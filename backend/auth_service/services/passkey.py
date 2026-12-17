"""PasskeyService - WebAuthn registration, authentication and management (``py_webauthn``).

* RP ID / RP name / origins are SETTINGS (``WEBAUTHN_*``): a credential is permanently bound to its
  RP ID, so hardcoding one would block reuse and silently invalidate every passkey if it changed.
* Challenges: single-use, server-random, cache-held; this is one of the few places that FAILS CLOSED
  on a cache outage (see ``passkey_challenge``).
* Clone detection: a non-zero counter that fails to advance is rejected; a counter that stays 0 is
  "unsupported" (platform / synced passkeys), never a clone signal (``_check_sign_count``).
* TOTP interaction: ``user_verified`` (read from the signed authenticator data, never claimed by the
  client) already proves two factors and skips the TOTP gate; ``False`` is single-factor like a bare
  password and is gated by TOTP exactly like ``AuthService.login`` (an ``MFAChallenge``).
* Login funnels through ``AuthService.issue_tokens`` - never a parallel minting path.
* Deleting the last sign-in method is refused (TOTP / recovery codes do not count).
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

import webauthn
from webauthn.helpers import (
    base64url_to_bytes,
    bytes_to_base64url,
    options_to_json_dict,
    parse_authentication_credential_json,
    parse_client_data_json,
    parse_registration_credential_json,
)
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    CredentialDeviceType,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from core.errors import ConflictError, NotFoundError, UnauthorizedError, ValidationError
from core.permissions import Actor

from auth_service.context import ServiceContext
from auth_service.errors import AuthErrorCode as C
from auth_service.hashers import is_password_usable
from auth_service.models import Passkey
from auth_service.request_meta import RequestMeta
from auth_service.services.auth import AuthService, MFAChallenge, TokenPair
from auth_service.services.mfa_token import MFATokenService
from auth_service.services.passkey_challenge import PasskeyChallengeService
from auth_service.services.totp import TOTPService
from auth_service.uow import AuthUoW

logger = logging.getLogger(__name__)


def _check_sign_count(*, stored_sign_count: int, new_sign_count: int) -> bool:
    """True when ``new_sign_count`` signals a cloned authenticator: ``0`` is never a clone signal
    (WebAuthn L2 6.1 allows counter-less authenticators); a non-zero value must strictly exceed the
    stored one."""
    if new_sign_count == 0:
        return False
    return new_sign_count <= stored_sign_count


class PasskeyService:
    def __init__(
        self,
        ctx: ServiceContext,
        *,
        challenges: PasskeyChallengeService,
        auth: AuthService,
        totp: TOTPService,
        mfa_tokens: MFATokenService,
    ) -> None:
        self.ctx = ctx
        self.challenges = challenges
        self._auth = auth
        self._totp = totp
        self._mfa_tokens = mfa_tokens

    @property
    def _rp_id(self) -> str:
        return self.ctx.settings.webauthn_rp_id

    @property
    def _origins(self) -> list[str]:
        return list(self.ctx.settings.webauthn_origins)

    # ---- registration (authenticated) ------------------------------------------------------
    async def registration_options(self, *, actor: Actor) -> dict[str, Any]:
        async with self.ctx.uow_factory() as uow:
            user = await self._require_user(uow, actor)
            existing = await uow.passkeys.list_for_user(user.id)
        options = webauthn.generate_registration_options(
            rp_id=self._rp_id,
            rp_name=self.ctx.settings.webauthn_rp_name,
            user_id=str(user.id).encode(),
            user_name=user.email,
            user_display_name=user.full_name or user.email,
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.PREFERRED,
                user_verification=UserVerificationRequirement.PREFERRED,
            ),
            exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(p.credential_id)) for p in existing],
        )
        await self.challenges.issue_registration_challenge(options.challenge, user_id=str(user.id))
        return options_to_json_dict(options)

    async def registration_verify(self, *, actor: Actor, credential: dict[str, Any], name: str = "") -> Passkey:
        async with self.ctx.uow_factory() as uow:
            user = await self._require_user(uow, actor)
        try:
            parsed = parse_registration_credential_json(credential)
            client_data = parse_client_data_json(parsed.response.client_data_json)
        except (WebAuthnException, ValueError, KeyError, TypeError) as exc:
            raise self._invalid_registration() from exc

        if not await self.challenges.consume_registration_challenge(client_data.challenge, user_id=str(user.id)):
            raise self._invalid_registration()

        credential_id = bytes_to_base64url(parsed.raw_id)
        async with self.ctx.uow_factory() as uow:
            if await uow.passkeys.get_by_credential_id(credential_id) is not None:
                raise ConflictError("This passkey is already registered", code=C.PASSKEY_ALREADY_REGISTERED)
            try:
                verified = webauthn.verify_registration_response(
                    credential=parsed,
                    expected_challenge=client_data.challenge,
                    expected_rp_id=self._rp_id,
                    expected_origin=self._origins,
                    require_user_verification=False,
                )
            except WebAuthnException as exc:
                logger.warning("auth.passkey.registration_verify_failed", extra={"actor_id": str(user.id)}, exc_info=True)
                raise self._invalid_registration() from exc

            transports = [t.value for t in (parsed.response.transports or [])]
            passkey = await uow.passkeys.create(
                user_id=user.id,
                credential_id=bytes_to_base64url(verified.credential_id),
                public_key=bytes_to_base64url(verified.credential_public_key),
                sign_count=verified.sign_count,
                transports=transports,
                aaguid=verified.aaguid,
                backup_eligible=(verified.credential_device_type == CredentialDeviceType.MULTI_DEVICE),
                backup_state=verified.credential_backed_up,
                name=name or self._default_name(),
            )
            await uow.commit()
        # AUDIT: host may record auth.passkey_registered here
        return passkey

    # ---- authentication (unauthenticated, usernameless) -------------------------------------
    async def authentication_options(self) -> dict[str, Any]:
        """``allow_credentials`` is omitted on purpose: the browser offers whatever discoverable
        credential it holds for this RP ID; the account is resolved from the credential presented."""
        options = webauthn.generate_authentication_options(
            rp_id=self._rp_id, user_verification=UserVerificationRequirement.PREFERRED
        )
        await self.challenges.issue_authentication_challenge(options.challenge)
        return options_to_json_dict(options)

    async def authentication_verify(self, *, credential: dict[str, Any], meta: RequestMeta) -> TokenPair | MFAChallenge:
        try:
            parsed = parse_authentication_credential_json(credential)
            client_data = parse_client_data_json(parsed.response.client_data_json)
        except (WebAuthnException, ValueError, KeyError, TypeError) as exc:
            raise self._invalid_authentication() from exc

        if not await self.challenges.consume_authentication_challenge(client_data.challenge):
            raise self._invalid_authentication()

        credential_id = bytes_to_base64url(parsed.raw_id)
        async with self.ctx.uow_factory() as uow:
            passkey = await uow.passkeys.get_by_credential_id(credential_id)
            if passkey is None:
                raise self._invalid_authentication()
            try:
                verified = webauthn.verify_authentication_response(
                    credential=parsed,
                    expected_challenge=client_data.challenge,
                    expected_rp_id=self._rp_id,
                    expected_origin=self._origins,
                    credential_public_key=base64url_to_bytes(passkey.public_key),
                    credential_current_sign_count=passkey.sign_count,
                    require_user_verification=False,
                )
            except WebAuthnException as exc:
                logger.warning("auth.passkey.authentication_verify_failed", extra={"passkey_id": str(passkey.id)}, exc_info=True)
                raise self._invalid_authentication() from exc

            if _check_sign_count(stored_sign_count=passkey.sign_count, new_sign_count=verified.new_sign_count):
                logger.warning(
                    "auth.passkey.clone_detected",
                    extra={
                        "passkey_id": str(passkey.id),
                        "user_id": str(passkey.user_id),
                        "stored_sign_count": passkey.sign_count,
                        "presented_sign_count": verified.new_sign_count,
                    },
                )
                raise UnauthorizedError("Passkey rejected - possible cloned authenticator", code=C.PASSKEY_CLONE_DETECTED)

            await uow.passkeys.record_use(
                passkey, sign_count=verified.new_sign_count, backup_state=verified.credential_backed_up, now=self.ctx.now()
            )
            user = await uow.users.get_by_id(passkey.user_id)
            await uow.commit()

        if user is None or not user.is_active:
            raise UnauthorizedError("Account is disabled", code=C.ACCOUNT_DISABLED)

        if verified.user_verified:
            # AUDIT: host may record auth.login (via=passkey, mfa=True) here
            return await self._auth.issue_tokens(user=user, meta=meta)

        if await self._totp.is_enabled(user):
            mfa_token = await self._mfa_tokens.issue(user)
            # AUDIT: host may record auth.mfa_challenge_issued (via=passkey) here
            return MFAChallenge(mfa_token=mfa_token, user=user)

        return await self._auth.issue_tokens(user=user, meta=meta)

    # ---- management (authenticated) ----------------------------------------------------------
    async def page_for_actor(self, actor: Actor, params: Any) -> tuple[list[Passkey], int, Any]:
        async with self.ctx.uow_factory() as uow:
            return await uow.passkeys.page_for_user(actor.id, params, None)

    async def list_for_actor(self, actor: Actor) -> list[Passkey]:
        async with self.ctx.uow_factory() as uow:
            return await uow.passkeys.list_for_user(actor.id)

    async def rename_for_actor(self, *, actor: Actor, passkey_id: UUID, version: int, name: str) -> Passkey:
        async with self.ctx.uow_factory() as uow:
            passkey = await self._require_owned(uow, actor, passkey_id)
            renamed = await uow.passkeys.optimistic_update(passkey.id, version, {"name": name})
            await uow.commit()
        # AUDIT: host may record auth.passkey_renamed here
        return renamed

    async def delete_for_actor(self, *, actor: Actor, passkey_id: UUID) -> None:
        """Refused (409 ``passkey_last_credential``) when it would leave the account with no usable
        password, no other passkey and no linked social account."""
        async with self.ctx.uow_factory() as uow:
            user = await uow.users.get_by_id(actor.id)
            if not user:
                raise NotFoundError("User not found")
            passkey = await self._require_owned(uow, actor, passkey_id)
            if await uow.passkeys.count_for_user(user.id) <= 1 and not await self._has_other_auth_method(uow, user):
                raise ConflictError(
                    "Cannot delete your last sign-in method. Set a password or add another passkey first.",
                    code=C.PASSKEY_LAST_CREDENTIAL,
                )
            await uow.passkeys.delete(passkey)
            await uow.commit()
        # AUDIT: host may record auth.passkey_deleted here

    # ---- helpers --------------------------------------------------------------------------
    async def _require_user(self, uow: AuthUoW, actor: Actor) -> Any:
        user = await uow.users.get_by_id(actor.id)
        if not user:
            raise NotFoundError("User not found")
        return user

    async def _require_owned(self, uow: AuthUoW, actor: Actor, passkey_id: UUID) -> Passkey:
        passkey = await uow.passkeys.get_for_user(actor.id, passkey_id)
        if passkey is None:
            raise NotFoundError("Passkey not found")
        return passkey

    @staticmethod
    async def _has_other_auth_method(uow: AuthUoW, user: Any) -> bool:
        return is_password_usable(user.password) or await uow.social.exists_for_user(user.id)

    def _default_name(self) -> str:
        return f"Passkey added {self.ctx.now():%b %d, %Y}"

    @staticmethod
    def _invalid_registration() -> ValidationError:
        return ValidationError("Passkey registration could not be verified", code=C.INVALID_PASSKEY_REGISTRATION)

    @staticmethod
    def _invalid_authentication() -> UnauthorizedError:
        return UnauthorizedError("Passkey authentication could not be verified", code=C.INVALID_PASSKEY)
