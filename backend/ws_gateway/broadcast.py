"""Pluggable broadcast backends (the replacement for the Channels channel layer).

A backend fans a message published to a *group* out to every subscriber of that group in EVERY worker
process. ``InMemoryBroadcast`` is single-process (default, tests); ``RedisBroadcast`` uses Redis pub/sub so
several uvicorn workers/replicas all deliver. Messages are MessagePack round-tripped on publish in both, so
handlers see the same types regardless of the backend. Delivery is best-effort (at-most-once, no replay).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
from typing import Any, Protocol

from ws_gateway.protocol import pack, unpack

logger = logging.getLogger(__name__)

GROUP_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,100}$")  # same restriction as channels_redis


def validate_group_name(group: Any) -> str:
    if not isinstance(group, str) or not GROUP_RE.match(group):
        raise ValueError(f"Invalid group name {group!r} (ASCII letters, digits, '-', '_', '.'; max 100)")
    return group


class Subscriber(Protocol):
    def deliver(self, group: str, message: dict[str, Any]) -> None:
        """Non-blocking; called from the backend's task."""
        ...


class BroadcastBackend(Protocol):
    async def start(self) -> None: ...
    async def stop(self) -> None: ...
    async def subscribe(self, group: str, subscriber: Subscriber) -> None: ...
    async def unsubscribe(self, group: str, subscriber: Subscriber) -> None: ...
    async def publish(self, group: str, message: dict[str, Any]) -> None: ...


def _dispatch(subs: set[Any], group: str, message: dict[str, Any]) -> None:
    for sub in list(subs):
        try:
            sub.deliver(group, message)
        except Exception:  # noqa: BLE001 - one bad subscriber must not starve the rest
            logger.exception("ws_gateway.deliver_failed", extra={"group": group})


class InMemoryBroadcast:
    def __init__(self) -> None:
        self._groups: dict[str, set[Any]] = {}

    async def start(self) -> None:
        return None

    async def stop(self) -> None:
        self._groups.clear()

    async def subscribe(self, group: str, subscriber: Subscriber) -> None:
        self._groups.setdefault(validate_group_name(group), set()).add(subscriber)

    async def unsubscribe(self, group: str, subscriber: Subscriber) -> None:
        subs = self._groups.get(group)
        if subs is not None:
            subs.discard(subscriber)
            if not subs:
                del self._groups[group]

    async def publish(self, group: str, message: dict[str, Any]) -> None:
        validate_group_name(group)
        subs = self._groups.get(group)
        message = unpack(pack(message))  # same type normalisation as the Redis path (and validates encodability)
        message["group"] = group
        if subs:
            _dispatch(subs, group, message)


class RedisBroadcast:
    """Redis pub/sub fan-out. ``client`` is a ``redis.asyncio.Redis`` created WITHOUT ``decode_responses``."""

    def __init__(self, client: Any = None, *, url: str | None = None, prefix: str = "ws_gateway:") -> None:
        if client is None:
            import redis.asyncio as redis

            client = redis.from_url(url or "redis://localhost:6379/0")
        self._client = client
        self._prefix = prefix
        self._groups: dict[str, set[Any]] = {}
        self._lock = asyncio.Lock()
        self._pubsub: Any = None
        self._reader: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()
        self._pending = 0

    def _chan(self, group: str) -> str:
        return f"{self._prefix}{group}"

    async def start(self) -> None:
        if self._reader is None or self._reader.done():
            self._pubsub = self._client.pubsub()
            self._reader = asyncio.create_task(self._read_loop(), name="ws_gateway.redis_reader")

    async def stop(self) -> None:
        if self._reader is not None:
            self._reader.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._reader
            self._reader = None
        if self._pubsub is not None:
            with contextlib.suppress(Exception):
                await self._pubsub.aclose()
            self._pubsub = None
        self._groups.clear()

    async def aclose(self) -> None:
        await self.stop()
        with contextlib.suppress(Exception):
            await self._client.aclose()

    async def subscribe(self, group: str, subscriber: Subscriber) -> None:
        validate_group_name(group)
        await self.start()
        async with self._lock:
            subs = self._groups.setdefault(group, set())
            if not subs:
                self._pending += 1
                try:
                    await self._pubsub.subscribe(self._chan(group))
                except Exception:
                    self._groups.pop(group, None)
                    raise
                finally:
                    self._pending -= 1
            subs.add(subscriber)
        self._wake.set()

    async def unsubscribe(self, group: str, subscriber: Subscriber) -> None:
        async with self._lock:
            subs = self._groups.get(group)
            if subs is None:
                return
            subs.discard(subscriber)
            if not subs:
                del self._groups[group]
                with contextlib.suppress(Exception):
                    await self._pubsub.unsubscribe(self._chan(group))

    async def publish(self, group: str, message: dict[str, Any]) -> None:
        validate_group_name(group)
        await self._client.publish(self._chan(group), pack(message))

    async def _resubscribe(self) -> None:
        old, self._pubsub = self._pubsub, self._client.pubsub()
        if old is not None:  # never leak the previous connection
            with contextlib.suppress(Exception):
                await old.aclose()
        async with self._lock:
            if self._groups:
                await self._pubsub.subscribe(*[self._chan(g) for g in self._groups])

    async def _read_loop(self) -> None:
        backoff = 0.2
        plen = len(self._prefix)
        while True:
            try:
                if not self._groups:
                    self._wake.clear()
                    await self._wake.wait()
                    continue
                if getattr(self._pubsub, "connection", True) is None:
                    if self._pending:  # subscribe() still in flight
                        await asyncio.sleep(0.01)
                    else:  # the pubsub connection was dropped/closed: rebuild it
                        await self._resubscribe()
                    continue
                msg = await self._pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if msg is None:
                    await asyncio.sleep(0)
                    continue
                backoff = 0.2
                channel = msg["channel"]
                channel = channel.decode() if isinstance(channel, bytes) else channel
                group = channel[plen:]
                subs = self._groups.get(group)
                if subs:
                    try:
                        message = unpack(msg["data"])
                        if not isinstance(message, dict):
                            raise ValueError("not a dict")
                    except Exception:  # noqa: BLE001 - one garbage message must not tear the connection down
                        logger.warning("ws_gateway.redis_bad_message", extra={"group": group})
                        continue
                    message["group"] = group  # route by the channel it arrived on, never by the body
                    _dispatch(subs, group, message)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - connection lost: back off, rebuild the subscription
                logger.exception("ws_gateway.redis_reader_error")
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 5.0)
                with contextlib.suppress(Exception):
                    await self._resubscribe()
