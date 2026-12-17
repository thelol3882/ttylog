"""Host wiring: `install(app)`."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import FastAPI

from core.error_codes import register_error_codes
from notification_service.enqueue import Enqueuer, InProcessEnqueuer
from notification_service.errors import NotificationErrorCode
from notification_service.registry import NotificationTypeSpec, TypeRegistry
from notification_service.routers import router
from notification_service.runtime import NotificationHooks, Runtime
from notification_service.settings import NotificationsSettings


def install(
    app: FastAPI,
    settings: NotificationsSettings | None = None,
    *,
    prefix: str = "/api/v1/notifications",
    hooks: NotificationHooks | None = None,
    types: Iterable[NotificationTypeSpec] = (),
    enqueuer: Enqueuer | None = None,
    runtime: Runtime | None = None,
    check_on_startup: Literal["raise", "log", "off"] = "raise",
) -> None:
    """Idempotent. Call once from the host AFTER `install_core(app)`. Includes the router under `prefix`.

    * `settings`: published at `app.state.notifications_settings` (default: `NOTIFICATIONS_*` env).
    * `hooks`: the callable seams (publisher, role resolver, presence reader, ...).
    * `types`: notification types to register (more via `facade.register_type`).
    * `enqueuer`: where deferred/retried/fan-out jobs go (default `InProcessEnqueuer`: asyncio tasks, not
      durable - plug a queue for production deferrals).
    * `runtime`: pin a prebuilt `Runtime` (tests, workers) instead of building one lazily on first use
      (the database session factory may only exist once the lifespan has started).

    * `check_on_startup`: run the configuration checks (`checks.py`, the `manage.py check` equivalents) when the
      lifespan starts: `raise` (default) aborts startup on an Error, `log` only logs, `off` skips.

    The runtime's enqueuer is closed (pending in-process work cancelled) on shutdown, BEFORE `install_core`
    disposes the engine.
    """
    if getattr(app.state, "notifications_installed", False):
        if settings is not None:
            app.state.notifications_settings = settings
        return
    app.state.notifications_installed = True
    if settings is not None:
        app.state.notifications_settings = settings
    register_error_codes("notification_service", NotificationErrorCode)

    registry = TypeRegistry(list(types))
    app.state.notification_config = {
        "hooks": hooks or NotificationHooks(),
        "enqueuer": enqueuer if enqueuer is not None else InProcessEnqueuer(),
        "types": registry,
    }
    if runtime is not None:
        app.state.notification_runtime = runtime

    inner = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(a: FastAPI) -> AsyncIterator[Any]:
        async with inner(a) as state:
            if check_on_startup != "off" and getattr(a.state, "session_factory", None) is not None:
                _run_checks(a, check_on_startup)
            try:
                yield state
            finally:
                rt = getattr(a.state, "notification_runtime", None)
                closer = getattr(getattr(rt, "enqueuer", None), "aclose", None)
                if closer is not None:
                    await closer()

    app.router.lifespan_context = lifespan
    app.include_router(router, prefix=prefix)


def _run_checks(app: FastAPI, mode: str) -> None:
    import logging

    from notification_service.checks import check_notification_channels, raise_on_errors
    from notification_service.deps import runtime_for_app

    rt = runtime_for_app(app)
    messages = check_notification_channels(rt.settings, rt.channels)
    log = logging.getLogger(__name__)
    for m in messages:
        (log.error if m.level == "error" else log.warning)("notification_service check: %s", m)
    if mode == "raise":
        raise_on_errors(messages)
