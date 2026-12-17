"""Fall-open idempotency guard for at-least-once delivery side effects.

A redelivered job/webhook carrying the same key is skipped; if the cache is down the side
effect RUNS (the dedup guarantee degrades, the side effect is never dropped).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import Awaitable, Callable

from core.cache import Cache, cache_failures

logger = logging.getLogger(__name__)


def dedup_key(namespace: str, *parts: str) -> str:
    """Stable key; parts are hashed so secrets (OTP codes) never appear in key names."""
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()
    return f"idempotency:{namespace}:{digest}"


async def acquire(cache: Cache, key: str, *, timeout: int = 3600) -> bool:
    """True = caller owns the side effect. Falls open (True) on cache errors."""
    try:
        return bool(await cache.add(key, timeout))
    except cache_failures():
        logger.warning("idempotency.cache_unavailable_falling_open", extra={"event": "idempotency.unavailable", "key": key})
        return True


async def release(cache: Cache, key: str) -> None:
    """Drop the marker so a legitimate retry is not blocked. Swallows cache errors."""
    try:
        await cache.delete(key)
    except cache_failures():
        pass


async def run_once[T](
    cache: Cache, key: str, fn: Callable[[], Awaitable[T]], *, timeout: int = 3600
) -> T | None:
    """Run `fn()` at most once per `key` within `timeout` s. Marker is released if `fn` raises.
    Returns fn's result, or None if skipped as a duplicate."""
    if not await acquire(cache, key, timeout=timeout):
        logger.info("idempotency.duplicate_skipped", extra={"event": "idempotency.duplicate", "key": key})
        return None
    try:
        return await fn()
    except BaseException:  # incl. CancelledError: a cancelled attempt must not block the retry
        await asyncio.shield(release(cache, key))
        raise
