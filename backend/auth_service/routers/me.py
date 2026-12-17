from __future__ import annotations

import logging

from fastapi import APIRouter, Request

from core.permissions import CurrentActor

from auth_service.deps import ServicesDep
from auth_service.schemas import MessageOut, PasswordChangeIn, UserOut, UserUpdateIn

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/me/", response_model=UserOut)
async def get_me(actor: CurrentActor, services: ServicesDep):
    """The caller's own user (identity endpoint the BFF's ``paths.me`` points at)."""
    return UserOut.model_validate(await services.auth.get_me(actor=actor))


@router.patch("/me/", response_model=UserOut)
async def update_me(data: UserUpdateIn, actor: CurrentActor, services: ServicesDep):
    changes = data.model_dump(exclude_unset=True)
    version = changes.pop("version")
    return UserOut.model_validate(await services.auth.update_me(actor=actor, version=version, data=changes))


@router.post("/me/password/", response_model=MessageOut)
async def change_password(data: PasswordChangeIn, actor: CurrentActor, request: Request, services: ServicesDep) -> MessageOut:
    # The access token's session_family_id claim identifies the caller's own session so it can be
    # spared; absent (override / pre-claim token) -> every session is revoked.
    claims = getattr(request.state, "access_claims", None) or {}
    await services.auth.change_password(
        actor=actor,
        old_password=data.old_password,
        new_password=data.new_password,
        current_family_id=claims.get("session_family_id"),
    )
    logger.info("user.password_changed", extra={"actor_id": str(actor.id)})
    return MessageOut(message="Password changed")
