"""Flask application factory — assembles the app with all blueprints and middleware."""

import structlog
from flask import Flask, jsonify
from flask_cors import CORS

from app.config import Config
from app.core.database import init_db, create_tables
from app.core.redis_client import init_redis
from app.core.exceptions import AppError
from app.workers.flush_worker import FlushWorker

# Configure structlog for JSON-formatted, structured logging
structlog.configure(
    processors=[
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.JSONRenderer(),
    ],
    wrapper_class=structlog.stdlib.BoundLogger,
    context_class=dict,
    logger_factory=structlog.PrintLoggerFactory(),
)

logger = structlog.get_logger(__name__)

# Module-level flush worker reference
_flush_worker = None


def create_app(config: Config | None = None) -> Flask:
    """Create and configure the Flask application.

    Args:
        config: Configuration object. Defaults to Config() if not provided.

    Returns:
        Configured Flask application instance
    """
    global _flush_worker

    flask_app = Flask(__name__)

    # Load config
    cfg = config or Config()
    flask_app.config["JWT_SECRET_KEY"] = cfg.JWT_SECRET_KEY
    flask_app.config["JWT_ACCESS_TOKEN_EXPIRES_MINUTES"] = cfg.JWT_ACCESS_TOKEN_EXPIRES_MINUTES
    flask_app.config["RATE_LIMIT_VOTES_PER_MINUTE"] = cfg.RATE_LIMIT_VOTES_PER_MINUTE
    flask_app.config["LOAD_TEST_SECRET"] = cfg.LOAD_TEST_SECRET

    # CORS
    CORS(flask_app, origins=cfg.CORS_ORIGINS.split(","), supports_credentials=True)

    # Initialize database
    init_db(cfg.DATABASE_URL, echo=cfg.SQLALCHEMY_ECHO)

    # Import models so they register with Base before creating tables
    import app.models  # noqa: F401
    create_tables()

    # Initialize Redis
    try:
        init_redis(cfg.REDIS_URL)
        logger.info("redis.connected", url=cfg.REDIS_URL)
    except Exception as e:
        logger.error("redis.connection_failed", error=str(e))
        raise

    # Register blueprints
    from app.api.auth import auth_bp
    from app.api.polls import polls_bp
    from app.api.votes import votes_bp
    from app.api.stream import stream_bp
    from app.api.testing import testing_bp

    flask_app.register_blueprint(auth_bp)
    flask_app.register_blueprint(polls_bp)
    flask_app.register_blueprint(votes_bp)
    flask_app.register_blueprint(stream_bp)
    flask_app.register_blueprint(testing_bp)

    # Global error handler for AppError hierarchy
    @flask_app.errorhandler(AppError)
    def handle_app_error(error: AppError):
        logger.warning(
            "app.error",
            error_code=error.error_code,
            message=error.message,
            status_code=error.status_code,
        )
        return jsonify({
            "success": False,
            "data": None,
            "error": {
                "code": error.error_code,
                "message": error.message,
            },
        }), error.status_code

    # Catch-all for unexpected errors
    @flask_app.errorhandler(Exception)
    def handle_unexpected_error(error: Exception):
        logger.exception("app.unexpected_error", error=str(error))
        return jsonify({
            "success": False,
            "data": None,
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "An unexpected error occurred",
            },
        }), 500

    # Health check endpoint
    @flask_app.route("/api/health", methods=["GET"])
    def health():
        return {"status": "ok"}

    # Start flush worker (only if not in testing)
    if not isinstance(config, type) or not getattr(config, "_testing", False):
        _flush_worker = FlushWorker(interval_seconds=cfg.FLUSH_INTERVAL_SECONDS)
        _flush_worker.start()

    logger.info("app.started", cors_origins=cfg.CORS_ORIGINS)

    return flask_app
