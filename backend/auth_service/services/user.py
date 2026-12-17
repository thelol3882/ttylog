"""UserService - admin user management + facade-backing reads (no HTTP endpoints, like Django)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from core.errors import NotFoundError, ValidationError
from core.permissions import Actor, require_admin

from auth_service.constants import RESERVED_ROLE_SUPERUSER, ROLE_CUSTOMER
from auth_service.context import ServiceContext
from auth_service.errors import AuthErrorCode as C
from auth_service.events import AdminTempPasswordIssued
from auth_service.hashers import amake_password
from auth_service.services.session import SessionService


class UserService:
    def __init__(self, ctx: ServiceContext, sessions: SessionService) -> None:
        self.ctx = ctx
        self.sessions = sessions

    async def _hash(self, raw: str | None) -> str:
        return await amake_password(raw, iterations=self.ctx.settings.password_hash_iterations)

    async def list_users(self, *, actor: Actor, role: str | None = None) -> list[Any]:
        require_admin(actor)
        async with self.ctx.uow_factory() as uow:
            return await (uow.users.list_with_role(role) if role else uow.users.list_all())

    async def get_user(self, *, actor: Actor, user_id: UUID) -> Any:
        require_admin(actor)
        async with self.ctx.uow_factory() as uow:
            user = await uow.users.get_by_id(user_id)
        if not user:
            raise NotFoundError("User not found")
        return user

    async def update_user(self, *, actor: Actor, user_id: UUID, version: int | None, data: dict[str, Any]) -> Any:
        """Editable fields only, optimistic-locked via ``version``."""
        require_admin(actor)
        if version is None:
            raise ValidationError(
                "'version' is required for optimistic locking", details={"version": ["This field is required."]}
            )
        roles = self.ctx.settings.roles
        if "roles" in data:
            invalid = [r for r in data["roles"] if r not in roles or r == RESERVED_ROLE_SUPERUSER]
            if invalid:
                raise ValidationError(f"Unknown role(s): {invalid}. Allowed: {list(roles)}", code=C.INVALID_ROLE)
        allowed = {"full_name", "roles", "is_active", "must_change_password"}
        update = {k: v for k, v in data.items() if k in allowed}
        if not update:
            return await self.get_user(actor=actor, user_id=user_id)
        async with self.ctx.uow_factory() as uow:
            updated = await uow.users.optimistic_update(user_id, version, update)
            await uow.commit()
        # AUDIT: host may record user.updated here
        return updated

    # ---- facade-backing reads (no actor) ---------------------------------------------------
    async def get_by_id(self, user_id: UUID) -> Any:
        async with self.ctx.uow_factory() as uow:
            return await uow.users.get_by_id(user_id)

    async def get_by_email(self, email: str) -> Any:
        async with self.ctx.uow_factory() as uow:
            return await uow.users.get_by_email(email)

    async def find_id_by_email(self, email: str) -> UUID | None:
        if not email:
            return None
        async with self.ctx.uow_factory() as uow:
            return await uow.users.find_id_by_email(email)

    async def create_customer(
        self,
        *,
        email: str,
        password: str,
        full_name: str,
        must_change_password: bool = True,
        email_verified: bool = True,
        phone: str = "",
    ) -> Any:
        """Customer-role user; roles are hard-coded (staff onboarding goes through ``StaffService``)."""
        normalized_phone: str | None = phone.strip() or None
        password_hash = await self._hash(password)
        async with self.ctx.uow_factory() as uow:
            if normalized_phone is not None and await uow.users.get_by_phone(normalized_phone) is not None:
                normalized_phone = None
            user = await uow.users.create_user(
                email=email,
                password_hash=password_hash,
                full_name=full_name,
                roles=[ROLE_CUSTOMER],
                must_change_password=must_change_password,
                email_verified=email_verified,
                phone=normalized_phone,
            )
            await uow.commit()
        return user

    async def list_active_for_role_fanout(self) -> list[Any]:
        async with self.ctx.uow_factory() as uow:
            return await uow.users.list_active_for_role_fanout()

    async def reset_user_password(self, *, actor: Actor, user_id: UUID) -> None:
        """Admin-forced reset: fresh temp password, ``must_change_password``, EVERY session revoked.
        The temp password is NEVER returned - it goes out via the ``send_temp_password`` hook."""
        require_admin(actor)
        temp_password = self.ctx.hooks.generate_temp_password()
        new_hash = await self._hash(temp_password)
        async with self.ctx.uow_factory() as uow:
            user = await uow.users.get_by_id(user_id)
            if not user:
                raise NotFoundError("User not found")
            await uow.users.set_password(user, new_hash, must_change_password=True)
            result = await self.sessions.revoke_all_in_uow(uow, user.id, reason="admin_password_reset")
            await uow.commit()
        await self.sessions.finish_revoke(result)
        self.ctx.events.publish(AdminTempPasswordIssued(email=user.email, temp_password=temp_password))
        # AUDIT: host may record user.password_reset_admin here
