"""Background jobs (Django: Celery tasks) as plain async functions with explicit dependencies.

* ``cleanup_expired_refresh_token_records`` - hard-delete expired ledger rows (suggested: hourly /
  daily; CLI ``cleanup-refresh-tokens`` or ``PeriodicTask``).
* ``send_new_device_alert`` / ``enrich_session_geolocation`` - the event listeners, also callable
  as jobs (re-exported from ``services.security_alerts``).
Delivery tasks (OTP / reset / temp password) are event subscribers wired by ``install()``.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from core.db import SessionFactory

from auth_service.repositories.sql import SqlRefreshTokenRecordRepository
from auth_service.services.security_alerts import enrich_session_geolocation, send_new_device_alert

logger = logging.getLogger(__name__)


async def cleanup_expired_refresh_token_records(session_factory: SessionFactory, *, now: datetime | None = None) -> int:
    """Idempotent. Returns the number of deleted rows."""
    async with session_factory() as session:
        deleted = await SqlRefreshTokenRecordRepository(session).delete_expired(now or datetime.now(UTC))
        await session.commit()
    logger.info("Deleted expired refresh token records", extra={"event": "auth.cleanup.refresh_token_records", "deleted_count": deleted})
    return deleted


__all__ = ["cleanup_expired_refresh_token_records", "enrich_session_geolocation", "send_new_device_alert"]
