"""`Runtime` - the explicit dependency bundle every service and job receives (no globals, no FastAPI).

    runtime = build_runtime(session_factory, settings, cache=cache, hooks=NotificationHooks(...))
    await NotificationService(runtime).dispatch(recipient_id=..., type=..., title=...)
    await run_job(runtime, "deliver_batch", {...})

`install(app)` builds one and stores it at `app.state.notification_runtime`; jobs/CLI outside a request
use `runtime_for_app(app)` or build their own.

`NotificationHooks` collects the callable-shaped Django settings seams (`NOTIFICATIONS_PUBLISHER`,
`NOTIFICATIONS_ROLE_RESOLVER`, ...). Every hook may be sync or async unless noted.
"""

from __future__ import annotations

import inspect
import logging
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, TypeVar

from core.cache import Cache, MemoryCache
from core.db import SessionFactory
from core.events import EventPublisher
from notification_service.channels.email.channel import EmailChannel
from notification_service.channels.registry import ChannelRegistry
from notification_service.channels.web_push.channel import WebPushChannel
from notification_service.enqueue import Enqueuer, InProcessEnqueuer
from notification_service.registry import TypeRegistry
from notification_service.services.contact import RecipientContactService
from notification_service.services.ledger import Ledger
from notification_service.settings import NotificationsSettings
from notification_service.uow import NotificationsUoW, SqlNotificationsUoW

logger = logging.getLogger(__name__)

T = TypeVar("T")


async def maybe_await(value: Awaitable[T] | T) -> T:
    return await value if inspect.isawaitable(value) else value  # type: ignore[no-any-return]


@dataclass
class NotificationHooks:
    """Host seams (Django `NOTIFICATIONS_*` callables). All optional; the defaults are the Django defaults."""

    #: `(user_id, event_type, payload) -> bool`. Default: lazy `ws_gateway.push.push_to_group` adapter.
    publisher: Callable[[Any, str, dict[str, Any]], Awaitable[bool] | bool] | None = None
    #: `(user_id) -> (group_name, topic)`, sync. Default `("notifications_<id>", "notifications.<id>")`.
    topic_builder: Callable[[Any], tuple[str, str]] | None = None
    #: `(role) -> Iterable[user_id] | None`. `dispatch_role` raises `NotificationsConfigError` when unset.
    role_resolver: Callable[[str], Awaitable[Iterable[Any] | None] | Iterable[Any] | None] | None = None
    #: `() -> Iterable[str] | None`. None = any type string is accepted (permissive).
    known_types: Callable[[], Awaitable[Iterable[str] | None] | Iterable[str] | None] | None = None
    #: `(actor) -> Sequence[str]`. None = every registered spec's type, in registration order.
    visible_types_for: Callable[[Any], Awaitable[Sequence[str]] | Sequence[str]] | None = None
    #: `(type, lang) -> str`, sync. None = the type string itself.
    type_label: Callable[[str, str], str] | None = None
    #: `(user_ids: set) -> set`. None = nobody is ever present (the presence gate is inert).
    presence_reader: Callable[[set[Any]], Awaitable[set[Any]] | set[Any]] | None = None
    #: `(rows) -> list[dict]`. None = a minimal id/type/title/body/created_at/is_read/group_count dict.
    in_app_serializer: Callable[[Sequence[Any]], Awaitable[list[dict[str, Any]]] | list[dict[str, Any]]] | None = None
    #: `(notification, scope) -> str`, SYNC (called from the pure `build()`). None = "/".
    web_push_target_url: Callable[[Any, str], str] | None = None
    #: `(requested, actor) -> str`. None = always `settings.web_push_scopes[0]`.
    web_push_scope_clamp: Callable[[str, Any], Awaitable[str] | str] | None = None
    #: `(actor, permission) -> None`, raising on denial. Default: `core.permissions.require_admin`.
    permission_check: Callable[[Any, str], Awaitable[None] | None] | None = None
    #: `(template, context, lang) -> html`. None = text-only email.
    email_renderer: Callable[[str, Mapping[str, Any], str], Awaitable[str] | str] | None = None
    #: `async (*, recipient, subject, body, html_body=None) -> None`, raising on hard failure.
    #: Default: the FastAPI `messaging` package's facade.
    email_transport: Callable[..., Awaitable[None]] | None = None
    #: `(user_ids) -> {user_id: email}`. Default: `RecipientContactService` over `NOTIFICATIONS_USER_TABLE`.
    email_address_resolver: Callable[[Sequence[Any]], Awaitable[Mapping[Any, str]] | Mapping[Any, str]] | None = None


def _make_messaging_transport(get_facade: Callable[[], Any]) -> Callable[..., Awaitable[None]]:
    """The default email transport: `messaging.public.MessagingFacade.send("email", ...)`, imported lazily.
    `messaging` absent -> logs one WARNING and RAISES (deliberately, rather than silently no-opping: a silent
    no-op would look like a delivered email; raising classifies the envelope FAILED). `get_facade()` returns
    the app-pinned facade (`Runtime.messaging`), else a facade is built from the environment."""

    async def transport(**kwargs: Any) -> None:
        try:
            from messaging.public import MessagingFacade  # type: ignore[import-not-found]
        except ImportError:
            logger.warning(
                "notification.email_transport_unconfigured", extra={"recipient_present": bool(kwargs.get("recipient"))}
            )
            raise RuntimeError(
                "NotificationHooks.email_transport is unset and the default adapter's `messaging` package is "
                "not installed - configure email_transport or vendor `messaging/`"
            ) from None
        facade = get_facade() or MessagingFacade()
        await facade.send(
            "email",
            recipient=kwargs["recipient"],
            subject=kwargs["subject"],
            body=kwargs["body"],
            html_body=kwargs.get("html_body"),
        )

    return transport


@dataclass(eq=False)
class Runtime:
    settings: NotificationsSettings
    session_factory: SessionFactory
    cache: Cache
    types: TypeRegistry
    channels: ChannelRegistry
    hooks: NotificationHooks
    enqueuer: Enqueuer
    uow_factory: Callable[[], NotificationsUoW]
    ledger: Ledger
    events: EventPublisher | None = None
    #: Optional lazily-resolved messaging facade getter (set by install for app-pinned facades).
    messaging: Callable[[], Any] | None = None
    extras: dict[str, Any] = field(default_factory=dict)

    async def enqueue(
        self, job: str, kwargs: dict[str, Any], *, eta: datetime | None = None, countdown: float | None = None
    ) -> None:
        """Hand a job to the enqueuer, always with the configured queue name (never a hardcoded one)."""
        await self.enqueuer.enqueue(job, kwargs, eta=eta, countdown=countdown, queue=self.settings.queue or None)

    def enabled_channels(self) -> Mapping[str, Any]:
        return self.channels.enabled_channels(self.settings)


def build_runtime(
    session_factory: SessionFactory,
    settings: NotificationsSettings | None = None,
    *,
    cache: Cache | None = None,
    hooks: NotificationHooks | None = None,
    enqueuer: Enqueuer | None = None,
    types: TypeRegistry | None = None,
    events: EventPublisher | None = None,
    uow_factory: Callable[[], NotificationsUoW] | None = None,
    register_default_channels: bool = True,
) -> Runtime:
    """Assemble a runtime. Registers the two shipped channels (`email`, `web_push`) UNCONDITIONALLY: the
    allowlist (`settings.channels`) decides what is enabled."""
    settings = settings or NotificationsSettings()
    hooks = hooks or NotificationHooks()
    types = types if types is not None else TypeRegistry()
    factory = uow_factory or (lambda: SqlNotificationsUoW(session_factory))
    holder: dict[str, Runtime] = {}

    def get_settings() -> NotificationsSettings:
        return holder["rt"].settings

    channels = ChannelRegistry()
    if register_default_channels:
        contact = RecipientContactService(session_factory, get_settings)
        channels.register(
            EmailChannel(
                types=types,
                hooks=hooks,
                default_transport=_make_messaging_transport(
                    lambda: holder["rt"].messaging() if holder["rt"].messaging is not None else None
                ),
                address_resolver=contact.emails_for,
            )
        )
        channels.register(WebPushChannel(factory, get_settings, hooks))
    default_enqueuer = enqueuer if enqueuer is not None else InProcessEnqueuer()
    rt = Runtime(
        settings=settings,
        session_factory=session_factory,
        cache=cache if cache is not None else MemoryCache(),
        types=types,
        channels=channels,
        hooks=hooks,
        enqueuer=default_enqueuer,
        uow_factory=factory,
        ledger=Ledger(factory),
        events=events,
    )
    holder["rt"] = rt
    if isinstance(default_enqueuer, InProcessEnqueuer):
        from notification_service.jobs import run_job

        async def _runner(name: str, kwargs: dict[str, Any]) -> object:
            return await run_job(rt, name, kwargs)

        default_enqueuer.bind(_runner)
    return rt
