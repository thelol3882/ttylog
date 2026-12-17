"""Background event subscribers (Django: the Celery tasks / EventBus listeners bound in ready())."""

from __future__ import annotations

import logging
from typing import Any

from core.events import EventBus

from auth_service.events import AdminTempPasswordIssued, NewDeviceLogin, OtpIssued, PasswordResetCodeIssued, SessionIssued
from auth_service.runtime import make_context
from auth_service.services import security_alerts
from auth_service.settings import AuthSettings, get_auth_settings

logger = logging.getLogger(__name__)


class _Conn:
    def __init__(self, app: Any) -> None:
        self.app = app


def subscribe_all(app: Any, bus: EventBus) -> None:
    def ctx_for(events: Any):  # type: ignore[no-untyped-def]
        settings: AuthSettings = get_auth_settings(_Conn(app))  # type: ignore[arg-type]
        return make_context(
            session_factory=app.state.session_factory,
            settings=settings,
            events=events,
            cache=getattr(app.state, "cache", None),
            runtime=app.state.auth_runtime,
        )

    async def on_new_device(e: NewDeviceLogin) -> None:
        await security_alerts.send_new_device_alert(ctx_for(bus.collector()), user_id=e.user_id, session_id=e.session_id, reason=e.reason)

    async def on_session_issued(e: SessionIssued) -> None:
        async with bus.collector() as events:  # the listener may re-publish NewDeviceLogin
            await security_alerts.enrich_session_geolocation(ctx_for(events), session_id=e.session_id)

    def hooks() -> Any:
        return app.state.auth_runtime.hooks

    async def on_otp(e: OtpIssued) -> None:
        sender = hooks().send_otp
        if sender is None:
            logger.warning("auth_service: send_otp hook not configured", extra={"to": e.recipient})
            return
        await sender(e.channel, e.recipient, e.code, e.lang)

    async def on_reset(e: PasswordResetCodeIssued) -> None:
        sender = hooks().send_password_reset
        if sender is None:
            logger.warning("auth_service: send_password_reset hook not configured", extra={"to": e.email})
            return
        await sender(e.email, e.code, e.lang)

    async def on_temp_password(e: AdminTempPasswordIssued) -> None:
        sender = hooks().send_temp_password
        if sender is None:
            logger.warning("auth_service: send_temp_password hook not configured", extra={"to": e.email})
            return
        await sender(e.email, e.temp_password, e.lang)

    bus.subscribe(NewDeviceLogin, on_new_device, background=True)
    bus.subscribe(SessionIssued, on_session_issued, background=True)
    bus.subscribe(OtpIssued, on_otp, background=True)
    bus.subscribe(PasswordResetCodeIssued, on_reset, background=True)
    bus.subscribe(AdminTempPasswordIssued, on_temp_password, background=True)
