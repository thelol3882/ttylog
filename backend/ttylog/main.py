"""FastAPI application factory for ttylog BBS."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import auth_service
import notification_service
import ws_gateway
from core.app import install_core
from core.config import CoreSettings
from core.error_codes import register_error_codes
from core.logs import setup_logging
from notification_service.public import facade_for_app
from ttylog.ansi.router import router as ansi_router
from ttylog.config import TtylogSettings
from ttylog.core.clock import SystemClock
from ttylog.core.error_codes import TtylogErrorCode
from ttylog.core.outbox import drain_outbox_batch
from ttylog.follows.routers import router as follows_router
from ttylog.health.router import router as health_router
from ttylog.posts.routers import router as posts_router
from ttylog.profiles.routers import router as profiles_router
from ttylog.realtime.handlers import OutboxHandlers
from ttylog.realtime.notification_types import BBS_NOTIFICATION_TYPES
from ttylog.realtime.presence import router as presence_router
from ttylog.realtime.topics import register_topics
from ws_gateway.push import push_to_group

logger = logging.getLogger(__name__)


def _build_inline_nudge(app: FastAPI):
    async def _nudge() -> None:
        handlers = OutboxHandlers(
            session_factory=app.state.session_factory,
            notifications=facade_for_app(app),
            push_to_group=push_to_group,
        )
        await drain_outbox_batch(
            app.state.session_factory,
            handlers.dispatch,
            clock=SystemClock(),
        )

    return _nudge


def _build_worker_nudge(app: FastAPI):
    async def _nudge() -> None:
        pool = getattr(app.state, "arq_pool", None)
        if pool is not None:
            await pool.enqueue_job("drain_outbox")

    return _nudge


def create_app(
    *,
    core_settings: CoreSettings | None = None,
    ttylog_settings: TtylogSettings | None = None,
    session_factory: Any = None,
    cache: Any = None,
    ws_backend: Any = None,
) -> FastAPI:
    resolved_core = core_settings or CoreSettings()
    resolved_ttylog = ttylog_settings or TtylogSettings()

    @asynccontextmanager
    async def _lifespan(a: FastAPI) -> AsyncIterator[None]:
        if resolved_ttylog.outbox_mode == "worker" and resolved_core.redis_url:
            try:
                a.state.arq_pool = await create_pool(
                    RedisSettings.from_dsn(resolved_core.redis_url)
                )
            except Exception:
                logger.exception("outbox.arq_pool_connect_failed")
                a.state.arq_pool = None
        try:
            yield
        finally:
            pool = getattr(a.state, "arq_pool", None)
            if pool is not None:
                await pool.close()

    app = FastAPI(
        title="ttylog BBS API",
        version="0.2.0",
        redirect_slashes=False,
        lifespan=_lifespan,
    )
    app.state.ttylog_settings = resolved_ttylog

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_ttylog.cors_origin_list(),
        allow_origin_regex=resolved_ttylog.cors_origin_regex or None,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    install_core(
        app,
        resolved_core,
        session_factory=session_factory,
        cache=cache,
        actor_resolver=auth_service.actor_resolver,
    )
    register_error_codes("ttylog", TtylogErrorCode)

    auth_service.install(app, prefix="/v1/auth")
    ws_gateway.install(app, prefix="", backend=ws_backend)
    notification_service.install(
        app,
        prefix="/api/v1/notifications",
        types=BBS_NOTIFICATION_TYPES,
        check_on_startup="log",
    )

    register_topics(app)
    app.state.outbox_nudge = (
        _build_inline_nudge(app)
        if resolved_ttylog.outbox_mode == "inline"
        else _build_worker_nudge(app)
    )

    app.include_router(health_router)
    app.include_router(profiles_router, prefix="/api/v1/profiles")
    app.include_router(posts_router, prefix="/api/v1/posts")
    app.include_router(follows_router, prefix="/api/v1/follows")
    app.include_router(presence_router, prefix="/api/v1/presence")
    app.include_router(ansi_router)

    return app


def build_production_app() -> FastAPI:
    setup_logging()
    return create_app()
