"""Aggregated router (mount-relative; ``install(app, prefix=...)`` mounts it, default ``/v1/auth``)."""

from fastapi import APIRouter

from auth_service.routers import auth, me, mfa, otp, passkeys, password, social, ws_ticket

router = APIRouter()
for _r in (auth.router, social.router, otp.router, password.router, me.router, ws_ticket.router, mfa.router, passkeys.router):
    router.include_router(_r)

__all__ = ["router"]
