"""FastAPI application factory for ttylog BBS."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import auth_service
import notification_service
import ws_gateway
from core.app import install_core
from core.config import CoreSettings
from core.error_codes import register_error_codes
from core.logs import setup_logging
from ttylog.ansi.router import router as ansi_router
from ttylog.config import TtylogSettings
from ttylog.core.error_codes import TtylogErrorCode
from ttylog.follows.routers import router as follows_router
from ttylog.health.router import router as health_router
from ttylog.posts.routers import router as posts_router
from ttylog.profiles.routers import router as profiles_router
from ttylog.realtime.handlers import register_handlers
from ttylog.realtime.notification_types import BBS_NOTIFICATION_TYPES
from ttylog.realtime.topics import register_topics


def create_app(
    *,
    core_settings: CoreSettings | None = None,
    ttylog_settings: TtylogSettings | None = None,
    session_factory: Any = None,
    cache: Any = None,
    ws_backend: Any = None,
) -> FastAPI:
    app = FastAPI(
        title="ttylog BBS API",
        version="0.1.0",
        redirect_slashes=False,
    )

    resolved_ttylog = ttylog_settings or TtylogSettings()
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
        core_settings,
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
    register_handlers(app)

    app.include_router(health_router)
    app.include_router(profiles_router, prefix="/api/v1/profiles")
    app.include_router(posts_router, prefix="/api/v1/posts")
    app.include_router(follows_router, prefix="/api/v1/follows")
    app.include_router(ansi_router)

    return app


def build_production_app() -> FastAPI:
    setup_logging()
    return create_app()
