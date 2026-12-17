"""Test helpers for core and for every package built on it (importable without pytest)."""

from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx
from fastapi import APIRouter, FastAPI
from pydantic import SecretStr
from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import StaticPool

from core.app import install_core
from core.config import CoreSettings, reset_core_settings
from core.db import Base, SessionFactory, create_session_factory
from core.events import EventBus
from core.permissions import Actor, resolve_actor

__all__ = [
    "CapturedEvents", "actor_for", "admin_actor", "async_client", "capture_events", "make_app",
    "make_settings", "override_actor", "postgres_session_factory", "postgres_url",
    "reset_core_settings", "sqlite_session_factory",
]


def make_settings(**overrides: Any) -> CoreSettings:
    """CoreSettings for tests: debug on (dev keys), no env reads that matter."""
    values: dict[str, Any] = {"debug": True, "secret_key": SecretStr("test-secret")}
    values.update(overrides)
    return CoreSettings(**values)


def actor_for(*roles: str, id: uuid.UUID | None = None, email: str | None = None) -> Actor:
    return Actor(id=id or uuid.uuid4(), roles=frozenset(roles), email=email)


def admin_actor(**kw: Any) -> Actor:
    return actor_for("admin", **kw)


def override_actor(app: FastAPI, actor: Actor | None) -> None:
    """Make every request authenticated as `actor` (None = anonymous) without any auth."""
    async def _fixed() -> Actor | None:
        return actor

    app.dependency_overrides[resolve_actor] = _fixed


def make_app(
    *routers: APIRouter,
    settings: CoreSettings | None = None,
    actor: Actor | None = None,
    session_factory: SessionFactory | None = None,
    event_bus: EventBus | None = None,
    **install_kwargs: Any,
) -> FastAPI:
    """A FastAPI app with core installed, routers included, optional fixed actor."""
    app = FastAPI(redirect_slashes=False)  # paths match Django's trailing slashes exactly
    install_core(app, settings or make_settings(), session_factory=session_factory,
                 event_bus=event_bus, **install_kwargs)
    for r in routers:
        app.include_router(r)
    if actor is not None:
        override_actor(app, actor)
    return app


def async_client(app: FastAPI, **kwargs: Any) -> httpx.AsyncClient:
    """In-process client. raise_app_exceptions=False so unhandled errors surface as the 500
    envelope (like production) instead of raising into the test."""
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="http://test", **kwargs)


@asynccontextmanager
async def sqlite_session_factory(
    metadata: MetaData | None = None, url: str = "sqlite+aiosqlite:///:memory:"
) -> AsyncIterator[SessionFactory]:
    """In-memory aiosqlite DB with `metadata` (default: core Base.metadata) created; disposed on exit."""
    engine: AsyncEngine = create_async_engine(
        url, poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    async with engine.begin() as conn:
        await conn.run_sync((metadata or Base.metadata).create_all)
    try:
        yield create_session_factory(engine)
    finally:
        await engine.dispose()


def postgres_url() -> str | None:
    """`CORE_TEST_DATABASE_URL` (e.g. postgresql+asyncpg://user:pw@localhost/test) or None."""
    return os.environ.get("CORE_TEST_DATABASE_URL") or None


@asynccontextmanager
async def postgres_session_factory(metadata: MetaData | None = None) -> AsyncIterator[SessionFactory]:
    """Real PostgreSQL for the features SQLite cannot test (FOR UPDATE SKIP LOCKED, JSONB operators,
    timestamptz, atomic increments). Tables are created before and DROPPED after (use a throwaway
    database). Skips the test when `CORE_TEST_DATABASE_URL` is unset; mark such tests
    `@pytest.mark.postgres`."""
    url = postgres_url()
    if url is None:
        import pytest

        pytest.skip("CORE_TEST_DATABASE_URL not set")
    md = metadata or Base.metadata
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(md.drop_all)
        await conn.run_sync(md.create_all)
    try:
        yield create_session_factory(engine)
    finally:
        async with engine.begin() as conn:
            await conn.run_sync(md.drop_all)
        await engine.dispose()


@dataclass
class CapturedEvents:
    events: list[object]

    def __iter__(self):  # type: ignore[no-untyped-def]
        return iter(self.events)

    def __len__(self) -> int:
        return len(self.events)

    def of(self, event_type: type) -> list[Any]:
        return [e for e in self.events if isinstance(e, event_type)]

    def count(self, event_type: type) -> int:
        return len(self.of(event_type))

    def names(self) -> list[str]:
        return [type(e).__name__ for e in self.events]


@asynccontextmanager
async def capture_events(bus: EventBus) -> AsyncIterator[CapturedEvents]:
    """Record every event DISPATCHED on `bus` (i.e. delivered after commit) while active."""
    captured = CapturedEvents([])

    async def record(event: object) -> None:
        captured.events.append(event)

    bus.subscribe(object, record)
    try:
        yield captured
    finally:
        bus.unsubscribe(object, record)


