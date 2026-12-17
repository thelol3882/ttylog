from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request

from auth_service.deps import ServicesDep, throttle
from auth_service.request_meta import extract_request_meta
from auth_service.routers._common import token_pair_out
from auth_service.schemas import SocialLoginIn, SocialProviderOut, TokenPairOut
from auth_service.social.registry import descriptor

logger = logging.getLogger(__name__)
router = APIRouter()


# Registered BEFORE ``/social/{provider}/`` so "providers" is not taken for a provider id.
@router.get("/social/providers/", response_model=list[SocialProviderOut])
async def social_providers(services: ServicesDep) -> list[dict]:
    """Enabled providers (static list; no auth, no throttle)."""
    return descriptor(services.ctx.providers)


@router.post("/social/{provider}/", dependencies=[Depends(throttle("social_login"))], response_model=TokenPairOut)
async def social_login(provider: str, data: SocialLoginIn, request: Request, services: ServicesDep) -> TokenPairOut:
    """``{credential}`` -> same shape as ``POST /login/``."""
    pair = await services.social.login_with_provider(
        provider_id=provider, credential=data.credential, meta=extract_request_meta(request)
    )
    logger.info("social.login.success", extra={"provider": provider, "actor_id": str(pair.user.id)})
    return token_pair_out(pair)
