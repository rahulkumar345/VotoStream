"""Auth API routes — registration, login, logout, and user info."""

import structlog
from flask import Blueprint, request, g
from marshmallow import ValidationError as MarshmallowValidationError

from app.core.auth_middleware import require_auth
from app.core.exceptions import ValidationError, AppError
from app.services import auth_service
from app.schemas.auth_schema import RegisterSchema, LoginSchema

logger = structlog.get_logger(__name__)

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")

_register_schema = RegisterSchema()
_login_schema = LoginSchema()


@auth_bp.route("/register", methods=["POST"])
def register():
    """Create a new user account."""
    try:
        try:
            registration_input = _register_schema.load(request.get_json() or {})
        except MarshmallowValidationError as validation_error:
            raise ValidationError(str(validation_error.messages))

        user_response_dict = auth_service.register_user(
            email=registration_input["email"],
            password=registration_input["password"],
            display_name=registration_input["display_name"],
        )

        if user_response_dict is None:
            logger.error("auth.register.unexpected_failure")
            return {"success": False, "data": None, "error": "Registration failed"}, 500

        logger.info("auth.register.success", email=registration_input["email"])
        return {"success": True, "data": user_response_dict, "error": None}, 201
    except AppError:
        raise
    except Exception as unexpected_error:
        logger.error("auth.register.failed", error=str(unexpected_error))
        return {"success": False, "data": None, "error": "Internal server error"}, 500


@auth_bp.route("/login", methods=["POST"])
def login():
    """Authenticate and receive a JWT."""
    try:
        from flask import current_app

        try:
            login_input = _login_schema.load(request.get_json() or {})
        except MarshmallowValidationError as validation_error:
            raise ValidationError(str(validation_error.messages))

        login_response_dict = auth_service.login_user(
            email=login_input["email"],
            password=login_input["password"],
            secret_key=current_app.config["JWT_SECRET_KEY"],
            expires_minutes=current_app.config["JWT_ACCESS_TOKEN_EXPIRES_MINUTES"],
        )

        if login_response_dict is None:
            logger.error("auth.login.unexpected_failure")
            return {"success": False, "data": None, "error": "Login failed"}, 500

        logger.info("auth.login.success", email=login_input["email"])
        return {"success": True, "data": login_response_dict, "error": None}
    except AppError:
        raise
    except Exception as unexpected_error:
        logger.error("auth.login.failed", error=str(unexpected_error))
        return {"success": False, "data": None, "error": "Internal server error"}, 500


@auth_bp.route("/logout", methods=["POST"])
@require_auth
def logout():
    """Revoke the current JWT."""
    try:
        from flask import current_app

        token_ttl_seconds = current_app.config["JWT_ACCESS_TOKEN_EXPIRES_MINUTES"] * 60
        auth_service.logout_token(g.token_jti, ttl_seconds=token_ttl_seconds)

        logger.info("auth.logout.success", user_id=g.user_id)
        return {"success": True, "data": {"message": "Logged out"}, "error": None}
    except AppError:
        raise
    except Exception as unexpected_error:
        logger.error("auth.logout.failed", error=str(unexpected_error))
        return {"success": False, "data": None, "error": "Internal server error"}, 500


@auth_bp.route("/me", methods=["GET"])
@require_auth
def me():
    """Get the current authenticated user's info."""
    try:
        user_response_dict = auth_service.get_user_by_id(g.user_id)
        if not user_response_dict:
            return {"success": False, "data": None, "error": "User not found"}, 404

        logger.info("auth.me.success", user_id=g.user_id)
        return {"success": True, "data": user_response_dict, "error": None}
    except AppError:
        raise
    except Exception as unexpected_error:
        logger.error("auth.me.failed", error=str(unexpected_error))
        return {"success": False, "data": None, "error": "Internal server error"}, 500
