"""TOTP two-factor endpoints."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request

from core.permissions import CurrentActor

from auth_service.deps import ServicesDep, throttle
from auth_service.request_meta import extract_request_meta
from auth_service.routers._common import token_pair_out
from auth_service.schemas import (
    MFALoginVerifyIn,
    RecoveryCodesOut,
    ReproofIn,
    TOTPEnrollConfirmIn,
    TOTPEnrollStartOut,
    TokenPairOut,
)

logger = logging.getLogger(__name__)
router = APIRouter()
_manage = [Depends(throttle("mfa_manage", by="user"))]


@router.post("/login/mfa/", dependencies=[Depends(throttle("mfa_verify"))], response_model=TokenPairOut)
async def login_mfa_verify(data: MFALoginVerifyIn, request: Request, services: ServicesDep) -> TokenPairOut:
    """Step 2: ``{mfa_token, code}`` (TOTP or recovery code) -> token pair."""
    pair = await services.auth.login_verify_mfa(mfa_token=data.mfa_token, code=data.code, meta=extract_request_meta(request))
    logger.info("user.login_mfa_verified", extra={"actor_id": str(pair.user.id)})
    return token_pair_out(pair)


@router.get("/mfa/totp/", response_model=None)
async def totp_status(actor: CurrentActor, services: ServicesDep) -> dict:
    return await services.totp.status(actor=actor)


@router.post("/mfa/totp/enroll/", dependencies=_manage, response_model=TOTPEnrollStartOut)
async def totp_enroll_start(actor: CurrentActor, services: ServicesDep) -> TOTPEnrollStartOut:
    e = await services.totp.enroll_start(actor=actor)
    return TOTPEnrollStartOut(secret=e.secret, otpauth_uri=e.otpauth_uri)


@router.post("/mfa/totp/confirm/", dependencies=_manage, response_model=RecoveryCodesOut)
async def totp_enroll_confirm(data: TOTPEnrollConfirmIn, actor: CurrentActor, services: ServicesDep) -> RecoveryCodesOut:
    """Proves a code and returns the recovery codes ONCE; does NOT enable TOTP (``activate`` does)."""
    codes = await services.totp.enroll_confirm(actor=actor, code=data.code)
    logger.info("user.mfa_enroll_confirmed", extra={"actor_id": str(actor.id)})
    return RecoveryCodesOut(recovery_codes=codes)


@router.post("/mfa/totp/activate/", dependencies=_manage, response_model=None)
async def totp_enroll_activate(actor: CurrentActor, services: ServicesDep) -> dict:
    result = await services.totp.enroll_activate(actor=actor)
    logger.info("user.mfa_enabled", extra={"actor_id": str(actor.id)})
    return result


@router.post("/mfa/totp/disable/", dependencies=_manage, response_model=None)
async def totp_disable(data: ReproofIn, actor: CurrentActor, services: ServicesDep) -> dict:
    await services.totp.disable(actor=actor, password=data.password or None, code=data.code or None)
    logger.info("user.mfa_disabled", extra={"actor_id": str(actor.id)})
    return {"enabled": False}


@router.post("/mfa/recovery-codes/regenerate/", dependencies=_manage, response_model=RecoveryCodesOut)
async def recovery_codes_regenerate(data: ReproofIn, actor: CurrentActor, services: ServicesDep) -> RecoveryCodesOut:
    codes = await services.totp.regenerate_recovery_codes(actor=actor, password=data.password or None, code=data.code or None)
    return RecoveryCodesOut(recovery_codes=codes)
