"""Poll service — CRUD operations and state machine enforcement."""

from datetime import datetime, timezone

import structlog

from app.core.database import get_session
from app.core.exceptions import NotFoundError, ForbiddenError, ValidationError, ConflictError, AppError
from app.models.poll import Poll, Option, VALID_TRANSITIONS_DICT

logger = structlog.get_logger(__name__)


def create_poll(
    creator_id: str,
    title: str,
    option_input_list: list[dict],
    description: str | None = None,
    closes_at: datetime | None = None,
) -> dict | None:
    """Create a new poll with options.

    Args:
        creator_id: ID of the user creating the poll
        title: Poll title/question
        option_input_list: List of {"label": str} dicts
        description: Optional description
        closes_at: Optional auto-close time

    Returns:
        Serialized poll dict, or None on unexpected failure
    """
    try:
        with get_session() as session:
            poll = Poll(
                title=title.strip(),
                description=description.strip() if description else None,
                status="active",
                creator_id=creator_id,
                closes_at=closes_at,
            )
            session.add(poll)
            session.flush()  # Get poll.id before creating options

            for position_index, option_input in enumerate(option_input_list):
                option = Option(
                    poll_id=poll.id,
                    label=option_input["label"].strip(),
                    position=position_index,
                )
                session.add(option)

            session.commit()
            session.refresh(poll)

            logger.info("poll_service.create_poll.success",
                        poll_id=poll.id, creator_id=creator_id,
                        option_count=len(option_input_list))
            return poll.to_dict()
    except AppError:
        raise
    except Exception as unexpected_error:
        logger.error("poll_service.create_poll.failed",
                     error=str(unexpected_error), creator_id=creator_id)
        return None


def get_poll(poll_id: str) -> dict | None:
    """Get a poll by ID.

    Args:
        poll_id: The poll's unique identifier

    Returns:
        Serialized poll dict, or None on unexpected failure

    Raises:
        NotFoundError: If poll does not exist
    """
    try:
        with get_session() as session:
            poll = session.query(Poll).filter(Poll.id == poll_id).first()
            if not poll:
                raise NotFoundError(f"Poll '{poll_id}' not found")

            # Auto-close expired polls
            is_expired = (
                poll.status == "active"
                and poll.closes_at
                and datetime.now(timezone.utc) >= poll.closes_at
            )
            if is_expired:
                poll.status = "closed"
                session.commit()
                logger.info("poll_service.get_poll.auto_closed", poll_id=poll.id)

            logger.info("poll_service.get_poll.success", poll_id=poll_id)
            return poll.to_dict()
    except AppError:
        raise
    except Exception as unexpected_error:
        logger.error("poll_service.get_poll.failed",
                     error=str(unexpected_error), poll_id=poll_id)
        return None


def list_polls_by_creator(creator_id: str) -> list[dict]:
    """List all polls created by a specific user.

    Args:
        creator_id: The creator's user ID

    Returns:
        List of serialized poll dicts (empty list on failure)
    """
    try:
        with get_session() as session:
            poll_list = (
                session.query(Poll)
                .filter(Poll.creator_id == creator_id)
                .order_by(Poll.created_at.desc())
                .all()
            )
            logger.info("poll_service.list_polls_by_creator.success",
                        creator_id=creator_id, count=len(poll_list))
            return [poll.to_dict() for poll in poll_list]
    except Exception as unexpected_error:
        logger.error("poll_service.list_polls_by_creator.failed",
                     error=str(unexpected_error), creator_id=creator_id)
        return []


def close_poll(poll_id: str, user_id: str) -> dict | None:
    """Close a poll manually.

    Only the creator can close a poll. Only active polls can be closed.

    Args:
        poll_id: The poll's unique identifier
        user_id: The requesting user's ID

    Returns:
        Serialized poll dict, or None on unexpected failure

    Raises:
        NotFoundError: If poll does not exist
        ForbiddenError: If user is not the creator
        ConflictError: If poll is not in a valid state for closing
    """
    try:
        with get_session() as session:
            poll = session.query(Poll).filter(Poll.id == poll_id).first()
            if not poll:
                raise NotFoundError(f"Poll '{poll_id}' not found")

            if poll.creator_id != user_id:
                raise ForbiddenError("Only the poll creator can close this poll")

            if not poll.check_can_transition_to("closed"):
                raise ConflictError(
                    f"Cannot close poll in '{poll.status}' state. "
                    f"Valid transitions: {VALID_TRANSITIONS_DICT.get(poll.status, [])}"
                )

            poll.status = "closed"
            session.commit()

            logger.info("poll_service.close_poll.success",
                        poll_id=poll.id, by_user=user_id)
            return poll.to_dict()
    except AppError:
        raise
    except Exception as unexpected_error:
        logger.error("poll_service.close_poll.failed",
                     error=str(unexpected_error), poll_id=poll_id, user_id=user_id)
        return None


def get_option_id_set_for_poll(poll_id: str) -> set[str]:
    """Get the set of valid option IDs for a poll.

    Used by vote_service to validate that a vote references a real option.

    Args:
        poll_id: The poll's unique identifier

    Returns:
        Set of option ID strings (empty set on failure)

    Raises:
        NotFoundError: If poll does not exist
    """
    try:
        with get_session() as session:
            poll = session.query(Poll).filter(Poll.id == poll_id).first()
            if not poll:
                raise NotFoundError(f"Poll '{poll_id}' not found")
            option_id_set = {opt.id for opt in poll.options}
            logger.info("poll_service.get_option_id_set_for_poll.success",
                        poll_id=poll_id, option_count=len(option_id_set))
            return option_id_set
    except AppError:
        raise
    except Exception as unexpected_error:
        logger.error("poll_service.get_option_id_set_for_poll.failed",
                     error=str(unexpected_error), poll_id=poll_id)
        return set()


def check_is_poll_voteable(poll_id: str) -> bool:
    """Check if a poll is currently accepting votes.

    Args:
        poll_id: The poll's unique identifier

    Returns:
        True if poll is active and accepting votes, False otherwise
    """
    try:
        with get_session() as session:
            poll = session.query(Poll).filter(Poll.id == poll_id).first()
            if not poll:
                logger.warning("poll_service.check_is_poll_voteable.not_found",
                               poll_id=poll_id)
                return False
            is_voteable = poll.check_is_voteable()
            logger.info("poll_service.check_is_poll_voteable.success",
                        poll_id=poll_id, is_voteable=is_voteable)
            return is_voteable
    except Exception as unexpected_error:
        logger.error("poll_service.check_is_poll_voteable.failed",
                     error=str(unexpected_error), poll_id=poll_id)
        return False


def get_poll_vote_context(poll_id: str) -> tuple[bool, set[str]]:
    """Get both voteable status and option IDs in a single DB query.

    Optimized for the vote hot path — one session, one query, one relationship
    load instead of two separate functions hitting the DB independently.

    Args:
        poll_id: The poll's unique identifier

    Returns:
        Tuple of (is_voteable, option_id_set). Returns (False, empty set) on failure.

    Raises:
        NotFoundError: If poll does not exist
    """
    try:
        with get_session() as session:
            poll = session.query(Poll).filter(Poll.id == poll_id).first()
            if not poll:
                raise NotFoundError(f"Poll '{poll_id}' not found")
            is_voteable = poll.check_is_voteable()
            option_id_set = {opt.id for opt in poll.options}
            return is_voteable, option_id_set
    except AppError:
        raise
    except Exception as unexpected_error:
        logger.error("poll_service.get_poll_vote_context.failed",
                     error=str(unexpected_error), poll_id=poll_id)
        return False, set()

