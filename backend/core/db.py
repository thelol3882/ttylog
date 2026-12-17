"""SQLAlchemy 2 async: declarative Base (naming convention), engine/session factory, deps."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends
from starlette.requests import HTTPConnection
from sqlalchemy import JSON, MetaData
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

# JSONB on PostgreSQL, JSON elsewhere (SQLite in tests). Mutating a loaded dict in place is
# NOT tracked: assign a new dict.
JSONType = JSON().with_variant(JSONB(), "postgresql")

type SessionFactory = async_sessionmaker[AsyncSession]


class Base(DeclarativeBase):
    """Base of every ORM model of every package: one shared MetaData, so a host's Alembic
    `target_metadata = Base.metadata` sees all imported packages."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def create_engine(database_url: str, **kwargs: object) -> AsyncEngine:
    return create_async_engine(database_url, pool_pre_ping=True, **kwargs)  # type: ignore[arg-type]


def create_session_factory(engine: AsyncEngine) -> SessionFactory:
    return async_sessionmaker(engine, expire_on_commit=False)


def get_session_factory(conn: HTTPConnection) -> SessionFactory:
    """Dependency: the factory install_core stored on `app.state.session_factory`."""
    factory = getattr(conn.app.state, "session_factory", None)
    if factory is None:
        raise RuntimeError("app.state.session_factory is not set; pass database_url/session_factory to install_core")
    return factory


SessionFactoryDep = Annotated[SessionFactory, Depends(get_session_factory)]


async def get_session(factory: SessionFactoryDep) -> AsyncIterator[AsyncSession]:
    """Simple per-request session (rolled back and closed at the end; commit explicitly).
    Layered packages should prefer a UoW (core.uow)."""
    async with factory() as session:
        try:
            yield session
        finally:
            await session.rollback()


SessionDep = Annotated[AsyncSession, Depends(get_session)]
