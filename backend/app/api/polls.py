"""Poll API routes — create, get, list, and close polls."""

import structlog
from flask import Blueprint, request, g
from marshmallow import ValidationError as MarshmallowValidationError

from app.core.auth_middleware import require_auth
from app.core.exceptions import ValidationError, AppError
from app.services import poll_service
from app.schemas.poll_schema import CreatePollSchema

logger = structlog.get_logger(__name__)

polls_bp = Blueprint("polls", __name__, url_prefix="/api/polls")

_create_schema = CreatePollSchema()


@polls_bp.route("", methods=["POST"])
@require_auth
def create_poll():
    """Create a new poll with options."""
    try:
        try:
            poll_creation_input = _create_schema.load(request.get_json() or {})
        except MarshmallowValidationError as validation_error:
            raise ValidationError(str(validation_error.messages))

        poll_response_dict = poll_service.create_poll(
            creator_id=g.user_id,
            title=poll_creation_input["title"],
            option_input_list=poll_creation_input["options"],
            description=poll_creation_input.get("description"),
            closes_at=poll_creation_input.get("closes_at"),
        )

        if poll_response_dict is None:
            logger.error("polls.create_poll.unexpected_failure")
            return {"success": False, "data": None, "error": "Poll creation failed"}, 500

        logger.info("polls.create_poll.success", poll_id=poll_response_dict.get("id"))
        return {"success": True, "data": poll_response_dict, "error": None}, 201
    except AppError:
        raise
    except Exception as unexpected_error:
        logger.error("polls.create_poll.failed", error=str(unexpected_error))
        return {"success": False, "data": None, "error": "Internal server error"}, 500


@polls_bp.route("/<poll_id>", methods=["GET"])
def get_poll(poll_id: str):
    """Get a single poll by ID (public)."""
    try:
        poll_response_dict = poll_service.get_poll(poll_id)

        if poll_response_dict is None:
            logger.error("polls.get_poll.unexpected_failure", poll_id=poll_id)
            return {"success": False, "data": None, "error": "Failed to retrieve poll"}, 500

        logger.info("polls.get_poll.success", poll_id=poll_id)
        return {"success": True, "data": poll_response_dict, "error": None}
    except AppError:
        raise
    except Exception as unexpected_error:
        logger.error("polls.get_poll.failed", error=str(unexpected_error), poll_id=poll_id)
        return {"success": False, "data": None, "error": "Internal server error"}, 500


@polls_bp.route("", methods=["GET"])
@require_auth
def list_my_polls():
    """List all polls created by the authenticated user."""
    try:
        poll_response_list = poll_service.list_polls_by_creator(g.user_id)

        logger.info("polls.list_my_polls.success",
                     user_id=g.user_id, count=len(poll_response_list))
        return {"success": True, "data": poll_response_list, "error": None}
    except AppError:
        raise
    except Exception as unexpected_error:
        logger.error("polls.list_my_polls.failed", error=str(unexpected_error))
        return {"success": False, "data": None, "error": "Internal server error"}, 500


@polls_bp.route("/<poll_id>/close", methods=["PATCH"])
@require_auth
def close_poll(poll_id: str):
    """Close a poll (creator only)."""
    try:
        poll_response_dict = poll_service.close_poll(poll_id, g.user_id)

        if poll_response_dict is None:
            logger.error("polls.close_poll.unexpected_failure", poll_id=poll_id)
            return {"success": False, "data": None, "error": "Failed to close poll"}, 500

        logger.info("polls.close_poll.success", poll_id=poll_id)
        return {"success": True, "data": poll_response_dict, "error": None}
    except AppError:
        raise
    except Exception as unexpected_error:
        logger.error("polls.close_poll.failed", error=str(unexpected_error), poll_id=poll_id)
        return {"success": False, "data": None, "error": "Internal server error"}, 500
