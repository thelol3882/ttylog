"""Passkey (WebAuthn) endpoints."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from core.pagination import Page, PageParamsDep
from core.permissions import CurrentActor

from auth_service.deps import ServicesDep, throttle
from auth_service.request_meta import extract_request_meta
from auth_service.routers._common import login_out
from auth_service.schemas import (
    PasskeyAuthenticationVerifyIn,
    PasskeyOut,
    PasskeyRegistrationVerifyIn,
    PasskeyRenameIn,
)

logger = logging.getLogger(__name__)
router = APIRouter()
_manage = [Depends(throttle("passkey_manage", by="user"))]
_auth = [Depends(throttle("passkey_auth"))]


@router.post("/passkeys/registration/options/", dependencies=_manage)
async def registration_options(actor: CurrentActor, services: ServicesDep) -> dict[str, Any]:
    return await services.passkeys.registration_options(actor=actor)


@router.post("/passkeys/registration/verify/", dependencies=_manage, status_code=201, response_model=PasskeyOut)
async def registration_verify(data: PasskeyRegistrationVerifyIn, actor: CurrentActor, services: ServicesDep):
    passkey = await services.passkeys.registration_verify(actor=actor, credential=data.credential, name=data.name)
    logger.info("user.passkey_registered", extra={"actor_id": str(actor.id)})
    return PasskeyOut.model_validate(passkey)


@router.post("/passkeys/authentication/options/", dependencies=_auth)
async def authentication_options(services: ServicesDep) -> dict[str, Any]:
    return await services.passkeys.authentication_options()


@router.post("/passkeys/authentication/verify/", dependencies=_auth, response_model=None)
async def authentication_verify(data: PasskeyAuthenticationVerifyIn, request: Request, services: ServicesDep):
    """Token pair, or ``{mfa_required: true, mfa_token}`` when the passkey did not assert user
    verification AND the account has TOTP enabled."""
    result = await services.passkeys.authentication_verify(credential=data.credential, meta=extract_request_meta(request))
    logger.info("user.passkey_login", extra={"actor_id": str(result.user.id)})
    return login_out(result)


@router.get("/passkeys/", dependencies=_manage, response_model=Page[PasskeyOut])
async def list_passkeys(actor: CurrentActor, params: PageParamsDep, request: Request, services: ServicesDep):
    rows, count, resolved = await services.passkeys.page_for_actor(actor, params)
    return Page[PasskeyOut].build([PasskeyOut.model_validate(r) for r in rows], count, resolved, request)


@router.patch("/passkeys/{pk}/", dependencies=_manage, response_model=PasskeyOut)
async def rename_passkey(pk: UUID, data: PasskeyRenameIn, actor: CurrentActor, services: ServicesDep):
    passkey = await services.passkeys.rename_for_actor(actor=actor, passkey_id=pk, version=data.version, name=data.name)
    return PasskeyOut.model_validate(passkey)


@router.delete("/passkeys/{pk}/", dependencies=_manage, status_code=204)
async def delete_passkey(pk: UUID, actor: CurrentActor, services: ServicesDep) -> Response:
    await services.passkeys.delete_for_actor(actor=actor, passkey_id=pk)
    return Response(status_code=204)
