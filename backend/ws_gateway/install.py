"""``install(app)``: runtime, handler registry, broadcast backend, publisher aliases, route, lifespan."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI

from core.config import get_core_settings

from ws_gateway.broadcast import BroadcastBackend, InMemoryBroadcast, RedisBroadcast
from ws_gateway.gateway import GatewayRuntime
from ws_gateway.push import GatewayPublisher, set_default_publisher
from ws_gateway.routers import router
from ws_gateway.settings import WsGatewaySettings, import_string
from ws_gateway.topics import HandlerRegistry

logger = logging.getLogger(__name__)

DEFAULT_PREFIX = ""  # the endpoint is /ws/ at the root, as in Django (ws-gateway/web builds <origin>/ws/)


def _callable(value: Any) -> Any:
    return import_string(value) if isinstance(value, str) else value


def build_backend(settings: WsGatewaySettings) -> BroadcastBackend:
    if settings.broadcast == "redis":
        url = settings.redis_url or get_core_settings().redis_url
        if not url:
            raise RuntimeError("WS_GATEWAY_BROADCAST=redis needs WS_GATEWAY_REDIS_URL (or CORE_REDIS_URL)")
        if settings.redis_prefix == "ws_gateway:":
            logger.warning(
                "ws_gateway.default_redis_prefix: deployments sharing one Redis would cross-talk; "
                "set WS_GATEWAY_REDIS_PREFIX per deployment/environment"
            )
        return RedisBroadcast(url=url, prefix=settings.redis_prefix)
    return InMemoryBroadcast()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    rt: GatewayRuntime = app.state.ws_gateway
    await rt.backend.start()
    try:
        yield
    finally:
        await rt.close_all()
        stop = getattr(rt.backend, "aclose", None) or rt.backend.stop
        await stop()


def install(
    app: FastAPI,
    settings: WsGatewaySettings | None = None,
    *,
    prefix: str = DEFAULT_PREFIX,
    backend: BroadcastBackend | None = None,
    ticket_validator: Any = None,
    actor_resolver: Any = None,
    tenant_resolver: Any = None,
    lang_resolver: Any = None,
    manage_lifespan: bool = True,
) -> GatewayRuntime:
    """Call after ``install_core(app)`` and BEFORE packages that register handlers (ai, chat, ...). Idempotent."""
    existing = getattr(app.state, "ws_gateway", None)
    if existing is not None:
        return existing
    if settings is not None:
        app.state.ws_gateway_settings = settings
    s = getattr(app.state, "ws_gateway_settings", None) or WsGatewaySettings()
    registry = getattr(app.state, "ws_gateway_registry", None)
    if registry is None:
        registry = app.state.ws_gateway_registry = HandlerRegistry()
    backend = backend or build_backend(s)
    publisher = GatewayPublisher(backend)
    rt = GatewayRuntime(
        settings=s,
        backend=backend,
        handlers=registry,
        publisher=publisher,
        ticket_validator=_callable(ticket_validator or s.ticket_validator),
        actor_resolver=actor_resolver,
        tenant_resolver=_callable(tenant_resolver or s.tenant_resolver),
        lang_resolver=_callable(lang_resolver or s.lang_resolver),
    )
    app.state.ws_gateway = rt
    app.state.ws_gateway_publisher = publisher
    # Plug the publisher into the sibling packages' seams unless the host set its own.
    for attr in ("ai_quota_publisher", "chat_publisher"):
        if getattr(app.state, attr, None) is None:
            setattr(app.state, attr, publisher)
    set_default_publisher(publisher)
    app.include_router(router, prefix=prefix)

    if manage_lifespan:
        inner = app.router.lifespan_context

        @asynccontextmanager
        async def wrapped(a: FastAPI) -> AsyncIterator[Any]:
            async with lifespan(a):
                async with inner(a) as state:
                    yield state

        app.router.lifespan_context = wrapped
    return rt
