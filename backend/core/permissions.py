"""Actor + guards + the authentication seam.

core does NOT authenticate. The auth package (or host) provides the actor in one of three ways,
checked in this order by `resolve_actor`:
  1. `request.state.actor` set by an auth middleware/dependency;
  2. `app.state.actor_resolver`: `async (HTTPConnection) -> Actor | None` (install_core(actor_resolver=...));
  3. nothing -> anonymous (None).
Works for HTTP and WebSocket routes (the parameter is an `HTTPConnection`).

Resolver contract (implemented by the auth package):
  * no credentials -> return None (anonymous);
  * credentials present but invalid/expired -> RAISE `UnauthorizedError` (401), even on endpoints
    that use `OptionalActor` (same as DRF + simplejwt);
  * mapping `is_staff`/`is_superuser` to the roles in `CORE_ADMIN_ROLES` is the resolver's job.

HTTP-edge dependencies (`CurrentActor`, `AdminActor`, `roles_required`) reproduce DRF's wire:
401 `not_authenticated` "Authentication credentials were not provided."; 403 `permission_denied`
"You do not have permission to perform this action." with `details.required_role` (sorted list).
The service-level `require_*` guards keep the Django *service* codes/messages.
Tests override the seam: `app.dependency_overrides[resolve_actor] = lambda: Actor(...)`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Collection, Iterable
from dataclasses import dataclass, field
from typing import Annotated
from uuid import UUID

from fastapi import Depends
from starlette.requests import HTTPConnection

from core.config import get_core_settings
from core.context import (
    reset_current_actor_email,
    reset_current_actor_id,
    set_current_actor_email,
    set_current_actor_id,
    update_request_context,
)
from core.errors import PermissionDeniedError, UnauthorizedError


@dataclass(frozen=True)
class Actor:
    """The authenticated caller. `roles` is any iterable of str; stored as a frozenset."""

    id: UUID
    roles: frozenset[str] = field(default_factory=frozenset)
    email: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "roles", frozenset(self.roles))

    def has_role(self, role: str) -> bool:
        return role in self.roles

    def has_any_role(self, *roles: str) -> bool:
        return bool(self.roles & set(roles))

    def has_all_roles(self, *roles: str) -> bool:
        return set(roles) <= self.roles

    def is_admin(self, admin_roles: Collection[str] | None = None) -> bool:
        admin = admin_roles if admin_roles is not None else get_core_settings().admin_roles
        return bool(self.roles & set(admin))


type ActorResolver = Callable[[HTTPConnection], Awaitable[Actor | None]]


# --- service-layer guards (raise core errors; no FastAPI needed to call them) ---------


def require_authenticated(actor: Actor | None) -> Actor:
    if actor is None:
        raise UnauthorizedError("Authentication required")
    return actor


def require_role(actor: Actor, role: str) -> None:
    if not actor.has_role(role):
        raise PermissionDeniedError(
            f"You must have the '{role}' role to perform this action", required_role=role
        )


def require_any_role(actor: Actor, *roles: str) -> None:
    if not actor.has_any_role(*roles):
        listed = ", ".join(f"'{r}'" for r in roles)
        raise PermissionDeniedError(f"You must have one of these roles: {listed}", required_role=list(roles))


def require_all_roles(actor: Actor, *roles: str) -> None:
    if not actor.has_all_roles(*roles):
        listed = ", ".join(f"'{r}'" for r in roles)
        raise PermissionDeniedError(f"You must have all of these roles: {listed}", required_role=list(roles))


def require_admin(actor: Actor) -> None:
    if not actor.is_admin():
        admin = sorted(get_core_settings().admin_roles)
        raise PermissionDeniedError(
            "You must have an admin role to perform this action",
            required_role=admin[0] if len(admin) == 1 else admin,
        )


def require_self_or_admin(actor: Actor, resource_user_id: UUID | None) -> None:
    if actor.id != resource_user_id and not actor.is_admin():
        raise PermissionDeniedError("You can only access your own resources unless you are an admin")


# --- FastAPI seam -------------------------------------------------------------------


async def resolve_actor(conn: HTTPConnection) -> Actor | None:
    """THE seam. Override in tests; implemented by the auth package via the hooks above."""
    actor = getattr(conn.state, "actor", None)
    if actor is not None:
        return actor
    resolver: ActorResolver | None = getattr(conn.app.state, "actor_resolver", None)
    if resolver is not None:
        return await resolver(conn)
    return None


async def get_optional_actor(
    actor: Annotated[Actor | None, Depends(resolve_actor)],
) -> AsyncIterator[Actor | None]:
    """Resolved actor or None. Also publishes the actor (id + email) to the contextvars (audit
    stamping) and the request log context for the duration of the request."""
    id_token = set_current_actor_id(actor.id if actor else None)
    email_token = set_current_actor_email(actor.email if actor else None)
    if actor is not None:
        update_request_context(user_id=str(actor.id))
    try:
        yield actor
    finally:
        reset_current_actor_email(email_token)
        reset_current_actor_id(id_token)


DRF_NOT_AUTHENTICATED = "Authentication credentials were not provided."
DRF_PERMISSION_DENIED = "You do not have permission to perform this action."


async def get_current_actor(
    actor: Annotated[Actor | None, Depends(get_optional_actor)],
) -> Actor:
    if actor is None:
        raise UnauthorizedError(DRF_NOT_AUTHENTICATED, code="not_authenticated")
    return actor


async def get_admin_actor(actor: Annotated[Actor, Depends(get_current_actor)]) -> Actor:
    if not actor.is_admin():
        raise PermissionDeniedError(
            DRF_PERMISSION_DENIED, code="permission_denied",
            required_role=sorted(get_core_settings().admin_roles),
        )
    return actor


OptionalActor = Annotated[Actor | None, Depends(get_optional_actor)]
CurrentActor = Annotated[Actor, Depends(get_current_actor)]
AdminActor = Annotated[Actor, Depends(get_admin_actor)]


def roles_required(*roles: str, all_roles: bool = False) -> Callable[..., Awaitable[Actor]]:
    """Dependency factory: `Depends(roles_required("editor", "admin"))` (any of; all with all_roles)."""

    async def dependency(actor: CurrentActor) -> Actor:
        ok = actor.has_all_roles(*roles) if all_roles else actor.has_any_role(*roles)
        if not ok:
            raise PermissionDeniedError(
                DRF_PERMISSION_DENIED, code="permission_denied", required_role=sorted(roles)
            )
        return actor

    return dependency


def actor_roles(roles: Iterable[str]) -> frozenset[str]:
    return frozenset(roles)
