"""The identity provider's seam into core: ``actor_resolver``.

    install_core(app, actor_resolver=auth_service.actor_resolver)

Contract (core's ``resolve_actor``): no credentials -> ``None``; credentials present but
invalid / expired / revoked -> ``UnauthorizedError`` (401, even on ``OptionalActor`` endpoints, like
simplejwt). ``is_staff`` / ``is_superuser`` imply every role in ``CORE_ADMIN_ROLES``; the user's
``roles`` are added.

* HTTP: ``Authorization: Bearer <access JWT>``. After signature / expiry / type validation the
  token's ``session_family_id`` is checked against the revoked-family deny-list (fall-open on a
  cache outage and for old tokens without the claim, bounded by the access-token lifetime); the
  user must exist and be active. The verified claims are left on ``conn.state.access_claims``
  (``POST /me/password/`` spares the caller's own family with them).
* WebSocket: ``?ticket=`` (single-use ticket minted by ``POST /ws-ticket/``). An unknown / expired /
  already-used ticket -> anonymous (``None``), like the Django ws middleware, so the consumer closes
  4401. ``?token=`` (access JWT) only when ``AUTH_WS_ALLOW_QUERY_TOKEN`` is on.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from starlette.requests import HTTPConnection

from core.config import get_core_settings
from core.errors import UnauthorizedError
from core.permissions import Actor

from auth_service import tokens as jwt_tokens
from auth_service.deps import build_services
from auth_service.constants import RESERVED_ROLE_SUPERUSER
from auth_service.errors import AuthErrorCode as C
from auth_service.events import SessionIssued  # noqa: F401  (re-export convenience)
from auth_service.services import AuthServices
from auth_service.settings import AuthSettings, get_auth_settings

_NOT_VALID_MSG = "Given token not valid for any token type"


def actor_from_user(user: Any) -> Actor:
    """``Actor`` for a user row: staff / superuser -> ``CORE_ADMIN_ROLES``; plus ``user.roles``."""
    roles: set[str] = set()
    if getattr(user, "is_superuser", False) or getattr(user, "is_staff", False):
        roles |= set(get_core_settings().admin_roles)
    roles.update(getattr(user, "roles", None) or [])
    roles.discard(RESERVED_ROLE_SUPERUSER)  # never trust it from the roles column
    if getattr(user, "is_superuser", False):
        roles.add(RESERVED_ROLE_SUPERUSER)  # the ONLY way an Actor gets it (rbac's bypass key)
    return Actor(id=user.id, roles=frozenset(roles), email=getattr(user, "email", None))


def _not_valid(message: str = _NOT_VALID_MSG) -> UnauthorizedError:
    return UnauthorizedError(
        message,
        code=C.TOKEN_NOT_VALID,
        details={
            "detail": message,
            "code": "token_not_valid",
            "messages": [{"token_class": "AccessToken", "token_type": "access", "message": "Token is invalid or expired"}],
        },
    )


class _NullEvents:
    def publish(self, event: object) -> None:  # the resolver never publishes
        return None


async def authenticate_access_token(services: AuthServices, raw: str) -> tuple[Actor, dict[str, Any]]:
    """Validate an access JWT -> (Actor, claims). Raises ``UnauthorizedError``."""
    ctx = services.ctx
    try:
        decoded = jwt_tokens.decode(raw, jwt_tokens.ACCESS, ctx.settings, now=ctx.now())
    except jwt_tokens.TokenError as exc:
        raise _not_valid() from exc
    family = decoded.family_id
    if family and await services.revocation.is_family_revoked(family):
        raise _not_valid("Access token belongs to a revoked session family.")
    try:
        user_id = UUID(decoded.user_id)
    except ValueError as exc:
        raise _not_valid() from exc
    async with ctx.uow_factory() as uow:
        user = await uow.users.get_by_id(user_id)
    if user is None:
        raise UnauthorizedError("User not found", code=C.AUTHENTICATION_FAILED)
    if not user.is_active:
        raise UnauthorizedError("User is inactive", code=C.AUTHENTICATION_FAILED)
    return actor_from_user(user), dict(decoded.payload)


async def actor_resolver(conn: HTTPConnection) -> Actor | None:
    settings: AuthSettings = get_auth_settings(conn)
    services = build_services(conn, settings, _NullEvents())

    if conn.scope.get("type") == "websocket":
        ticket = conn.query_params.get("ticket")
        if ticket:
            user_id = await services.ws_tickets.consume(ticket)
            if user_id is None:
                return None
            async with services.ctx.uow_factory() as uow:
                user = await uow.users.get_by_id(user_id)
            return actor_from_user(user) if user is not None and user.is_active else None
        token = conn.query_params.get("token")
        if token and settings.ws_allow_query_token:
            actor, claims = await authenticate_access_token(services, token)
            conn.state.access_claims = claims
            return actor

    header = conn.headers.get("authorization")
    if not header:
        return None
    parts = header.split()
    if not parts or parts[0].lower() != "bearer":
        return None
    if len(parts) != 2:
        raise UnauthorizedError(
            "Authorization header must contain two space-delimited values", code=C.AUTHENTICATION_FAILED
        )
    actor, claims = await authenticate_access_token(services, parts[1])
    conn.state.access_claims = claims
    return actor
