"""Password reset (anonymous) and admin-issued password setup."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from core.deps import LangDep
from core.permissions import AdminActor

from auth_service.deps import ServicesDep, throttle
from auth_service.schemas import (
    CompletePasswordSetupIn,
    GeneratePasswordSetupTokenIn,
    MessageOut,
    PasswordResetRequestIn,
    PasswordResetVerifyIn,
    PasswordSetupTokenOut,
)

router = APIRouter()


@router.post("/password-reset/", dependencies=[Depends(throttle("password_reset_request"))], response_model=MessageOut)
async def password_reset_request(data: PasswordResetRequestIn, lang: LangDep, services: ServicesDep) -> MessageOut:
    """Always 200 with the same message whether or not the email has an account."""
    await services.password_reset.request(email=data.email, lang=lang)
    return MessageOut(message="If an account with that email exists, a code has been sent.")


# No throttle scope of its own: the code's per-record attempt cap is the brute-force floor.
@router.post("/password-reset/verify/", response_model=MessageOut)
async def password_reset_verify(data: PasswordResetVerifyIn, services: ServicesDep) -> MessageOut:
    await services.password_reset.verify(email=data.email, code=data.code, new_password=data.new_password)
    return MessageOut(message="Password reset successful")


@router.post("/password/setup/generate/", response_model=PasswordSetupTokenOut)
async def password_setup_generate(data: GeneratePasswordSetupTokenIn, actor: AdminActor, services: ServicesDep) -> dict:
    """Admin-only. The raw token is shown exactly once."""
    return await services.password_setup.generate(actor=actor, user_id=data.user_id)


@router.post("/password/setup/complete/", dependencies=[Depends(throttle("password_setup"))], response_model=MessageOut)
async def password_setup_complete(data: CompletePasswordSetupIn, services: ServicesDep) -> MessageOut:
    await services.password_setup.consume(token_raw=data.token, new_password=data.new_password)
    return MessageOut(message="Password set")
