"""Password policy on EVERY user-chosen password (change / reset / setup completion).

PROPAGATION (MUST PROPAGATE): a serializer's bare ``min_length`` is not enough - the configured
policy (length, common, numeric, similarity to the user's own email/name, HIBP breach check) must
run on each path that hashes a user-supplied password. Delegates to ``core.password_validators``.
"""

from __future__ import annotations

from core.password_validators import validate_password
from core.config import get_core_settings

from auth_service.context import ServiceContext
from auth_service.errors import AuthErrorCode


async def enforce_password_policy(ctx: ServiceContext, password: str, *, email: str | None = None, full_name: str | None = None) -> None:
    """Raises ``ValidationError(code="password_too_weak")`` with all messages joined."""
    await validate_password(
        password,
        user_attrs={"email": email, "full_name": full_name},
        cache=ctx.core_cache,
        settings=get_core_settings(),
    )


__all__ = ["AuthErrorCode", "enforce_password_policy"]
