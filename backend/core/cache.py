"""Tiny async cache Protocol (used by idempotency + HIBP caching) with Redis and in-memory impls."""

from __future__ import annotations

import time
from typing import Any, Protocol


class Cache(Protocol):
    async def get(self, key: str) -> str | None: ...
    async def set(self, key: str, value: str, ttl: int) -> None: ...
    async def add(self, key: str, ttl: int) -> bool:
        """Atomic set-if-absent (SETNX). True if the caller created the key."""
        ...

    async def delete(self, key: str) -> None: ...

    async def incr(self, key: str, ttl: int) -> int:
        """Atomically add 1 and return the new value; the TTL is set only when the key is created."""
        ...

    async def pop(self, key: str) -> str | None:
        """Atomically read and delete (GETDEL): of concurrent callers, at most one gets the value."""
        ...


class MemoryCache:
    """Process-local cache; fine for tests and single-process deployments."""

    _SWEEP_EVERY = 1024  # writes between sweeps of expired keys (keys never read again would leak)

    def __init__(self) -> None:
        self._data: dict[str, tuple[str, float]] = {}
        self._writes = 0

    def _maybe_sweep(self) -> None:
        self._writes += 1
        if self._writes % self._SWEEP_EVERY:
            return
        now = time.monotonic()
        for key in [k for k, (_, exp) in self._data.items() if exp <= now]:
            del self._data[key]

    def _live(self, key: str) -> str | None:
        item = self._data.get(key)
        if item is None:
            return None
        if item[1] <= time.monotonic():
            del self._data[key]
            return None
        return item[0]

    async def get(self, key: str) -> str | None:
        return self._live(key)

    async def set(self, key: str, value: str, ttl: int) -> None:
        self._maybe_sweep()
        self._data[key] = (value, time.monotonic() + ttl)

    async def add(self, key: str, ttl: int) -> bool:
        if self._live(key) is not None:
            return False
        self._maybe_sweep()
        self._data[key] = ("1", time.monotonic() + ttl)
        return True

    async def delete(self, key: str) -> None:
        self._data.pop(key, None)

    # No await between read and write below, so these are atomic within one event loop.
    async def incr(self, key: str, ttl: int) -> int:
        current = self._live(key)
        if current is None:
            self._maybe_sweep()
            self._data[key] = ("1", time.monotonic() + ttl)
            return 1
        value = int(current) + 1
        self._data[key] = (str(value), self._data[key][1])
        return value

    async def pop(self, key: str) -> str | None:
        value = self._live(key)
        self._data.pop(key, None)
        return value


class RedisCache:
    """Wraps a `redis.asyncio.Redis` client (created with decode_responses=True)."""

    def __init__(self, client: Any) -> None:
        self.client = client

    @classmethod
    def from_url(cls, url: str) -> RedisCache:
        import redis.asyncio as redis

        return cls(redis.from_url(url, decode_responses=True))

    async def get(self, key: str) -> str | None:
        value = await self.client.get(key)
        return value.decode() if isinstance(value, bytes) else value

    async def set(self, key: str, value: str, ttl: int) -> None:
        await self.client.set(key, value, ex=ttl)

    async def add(self, key: str, ttl: int) -> bool:
        return bool(await self.client.set(key, "1", ex=ttl, nx=True))

    async def delete(self, key: str) -> None:
        await self.client.delete(key)

    # Lua keeps both atomic on any Redis version (no reliance on EXPIRE NX / GETDEL from 6.2+/7+).
    _INCR = "local v = redis.call('INCR', KEYS[1]) if v == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end return v"
    _POP = "local v = redis.call('GET', KEYS[1]) if v then redis.call('DEL', KEYS[1]) end return v"

    async def incr(self, key: str, ttl: int) -> int:
        return int(await self.client.eval(self._INCR, 1, key, int(ttl)))

    async def pop(self, key: str) -> str | None:
        value = await self.client.eval(self._POP, 1, key)
        return value.decode() if isinstance(value, bytes) else value

    async def aclose(self) -> None:
        await self.client.aclose()


def cache_failures() -> tuple[type[BaseException], ...]:
    """Exception types a Redis-backed cache can raise (redis is optional)."""
    base: tuple[type[BaseException], ...] = (ConnectionError, OSError, TimeoutError)
    try:
        import redis.exceptions as rexc

        return (rexc.RedisError, *base)
    except ImportError:  # pragma: no cover
        return base
