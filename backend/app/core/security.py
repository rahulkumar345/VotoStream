"""JWT token management and password hashing utilities."""

import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
import structlog

from app.core.exceptions import AuthError

logger = structlog.get_logger(__name__)


def hash_password(plain_password: str) -> str | None:
    """Hash a plaintext password with bcrypt (cost factor 12).

    Args:
        plain_password: The plaintext password to hash

    Returns:
        Bcrypt hash string, or None on unexpected failure
    """
    try:
        salt = bcrypt.gensalt(rounds=12)
        hashed = bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")
        logger.info("security.hash_password.success")
        return hashed
    except Exception as unexpected_error:
        logger.error("security.hash_password.failed", error=str(unexpected_error))
        return None


def check_is_password_valid(plain_password: str, hashed_password: str) -> bool:
    """Check if a plaintext password matches a bcrypt hash.

    Args:
        plain_password: The plaintext password to verify
        hashed_password: The bcrypt hash to check against

    Returns:
        True if password matches, False otherwise (including on errors)
    """
    try:
        is_valid = bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
        logger.info("security.check_is_password_valid.completed", is_valid=is_valid)
        return is_valid
    except Exception as unexpected_error:
        logger.error("security.check_is_password_valid.failed",
                     error=str(unexpected_error))
        return False


def create_access_token(
    user_id: str,
    secret_key: str,
    expires_minutes: int = 60,
) -> str | None:
    """Create a JWT access token.

    Token payload includes:
    - sub: user ID
    - jti: unique token ID (for blocklist/revocation)
    - exp: expiration timestamp
    - iat: issued-at timestamp

    Args:
        user_id: The user's unique identifier
        secret_key: JWT signing key
        expires_minutes: Token validity duration in minutes

    Returns:
        Encoded JWT string, or None on unexpected failure
    """
    try:
        now = datetime.now(timezone.utc)
        token_payload_dict = {
            "sub": user_id,
            "jti": str(uuid.uuid4()),
            "exp": now + timedelta(minutes=expires_minutes),
            "iat": now,
        }
        access_token = jwt.encode(token_payload_dict, secret_key, algorithm="HS256")
        logger.info("security.create_access_token.success", user_id=user_id)
        return access_token
    except Exception as unexpected_error:
        logger.error("security.create_access_token.failed",
                     error=str(unexpected_error), user_id=user_id)
        return None


def decode_access_token(token: str, secret_key: str) -> dict:
    """Decode and validate a JWT access token.

    Args:
        token: The JWT string to decode
        secret_key: JWT signing key

    Returns:
        The token payload dict on success

    Raises:
        AuthError: On expired or invalid tokens
    """
    try:
        token_payload_dict = jwt.decode(token, secret_key, algorithms=["HS256"])
        logger.info("security.decode_access_token.success",
                     user_id=token_payload_dict.get("sub"))
        return token_payload_dict
    except jwt.ExpiredSignatureError:
        raise AuthError("Token has expired", error_code="TOKEN_EXPIRED")
    except jwt.InvalidTokenError:
        raise AuthError("Invalid token", error_code="TOKEN_INVALID")
    except Exception as unexpected_error:
        logger.error("security.decode_access_token.failed",
                     error=str(unexpected_error))
        raise AuthError("Token processing failed", error_code="TOKEN_ERROR")
