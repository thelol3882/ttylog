"""Repository helpers: generic SQL base + in-memory fake base.

Pattern (see docs/fastapi-conventions.md): per domain, a `Protocol` describes the repository,
a `SqlXRepository(SqlRepository[XModel])` implements it and an `InMemoryXRepository`
(`InMemoryRepository`) is the unit-test fake. Services depend on the Protocol only.
"""

from __future__ import annotations

from typing import Any, Protocol

from sqlalchemy import Select, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.context import get_current_actor_id
from core.errors import ConflictError, NotFoundError
from core.models import SoftDeleteMixin, utcnow


class Repository[T](Protocol):
    async def get_by_id(self, pk: Any) -> T | None: ...
    async def exists(self, **filters: Any) -> bool: ...
    async def add(self, obj: T) -> T: ...


STALE_MESSAGE = "Record was modified by another user. Please refresh and try again."


class SqlRepository[ModelT]:
    """Subclass and set `model`. Route every read through `_select()` so cross-cutting filters
    (soft delete, tenant scope) apply in one place. Repositories flush, never commit."""

    model: type[ModelT]
    include_deleted: bool = False  # soft-delete models: set True on a repo that must see them

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    def _select(self) -> Select[tuple[ModelT]]:
        stmt = select(self.model)
        if not self.include_deleted and issubclass(self.model, SoftDeleteMixin):
            stmt = stmt.where(self.model.deleted_at.is_(None))  # type: ignore[attr-defined]
        return stmt

    async def get_by_id(self, pk: Any) -> ModelT | None:
        pk_col = self.model.__mapper__.primary_key[0]  # type: ignore[attr-defined]
        return await self.session.scalar(self._select().where(pk_col == pk))

    async def exists(self, **filters: Any) -> bool:
        stmt = self._select().filter_by(**filters).limit(1)
        return (await self.session.scalar(stmt)) is not None

    async def add(self, obj: ModelT) -> ModelT:
        self.session.add(obj)
        await self.session.flush()
        return obj

    async def optimistic_update(self, pk: Any, version: int, data: dict[str, Any]) -> ModelT:
        """UPDATE ... WHERE id=pk AND version=version, bumping `version`, `updated_at` and
        `updated_by` (from the actor contextvar). NotFoundError if the row is gone,
        ConflictError(details={expected_version, current_version}) on a stale version."""
        pk_col = self.model.__mapper__.primary_key[0]  # type: ignore[attr-defined]
        extra: dict[str, Any] = {}
        actor = get_current_actor_id()
        if actor is not None and hasattr(self.model, "updated_by"):
            extra["updated_by"] = actor
        if hasattr(self.model, "updated_at"):
            extra["updated_at"] = utcnow()
        stmt = (
            update(self.model)
            .where(pk_col == pk)
            .where(self.model.version == version)  # type: ignore[attr-defined]
        )
        scope = self._select().whereclause  # soft-delete / tenant criteria of the subclass
        if scope is not None:
            stmt = stmt.where(scope)
        stmt = stmt.values(**data, version=version + 1, **extra).execution_options(synchronize_session=False)
        result = await self.session.execute(stmt)
        if result.rowcount == 0:  # type: ignore[attr-defined]
            current = await self.get_by_id(pk)
            if current is None:
                raise NotFoundError("Record not found")
            raise ConflictError(
                STALE_MESSAGE,
                details={"expected_version": version, "current_version": current.version},  # type: ignore[attr-defined]
            )
        obj = await self.session.scalar(
            self._select().where(pk_col == pk).execution_options(populate_existing=True)
        )
        if obj is None:  # deleted/hidden between UPDATE and re-read
            raise NotFoundError("Record not found")
        return obj

    async def soft_delete(self, obj: ModelT) -> ModelT:
        if not isinstance(obj, SoftDeleteMixin):
            raise TypeError(f"{type(obj).__name__} is not a SoftDeleteMixin")
        obj.soft_delete()
        await self.session.flush()
        return obj


class InMemoryRepository[T]:
    """Generic test fake keyed by `id`. Mirrors `optimistic_update` semantics."""

    def __init__(self) -> None:
        self.items: dict[Any, T] = {}

    async def get_by_id(self, pk: Any) -> T | None:
        return self.items.get(pk)

    async def exists(self, **filters: Any) -> bool:
        return any(all(getattr(o, k) == v for k, v in filters.items()) for o in self.items.values())

    async def add(self, obj: T) -> T:
        key = getattr(obj, "id", None)
        if key is None:
            from core.models import uuid7

            key = uuid7()
            object.__setattr__(obj, "id", key)
        self.items[key] = obj
        return obj

    async def list(self, **filters: Any) -> list[T]:
        return [o for o in self.items.values() if all(getattr(o, k) == v for k, v in filters.items())]

    async def delete(self, pk: Any) -> None:
        self.items.pop(pk, None)

    async def optimistic_update(self, pk: Any, version: int, data: dict[str, Any]) -> T:
        obj = self.items.get(pk)
        if obj is None:
            raise NotFoundError("Record not found")
        current = getattr(obj, "version", 0)
        if current != version:
            raise ConflictError(
                STALE_MESSAGE, details={"expected_version": version, "current_version": current}
            )
        for k, v in data.items():
            object.__setattr__(obj, k, v)
        object.__setattr__(obj, "version", version + 1)
        return obj

