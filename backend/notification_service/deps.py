"""Depends wiring: the runtime, service builders, throttles."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from typing import Annotated

from fastapi import Depends, FastAPI
from starlette.requests import HTTPConnection

from core.deps import EventCollectorDep
from core.permissions import CurrentActor
from core.throttle import Throttle
from notification_service.runtime import Runtime
from notification_service.services.notification import NotificationService
from notification_service.services.preference_service import NotificationPreferenceService
from notification_service.services.web_push_subscription import WebPushSubscriptionService
from notification_service.settings import NotificationsSettings, get_notifications_settings


def runtime_for_app(app: FastAPI) -> Runtime:
    """The app's runtime, built lazily on first use (the database may only exist once the lifespan started).
    Usable outside a request (jobs, CLI, host event handlers). `install(app, runtime=...)` pins one."""
    existing = getattr(app.state, "notification_runtime", None)
    if existing is not None:
        return existing  # type: ignore[no-any-return]
    from notification_service.runtime import build_runtime

    cfg = getattr(app.state, "notification_config", None)
    if cfg is None:
        raise RuntimeError("notification_service is not installed; call notification_service.install(app)")
    factory = getattr(app.state, "session_factory", None)
    if factory is None:
        raise RuntimeError("app.state.session_factory is not set; pass database_url/session_factory to install_core")
    settings = getattr(app.state, "notifications_settings", None) or get_notifications_settings(SimpleNamespace(app=app))  # type: ignore[arg-type]
    runtime = build_runtime(
        factory,
        settings,
        cache=getattr(app.state, "cache", None),
        hooks=cfg["hooks"],
        enqueuer=cfg["enqueuer"],
        types=cfg["types"],
        events=None,
    )
    runtime.messaging = lambda: _messaging_facade(app)
    app.state.notification_runtime = runtime
    return runtime


def _messaging_facade(app: FastAPI):  # type: ignore[no-untyped-def]
    """The app-pinned `messaging` facade (host override), else None -> a facade built from the environment."""
    try:
        from messaging.public import facade_for_app  # type: ignore[import-not-found]
    except ImportError:
        return None
    return facade_for_app(app)


def get_runtime(conn: HTTPConnection) -> Runtime:
    return runtime_for_app(conn.app)  # type: ignore[arg-type]


def get_request_runtime(rt: Annotated[Runtime, Depends(get_runtime)], events: EventCollectorDep) -> Runtime:
    """Per-request copy of the runtime whose `events` is the request's collector (drained after the endpoint
    succeeded, dropped if it raised). Everything else is shared."""
    return replace(rt, events=events)


RuntimeDep = Annotated[Runtime, Depends(get_request_runtime)]


def get_notification_service(rt: RuntimeDep) -> NotificationService:
    return NotificationService(rt)


def get_preference_service(rt: RuntimeDep) -> NotificationPreferenceService:
    return NotificationPreferenceService(rt)


def get_web_push_service(rt: RuntimeDep) -> WebPushSubscriptionService:
    return WebPushSubscriptionService(rt)


NotificationServiceDep = Annotated[NotificationService, Depends(get_notification_service)]
PreferenceServiceDep = Annotated[NotificationPreferenceService, Depends(get_preference_service)]
WebPushServiceDep = Annotated[WebPushSubscriptionService, Depends(get_web_push_service)]

SettingsDep = Annotated[NotificationsSettings, Depends(get_notifications_settings)]


# -- throttles (DRF UserRateThrottle scopes `notification_action` / `notification_subscribe`) -------


async def _check(conn: HTTPConnection, actor: CurrentActor, rate: str, scope: str) -> None:
    cache = getattr(conn.app.state, "cache", None)
    if cache is None:
        return
    await Throttle(cache, rate, scope=scope).check(f"user:{actor.id}")


async def action_throttle(conn: HTTPConnection, actor: CurrentActor, settings: SettingsDep) -> None:
    """Per-user cap on mark-read / mark-all-read / preferences GET+PATCH (scope `notification_action`).
    Declared AFTER `CurrentActor` on each route so an anonymous request answers 401 before it is counted."""
    await _check(conn, actor, settings.action_rate, "notification_action")


async def subscribe_throttle(conn: HTTPConnection, actor: CurrentActor, settings: SettingsDep) -> None:
    """Per-user cap on web-push subscription register/resync (scope `notification_subscribe`): bounds a
    buggy resync loop (registration fires on every page load), not legitimate traffic."""
    await _check(conn, actor, settings.subscribe_rate, "notification_subscribe")


ActionThrottle = Annotated[None, Depends(action_throttle)]
SubscribeThrottle = Annotated[None, Depends(subscribe_throttle)]
