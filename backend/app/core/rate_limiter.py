"""Redis-based sliding window rate limiter."""

import structlog

from app.core.exceptions import RateLimitError
from app.core.redis_client import get_redis

logger = structlog.get_logger(__name__)


def check_rate_limit(
    key: str,
    max_requests: int,
    window_seconds: int = 60,
) -> None:
    """Check if a request is within the rate limit.

    Uses a simple Redis counter with TTL expiry. The first request in a
    window sets the key with a TTL. Subsequent requests increment the counter.
    When the counter exceeds max_requests, a RateLimitError is raised.

    Args:
        key: Unique identifier for the rate limit bucket (e.g. "vote:192.168.1.1")
        max_requests: Maximum number of requests allowed in the window
        window_seconds: Duration of the rate limit window in seconds

    Raises:
        RateLimitError: When the rate limit is exceeded
    """
    try:
        redis = get_redis()
        rate_key = f"rate:{key}"

        current_request_count = redis.get(rate_key)

        if current_request_count is None:
            # First request in this window — set counter with TTL
            pipe = redis.pipeline()
            pipe.set(rate_key, 1)
            pipe.expire(rate_key, window_seconds)
            pipe.execute()
            logger.info("rate_limiter.check_rate_limit.window_started",
                        key=key, window_seconds=window_seconds)
            return

        if int(current_request_count) >= max_requests:
            remaining_ttl = redis.ttl(rate_key)
            logger.warning("rate_limiter.check_rate_limit.exceeded",
                           key=key, current_count=int(current_request_count),
                           max_requests=max_requests)
            raise RateLimitError(
                f"Rate limit exceeded. Try again in {remaining_ttl} seconds."
            )

        redis.incr(rate_key)
    except RateLimitError:
        raise  # Let rate limit errors propagate to global handler
    except Exception as unexpected_error:
        logger.error("rate_limiter.check_rate_limit.failed",
                     error=str(unexpected_error), key=key)
        # Fail open — don't block requests if rate limiter has issues
        return
