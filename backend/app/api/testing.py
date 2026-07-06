"""Testing API routes — manage load test users and reset polls.

Protected by LOAD_TEST_SECRET header.
"""

import structlog
from flask import Blueprint, request, jsonify

from app.core.database import get_session
from app.core.redis_client import get_redis
from app.core.security import hash_password, create_access_token
from app.models.user import User

logger = structlog.get_logger(__name__)

testing_bp = Blueprint("testing", __name__, url_prefix="/api/testing")

_TEST_PASSWORD = "LoadTest123!"


def _check_secret():
    """Verify X-Load-Test header matches the configured secret.

    Returns:
        None if authorized, or a JSON error response tuple if unauthorized
    """
    try:
        from flask import current_app
        secret_header = request.headers.get("X-Load-Test")
        expected_secret = current_app.config.get("LOAD_TEST_SECRET")
        if not secret_header or secret_header != expected_secret:
            logger.warning("testing._check_secret.unauthorized")
            return jsonify({"success": False, "error": "Unauthorized"}), 401
        return None
    except Exception as unexpected_error:
        logger.error("testing._check_secret.failed", error=str(unexpected_error))
        return jsonify({"success": False, "error": "Auth check failed"}), 500


@testing_bp.route("/users", methods=["GET"])
def get_test_users():
    """Return all existing test users with their emails."""
    try:
        auth_error_response = _check_secret()
        if auth_error_response:
            return auth_error_response

        with get_session() as session:
            test_user_list = session.query(User).filter(User.is_test == True).all()  # noqa: E712
            logger.info("testing.get_test_users.success", count=len(test_user_list))
            return jsonify({
                "success": True,
                "data": {
                    "count": len(test_user_list),
                    "users": [
                        {"id": user.id, "email": user.email, "display_name": user.display_name}
                        for user in test_user_list
                    ],
                    "password": _TEST_PASSWORD,
                },
            })
    except Exception as unexpected_error:
        logger.error("testing.get_test_users.failed", error=str(unexpected_error))
        return jsonify({"success": False, "error": "Internal server error"}), 500


@testing_bp.route("/users", methods=["POST"])
def create_test_users():
    """Create N test users. Request body: {"count": 50}"""
    try:
        auth_error_response = _check_secret()
        if auth_error_response:
            return auth_error_response

        request_body = request.get_json() or {}
        requested_count = request_body.get("count", 10)
        import os
        max_allowed_count = int(os.getenv("LOAD_TEST_MAX_USERS", "10000"))
        if requested_count > max_allowed_count:
            return jsonify({"success": False, "error": f"Max {max_allowed_count} users per request"}), 400

        password_hash = hash_password(_TEST_PASSWORD)
        created_count = 0

        with get_session() as session:
            # Find highest existing test user index
            import re
            existing_email_list = session.query(User.email).filter(
                User.is_test == True,  # noqa: E712
                User.email.like("loadtest_%@test.com"),
            ).all()

            max_existing_index = 0
            for (email,) in existing_email_list:
                index_match = re.search(r"loadtest_(\d+)@", email)
                if index_match:
                    max_existing_index = max(max_existing_index, int(index_match.group(1)))

            start_index = max_existing_index + 1

            for user_index in range(start_index, start_index + requested_count):
                user = User(
                    email=f"loadtest_{user_index}@test.com",
                    password_hash=password_hash,
                    display_name=f"Load Tester {user_index}",
                    is_test=True,
                )
                session.add(user)
                created_count += 1

            session.commit()

        logger.info("testing.create_test_users.success", created_count=created_count)
        return jsonify({
            "success": True,
            "data": {"created": created_count, "password": _TEST_PASSWORD},
        }), 201
    except Exception as unexpected_error:
        logger.error("testing.create_test_users.failed", error=str(unexpected_error))
        return jsonify({"success": False, "error": "Internal server error"}), 500


@testing_bp.route("/users", methods=["DELETE"])
def delete_test_users():
    """Delete all test users and their votes."""
    try:
        auth_error_response = _check_secret()
        if auth_error_response:
            return auth_error_response

        with get_session() as session:
            deleted_count = session.query(User).filter(User.is_test == True).delete()  # noqa: E712
            session.commit()

        logger.info("testing.delete_test_users.success", deleted_count=deleted_count)
        return jsonify({
            "success": True,
            "data": {"deleted": deleted_count},
        })
    except Exception as unexpected_error:
        logger.error("testing.delete_test_users.failed", error=str(unexpected_error))
        return jsonify({"success": False, "error": "Internal server error"}), 500


@testing_bp.route("/reset-poll/<poll_id>", methods=["POST"])
def reset_poll_dedup(poll_id: str):
    """Clear Redis dedup sets and counters for a poll.

    This allows re-running load tests on the same poll without
    getting 409 duplicate errors from previous runs.
    """
    try:
        auth_error_response = _check_secret()
        if auth_error_response:
            return auth_error_response

        redis = get_redis()

        # Find and delete all Redis keys for this poll
        redis_key_list = []
        cursor = 0
        while True:
            cursor, matched_key_list = redis.scan(cursor, match=f"poll:{poll_id}:*", count=100)
            redis_key_list.extend(matched_key_list)
            if cursor == 0:
                break

        cleared_count = 0
        if redis_key_list:
            cleared_count = redis.delete(*redis_key_list)

        logger.info("testing.reset_poll_dedup.success",
                     poll_id=poll_id, cleared_count=cleared_count,
                     key_count=len(redis_key_list))
        return jsonify({
            "success": True,
            "data": {"cleared": cleared_count, "keys": len(redis_key_list)},
        })
    except Exception as unexpected_error:
        logger.error("testing.reset_poll_dedup.failed",
                     error=str(unexpected_error), poll_id=poll_id)
        return jsonify({"success": False, "error": "Internal server error"}), 500


@testing_bp.route("/tokens", methods=["POST"])
def bulk_generate_tokens():
    """Generate JWTs for test users in bulk — no login required.

    Request body: {"count": 500}

    This skips bcrypt password verification entirely and signs JWTs
    directly, reducing setup from minutes to seconds.
    """
    try:
        auth_error_response = _check_secret()
        if auth_error_response:
            return auth_error_response

        from flask import current_app

        request_body = request.get_json() or {}
        requested_count = request_body.get("count", 100)

        secret_key = current_app.config["JWT_SECRET_KEY"]
        expires_minutes = current_app.config["JWT_ACCESS_TOKEN_EXPIRES_MINUTES"]

        with get_session() as session:
            test_user_list = (
                session.query(User)
                .filter(User.is_test == True)  # noqa: E712
                .limit(requested_count)
                .all()
            )

            token_list = []
            for user in test_user_list:
                access_token = create_access_token(user.id, secret_key, expires_minutes)
                token_list.append({
                    "user_id": user.id,
                    "email": user.email,
                    "token": access_token,
                })

        logger.info("testing.bulk_generate_tokens.success",
                     generated_count=len(token_list))
        return jsonify({
            "success": True,
            "data": {
                "count": len(token_list),
                "tokens": token_list,
            },
        })
    except Exception as unexpected_error:
        logger.error("testing.bulk_generate_tokens.failed",
                     error=str(unexpected_error))
        return jsonify({"success": False, "error": "Internal server error"}), 500
