"""``ServiceContext``: everything a service needs, passed explicitly (no globals)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from core.cache import Cache
from core.events import EventPublisher

from auth_service.cache_keys import AuthCache
from auth_service.hooks import AuthHooks
from auth_service.settings import AuthSettings
from auth_service.uow import AuthUoW


def _utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass
class ServiceContext:
    uow_factory: Callable[[], AuthUoW]
    events: EventPublisher
    settings: AuthSettings
    core_cache: Cache  # raw core cache (HIBP caching, throttling)
    hooks: AuthHooks = field(default_factory=AuthHooks)
    clock: Callable[[], datetime] = _utcnow
    #: social providers by id (see auth_service.social.registry.default_providers)
    providers: dict[str, Any] = field(default_factory=dict)
    cache: AuthCache = field(init=False)

    def __post_init__(self) -> None:
        self.cache = AuthCache(self.core_cache)

    def now(self) -> datetime:
        return self.clock()
