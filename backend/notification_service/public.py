"""Cross-package entry point: `NotificationsFacade` + `get_notifications_facade` dependency.

Other packages (and host code) dispatch notifications ONLY through this - never through repositories,
models or services:

    from notification_service.public import NotificationsFacade, get_notifications_facade

    @router.post("/invoices/{id}/remind/")
    async def remind(facade: Annotated[NotificationsFacade, Depends(get_notifications_facade)]): ...
        await facade.dispatch(recipient_id=..., type="billing.invoice_overdue", title="Invoice overdue")

Outside a request (jobs, event subscribers) use `facade_for_app(app)`. Tests: `app.state.notifications_facade = Fake()`.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, FastAPI
from starlette.requests import HTTPConnection

from core.events import EventPublisher
from core.permissions import Actor
from notification_service.channels.base import ChannelOutcome
from notification_service.deps import runtime_for_app
from notification_service.models import Notification
from notification_service.registry import NotificationTypeSpec
from notification_service.runtime import Runtime
from notification_service.services.delivery import DeliveryService
from notification_service.services.notification import NotificationService

__all__ = ["NotificationsFacade", "NotificationsFacadeDep", "facade_for_app", "get_notifications_facade"]


class NotificationsFacade:
    """Dispatch notifications. `events` (optional) receives `NotificationsDispatched` after commit."""

    def __init__(self, runtime: Runtime, events: EventPublisher | None = None) -> None:
        self.runtime = runtime
        self._service = NotificationService(_with_events(runtime, events))
        self._delivery = DeliveryService(runtime)

    def register_type(self, spec: NotificationTypeSpec) -> None:
        """Register a notification type (see `registry.NotificationTypeSpec`)."""
        self.runtime.types.register(spec)

    async def dispatch(self, **kwargs: Any) -> Notification:
        """One recipient: `recipient_id, type, title, body="", data=None, target_type=None, target_id=None,
        dedup_key=None, channel_data=None, send_realtime=True, respect_preferences=True`."""
        return await self._service.dispatch(**kwargs)

    async def dispatch_many(self, **kwargs: Any) -> list[Notification]:
        return await self._service.dispatch_many(**kwargs)

    async def dispatch_role(self, **kwargs: Any) -> list[Notification]:
        return await self._service.dispatch_role(**kwargs)

    async def broadcast(self, *, actor: Actor, **kwargs: Any) -> list[Notification]:
        """Permissioned operator broadcast (always `respect_preferences=False`)."""
        return await self._service.broadcast(actor=actor, **kwargs)

    async def deliver_transactional(
        self, channel: str, *, recipient: str, content: Any, lang: str | None = None, user_id: UUID | None = None
    ) -> ChannelOutcome:
        """A user-less send on a channel that `supports_transactional` (an OTP e-mail, an invite)."""
        return await self._delivery.deliver_transactional(channel, recipient=recipient, content=content, lang=lang, user_id=user_id)


def _with_events(runtime: Runtime, events: EventPublisher | None) -> Runtime:
    if events is None:
        return runtime
    from dataclasses import replace

    return replace(runtime, events=events)


def facade_for_app(app: FastAPI, events: EventPublisher | None = None) -> NotificationsFacade:
    """The facade for `app`, usable outside a request: the one pinned in `app.state.notifications_facade`
    (tests/host), else one over the app's runtime."""
    pinned = getattr(app.state, "notifications_facade", None)
    if pinned is not None:
        return pinned  # type: ignore[no-any-return]
    return NotificationsFacade(runtime_for_app(app), events)


def get_notifications_facade(conn: HTTPConnection) -> NotificationsFacade:
    return facade_for_app(conn.app)  # type: ignore[arg-type]


NotificationsFacadeDep = Annotated[NotificationsFacade, Depends(get_notifications_facade)]
