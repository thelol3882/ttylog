"""StaffService - staff lifecycle (create / role-update / activate / deactivate). Admin-only; no
HTTP view (host-specific policy), like Django. Publishes ``Staff*`` events."""

from __future__ import annotations

import logging
import secrets
from typing import Any
from uuid import UUID

from core.errors import NotFoundError, ValidationError
from core.permissions import Actor, require_admin

from auth_service.context import ServiceContext
from auth_service.constants import RESERVED_ROLE_SUPERUSER
from auth_service.errors import AuthErrorCode as C
from auth_service.events import StaffRolesUpdated, StaffUserActivated, StaffUserCreated, StaffUserDeactivated
from auth_service.hashers import amake_password
from auth_service.services.password_reset import PasswordResetService
from auth_service.uow import AuthUoW

logger = logging.getLogger(__name__)


class StaffService:
    def __init__(self, ctx: ServiceContext, password_reset: PasswordResetService) -> None:
        self.ctx = ctx
        self.password_reset = password_reset

    def _validate_roles(self, roles: list[str]) -> None:
        if not isinstance(roles, list) or not roles:
            raise ValidationError("roles must be a non-empty list", code=C.INVALID_ROLES)
        if RESERVED_ROLE_SUPERUSER in roles:
            raise ValidationError(f"'{RESERVED_ROLE_SUPERUSER}' is reserved and cannot be granted", code=C.INVALID_ROLE)
        allowed = self.ctx.settings.roles
        invalid = [r for r in roles if r not in allowed]
        if invalid:
            raise ValidationError(f"Unknown role(s): {invalid}. Allowed: {list(allowed)}", code=C.INVALID_ROLE)

    @staticmethod
    async def _get_or_404(uow: AuthUoW, user_id: UUID) -> Any:
        user = await uow.users.get_by_id(user_id)
        if not user:
            raise NotFoundError("User not found")
        return user

    async def create_staff_user(self, *, actor: Actor, email: str, full_name: str, roles: list[str], send_invite: bool) -> Any:
        require_admin(actor)
        self._validate_roles(roles)
        normalised = (email or "").strip().lower()
        if not normalised:
            raise ValidationError("email is required", code=C.INVALID_EMAIL)
        random_hash = await amake_password(secrets.token_urlsafe(24), iterations=self.ctx.settings.password_hash_iterations)
        async with self.ctx.uow_factory() as uow:
            if await uow.users.email_exists(normalised):
                raise ValidationError("A user with that email already exists", code=C.EMAIL_TAKEN)
            user = await uow.users.create_user(
                email=normalised,
                password_hash=random_hash,
                full_name=full_name or "",
                roles=list(roles),
                is_active=True,
                must_change_password=True,
                email_verified=False,
            )
            await uow.commit()
        logger.info("admin.staff.created", extra={"actor_id": str(actor.id), "user_id": str(user.id)})
        if send_invite:
            await self.password_reset.request(email=user.email)
        self.ctx.events.publish(
            StaffUserCreated(actor_id=actor.id, user_id=user.id, email=user.email, roles=list(user.roles or []), send_invite=bool(send_invite))
        )
        return user

    async def update_user_roles(self, *, actor: Actor, user_id: UUID, roles: list[str], version: int) -> Any:
        require_admin(actor)
        self._validate_roles(roles)
        if actor.id == user_id:
            raise ValidationError("You cannot change your own roles", code=C.SELF_ROLE_MODIFICATION_FORBIDDEN)
        async with self.ctx.uow_factory() as uow:
            target = await self._get_or_404(uow, user_id)
            before = list(target.roles or [])
            target_is_admin = "admin" in before or target.is_superuser
            if target_is_admin and target.is_active and "admin" not in roles and await uow.users.count_active_admins() <= 1:
                raise ValidationError("Cannot demote the last active admin", code=C.LAST_ADMIN_DEMOTION_FORBIDDEN)
            user = await uow.users.optimistic_update(user_id, version, {"roles": list(roles)})
            await uow.commit()
        self.ctx.events.publish(
            StaffRolesUpdated(actor_id=actor.id, user_id=user_id, before_roles=before, after_roles=list(user.roles or []))
        )
        return user

    async def deactivate_user(self, *, actor: Actor, user_id: UUID, version: int) -> Any:
        require_admin(actor)
        if actor.id == user_id:
            raise ValidationError("You cannot deactivate your own account", code=C.SELF_DEACTIVATION_FORBIDDEN)
        async with self.ctx.uow_factory() as uow:
            target = await self._get_or_404(uow, user_id)
            if not target.is_active:
                raise ValidationError("User is already inactive", code=C.ALREADY_INACTIVE)
            if ("admin" in (target.roles or []) or target.is_superuser) and await uow.users.count_active_admins() <= 1:
                raise ValidationError("Cannot deactivate the last active admin", code=C.LAST_ADMIN_DEACTIVATION_FORBIDDEN)
            user = await uow.users.optimistic_update(user_id, version, {"is_active": False})
            await uow.commit()
        self.ctx.events.publish(StaffUserDeactivated(actor_id=actor.id, user_id=user_id))
        return user

    async def activate_user(self, *, actor: Actor, user_id: UUID, version: int) -> Any:
        require_admin(actor)
        async with self.ctx.uow_factory() as uow:
            target = await self._get_or_404(uow, user_id)
            if target.is_active:
                raise ValidationError("User is already active", code=C.ALREADY_ACTIVE)
            user = await uow.users.optimistic_update(user_id, version, {"is_active": True})
            await uow.commit()
        self.ctx.events.publish(StaffUserActivated(actor_id=actor.id, user_id=user_id))
        return user
