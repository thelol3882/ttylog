"""Rate limiting over the `Cache` protocol (mirrors DRF `SimpleRateThrottle` semantics).

Sliding log per key: the timestamps of requests in the last `window` seconds are kept in the cache;
when `limit` is reached the request is refused with `TooManyRequestsError` (429, code "throttled",
`Retry-After` header; message like DRF: "Request was throttled. Expected available in N seconds.").
Fail-open: a cache outage never blocks requests. Not atomic across processes (same as DRF).

    limiter = Throttle(cache, "5/min", scope="login")
    await limiter.check(ip)                       # in a service, or
    @router.post("/login/", dependencies=[Depends(rate_limit("5/min", scope="login"))])
"""

from __future__ import annotations

import json
import logging
import math
import time
from collections.abc import Awaitable, Callable
from typing import Annotated, Literal

from fastapi import Depends
from starlette.requests import HTTPConnection

from core.cache import Cache, cache_failures
from core.errors import TooManyRequestsError
from core.net import resolve_client_ip
from core.permissions import Actor, resolve_actor

logger = logging.getLogger(__name__)

_PERIODS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def parse_rate(rate: str) -> tuple[int, int]:
    """"5/min" -> (5, 60); the unit is its first letter (s, m, h, d) like DRF."""
    num, _, period = rate.partition("/")
    try:
        return int(num), _PERIODS[period.strip()[0].lower()]
    except (ValueError, KeyError, IndexError):
        raise ValueError(f"Invalid rate {rate!r}; use e.g. '5/min', '100/hour'") from None


class Throttle:
    def __init__(self, cache: Cache, rate: str, *, scope: str, clock: Callable[[], float] = time.time) -> None:
        self.cache, self.scope, self.clock = cache, scope, clock
        self.limit, self.window = parse_rate(rate)

    def _key(self, ident: str) -> str:
        return f"throttle:{self.scope}:{ident}"

    async def check(self, ident: str) -> None:
        """Record this request or raise TooManyRequestsError."""
        key, now = self._key(ident), self.clock()
        try:
            raw = await self.cache.get(key)
            loaded = json.loads(raw) if raw else []
        except (*cache_failures(), ValueError):
            logger.warning("throttle.cache_unavailable_falling_open", extra={"scope": self.scope})
            return
        # a corrupt/foreign cached value is treated as "no history" (fail-open), never an error
        history: list[float] = sorted(
            (t for t in loaded if isinstance(t, (int, float)) and t > now - self.window), reverse=True
        ) if isinstance(loaded, list) else []
        if len(history) >= self.limit:
            remaining = self.window - (now - history[-1])
            available = self.limit - len(history) + 1
            if remaining <= 0:
                wait = 1
            elif available <= 0:  # more entries than the limit (rate lowered / shared scope)
                wait = max(1, math.ceil(remaining))
            else:
                wait = max(1, math.ceil(remaining / available))
            raise TooManyRequestsError(
                f"Request was throttled. Expected available in {wait} second{'s' if wait != 1 else ''}.",
                retry_after=wait,
            )
        history.insert(0, now)
        try:
            await self.cache.set(key, json.dumps(history), self.window)
        except cache_failures():
            logger.warning("throttle.cache_unavailable_falling_open", extra={"scope": self.scope})


def rate_limit(
    rate: str, *, scope: str, by: Literal["user_or_ip", "ip", "anon"] = "user_or_ip"
) -> Callable[..., Awaitable[None]]:
    """Dependency factory (uses `app.state.cache`):
      * `user_or_ip` - DRF UserRateThrottle: actor id when authenticated, else client IP;
      * `anon`       - DRF AnonRateThrottle: only anonymous requests are limited (by IP); authenticated
                       actors are not throttled by this scope;
      * `ip`         - everyone, keyed by client IP (even authenticated)."""
    async def _check(conn: HTTPConnection, actor: Actor | None) -> None:
        cache = getattr(conn.app.state, "cache", None)
        if cache is None:
            return
        ident = f"user:{actor.id}" if actor is not None else (resolve_client_ip(conn) or "unknown")
        await Throttle(cache, rate, scope=scope).check(ident)

    async def by_user_or_ip(conn: HTTPConnection, actor: Annotated[Actor | None, Depends(resolve_actor)]) -> None:
        await _check(conn, actor)  # `resolve_actor` is a dependency, so test overrides apply

    async def by_ip(conn: HTTPConnection) -> None:
        await _check(conn, None)

    async def by_anon(conn: HTTPConnection, actor: Annotated[Actor | None, Depends(resolve_actor)]) -> None:
        if actor is None:
            await _check(conn, None)

    return {"user_or_ip": by_user_or_ip, "ip": by_ip, "anon": by_anon}[by]
