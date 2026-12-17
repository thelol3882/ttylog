"""Unit of Work: one per domain, one per service method. Commit is explicit; exit rolls back.

    async with self._uow_factory() as uow:
        user = await uow.users.get_by_id(user_id)
        ...
        await uow.commit()

Events are published to an EventCollector and delivered AFTER commit (see core.events).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, Protocol, Self

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import SessionFactory

logger = logging.getLogger(__name__)


class UnitOfWork(Protocol):
    async def __aenter__(self) -> Self: ...
    async def __aexit__(self, *exc: object) -> None: ...
    async def commit(self) -> None: ...


type UowFactory[U] = Callable[[], U]


class SqlUnitOfWork:
    """Subclass, declare repositories, build them in `_init_repositories`:

        class SqlAuthUoW(SqlUnitOfWork):
            users: UserRepository
            def _init_repositories(self, session): self.users = SqlUserRepository(session)

    Exit rules:
      * exception -> rollback;
      * clean exit, read-only or already committed -> rows are detached (usable after the block);
      * clean exit with UNCOMMITTED WRITES (flushed or pending ORM changes, or an INSERT/UPDATE/DELETE
        executed on the session since the last commit) -> rollback, an error is logged and
        RuntimeError is raised: call `commit()` or raise. Writes are never silently dropped.
    """

    session: AsyncSession

    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory
        self._wrote = False

    def _init_repositories(self, session: AsyncSession) -> None:
        """Override: attach repositories bound to `session`."""

    async def __aenter__(self) -> Self:
        self.session = self._session_factory()
        self._wrote = False
        sync = self.session.sync_session
        event.listen(sync, "after_flush", self._mark_wrote)
        event.listen(sync, "do_orm_execute", self._on_execute)
        self._init_repositories(self.session)
        return self

    def _mark_wrote(self, *_: object) -> None:  # after_flush only fires when something was flushed
        self._wrote = True

    def _on_execute(self, state: Any) -> None:
        if state.is_insert or state.is_update or state.is_delete:
            self._wrote = True

    def _has_uncommitted_writes(self) -> bool:
        s = self.session
        pending = bool(s.new or s.deleted) or any(s.is_modified(o) for o in s.dirty)
        return self._wrote or pending

    async def commit(self) -> None:
        await self.session.commit()
        self._wrote = False

    async def rollback(self) -> None:
        await self.session.rollback()
        self._wrote = False

    async def __aexit__(self, exc_type: object = None, *exc: object) -> None:
        lost = exc_type is None and self._has_uncommitted_writes()
        try:
            if exc_type is None and not lost:
                # Detach first: rollback() would EXPIRE every loaded instance, and rows a read-only
                # (or committed) block returned must stay usable after the block (no lazy refresh).
                self.session.expunge_all()
            await self.session.rollback()  # no-op after commit; undoes everything otherwise
        finally:
            await self.session.close()
        if lost:
            logger.error("UoW exited with uncommitted writes; they were rolled back", extra={"uow": type(self).__name__})
            raise RuntimeError("UoW exited with uncommitted writes; call commit() or raise")


class InMemoryUnitOfWork:
    """Fake base: keep repositories on the instance and reuse ONE instance across `async with`
    blocks (`factory = lambda: uow`) so each 'transaction' sees earlier writes."""

    def __init__(self) -> None:
        self.commits = 0
        self.rollbacks = 0
        self.entered = 0

    async def __aenter__(self) -> Self:
        self.entered += 1
        return self

    async def __aexit__(self, exc_type: object, *exc: object) -> None:
        if exc_type is not None:
            self.rollbacks += 1

    async def commit(self) -> None:
        self.commits += 1

    async def rollback(self) -> None:
        self.rollbacks += 1


def sql_uow_factory[U: SqlUnitOfWork](cls: Callable[[SessionFactory], U], session_factory: SessionFactory) -> Callable[[], U]:
    return lambda: cls(session_factory)
