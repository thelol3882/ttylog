"""Process-level wiring held on ``app.state`` by ``install()`` and the helper that turns it into a
per-request / per-job ``ServiceContext``. No globals: tests set the attributes directly."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from core.cache import Cache, MemoryCache
from core.db import SessionFactory
from core.events import EventPublisher

from auth_service.context import ServiceContext
from auth_service.hooks import AuthHooks
from auth_service.settings import AuthSettings
from auth_service.social.registry import default_providers
from auth_service.uow import SqlAuthUoW


@dataclass
class AuthRuntime:
    hooks: AuthHooks = field(default_factory=AuthHooks)
    providers: dict[str, Any] = field(default_factory=default_providers)
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)


def make_context(
    *,
    session_factory: SessionFactory,
    settings: AuthSettings,
    events: EventPublisher,
    cache: Cache | None = None,
    runtime: AuthRuntime | None = None,
) -> ServiceContext:
    rt = runtime or AuthRuntime()
    return ServiceContext(
        uow_factory=lambda: SqlAuthUoW(session_factory),
        events=events,
        settings=settings,
        core_cache=cache if cache is not None else MemoryCache(),
        hooks=rt.hooks,
        clock=rt.clock,
        providers=rt.providers,
    )
