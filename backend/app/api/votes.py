"""Vote API route — submit a vote with rate limiting."""

import structlog
from flask import Blueprint, request, g
from marshmallow import ValidationError as MarshmallowValidationError

from app.core.auth_middleware import require_auth
from app.core.exceptions import ValidationError, AppError
from app.core.rate_limiter import check_rate_limit
from app.services import vote_service
from app.schemas.vote_schema import VoteSchema

logger = structlog.get_logger(__name__)

votes_bp = Blueprint("votes", __name__, url_prefix="/api/polls")

_vote_schema = VoteSchema()


@votes_bp.route("/<poll_id>/vote", methods=["POST"])
@require_auth
def cast_vote(poll_id: str):
    """Submit a vote on a poll.

    Rate limited per IP to prevent abuse.
    """
    try:
        from flask import current_app

        # Skip rate limit for load tests with valid secret
        load_test_header = request.headers.get("X-Load-Test")
        load_test_secret = current_app.config.get("LOAD_TEST_SECRET")
        is_load_test = load_test_header and load_test_header == load_test_secret

        if not is_load_test:
            # Rate limit by IP
            rate_limit_per_minute = current_app.config.get("RATE_LIMIT_VOTES_PER_MINUTE", 10)
            client_ip = request.remote_addr or "unknown"
            check_rate_limit(f"vote:{client_ip}", max_requests=rate_limit_per_minute, window_seconds=60)

        # Validate input
        try:
            vote_input = _vote_schema.load(request.get_json() or {})
        except MarshmallowValidationError as validation_error:
            raise ValidationError(str(validation_error.messages))

        vote_response_dict = vote_service.cast_vote(
            poll_id=poll_id,
            option_id=vote_input["option_id"],
            user_id=g.user_id,
        )

        if vote_response_dict is None:
            logger.error("votes.cast_vote.unexpected_failure",
                         poll_id=poll_id, user_id=g.user_id)
            return {"success": False, "data": None, "error": "Vote processing failed"}, 500

        logger.info("votes.cast_vote.success", poll_id=poll_id, user_id=g.user_id)
        return {"success": True, "data": vote_response_dict, "error": None}, 201
    except AppError:
        raise
    except Exception as unexpected_error:
        logger.error("votes.cast_vote.failed",
                     error=str(unexpected_error), poll_id=poll_id)
        return {"success": False, "data": None, "error": "Internal server error"}, 500


@votes_bp.route("/<poll_id>/results", methods=["GET"])
def get_results(poll_id: str):
    """Get current vote counts for a poll (public, snapshot)."""
    try:
        poll_result_dict = vote_service.get_live_results(poll_id)

        if poll_result_dict is None:
            logger.error("votes.get_results.unexpected_failure", poll_id=poll_id)
            return {"success": False, "data": None, "error": "Failed to retrieve results"}, 500

        logger.info("votes.get_results.success", poll_id=poll_id)
        return {"success": True, "data": poll_result_dict, "error": None}
    except AppError:
        raise
    except Exception as unexpected_error:
        logger.error("votes.get_results.failed",
                     error=str(unexpected_error), poll_id=poll_id)
        return {"success": False, "data": None, "error": "Internal server error"}, 500
