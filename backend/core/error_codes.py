"""Error-code registry. Packages declare a StrEnum of their codes and register it so two
packages cannot silently claim the same code string."""

from __future__ import annotations

from enum import StrEnum


class CoreErrorCode(StrEnum):
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    VALIDATION_ERROR = "validation_error"
    INVALID = "invalid"  # request (body/query) validation, per-field details
    PARSE_ERROR = "parse_error"
    BAD_REQUEST = "bad_request"
    PERMISSION_DENIED = "permission_denied"
    UNAUTHORIZED = "unauthorized"
    NOT_AUTHENTICATED = "not_authenticated"
    THROTTLED = "throttled"
    METHOD_NOT_ALLOWED = "method_not_allowed"
    API_ERROR = "api_error"
    SERVICE_UNAVAILABLE = "service_unavailable"
    INTERNAL_SERVER_ERROR = "internal_server_error"
    PASSWORD_PWNED = "password_pwned"


_REGISTRY: dict[str, str] = {}


def register_error_codes(owner: str, codes: type[StrEnum]) -> type[StrEnum]:
    """Register `codes` for `owner` (e.g. "auth_service"). Raises if a code string is already
    owned by ANOTHER PACKAGE. A value already owned by "core" (e.g. "not_found") is tolerated and
    stays core's: packages should not re-declare core codes (raise with `code=CoreErrorCode.X`)
    but doing so does not crash. Re-registering by the same owner is a no-op. Returns `codes`."""
    for member in codes:
        existing = _REGISTRY.get(member.value)
        if existing is not None and existing not in (owner, "core"):
            raise ValueError(f"error code {member.value!r} already registered by {existing!r}")
    for member in codes:
        _REGISTRY.setdefault(member.value, owner)
    return codes


def registered_error_codes() -> dict[str, str]:
    """code -> owner."""
    return dict(_REGISTRY)


register_error_codes("core", CoreErrorCode)
