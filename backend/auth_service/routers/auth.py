"""Login / logout / refresh / sessions (mount-relative; Django paths with trailing slashes)."""

from __future__ import annotations

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from core.pagination import Page, PageParamsDep
from core.permissions import CurrentActor

from auth_service.deps import ServicesDep, throttle
from auth_service.request_meta import extract_request_meta
from auth_service.routers._common import login_out
from auth_service.schemas import LoginIn, LogoutIn, MessageOut, PhoneLoginIn, RefreshIn, SessionOut

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/login/", dependencies=[Depends(throttle("login"))], response_model=None)
async def login(data: LoginIn, request: Request, services: ServicesDep):
    """``{email, password}`` -> ``{access, refresh, expires_in, refresh_expires_in, user, session,
    mfa_setup_required}`` or, for a TOTP account, ``{mfa_required: true, mfa_token}`` (no tokens)."""
    result = await services.auth.login(email=data.email, password=data.password, meta=extract_request_meta(request))
    logger.info("user.login", extra={"actor_id": str(result.user.id)})
    return login_out(result)


@router.post("/login/phone/", dependencies=[Depends(throttle("login"))], response_model=None)
async def phone_login(data: PhoneLoginIn, request: Request, services: ServicesDep):
    pair = await services.phone_login.login(phone=data.phone, password=data.password, meta=extract_request_meta(request))
    logger.info("user.phone_login", extra={"actor_id": str(pair.user.id)})
    return login_out(pair)


@router.post("/logout/", dependencies=[Depends(throttle("logout"))], response_model=MessageOut)
async def logout(data: LogoutIn, services: ServicesDep) -> MessageOut:
    """Authenticated by the refresh token itself (RFC 7009), NOT a Bearer access token, so it works
    after the access token expired. Idempotent: always 200."""
    await services.auth.logout(refresh_token=data.refresh or None)
    logger.info("user.logout")
    return MessageOut(message="Logged out")


@router.post("/token/refresh/", dependencies=[Depends(throttle("token_refresh"))], response_model=None)
async def token_refresh(data: RefreshIn, request: Request, services: ServicesDep):
    """``{refresh}`` -> ``{access, refresh}`` (rotation, single-flight, reuse detection)."""
    meta = extract_request_meta(request)
    result = await services.refresh.refresh(refresh=data.refresh, ip=meta.ip_address, user_agent=meta.user_agent)
    return JSONResponse(result.body, status_code=result.status)


@router.get("/sessions/", response_model=Page[SessionOut])
async def list_sessions(actor: CurrentActor, params: PageParamsDep, request: Request, services: ServicesDep):
    rows, count, resolved = await services.sessions.list_for_actor(actor, params)
    return Page[SessionOut].build([SessionOut.model_validate(r) for r in rows], count, resolved, request)


@router.delete("/sessions/{pk}/", status_code=204)
async def revoke_session(pk: UUID, actor: CurrentActor, services: ServicesDep) -> Response:
    await services.sessions.revoke_for_actor(actor=actor, session_id=pk)
    return Response(status_code=204)
