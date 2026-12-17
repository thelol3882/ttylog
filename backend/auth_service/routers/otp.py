from __future__ import annotations

from fastapi import APIRouter, Depends

from core.deps import LangDep

from auth_service.deps import ServicesDep, throttle
from auth_service.schemas import (
    EmailOTPRequestIn,
    EmailOTPVerifyIn,
    MessageOut,
    PhoneOTPRequestIn,
    PhoneOTPVerifyIn,
)

router = APIRouter()

# Identical for known / unknown destinations (anti-enumeration).
_GENERIC_OTP_REQUEST_MSG = "If an account with that contact exists, a code has been sent."


@router.post("/otp/email/request/", dependencies=[Depends(throttle("otp_request"))], response_model=MessageOut)
async def otp_email_request(data: EmailOTPRequestIn, lang: LangDep, services: ServicesDep) -> MessageOut:
    await services.otp.request_email(email=data.email, lang=lang)
    return MessageOut(message=_GENERIC_OTP_REQUEST_MSG)


@router.post("/otp/email/verify/", dependencies=[Depends(throttle("otp_verify"))], response_model=MessageOut)
async def otp_email_verify(data: EmailOTPVerifyIn, services: ServicesDep) -> MessageOut:
    await services.otp.verify_email(email=data.email, code=data.code)
    return MessageOut(message="OTP verified")


@router.post("/otp/phone/request/", dependencies=[Depends(throttle("otp_request"))], response_model=MessageOut)
async def otp_phone_request(data: PhoneOTPRequestIn, lang: LangDep, services: ServicesDep) -> MessageOut:
    await services.otp.request_phone(phone=data.phone, lang=lang)
    return MessageOut(message=_GENERIC_OTP_REQUEST_MSG)


@router.post("/otp/phone/verify/", dependencies=[Depends(throttle("otp_verify"))], response_model=MessageOut)
async def otp_phone_verify(data: PhoneOTPVerifyIn, services: ServicesDep) -> MessageOut:
    await services.otp.verify_phone(phone=data.phone, code=data.code)
    return MessageOut(message="OTP verified")
