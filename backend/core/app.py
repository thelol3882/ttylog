"""`install_core(app, settings)` - the one call a host makes."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI

from core import exception_handlers
from core.cache import Cache, MemoryCache, RedisCache
from core.config import CoreSettings, get_core_settings, set_core_settings
from core.db import SessionFactory, create_engine, create_session_factory
from core.events import EventBus, drain_background
from core.logs.middleware import TraceMiddleware
from core.permissions import ActorResolver


def install_core(
    app: FastAPI,
    settings: CoreSettings | None = None,
    *,
    session_factory: SessionFactory | None = None,
    event_bus: EventBus | None = None,
    cache: Cache | None = None,
    actor_resolver: ActorResolver | None = None,
    trace_middleware: bool = True,
) -> CoreSettings:
    """Wire core into `app`:

    * settings: passed object becomes the process-wide `get_core_settings()`;
      stored at `app.state.core_settings`.
    * exception handlers (envelope), TraceMiddleware (trace id, client IP, access log).
    * `app.state.event_bus` (given or new), `app.state.cache` (given; else Redis if
      `redis_url`; else in-memory), `app.state.actor_resolver` (the auth seam).
    * database: `session_factory` given -> `app.state.session_factory`. Else, if `database_url`
      is configured, an engine is created at startup and disposed at shutdown (lifespan is
      wrapped, so a host lifespan keeps working; it runs INSIDE ours).
    """
    if settings is not None:
        set_core_settings(settings)
    s = settings or get_core_settings()
    if getattr(app.state, "core_installed", False):  # idempotent: only refresh overridable state
        app.state.core_settings = s
        if event_bus is not None:
            app.state.event_bus = event_bus
        if cache is not None:
            app.state.cache = cache
        if actor_resolver is not None:
            app.state.actor_resolver = actor_resolver
        if session_factory is not None:
            app.state.session_factory = session_factory
        return s
    app.state.core_installed = True
    app.state.core_settings = s
    exception_handlers.register(app)
    if trace_middleware:
        app.add_middleware(TraceMiddleware, settings=s)

    app.state.event_bus = event_bus or EventBus()
    redis_cache: RedisCache | None = None
    if cache is None:
        if s.redis_url:
            redis_cache = RedisCache.from_url(s.redis_url)
            cache = redis_cache
        else:
            cache = MemoryCache()
    app.state.cache = cache
    if actor_resolver is not None:
        app.state.actor_resolver = actor_resolver
    if session_factory is not None:
        app.state.session_factory = session_factory

    own_db = session_factory is None and bool(s.database_url)
    inner = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(a: FastAPI) -> AsyncIterator[Any]:
        engine = None
        if own_db:
            engine = create_engine(s.database_url or "")
            a.state.session_factory = create_session_factory(engine)
            a.state.db_engine = engine
        try:
            async with inner(a) as state:
                yield state
        finally:
            await drain_background()
            if engine is not None:
                await engine.dispose()
            if redis_cache is not None:
                await redis_cache.aclose()

    app.router.lifespan_context = lifespan
    return s
