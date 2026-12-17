"""Cache key patterns + the fail-open cache wrapper (``AuthCache``).

Key names are the Django ones (``auth:...``). Every auth-side cache operation degrades
gracefully when the cache is unhealthy - a Redis outage never locks users out - EXCEPT where the
caller opts into fail-closed (passkey challenges: it only treats ``get`` -> ``None`` as "unknown").

counters use core's atomic ``Cache.incr(key, ttl)``; single-use claims (WS tickets, passkey
challenges) use the atomic ``Cache.pop(key)``. "Retry after" for a lock is remembered in the lock
marker itself (core has no ``ttl``).
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any

from core.cache import Cache, cache_failures

logger = logging.getLogger(__name__)


def refresh_result_key(jti: str) -> str:
    return f"auth:refresh_result:{jti}"


def refresh_lock_key(jti: str) -> str:
    return f"auth:refresh_lock:{jti}"


def jti_family_key(jti: str) -> str:
    return f"auth:jti_family:{jti}"


def login_fail_counter_key(email: str) -> str:
    return f"auth:login:fail:{email.lower()}"


def login_lock_key(email: str) -> str:
    return f"auth:login:lock:{email.lower()}"


def otp_fail_counter_key(identifier: str) -> str:
    return f"auth:otp:fail:{identifier.lower()}"


def otp_lock_key(identifier: str) -> str:
    return f"auth:otp:lock:{identifier.lower()}"


def ws_ticket_key(ticket: str) -> str:
    return f"auth:ws_ticket:{ticket}"


def mfa_fail_counter_key(identifier: str) -> str:
    return f"auth:mfa:fail:{identifier.lower()}"


def mfa_lock_key(identifier: str) -> str:
    return f"auth:mfa:lock:{identifier.lower()}"


def passkey_registration_challenge_key(challenge_b64: str) -> str:
    return f"auth:passkey:reg_challenge:{challenge_b64}"


def passkey_authentication_challenge_key(challenge_b64: str) -> str:
    return f"auth:passkey:auth_challenge:{challenge_b64}"


def family_revoked_key(family_id: str) -> str:
    return f"auth:family_revoked:{family_id}"


def new_device_alert_counter_key(user_id: str) -> str:
    return f"auth:new_device_alert:count:{user_id}"


class AuthCache:
    """Fall-open wrapper over core's ``Cache`` (values are JSON-encoded)."""

    def __init__(self, cache: Cache, clock: Any = time.time) -> None:
        self.raw = cache
        self._clock = clock

    async def get(self, key: str) -> Any:
        try:
            text = await self.raw.get(key)
        except cache_failures():
            logger.warning("Auth cache read failed; falling open", extra={"event": "auth.cache.unavailable", "key": key})
            return None
        if text is None:
            return None
        try:
            return json.loads(text)
        except ValueError:
            return text

    async def set(self, key: str, value: Any, timeout: int) -> bool:
        try:
            await self.raw.set(key, json.dumps(value), max(1, int(timeout)))
        except cache_failures():
            logger.warning("Auth cache write failed; falling open", extra={"event": "auth.cache.unavailable", "key": key})
            return False
        return True

    async def add(self, key: str, timeout: int) -> bool:
        """Atomic SETNX. True = acquired. Falls open to True so an outage cannot lock everyone out."""
        try:
            return await self.raw.add(key, max(1, int(timeout)))
        except cache_failures():
            logger.warning("Auth cache lock unavailable; falling open", extra={"event": "auth.cache.unavailable", "key": key})
            return True

    async def delete(self, key: str) -> None:
        try:
            await self.raw.delete(key)
        except cache_failures():
            pass  # stale keys expire via TTL

    # --- counters / single-use claims (core Cache.incr / Cache.pop: atomic) ------------------
    async def seed_and_incr(self, key: str, window_seconds: int) -> int | None:
        """Atomically increment the counter at ``key`` (TTL ``window_seconds`` set when it is created).
        Returns the new value, ``None`` on a cache failure (caller falls open)."""
        try:
            return int(await self.raw.incr(key, max(1, int(window_seconds))))
        except (*cache_failures(), ValueError):
            logger.warning("Auth cache incr failed; falling open", extra={"event": "auth.cache.unavailable", "key": key})
            return None

    async def pop(self, key: str) -> Any:
        """Atomic read-and-delete (GETDEL): of concurrent callers at most one gets the value.
        A cache failure returns ``None`` (= "unknown"), so single-use claims fail CLOSED."""
        try:
            text = await self.raw.pop(key)
        except cache_failures():
            logger.warning("Auth cache pop failed", extra={"event": "auth.cache.unavailable", "key": key})
            return None
        if text is None:
            return None
        try:
            return json.loads(text)
        except ValueError:
            return text

    async def remaining_seconds(self, key: str) -> int:
        """Seconds until a key written by ``set_with_expiry`` lapses (0 when absent / unsupported)."""
        value = await self.get(key)
        if isinstance(value, dict) and "exp" in value:
            return max(0, int(value["exp"] - self._clock()))
        return 0

    async def set_with_expiry(self, key: str, timeout: int) -> bool:
        """Set a marker that remembers its own expiry (for ``remaining_seconds``)."""
        return await self.set(key, {"v": "1", "exp": self._clock() + timeout}, timeout)
