"""One router, mount-relative; Django's `urlpatterns` order is kept (literal segments before `{pk}`)."""

from __future__ import annotations

from fastapi import APIRouter

from notification_service.routers import notifications, preferences, push

router = APIRouter()
# Order matters (a path-param mismatch is a 404, it does not fall through): the literal `preferences/` and
# `push/...` segments are registered ahead of the `{pk}` routes, exactly like Django's `urlpatterns`.
router.include_router(preferences.router)
router.include_router(push.router)
router.include_router(notifications.router)  # "/", "/read-all/", "/{pk}/read/", "/{pk}/"
