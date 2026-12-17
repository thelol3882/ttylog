"""arq worker entry point: drains ttylog_outbox -> notification_service -> Redis ws_gateway."""

from __future__ import annotations

import logging
import os
from typing import Any, ClassVar

from arq import cron
from arq.connections import RedisSettings

from core.cache import MemoryCache, RedisCache
from core.config import CoreSettings
from core.db import create_engine, create_session_factory
from core.logs import setup_logging
from notification_service.enqueue import InProcessEnqueuer
from notification_service.public import NotificationsFacade
from notification_service.registry import TypeRegistry
from notification_service.runtime import NotificationHooks, build_runtime
from notification_service.settings import NotificationsSettings
from ttylog.core.clock import SystemClock
from ttylog.core.outbox import drain_outbox_batch
from ttylog.realtime.handlers import OutboxHandlers
from ttylog.realtime.notification_types import BBS_NOTIFICATION_TYPES
from ws_gateway.broadcast import RedisBroadcast
from ws_gateway.push import GatewayPublisher, set_default_publisher
from ws_gateway.settings import WsGatewaySettings

logger = logging.getLogger(__name__)


def _redis_url() -> str:
    return (
        os.environ.get("WS_GATEWAY_REDIS_URL")
        or os.environ.get("CORE_REDIS_URL")
        or "redis://redis:6379/0"
    )


async def startup(ctx: dict[str, Any]) -> None:
    setup_logging()
    core_settings = CoreSettings()
    db_url = core_settings.resolved_database_url()
    if not db_url:
        raise RuntimeError("DATABASE_URL or CORE_DATABASE_URL is required for worker")

    engine = create_engine(db_url)
    session_factory = create_session_factory(engine)
    redis_url = _redis_url()
    cache = RedisCache.from_url(redis_url) if redis_url else MemoryCache()

    ws_settings = WsGatewaySettings()
    ws_backend = RedisBroadcast(redis_url, prefix=ws_settings.redis_prefix)
    await ws_backend.start()
    publisher = GatewayPublisher(ws_backend)
    set_default_publisher(publisher)

    notif_runtime = build_runtime(
        settings=NotificationsSettings(),
        session_factory=session_factory,
        cache=cache,
        hooks=NotificationHooks(),
        enqueuer=InProcessEnqueuer(),
        types=TypeRegistry(list(BBS_NOTIFICATION_TYPES)),
    )
    notifications = NotificationsFacade(notif_runtime)
    handlers = OutboxHandlers(
        session_factory=session_factory,
        notifications=notifications,
        push_to_group=publisher.push_to_group,
    )

    ctx["engine"] = engine
    ctx["session_factory"] = session_factory
    ctx["cache"] = cache
    ctx["ws_backend"] = ws_backend
    ctx["notif_runtime"] = notif_runtime
    ctx["handlers"] = handlers
    logger.info("ttylog.worker.started")


async def shutdown(ctx: dict[str, Any]) -> None:
    enqueuer = getattr(ctx.get("notif_runtime"), "enqueuer", None)
    if enqueuer is not None:
        await enqueuer.aclose()
    ws_backend = ctx.get("ws_backend")
    if ws_backend is not None:
        await ws_backend.stop()
    cache = ctx.get("cache")
    if cache is not None and hasattr(cache, "aclose"):
        await cache.aclose()
    engine = ctx.get("engine")
    if engine is not None:
        await engine.dispose()
    logger.info("ttylog.worker.stopped")


async def drain_outbox(ctx: dict[str, Any]) -> int:
    session_factory = ctx["session_factory"]
    handlers: OutboxHandlers = ctx["handlers"]
    total = 0
    while True:
        count = await drain_outbox_batch(
            session_factory,
            handlers.dispatch,
            clock=SystemClock(),
            batch_size=50,
        )
        total += count
        if count < 50:
            break
    return total


class WorkerSettings:
    functions: ClassVar[list[Any]] = [drain_outbox]
    cron_jobs: ClassVar[list[Any]] = [
        cron(drain_outbox, second={0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55}),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(_redis_url())
    keep_result = 0
