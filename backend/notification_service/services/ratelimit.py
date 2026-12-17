"""Per-user-per-category dispatch rate limiting.

Fixed windows bucketed with the same `floor(now / window)` scheme `registry._compose` uses for dedup/group
keys. One atomic `Cache.incr(key, ttl)` per consume (`notif:rl:<user>:<category>:<bucket>`); TTL is twice the
window so a bucket straddling a restart or a slow request still expires.

FALLS OPEN on any cache failure: a Redis outage degrades rate limiting, it never drops a notification.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime
from uuid import UUID

from core.cache import Cache, cache_failures
from notification_service.registry import RateLimit

logger = logging.getLogger(__name__)


async def consume(cache: Cache, *, user_id: UUID, limit: RateLimit, now: datetime) -> bool:
    """Consume one unit of `limit`'s budget. True = WITHIN budget (consumed, or the cache fell open);
    False = the budget for this window is already exhausted."""
    window_seconds = limit.window.total_seconds()
    bucket = math.floor(now.timestamp() / window_seconds)
    prefix = f"notif:rl:{user_id}:{limit.category}:{bucket}"
    ttl = max(1, int(window_seconds * 2))
    try:
        return await cache.incr(prefix, ttl) <= limit.limit
    except cache_failures():
        logger.warning(
            "notification.ratelimit_unavailable",
            extra={
                "event": "notification.ratelimit_unavailable",
                "user_id": str(user_id),
                "category": limit.category,
            },
        )
        return True
