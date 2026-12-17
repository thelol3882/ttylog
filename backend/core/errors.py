"""Application error hierarchy. No FastAPI import: services and jobs raise these.

`core.exception_handlers` turns them into the wire envelope
`{"code", "message", "details", "trace_id"}` (same as the Django side).
"""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Base class. `message` must be safe to show to end users."""

    default_code = "app_error"
    default_message = "An application error occurred"
    default_status = 500

    def __init__(
        self,
        message: str | None = None,
        code: str | None = None,
        details: Any = None,
        status: int | None = None,
        *,
        field: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.message = message or self.default_message
        self.code = str(code or self.default_code)
        self.status = status or self.default_status
        self.field = field
        # `field="email"` is shorthand for the per-field shape of request validation errors.
        if details is None and field is not None:
            details = {field: [self.message]}
        self.details = details
        self.headers = headers or {}
        super().__init__(self.message)

    @property
    def status_code(self) -> int:  # Django-side name
        return self.status

    def __str__(self) -> str:
        return f"[{self.code}] {self.message}"

    def __repr__(self) -> str:
        return f"<{type(self).__name__} code={self.code!r} message={self.message!r} status={self.status}>"

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}


class NotFoundError(AppError):
    default_code = "not_found"
    default_message = "Resource not found"
    default_status = 404


class ConflictError(AppError):
    """Duplicate data, stale optimistic-lock `version`."""

    default_code = "conflict"
    default_message = "Resource conflict"
    default_status = 409


class ValidationError(AppError):
    """Business-rule input failure. 400 (the wire never uses 422)."""

    default_code = "validation_error"
    default_message = "Validation failed"
    default_status = 400


class BadRequestError(AppError):
    default_code = "bad_request"
    default_message = "Bad request"
    default_status = 400


class PermissionDeniedError(AppError):
    default_code = "permission_denied"
    default_message = "You do not have permission to perform this action"
    default_status = 403

    def __init__(
        self,
        message: str | None = None,
        code: str | None = None,
        details: Any = None,
        status: int | None = None,
        *,
        required_role: str | list[str] | None = None,
        field: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message, code, details, status, field=field, headers=headers)
        self.required_role = required_role
        if required_role is not None:  # folded into details like the Django handler does
            base = dict(self.details) if isinstance(self.details, dict) else {}
            base["required_role"] = required_role
            self.details = base


class UnauthorizedError(AppError):
    default_code = "unauthorized"
    default_message = "Authentication required"
    default_status = 401


class TooManyRequestsError(AppError):
    default_code = "throttled"
    default_message = "Request was throttled"
    default_status = 429

    def __init__(self, message: str | None = None, *, retry_after: int | None = None, **kw: Any) -> None:
        super().__init__(message, **kw)
        self.retry_after = retry_after
        if retry_after is not None:
            self.headers["Retry-After"] = str(retry_after)


class InternalServerError(AppError):
    default_code = "internal_server_error"
    default_message = "An internal server error occurred"
    default_status = 500


class ServiceUnavailableError(AppError):
    default_code = "service_unavailable"
    default_message = "Service temporarily unavailable"
    default_status = 503
