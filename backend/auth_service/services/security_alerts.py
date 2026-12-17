"""Event listeners (Django: the two Celery tasks bound in ``AppConfig.ready``):

* ``send_new_device_alert`` - rate-limit, build the payload, hand it to the host's hook.
* ``enrich_session_geolocation`` - resolve the IP, persist country/city, compare with the previous
  login and re-publish ``NewDeviceLogin(reason="impossible_travel")`` when flagged.

Both are called as background event subscribers (see ``install``) and as plain jobs; they never
raise into the login that triggered them.
"""

from __future__ import annotations

import logging
from uuid import UUID

from auth_service.constants import SECURITY_ALERT_REASON_IMPOSSIBLE_TRAVEL, SECURITY_ALERT_REASON_NEW_DEVICE
from auth_service.context import ServiceContext
from auth_service.events import NewDeviceLogin
from auth_service.services.device_alert import alert_allowed
from auth_service.services.impossible_travel import check_impossible_travel

logger = logging.getLogger(__name__)


async def send_new_device_alert(
    ctx: ServiceContext, *, user_id: UUID | str, session_id: UUID | str, reason: str = SECURITY_ALERT_REASON_NEW_DEVICE
) -> bool:
    """True when the hook was called. One rate-limit budget shared across both reasons."""
    if not await alert_allowed(ctx, str(user_id)):
        logger.info(
            "New device alert rate-limited",
            extra={"event": "auth.new_device_alert.rate_limited", "user_id": str(user_id), "reason": reason},
        )
        return False
    async with ctx.uow_factory() as uow:
        session = await uow.sessions.get_by_id(UUID(str(session_id)))
    if session is None:
        return False
    sender = ctx.hooks.send_security_alert
    if sender is None:
        logger.warning(
            "auth_service.send_new_device_alert: security alert sender not configured",
            extra={"user_id": str(user_id), "reason": reason},
        )
        return False
    payload = {
        "reason": reason,
        "user_id": str(user_id),
        "device_type": session.device_type,
        "browser": session.browser,
        "os": session.os,
        "ip_address": session.ip_address or "",
        "occurred_at": session.created_at.isoformat(),
    }
    if reason == SECURITY_ALERT_REASON_IMPOSSIBLE_TRAVEL:
        payload["country"] = session.country  # type: ignore[assignment]
        payload["city"] = session.city  # type: ignore[assignment]
    await sender(payload)
    return True


async def enrich_session_geolocation(ctx: ServiceContext, *, session_id: UUID | str) -> bool:
    """Returns True when an impossible-travel alert was raised. Missing GeoIP database => no-op."""
    from auth_service.services.geoip import resolve_ip_geolocation

    path = ctx.settings.geoip_path
    async with ctx.uow_factory() as uow:
        session = await uow.sessions.get_by_id(UUID(str(session_id)))
        if session is None:
            return False
        location = resolve_ip_geolocation(session.ip_address, path)
        if location is not None:
            await uow.sessions.set_location(session, country=location.country, city=location.city)
            await uow.commit()
        previous = await uow.sessions.get_last_session_before(session.user_id, exclude_session_id=session.id)
    result = check_impossible_travel(session, previous, path)
    if not result.flagged:
        return False
    logger.warning(
        "Impossible travel detected",
        extra={
            "event": "auth.impossible_travel.detected",
            "user_id": str(session.user_id),
            "session_id": str(session.id),
            "velocity_kmh": result.velocity_kmh,
        },
    )
    ctx.events.publish(
        NewDeviceLogin(user_id=session.user_id, session_id=session.id, reason=SECURITY_ALERT_REASON_IMPOSSIBLE_TRAVEL)
    )
    return True
