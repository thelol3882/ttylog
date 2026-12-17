"""Domain-independent dependencies reading `app.state` (set by install_core)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends
from starlette.requests import HTTPConnection

from core.cache import Cache
from core.config import CoreSettings, get_core_settings
from core.events import EventBus, EventCollector
from core.i18n import resolve_lang

CoreSettingsDep = Annotated[CoreSettings, Depends(get_core_settings)]


def get_event_bus(conn: HTTPConnection) -> EventBus:
    bus = getattr(conn.app.state, "event_bus", None)
    if bus is None:
        raise RuntimeError("app.state.event_bus is not set; call install_core(app)")
    return bus


EventBusDep = Annotated[EventBus, Depends(get_event_bus)]


async def get_event_collector(bus: EventBusDep) -> AsyncIterator[EventCollector]:
    """Per-request collector. Drained after the endpoint RETURNED successfully and before the
    response is sent (scope="function"); if the endpoint raises, queued events are dropped."""
    collector = bus.collector()
    yield collector  # an endpoint exception is re-raised here, skipping the drain
    await collector.drain()


EventCollectorDep = Annotated[EventCollector, Depends(get_event_collector, scope="function")]


def get_cache(conn: HTTPConnection) -> Cache:
    cache = getattr(conn.app.state, "cache", None)
    if cache is None:
        raise RuntimeError("app.state.cache is not set; call install_core(app)")
    return cache


CacheDep = Annotated[Cache, Depends(get_cache)]


def get_lang(conn: HTTPConnection) -> str:
    return resolve_lang(conn)


LangDep = Annotated[str, Depends(get_lang)]
