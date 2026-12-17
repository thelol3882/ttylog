"""SocialAuthService - social login via pluggable providers.

Identity resolution: (1) existing ``SocialAccount(provider, sub)`` -> its user; (2) provider-verified
email (``identity.email_verified`` AND ``provider.email_trust == "verified"``) matching an existing
user -> link; (3) otherwise a NEW user (unusable password). An unverified email NEVER auto-links
(anyone could forge an identity claim to take over another user's account). Tokens are minted by
``AuthService.issue_tokens`` like every other login.
"""

from __future__ import annotations

import logging
from typing import Any

from core.errors import BadRequestError, UnauthorizedError

from auth_service.constants import ROLE_CUSTOMER
from auth_service.context import ServiceContext
from auth_service.errors import AuthErrorCode as C
from auth_service.hashers import make_unusable_password
from auth_service.request_meta import RequestMeta
from auth_service.services.auth import AuthService, TokenPair
from auth_service.uow import AuthUoW

logger = logging.getLogger(__name__)


class SocialAuthService:
    def __init__(self, ctx: ServiceContext, auth: AuthService) -> None:
        self.ctx = ctx
        self._auth = auth

    async def login_with_provider(self, *, provider_id: str, credential: str, meta: RequestMeta) -> TokenPair:
        provider = self.ctx.providers.get(provider_id)
        if provider is None:
            raise BadRequestError(f"Unknown social provider: '{provider_id}'.", code=C.UNKNOWN_PROVIDER)

        identity = await provider.verify(credential, self.ctx.settings)

        async with self.ctx.uow_factory() as uow:
            existing = await uow.social.get_by_provider_uid(provider_id, identity.sub)
            if existing is not None:
                user = await uow.users.get_by_id(existing.user_id)
                logger.info("social.login.returning", extra={"provider": provider_id, "user_id": str(existing.user_id)})
            elif identity.email_verified and provider.email_trust == "verified":
                existing_user = await uow.users.get_by_email(identity.email) if identity.email else None
                if existing_user is not None:
                    await uow.social.create(
                        user_id=existing_user.id, provider=provider_id, uid=identity.sub, email=identity.email, extra_data=identity.raw
                    )
                    user = existing_user
                    logger.info("social.login.email_merge", extra={"provider": provider_id, "user_id": str(user.id)})
                else:
                    user = await self._new_user(uow, provider_id, identity.email, identity, email_verified=True)
            else:
                safe_email = await self._safe_placeholder_email(uow, provider_id, identity.sub, identity.email)
                user = await self._new_user(uow, provider_id, safe_email, identity, email_verified=False)
            await uow.commit()

        if user is None or not user.is_active:
            raise UnauthorizedError("Account is disabled.", code=C.ACCOUNT_DISABLED)
        return await self._auth.issue_tokens(user=user, meta=meta)

    async def _new_user(self, uow: AuthUoW, provider_id: str, email: str, identity: Any, *, email_verified: bool) -> Any:
        user = await uow.users.create_user(
            email=email,
            password_hash=make_unusable_password(),
            full_name=identity.full_name,
            roles=[ROLE_CUSTOMER],
            email_verified=email_verified,
        )
        await uow.social.create(
            user_id=user.id, provider=provider_id, uid=identity.sub, email=identity.email, extra_data=identity.raw
        )
        logger.info(
            "social.login.new_user" if email_verified else "social.login.new_user_unverified",
            extra={"provider": provider_id, "user_id": str(user.id)},
        )
        return user

    @staticmethod
    async def _safe_placeholder_email(uow: AuthUoW, provider_id: str, sub: str, original_email: str) -> str:
        if original_email and not await uow.users.get_by_email(original_email):
            return original_email
        safe_sub = "".join(c if c.isalnum() or c in "-_" else "_" for c in sub)[:60]
        return f"oauth.{provider_id}.{safe_sub}@social.placeholder"
