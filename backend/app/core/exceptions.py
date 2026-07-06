"""Custom application exceptions with structured error codes."""


class AppError(Exception):
    """Base application error."""

    def __init__(self, message: str, status_code: int = 400, error_code: str = "APP_ERROR"):
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        super().__init__(self.message)


class AuthError(AppError):
    """Authentication or authorization failure."""

    def __init__(self, message: str = "Authentication required", error_code: str = "AUTH_ERROR"):
        super().__init__(message, status_code=401, error_code=error_code)


class ForbiddenError(AppError):
    """Action not permitted for this user."""

    def __init__(self, message: str = "Forbidden", error_code: str = "FORBIDDEN"):
        super().__init__(message, status_code=403, error_code=error_code)


class NotFoundError(AppError):
    """Requested resource does not exist."""

    def __init__(self, message: str = "Resource not found", error_code: str = "NOT_FOUND"):
        super().__init__(message, status_code=404, error_code=error_code)


class ConflictError(AppError):
    """Action conflicts with current state (e.g. duplicate vote)."""

    def __init__(self, message: str = "Conflict", error_code: str = "CONFLICT"):
        super().__init__(message, status_code=409, error_code=error_code)


class RateLimitError(AppError):
    """Request rate limit exceeded."""

    def __init__(self, message: str = "Rate limit exceeded", error_code: str = "RATE_LIMITED"):
        super().__init__(message, status_code=429, error_code=error_code)


class ValidationError(AppError):
    """Input validation failure."""

    def __init__(self, message: str = "Validation error", error_code: str = "VALIDATION_ERROR"):
        super().__init__(message, status_code=422, error_code=error_code)
