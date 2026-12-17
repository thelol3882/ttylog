"""Public facade - the ONLY thing other packages import from auth.

    from auth_service.public import AuthFacade, UserInfo, get_auth_facade

Never import auth's models / repositories / services. ``install()`` puts the facade on
``app.state.auth_facade``; consumers use the ``get_auth_facade`` dependency (tests set
``app.state.auth_facade = Fake()`` or override the dependency). ws-gateway: use
``consume_ws_ticket`` (single-use, returns the user id) or ``consume_ws_ticket_actor``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from starlette.requests import HTTPConnection

from core.permissions import Actor

from auth_service.services.ws_ticket import WsTicket
from auth_service.settings import AuthSettings, get_auth_settings


@dataclass(frozen=True)
class UserInfo:
    id: UUID
    email: str
    full_name: str
    phone: str | None
    roles: tuple[str, ...]
    is_active: bool
    is_staff: bool
    is_superuser: bool
    email_verified: bool
    must_change_password: bool

    @classmethod
    def from_user(cls, u: Any) -> "UserInfo":
        return cls(
            id=u.id, email=u.email, full_name=u.full_name, phone=u.phone, roles=tuple(u.roles or ()),
            is_active=u.is_active, is_staff=u.is_staff, is_superuser=u.is_superuser,
            email_verified=u.email_verified, must_change_password=u.must_change_password,
        )


class _NullEvents:
    def publish(self, event: object) -> None:
        return None


class AuthFacade:
    def __init__(self, app: Any) -> None:
        self._app = app

    def _services(self):  # type: ignore[no-untyped-def]
        from auth_service.deps import build_services

        conn = _AppConn(self._app)
        settings: AuthSettings = get_auth_settings(conn)  # type: ignore[arg-type]
        return build_services(conn, settings, _NullEvents())  # type: ignore[arg-type]

    # ---- authentication ---------------------------------------------------------------
    async def authenticate_access_token(self, raw_token: str) -> Actor:
        """Verify an access JWT like the HTTP resolver (family deny-list, active user). Raises
        ``core.errors.UnauthorizedError``."""
        from auth_service.authentication import authenticate_access_token

        actor, _claims = await authenticate_access_token(self._services(), raw_token)
        return actor

    async def actor_for_user_id(self, user_id: UUID) -> Actor | None:
        from auth_service.authentication import actor_from_user

        user = await self._services().users.get_by_id(user_id)
        return actor_from_user(user) if user is not None and user.is_active else None

    # ---- websocket tickets ---------------------------------------------------------------
    async def issue_ws_ticket(self, actor: Actor) -> WsTicket:
        return await self._services().ws_tickets.issue(actor)

    async def consume_ws_ticket(self, ticket: str) -> UUID | None:
        """Atomically pop a ticket; the user id, or ``None`` if unknown / expired / already used."""
        return await self._services().ws_tickets.consume(ticket)

    async def consume_ws_ticket_actor(self, ticket: str) -> Actor | None:
        user_id = await self.consume_ws_ticket(ticket)
        return None if user_id is None else await self.actor_for_user_id(user_id)

    # ---- users (facade-backing reads) ------------------------------------------------------
    async def get_user(self, user_id: UUID) -> UserInfo | None:
        user = await self._services().users.get_by_id(user_id)
        return UserInfo.from_user(user) if user is not None else None

    async def get_user_by_email(self, email: str) -> UserInfo | None:
        user = await self._services().users.get_by_email((email or "").lower())
        return UserInfo.from_user(user) if user is not None else None

    async def find_user_id_by_email(self, email: str) -> UUID | None:
        return await self._services().users.find_id_by_email(email)

    async def create_customer(self, **kwargs: Any) -> UserInfo:
        return UserInfo.from_user(await self._services().users.create_customer(**kwargs))

    async def revoke_all_sessions(self, user_id: UUID, *, reason: str = "revoked") -> int:
        return await self._services().sessions.revoke_all_for_user(user_id, reason=reason)


class _AppConn:
    """Minimal ``HTTPConnection`` stand-in (``.app``) for code running outside a request."""

    def __init__(self, app: Any) -> None:
        self.app = app


def get_auth_facade(conn: HTTPConnection) -> AuthFacade:
    facade = getattr(conn.app.state, "auth_facade", None)
    if facade is None:
        raise RuntimeError("app.state.auth_facade is not set; call auth_service.install(app)")
    return facade
