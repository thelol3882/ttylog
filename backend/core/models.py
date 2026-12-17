"""ORM mixins + a convenience `BaseModel` (the Django `BaseModel` equivalent).

Mixins are independent; compose per table. `BaseModel` = UUIDv7 pk + timestamps + audit +
version.

Column names mirror Django's DB columns: `id, created_at, updated_at, created_by, updated_by,
version, deleted_at` so a Django table can be adopted as-is.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, ClassVar, Self

from sqlalchemy import DateTime, Integer, event, func
from sqlalchemy.engine import Dialect
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, Session, mapped_column
from sqlalchemy.types import TypeDecorator
from uuid_utils import uuid7 as _uuid7

from core.context import get_current_actor_id
from core.db import Base


def uuid7() -> uuid.UUID:
    return uuid.UUID(str(_uuid7()))


def utcnow() -> datetime:
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator[datetime]):
    """timestamptz that always returns tz-aware UTC (SQLite drops tzinfo; this restores it)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("naive datetime; use timezone-aware values")
        return value.astimezone(UTC) if value is not None else None

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class UUIDv7PkMixin:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, server_default=func.now()
    )


class AuditMixin:
    """created_by / updated_by user ids, stamped on flush from the actor contextvar
    (`core.context`). System writes with no actor never overwrite an existing stamp."""

    created_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(default=None)


class VersionMixin:
    """Optimistic-lock counter, starts at 0. Bumped ONLY by
    `SqlRepository.optimistic_update` (like Django); plain ORM edits do not touch it."""

    version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class SoftDeleteMixin:
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None, index=True)

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    def soft_delete(self) -> None:
        self.deleted_at = utcnow()

    def restore(self) -> None:
        self.deleted_at = None


class SingletonMixin:
    """Single-row config tables. Set SINGLETON_PK to a fixed UUID; use `get_solo(session, Model)`."""

    SINGLETON_PK: ClassVar[uuid.UUID]


async def get_solo[M: SingletonMixin](session: AsyncSession, model: type[M]) -> M:
    """Fetch-or-create the single row (flushes; caller commits)."""
    obj = await session.get(model, model.SINGLETON_PK)  # type: ignore[arg-type]
    if obj is None:
        obj = model()
        obj.id = model.SINGLETON_PK  # type: ignore[attr-defined]
        session.add(obj)
        await session.flush()
    return obj


class BaseModel(UUIDv7PkMixin, TimestampMixin, AuditMixin, VersionMixin, Base):
    """Abstract convenience base: `class Article(BaseModel): __tablename__ = "news_article"`."""

    __abstract__ = True

    def __repr__(self) -> str:
        return f"<{type(self).__name__} id={getattr(self, 'id', None)}>"

    @classmethod
    def new(cls, **kwargs: Any) -> Self:
        return cls(**kwargs)


@event.listens_for(Session, "before_flush")
def _stamp_audit(session: Session, flush_context: Any, instances: Any) -> None:
    actor = get_current_actor_id()
    if actor is None:
        return
    for obj in session.new:
        if isinstance(obj, AuditMixin):
            if obj.created_by is None:
                obj.created_by = actor
            obj.updated_by = actor
    for obj in session.dirty:
        if isinstance(obj, AuditMixin) and session.is_modified(obj):
            obj.updated_by = actor
