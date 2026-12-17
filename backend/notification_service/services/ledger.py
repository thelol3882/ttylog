"""The delivery ledger: write buffer (`Ledger`) and dead-letter replay / pruning (`LedgerService`).

`Ledger.batch()` buffers every `record()` made inside the scope into ONE flush on exit instead of one
INSERT per outcome (the O(3N) savepoint defect PROPAGATION.md warns about: a heavily-deduped role fan-out
must cost O(1) ledger statements, independent of recipient count). Buffering is opt-in: with no scope
open, `record()` writes immediately in its own transaction.

The flush runs in its OWN unit of work, so a failure there (logged `notification.ledger_write_failed`,
swallowed) can never poison the caller's transaction - the equivalent of Django's savepoint isolation.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID

from core import idempotency
from core.models import utcnow
from notification_service.channels.base import Disposition
from notification_service.models import EVIDENCE_HANDOFF, DeliveryAttempt

if TYPE_CHECKING:
    from notification_service.runtime import Runtime
    from notification_service.uow import NotificationsUoW

logger = logging.getLogger(__name__)

#: Column widths of `kit_notification_delivery_attempts`. Django on SQLite never enforced them; PostgreSQL
#: does, and one over-long `detail` (an SMTP error string) would otherwise raise DataError and lose the
#: WHOLE flushed batch. Values are truncated, never rejected.
_DETAIL_MAX, _STATUS_MAX, _ADDRESS_KEY_MAX = 64, 64, 255

_active: ContextVar[tuple[Any, list[DeliveryAttempt]] | None] = ContextVar("notification_ledger_buffer", default=None)


def build_attempt(
    *,
    notification_id: UUID | None,
    recipient_id: UUID | None,
    channel: str,
    address_key: str,
    attempt: int,
    disposition: Disposition,
    provider_status: str = "",
    retry_after_s: int | None = None,
    detail: str = "",
) -> DeliveryAttempt:
    """Emit ONE structured log line whose `extra` keys are, field for field, the ledger columns, and
    return the (unsaved) row. The row and the log line carry the identical timestamp."""
    level = logging.ERROR if disposition is Disposition.FAILED else logging.INFO
    occurred_at = utcnow()
    logger.log(
        level,
        "notification.delivery_attempt",
        extra={
            "notification_id": str(notification_id) if notification_id else None,
            "recipient_id": str(recipient_id) if recipient_id else None,
            "channel": channel,
            "address_key": address_key,
            "attempt": attempt,
            "disposition": disposition.value,
            "provider_status": provider_status,
            "retry_after_s": retry_after_s,
            "detail": detail,
            "occurred_at": occurred_at.isoformat(),
        },
    )
    return DeliveryAttempt(
        notification_id=notification_id,
        recipient_id=recipient_id,
        channel=channel,
        address_key=address_key[:_ADDRESS_KEY_MAX],
        attempt=attempt,
        disposition=disposition.value,
        evidence=EVIDENCE_HANDOFF,
        provider_status=provider_status[:_STATUS_MAX],
        retry_after_s=retry_after_s,
        detail=detail[:_DETAIL_MAX],
        occurred_at=occurred_at,
    )


class Ledger:
    """The one ledger primitive used by the delivery spine, `InAppService` and the dedup-suppression path."""

    def __init__(self, uow_factory: Callable[[], NotificationsUoW]) -> None:
        self._uow_factory = uow_factory

    @asynccontextmanager
    async def batch(self) -> AsyncIterator[None]:
        """Buffer every `record()` made inside this scope into ONE flush on exit. Re-entrant: a nested scope
        joins the outer buffer and flushes nothing of its own."""
        current = _active.get()
        outermost = current is None or current[0] is not self
        token = None
        buffer: list[DeliveryAttempt]
        if outermost:
            buffer = []
            token = _active.set((self, buffer))
        else:
            assert current is not None
            buffer = current[1]
        try:
            yield
        finally:
            if token is not None:
                _active.reset(token)
            if outermost and buffer:
                await self.flush(buffer)

    async def flush(self, rows: Sequence[DeliveryAttempt]) -> None:
        """Write a batch in its own transaction; a failure is logged, never raised."""
        try:
            async with self._uow_factory() as uow:
                await uow.ledger.record_many(list(rows))
                await uow.commit()
        except Exception:  # noqa: BLE001 - the ledger must never break delivery
            logger.exception("notification.ledger_write_failed", extra={"row_count": len(rows)})

    async def record(
        self,
        *,
        notification_id: UUID | None,
        recipient_id: UUID | None,
        channel: str,
        address_key: str,
        attempt: int,
        disposition: Disposition,
        provider_status: str = "",
        retry_after_s: int | None = None,
        detail: str = "",
    ) -> None:
        row = build_attempt(
            notification_id=notification_id,
            recipient_id=recipient_id,
            channel=channel,
            address_key=address_key,
            attempt=attempt,
            disposition=disposition,
            provider_status=provider_status,
            retry_after_s=retry_after_s,
            detail=detail,
        )
        current = _active.get()
        if current is not None and current[0] is self:
            current[1].append(row)
        else:
            await self.flush([row])


@dataclass(frozen=True, slots=True)
class ReplayReport:
    """What `LedgerService.replay` actually did - every count separate, never folded into one "processed"
    number, so an operator can tell "nothing to replay" from "replay is silently discarding rows"."""

    considered: int = 0
    replayable: int = 0
    skipped_no_notification: int = 0
    skipped_unregistered_channel: int = 0
    skipped_missing_notification: int = 0
    dry_run: bool = False


def _chunked(seq: list[Any], size: int) -> list[list[Any]]:
    size = max(size, 1)
    return [seq[i : i + size] for i in range(0, len(seq), size)]


class LedgerService:
    """Dead-letter replay and ledger pruning."""

    def __init__(self, runtime: Runtime) -> None:
        self.rt = runtime

    async def replay(
        self,
        *,
        attempt_ids: Sequence[UUID] | None = None,
        channel: str | None = None,
        since: datetime | None = None,
        limit: int,
        dry_run: bool = False,
    ) -> ReplayReport:
        """Re-enqueue dead letters for delivery, at a fresh retry budget.

        1. Load dead letters, narrowed IN SQL by `attempt_ids`, `channel`, `since` before `limit`.
        2. Partition out the unreplayable rows, counting each reason separately.
        3. For each remaining row RELEASE the idempotency guard first (otherwise every replay inside the
           guard TTL would be recorded `duplicate_suppressed` and nothing would resend).
        4. Group by `(channel, notification type)` - NOT channel alone: delivery resolves preferences once
           per chunk using `rows[0].type`, an invariant replay is the first caller able to violate. Chunk by
           `fanout_chunk`, re-enqueue `deliver_batch` at `attempt=1` (a fresh budget).
        5. Stamp `replayed_at`.

        `dry_run=True` does steps 1-2 only.
        """
        from notification_service.jobs import JOB_DELIVER_BATCH

        rt = self.rt
        async with rt.uow_factory() as uow:
            rows = await uow.ledger.dead_letters(attempt_ids=attempt_ids, channel=channel, since=since, limit=limit)
            candidate_ids = [r.notification_id for r in rows if r.notification_id is not None]
            id_to_type = await uow.notifications.types_for(candidate_ids)

        enabled = rt.channels.enabled_channels(rt.settings)
        skipped_no_notification = skipped_unregistered_channel = skipped_missing_notification = 0
        replayable: list[DeliveryAttempt] = []
        for row in rows:
            if row.notification_id is None:
                skipped_no_notification += 1
            elif row.channel not in enabled:
                skipped_unregistered_channel += 1
            elif row.notification_id not in id_to_type:
                skipped_missing_notification += 1
            else:
                replayable.append(row)

        report = ReplayReport(
            considered=len(rows),
            replayable=len(replayable),
            skipped_no_notification=skipped_no_notification,
            skipped_unregistered_channel=skipped_unregistered_channel,
            skipped_missing_notification=skipped_missing_notification,
            dry_run=dry_run,
        )
        if dry_run or not replayable:
            return report

        by_channel_type: dict[tuple[str, str], list[DeliveryAttempt]] = {}
        for row in replayable:
            assert row.notification_id is not None
            by_channel_type.setdefault((row.channel, id_to_type[row.notification_id]), []).append(row)

        chunk_size = rt.settings.fanout_chunk
        for (chan, _type), group_rows in by_channel_type.items():
            for row in group_rows:
                guard_key = idempotency.dedup_key("notify.deliver", row.channel, str(row.notification_id), row.address_key)
                await idempotency.release(rt.cache, guard_key)
            ids = [row.notification_id for row in group_rows]
            for chunk in _chunked(ids, chunk_size):
                await rt.enqueue(
                    JOB_DELIVER_BATCH,
                    {
                        "channel": chan,
                        "notification_ids": [str(nid) for nid in chunk],
                        "attempt": 1,
                        "hops": 0,
                        "respect_preferences": True,
                    },
                )

        async with rt.uow_factory() as uow:
            await uow.ledger.mark_replayed([row.id for row in replayable], at=utcnow())
            await uow.commit()
        return report

    async def prune(self) -> tuple[int, int]:
        """Two horizons: ordinary rows older than `ledger_retention_days`, un-replayed dead letters kept
        until `ledger_deadletter_retention_days`. Bounded by `ledger_prune_batch_size`."""
        rt = self.rt
        now = utcnow()
        async with rt.uow_factory() as uow:
            ordinary, dead = await uow.ledger.prune(
                ordinary_before=now - timedelta(days=rt.settings.ledger_retention_days),
                deadletter_before=now - timedelta(days=rt.settings.ledger_deadletter_retention_days),
                batch_size=rt.settings.ledger_prune_batch_size,
            )
            await uow.commit()
        logger.info("notification.ledger_pruned", extra={"ordinary_deleted": ordinary, "deadletter_deleted": dead})
        return ordinary, dead
