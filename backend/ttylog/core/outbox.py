"""Transactional Outbox: persists domain events atomically in the same DB transaction."""

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import Index, Integer, String, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from core.db import Base, JSONType, SessionFactory
from core.models import UTCDateTime, uuid7
from core.uow import SqlUnitOfWork
from ttylog.core.clock import Clock, SystemClock

logger = logging.getLogger(__name__)

MAX_OUTBOX_ATTEMPTS = 5
RETRY_BACKOFF_SECONDS = (10, 60, 300, 1800, 7200)

type CommitNudge = Callable[[], Awaitable[None]]
type OutboxDispatcher = Callable[[str, dict[str, Any]], Awaitable[None]]


class OutboxEventModel(Base):
    """Durable outbox row storing only event type and entity IDs (never secrets or PII)."""

    __tablename__ = "ttylog_outbox"

    id: Mapped[UUID] = mapped_column(default=uuid7, primary_key=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    next_attempt_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True, nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True, default=None)
    failed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True, default=None)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)


Index(
    "ix_ttylog_outbox_pending",
    OutboxEventModel.processed_at,
    OutboxEventModel.failed_at,
    OutboxEventModel.next_attempt_at,
)


def _json_safe(value: Any) -> Any:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (tuple, list)):
        return [_json_safe(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    return value


def serialize_outbox_event(event: object) -> tuple[str, dict[str, Any]]:
    event_type = getattr(event, "OUTBOX_TYPE", type(event).__name__)
    if dataclasses.is_dataclass(event) and not isinstance(event, type):
        raw = dataclasses.asdict(event)
        payload = {k: _json_safe(v) for k, v in raw.items()}
    else:
        raise TypeError(f"Outbox event must be a dataclass instance, got {type(event)!r}")
    return str(event_type), payload


class OutboxUnitOfWork(SqlUnitOfWork):
    """SqlUnitOfWork with `uow.publish(event)` writing to `ttylog_outbox` in the same tx."""

    def __init__(
        self,
        session_factory: SessionFactory,
        *,
        clock: Clock | None = None,
        on_commit_nudge: CommitNudge | None = None,
    ) -> None:
        super().__init__(session_factory)
        self._clock = clock or SystemClock()
        self._on_commit_nudge = on_commit_nudge
        self._pending_events: list[object] = []

    def publish(self, event: object) -> None:
        self._pending_events.append(event)

    async def commit(self) -> None:
        had_events = bool(self._pending_events)
        if had_events:
            now = self._clock.now()
            assert self.session is not None
            for event in self._pending_events:
                event_type, payload = serialize_outbox_event(event)
                self.session.add(
                    OutboxEventModel(
                        id=uuid7(),
                        event_type=event_type,
                        payload=payload,
                        created_at=now,
                        next_attempt_at=now,
                    )
                )
            self._pending_events.clear()
        await super().commit()
        if had_events and self._on_commit_nudge is not None:
            try:
                await self._on_commit_nudge()
            except Exception:
                # Commit already succeeded; the worker's periodic sweep will pick up the row.
                logger.exception("outbox.nudge_failed")


async def _fetch_pending_rows(
    session: AsyncSession, *, now: datetime, batch_size: int
) -> list[OutboxEventModel]:
    stmt = (
        select(OutboxEventModel)
        .where(
            OutboxEventModel.processed_at.is_(None),
            OutboxEventModel.failed_at.is_(None),
            OutboxEventModel.next_attempt_at <= now,
        )
        .order_by(OutboxEventModel.created_at.asc())
        .limit(batch_size)
    )
    dialect_name = session.bind.dialect.name if session.bind is not None else ""
    if dialect_name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)
    return list((await session.execute(stmt)).scalars().all())


async def drain_outbox_batch(
    session_factory: SessionFactory,
    dispatcher: OutboxDispatcher,
    *,
    clock: Clock | None = None,
    batch_size: int = 50,
) -> int:
    """Process one batch of pending outbox rows safely with retry backoff and dead-lettering."""
    clk = clock or SystemClock()
    now = clk.now()
    processed = 0

    async with session_factory() as session:
        rows = await _fetch_pending_rows(session, now=now, batch_size=batch_size)
        for row in rows:
            try:
                await dispatcher(row.event_type, dict(row.payload))
            except Exception as exc:
                row.attempts += 1
                row.last_error = f"{type(exc).__name__}: {str(exc)[:420]}"
                if row.attempts >= MAX_OUTBOX_ATTEMPTS:
                    row.failed_at = clk.now()
                    logger.error(
                        "outbox.dead_letter",
                        extra={"event_id": str(row.id), "event_type": row.event_type},
                    )
                else:
                    delay = RETRY_BACKOFF_SECONDS[
                        min(row.attempts - 1, len(RETRY_BACKOFF_SECONDS) - 1)
                    ]
                    row.next_attempt_at = clk.now() + timedelta(seconds=delay)
                    logger.warning(
                        "outbox.retry_scheduled",
                        extra={
                            "event_id": str(row.id),
                            "event_type": row.event_type,
                            "attempts": row.attempts,
                            "delay_seconds": delay,
                        },
                    )
            else:
                row.processed_at = clk.now()
                row.last_error = None
                processed += 1
        await session.commit()

    return processed
