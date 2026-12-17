"""Phone + password login. Mirrors ``AuthService.login`` keyed on phone; token minting is delegated
to ``AuthService.issue_tokens`` - there is exactly ONE place that mints a token pair / creates a
``Session`` (PROPAGATION: a hand-rolled copy yielded access tokens with no ``session_family_id``
claim that survived family revocation)."""

from __future__ import annotations

import logging
from typing import Any

from core.errors import UnauthorizedError

from auth_service.context import ServiceContext
from auth_service.errors import AuthErrorCode as C
from auth_service.hashers import acheck_password
from auth_service.request_meta import RequestMeta
from auth_service.services.auth import AuthService, TokenPair, _dummy_hash
from auth_service.services.lockout import Lockout
from auth_service.services.otp import normalise_phone

logger = logging.getLogger(__name__)


class PhoneLoginService:
    def __init__(self, ctx: ServiceContext, lockout: Lockout, auth: AuthService) -> None:
        self.ctx = ctx
        self.lockout = lockout
        self._auth = auth

    async def login(self, *, phone: str, password: str, meta: RequestMeta) -> TokenPair:
        e164 = normalise_phone(phone)

        if await self.lockout.login.is_locked(e164):
            await self._record(user=None, meta=meta, success=False, reason="account_locked")
            raise UnauthorizedError(
                "Account temporarily locked. Try again later.",
                code=C.ACCOUNT_LOCKED,
                details={"retry_after_seconds": await self.lockout.login.remaining_seconds(e164)},
            )

        async with self.ctx.uow_factory() as uow:
            user = await uow.users.get_by_phone(e164)
        ok = await acheck_password(password, user.password if user else _dummy_hash(self.ctx.settings.password_hash_iterations))
        if not user or not ok:
            await self.lockout.login.record_failure(e164)
            await self._record(user=user, meta=meta, success=False, reason="invalid_credentials")
            raise UnauthorizedError("Invalid phone or password", code=C.INVALID_CREDENTIALS)

        if not user.is_active:
            await self._record(user=user, meta=meta, success=False, reason="account_disabled")
            raise UnauthorizedError("Account is disabled", code=C.ACCOUNT_DISABLED)

        await self.lockout.login.clear(e164)
        # Single token-minting path (session_family_id claim, ledger row, Session row, cache map).
        pair = await self._auth.issue_tokens(user=user, meta=meta)
        await self._record(user=user, meta=meta, success=True, reason="")
        return pair

    async def _record(self, *, user: Any | None, meta: RequestMeta, success: bool, reason: str) -> None:
        await self._auth._record_attempt(
            user_id=user.id if user else None,
            email=(user.email if user else "") or "",
            meta=meta,
            success=success,
            reason=reason,
        )
