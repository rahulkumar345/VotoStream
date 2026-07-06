"""Authentication service — registration, login, and token management."""

import structlog

from app.core.database import get_session
from app.core.exceptions import AuthError, ConflictError, AppError
from app.core.security import hash_password, check_is_password_valid, create_access_token
from app.core.redis_client import get_redis
from app.models.user import User

logger = structlog.get_logger(__name__)


def register_user(email: str, password: str, display_name: str, is_test: bool = False) -> dict | None:
    """Register a new user account.

    Args:
        email: User's email address (must be unique)
        password: Plaintext password (will be hashed)
        display_name: User's display name
        is_test: Whether this is a load-test account

    Returns:
        Dict with user data, or None on unexpected failure

    Raises:
        ConflictError: If email already exists
    """
    try:
        with get_session() as session:
            existing_user = session.query(User).filter(User.email == email.lower()).first()
            if existing_user:
                raise ConflictError("An account with this email already exists")

            password_hash = hash_password(password)
            if password_hash is None:
                logger.error("auth_service.register_user.hash_failed", email=email)
                return None

            user = User(
                email=email.lower().strip(),
                password_hash=password_hash,
                display_name=display_name.strip(),
                is_test=is_test,
            )
            session.add(user)
            session.commit()

            logger.info("auth_service.register_user.success",
                        user_id=user.id, email=user.email, is_test=is_test)
            return user.to_dict()
    except AppError:
        raise
    except Exception as unexpected_error:
        logger.error("auth_service.register_user.failed",
                     error=str(unexpected_error), email=email)
        return None


def login_user(email: str, password: str, secret_key: str, expires_minutes: int) -> dict | None:
    """Authenticate a user and return a JWT.

    Args:
        email: User's email address
        password: Plaintext password to verify
        secret_key: JWT signing key
        expires_minutes: Token expiry duration

    Returns:
        Dict with access_token and user data, or None on unexpected failure

    Raises:
        AuthError: If credentials are invalid
    """
    try:
        with get_session() as session:
            user = session.query(User).filter(User.email == email.lower()).first()
            if not user:
                raise AuthError("Invalid email or password", error_code="INVALID_CREDENTIALS")

            is_password_valid = check_is_password_valid(password, user.password_hash)
            if not is_password_valid:
                raise AuthError("Invalid email or password", error_code="INVALID_CREDENTIALS")

            access_token = create_access_token(user.id, secret_key, expires_minutes)
            if access_token is None:
                logger.error("auth_service.login_user.token_creation_failed",
                             user_id=user.id)
                return None

            logger.info("auth_service.login_user.success", user_id=user.id)
            return {
                "access_token": access_token,
                "token_type": "bearer",
                "user": user.to_dict(),
            }
    except AppError:
        raise
    except Exception as unexpected_error:
        logger.error("auth_service.login_user.failed",
                     error=str(unexpected_error), email=email)
        return None


def logout_token(jti: str, ttl_seconds: int = 3600) -> None:
    """Add a JWT's jti to the Redis blocklist (revoke it).

    Args:
        jti: The unique token identifier from the JWT payload
        ttl_seconds: How long to keep the blocklist entry (should match token expiry)
    """
    try:
        redis = get_redis()
        redis.set(f"blocklist:{jti}", "1", ex=ttl_seconds)
        logger.info("auth_service.logout_token.success", jti=jti)
    except Exception as unexpected_error:
        logger.error("auth_service.logout_token.failed",
                     error=str(unexpected_error), jti=jti)


def get_user_by_id(user_id: str) -> dict | None:
    """Look up a user by ID and return their public data.

    Args:
        user_id: The user's unique identifier

    Returns:
        User dict, or None if not found or on error
    """
    try:
        with get_session() as session:
            user = session.query(User).filter(User.id == user_id).first()
            if not user:
                logger.warning("auth_service.get_user_by_id.not_found",
                               user_id=user_id)
                return None
            logger.info("auth_service.get_user_by_id.success", user_id=user_id)
            return user.to_dict()
    except Exception as unexpected_error:
        logger.error("auth_service.get_user_by_id.failed",
                     error=str(unexpected_error), user_id=user_id)
        return None
