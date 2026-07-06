"""Authentication middleware — @require_auth decorator for protected routes."""

from functools import wraps

import structlog
from flask import g, request

from app.core.exceptions import AuthError
from app.core.redis_client import get_redis
from app.core.security import decode_access_token

logger = structlog.get_logger(__name__)


def require_auth(f):
    """Decorator that enforces JWT authentication on a route.

    Extracts the Bearer token from the Authorization header, decodes it,
    checks the token blocklist (for logout support), and sets g.user_id
    for downstream route handlers.

    Usage:
        @app.route("/protected")
        @require_auth
        def protected_route():
            user_id = g.user_id  # guaranteed to be set
    """

    @wraps(f)
    def decorated(*args, **kwargs):
        try:
            auth_header = request.headers.get("Authorization", "")

            if not auth_header.startswith("Bearer "):
                raise AuthError("Missing or malformed Authorization header")

            bearer_token = auth_header.split(" ", 1)[1]

            # Import here to avoid circular import with app factory
            from flask import current_app

            secret_key = current_app.config.get("JWT_SECRET_KEY")
            token_payload_dict = decode_access_token(bearer_token, secret_key)

            # Check if token has been revoked (logout blocklist)
            token_jti = token_payload_dict.get("jti")
            if token_jti:
                redis = get_redis()
                is_token_revoked = redis.get(f"blocklist:{token_jti}")
                if is_token_revoked:
                    raise AuthError("Token has been revoked", error_code="TOKEN_REVOKED")

            # Set user context for the rest of the request
            g.user_id = token_payload_dict["sub"]
            g.token_jti = token_jti

            logger.info("auth_middleware.require_auth.success",
                        user_id=g.user_id)

            return f(*args, **kwargs)
        except AuthError:
            raise  # Let auth errors propagate to global handler
        except Exception as unexpected_error:
            logger.error("auth_middleware.require_auth.failed",
                         error=str(unexpected_error))
            raise AuthError("Authentication processing failed")

    return decorated
