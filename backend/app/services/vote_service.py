"""Vote service — Redis-backed vote processing with dedup and buffering."""

import json
from datetime import datetime, timezone

import structlog

from app.core.exceptions import ConflictError, ValidationError, AppError
from app.core.redis_client import get_redis
from app.services import poll_service

logger = structlog.get_logger(__name__)


def cast_vote(poll_id: str, option_id: str, user_id: str) -> dict | None:
    """Process a vote through the Redis pipeline.

    Flow:
    1. Verify poll exists and is voteable
    2. Verify option belongs to poll
    3. Check Redis SET for dedup (has user already voted?)
    4. Pipeline: INCR option counter + INCR total + RPUSH buffer + PUBLISH update
       (all in ONE Redis round-trip)

    Args:
        poll_id: ID of the poll being voted on
        option_id: ID of the chosen option
        user_id: ID of the voting user

    Returns:
        Dict with vote confirmation, or None on unexpected failure

    Raises:
        ValidationError: If poll is not active or option is invalid
        ConflictError: If user has already voted on this poll
    """
    try:
        redis = get_redis()

        # 1. Get poll context in ONE db query (voteable status + option IDs)
        is_voteable, valid_option_id_set = poll_service.get_poll_vote_context(poll_id)
        if not is_voteable:
            raise ValidationError("This poll is not accepting votes")

        # 2. Verify option belongs to poll
        if option_id not in valid_option_id_set:
            raise ValidationError(f"Option '{option_id}' is not a valid option for this poll")

        # 3. Dedup check: has this user already voted?
        voters_key = f"poll:{poll_id}:voters"
        is_already_voted = not redis.sadd(voters_key, user_id)
        if is_already_voted:
            raise ConflictError("You have already voted on this poll")

        # 4. Pipeline: batch all remaining writes into ONE Redis round-trip
        option_count_key = f"poll:{poll_id}:option:{option_id}:count"
        total_count_key = f"poll:{poll_id}:total"
        vote_record_json = json.dumps({
            "poll_id": poll_id,
            "option_id": option_id,
            "user_id": user_id,
            "voted_at": datetime.now(timezone.utc).isoformat(),
        })

        pipe = redis.pipeline()
        pipe.incr(option_count_key)                            # returns new option count
        pipe.incr(total_count_key)                             # returns new total
        pipe.rpush(f"poll:{poll_id}:buffer", vote_record_json)
        # Also read counts for OTHER options in the same pipeline
        other_option_id_list = [oid for oid in valid_option_id_set if oid != option_id]
        for other_id in other_option_id_list:
            pipe.get(f"poll:{poll_id}:option:{other_id}:count")
        pipeline_result_list = pipe.execute()

        new_option_count = pipeline_result_list[0]
        new_total_count = pipeline_result_list[1]
        # pipeline_result_list[2] = RPUSH result (ignore)
        # pipeline_result_list[3:] = other option counts

        # Build full results snapshot for SSE broadcast using pipeline results
        # Reuses valid_option_id_set from validation (no extra DB query)
        # Uses INCR result for voted option (no extra Redis read)
        option_count_dict = {option_id: new_option_count}
        for i, other_id in enumerate(other_option_id_list):
            count_value = pipeline_result_list[3 + i]
            option_count_dict[other_id] = int(count_value) if count_value else 0

        redis.publish(f"poll:{poll_id}:results", json.dumps({
            "type": "vote_update",
            "poll_id": poll_id,
            "options": option_count_dict,
            "total": new_total_count,
        }))

        logger.info(
            "vote_service.cast_vote.success",
            poll_id=poll_id,
            option_id=option_id,
            user_id=user_id,
            option_count=new_option_count,
            total=new_total_count,
        )

        return {
            "poll_id": poll_id,
            "option_id": option_id,
            "message": "Vote recorded successfully",
        }
    except AppError:
        raise
    except Exception as unexpected_error:
        logger.error("vote_service.cast_vote.failed",
                     error=str(unexpected_error),
                     poll_id=poll_id, option_id=option_id, user_id=user_id)
        return None


def get_live_results(poll_id: str) -> dict | None:
    """Get current vote counts from Redis (real-time, not from DB).

    Args:
        poll_id: The poll's unique identifier

    Returns:
        Dict with option counts and total votes, or None on failure
    """
    try:
        redis = get_redis()
        valid_option_id_set = poll_service.get_option_id_set_for_poll(poll_id)

        option_count_dict = {}
        for option_id in valid_option_id_set:
            count_value = redis.get(f"poll:{poll_id}:option:{option_id}:count")
            option_count_dict[option_id] = int(count_value) if count_value else 0

        total_count_value = redis.get(f"poll:{poll_id}:total")

        live_result_dict = {
            "poll_id": poll_id,
            "options": option_count_dict,
            "total": int(total_count_value) if total_count_value else 0,
        }

        logger.info("vote_service.get_live_results.success",
                     poll_id=poll_id, total=live_result_dict["total"])
        return live_result_dict
    except AppError:
        raise
    except Exception as unexpected_error:
        logger.error("vote_service.get_live_results.failed",
                     error=str(unexpected_error), poll_id=poll_id)
        return None
