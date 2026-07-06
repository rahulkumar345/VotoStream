"""Redis client singleton for caching, pub/sub, and rate limiting."""

import redis
import structlog

logger = structlog.get_logger(__name__)

# Module-level singleton — initialized once in create_app
_redis_client: redis.Redis | None = None


def init_redis(redis_url: str):
    """Initialize the Redis client.

    Called once during app startup from the Flask app factory.

    Args:
        redis_url: Redis connection URL (e.g. redis://localhost:6379/0)
    """
    try:
        global _redis_client
        _redis_client = redis.Redis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=5,
            socket_timeout=5,
            retry_on_timeout=True,
        )
        # Verify connection
        _redis_client.ping()
        logger.info("redis_client.init_redis.success", redis_url=redis_url)
    except Exception as unexpected_error:
        logger.error("redis_client.init_redis.failed",
                     error=str(unexpected_error), redis_url=redis_url)
        raise


def get_redis() -> redis.Redis:
    """Get the Redis client instance.

    Returns:
        The initialized Redis client

    Raises:
        RuntimeError: If Redis has not been initialized
    """
    if _redis_client is None:
        raise RuntimeError("Redis not initialized. Call init_redis() first.")
    return _redis_client
