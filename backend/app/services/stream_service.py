"""SSE stream service — Server-Sent Events via Redis Pub/Sub."""

import json

import structlog

from app.core.redis_client import get_redis

logger = structlog.get_logger(__name__)


def stream_results(poll_id: str):
    """Generator that yields SSE-formatted events for a poll's live results.

    Uses Redis Pub/Sub to listen for vote updates. Each time a vote is cast,
    the updated results are published to the poll's channel and forwarded
    to all connected SSE clients.

    Sends a heartbeat comment every 15 seconds to detect dead connections
    and free up Waitress threads.

    Args:
        poll_id: The poll's unique identifier

    Yields:
        SSE-formatted strings: "data: {...}\\n\\n"
    """
    redis = get_redis()
    pubsub = redis.pubsub()
    channel_name = f"poll:{poll_id}:results"

    pubsub.subscribe(channel_name)
    logger.info("stream_service.stream_results.connected",
                poll_id=poll_id, channel=channel_name)

    try:
        while True:
            # get_message with timeout instead of blocking listen()
            # This lets us send heartbeats and detect dead connections
            message = pubsub.get_message(ignore_subscribe_messages=True, timeout=15.0)
            if message is not None and message["type"] == "message":
                event_payload = message["data"]
                yield f"data: {event_payload}\n\n"
            else:
                # Send SSE comment as heartbeat (keeps connection alive,
                # triggers write error if client disconnected)
                yield ": heartbeat\n\n"
    except (GeneratorExit, BrokenPipeError):
        logger.info("stream_service.stream_results.disconnected",
                     poll_id=poll_id)
    except Exception as unexpected_error:
        logger.error("stream_service.stream_results.failed",
                     error=str(unexpected_error), poll_id=poll_id)
    finally:
        pubsub.unsubscribe(channel_name)
        pubsub.close()
