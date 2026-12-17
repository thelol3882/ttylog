"""One WebSocket connection (the Channels ``GatewayConsumer`` equivalent).

Handler-facing API (what ``TopicHandler`` hooks receive as ``consumer``): ``actor``, ``tenant``, ``lang``,
``app``, ``websocket``, ``send_to_client()``, ``add_extra_group()``, ``call_service()``, ``get_query_param()``.

Concurrency: handler hooks (``handle_message`` / ``handle_event`` / ``on_subscribe``) of one connection never run
concurrently (a lock, like Channels' sequential dispatch). Backpressure: broadcasts land in a bounded per-connection
queue (overflow -> close 1013) and every outbound frame has ``send_timeout``.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import logging
import time
from typing import Any

from starlette.websockets import WebSocket

from core.errors import AppError
from core.permissions import Actor

from ws_gateway import protocol as p
from ws_gateway.auth import get_query_param, maybe_await
from ws_gateway.broadcast import validate_group_name
from ws_gateway.registry import SubscriptionRegistry
from ws_gateway.settings import WsGatewaySettings
from ws_gateway.topics import find_handler

logger = logging.getLogger(__name__)


class GatewayConnection:
    def __init__(
        self, websocket: WebSocket, *, runtime: Any, actor: Actor, tenant: Any = None, lang: str | None = None
    ) -> None:
        self.websocket = websocket
        self.runtime = runtime
        self.settings: WsGatewaySettings = runtime.settings
        self._actor, self._tenant, self._lang = actor, tenant, lang
        self._registry = SubscriptionRegistry()
        self._events: asyncio.Queue[dict[str, Any]] = asyncio.Queue(self.settings.event_queue_size)
        self._send_lock = asyncio.Lock()
        self._dispatch_lock = asyncio.Lock()
        self._closed = asyncio.Event()
        self._bg: set[asyncio.Task[Any]] = set()
        self._msg_count = 0
        self._window_start = time.monotonic()
        self._last_activity = time.monotonic()

    # ---- properties handlers use -----------------------------------------------------------------
    @property
    def actor(self) -> Actor:
        return self._actor

    @property
    def tenant(self) -> Any:
        return self._tenant

    @property
    def lang(self) -> str | None:
        return self._lang

    @property
    def app(self) -> Any:
        return self.websocket.app

    @property
    def scope(self) -> dict[str, Any]:
        return self.websocket.scope

    @property
    def is_open(self) -> bool:
        return not self._closed.is_set()

    def get_query_param(self, name: str) -> str | None:
        return get_query_param(self.scope, name)

    # ---- Subscriber protocol (called by the broadcast backend) --------------------------------------
    def deliver(self, group: str, message: dict[str, Any]) -> None:
        if self._closed.is_set():
            return
        message = {**message, "group": group}  # route by the group it was delivered on, not by the body
        try:
            self._events.put_nowait(message)
        except asyncio.QueueFull:
            logger.warning("ws_gateway.slow_consumer", extra={"user_id": str(self._actor.id)})
            self._spawn(self.close(p.CLOSE_TRY_AGAIN))

    def _spawn(self, coro: Any) -> None:
        task = asyncio.ensure_future(coro)
        self._bg.add(task)
        task.add_done_callback(self._bg.discard)

    # ---- lifecycle -----------------------------------------------------------------------------
    async def run(self) -> None:
        """After ``accept()``: pump frames until the client goes away or we close."""
        tasks = [asyncio.create_task(self._event_loop()), asyncio.create_task(self._heartbeat_loop())]
        try:
            while True:
                message = await self._receive()
                if message is None or message["type"] == "websocket.disconnect":
                    break
                async with self._dispatch_lock:
                    await self._on_receive(message.get("text"), message.get("bytes"))
        finally:
            self._closed.set()
            for t in [*tasks, *self._bg]:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await self._leave_all()

    async def _receive(self) -> dict[str, Any] | None:
        recv = asyncio.ensure_future(self.websocket.receive())
        closed = asyncio.ensure_future(self._closed.wait())
        try:
            await asyncio.wait({recv, closed}, return_when=asyncio.FIRST_COMPLETED)
            if recv.done():
                return recv.result()
            # we closed: give the server a moment to hand us the disconnect, then stop regardless
            try:
                return await asyncio.wait_for(recv, 1.0)
            except (TimeoutError, asyncio.TimeoutError):
                return None
        finally:
            closed.cancel()
            if not recv.done():
                recv.cancel()

    async def close(self, code: int = 1000) -> None:
        if self._closed.is_set():
            return
        self._closed.set()
        with contextlib.suppress(Exception):
            await asyncio.wait_for(self.websocket.close(code=code), self.settings.send_timeout)

    async def _leave_all(self) -> None:
        groups = set(self._registry.all_groups())
        self._registry.clear()
        for g in groups:
            with contextlib.suppress(Exception):
                await self.runtime.backend.unsubscribe(g, self)

    # ---- inbound -------------------------------------------------------------------------------
    async def _on_receive(self, text: str | None, raw: bytes | None) -> None:
        s = self.settings
        if raw is not None and len(raw) > s.max_frame_bytes or (text is not None and len(text) > s.max_frame_bytes):
            logger.warning("ws_gateway.frame_too_big", extra={"user_id": str(self._actor.id)})
            await self.close(p.CLOSE_TOO_BIG)
            return
        now = time.monotonic()
        self._last_activity = now
        if now - self._window_start > 1.0:
            self._msg_count = 0
            self._window_start = now
        self._msg_count += 1
        if self._msg_count > s.rate_limit_per_sec:
            await self._send_error("Rate limit exceeded", code=p.ERR_RATE_LIMITED)
            return
        if raw is None:
            await self._send_error("Binary MessagePack frames required")
            return
        try:
            msg = p.unpack(raw, max_len=s.max_frame_bytes)
        except Exception:  # noqa: BLE001
            await self._send_error("Invalid MessagePack data")
            return
        if not isinstance(msg, dict):
            await self._send_error("Message must be a dict")
            return
        action, topic = msg.get("action"), msg.get("topic")
        if action == "ping":
            await self._send_system("pong")
        elif action == "subscribe":
            await self._handle_subscribe(topic)
        elif action == "unsubscribe":
            await self._handle_unsubscribe(topic)
        elif action == "message":
            await self._handle_message(topic, msg.get("type"), msg.get("data"))
        else:
            await self._send_error(f"Unknown action: {action}")

    async def _guard(self, what: str, fn: Any, *args: Any, reply: bool = True) -> tuple[bool, Any]:
        """Run a handler hook. AppError -> error frame with its code (like Django's AppException);
        any other exception is logged and (if ``reply``) answered with a generic error: the socket stays open."""
        try:
            t = self.settings.handler_timeout
            if t:
                return True, await asyncio.wait_for(maybe_await(fn(*args)), t)
            return True, await maybe_await(fn(*args))
        except AppError as exc:
            if reply:
                await self._send_error(exc.message, code=exc.code)
        except (TimeoutError, asyncio.TimeoutError):
            logger.error("ws_gateway.handler_timeout", extra={"phase": what, "user_id": str(self._actor.id)})
            if reply:
                await self._send_error("Handler timed out")
        except Exception:  # noqa: BLE001
            logger.exception("ws_gateway.handler_failed", extra={"phase": what, "user_id": str(self._actor.id)})
            if reply:
                await self._send_error("Internal error")
        return False, None

    def _valid_topic(self, topic: Any) -> bool:
        return isinstance(topic, str) and 0 < len(topic) <= self.settings.max_topic_length

    async def _handle_subscribe(self, topic: Any) -> None:
        if not topic:
            await self._send_error("Missing 'topic' field")
            return
        if not self._valid_topic(topic):
            await self._send_error("Invalid 'topic' field")
            return
        if self._registry.is_alias(topic):
            await self._send_error(f"Unknown topic: {topic}", code=p.ERR_UNKNOWN_TOPIC)
            return
        if topic in self._registry:
            await self._send_system("subscribed", {"topic": topic})
            return
        if self._registry.topic_count() >= self.settings.max_subscriptions:
            await self._send_error("Too many subscriptions", code=p.ERR_SUBSCRIPTION_LIMIT)
            return
        handler, params = find_handler(self.runtime.handlers, topic)
        if handler is None:
            await self._send_error(f"Unknown topic: {topic}", code=p.ERR_UNKNOWN_TOPIC)
            return
        ok, allowed = await self._guard("can_subscribe", handler.can_subscribe, self, topic, params)
        if not ok:
            return
        if not allowed:
            await self._send_error("Permission denied for this topic", code=p.ERR_PERMISSION_DENIED)
            return
        try:
            group = validate_group_name(handler.get_group_name(params))
            await self.runtime.backend.subscribe(group, self)
        except ValueError:
            logger.error("ws_gateway.bad_group_name", extra={"topic": topic})
            await self._send_error("Invalid topic")
            return
        except Exception:  # noqa: BLE001 - broker down
            logger.exception("ws_gateway.subscribe_failed", extra={"topic": topic})
            await self._send_error("Realtime backend unavailable")
            return
        self._registry.add(topic, group, handler, params)
        await self._send_system("subscribed", {"topic": topic})
        hook = getattr(handler, "on_subscribe", None)
        if hook is not None:
            await self._guard("on_subscribe", hook, self, topic, params)

    async def add_extra_group(self, *, parent_topic: str, group_name: str, alias: str | None = None) -> bool:
        """Bind a SECONDARY group to an already-subscribed topic (e.g. staff-only traffic); cascade-removed on
        unsubscribe/disconnect. Handlers should echo ``event["topic"]`` (never the alias)."""
        alias = alias or f"{parent_topic}::{group_name}"
        validate_group_name(group_name)
        if parent_topic not in self._registry:
            return False
        await self.runtime.backend.subscribe(group_name, self)
        return self._registry.add_alias(parent_topic, alias, group_name)

    async def _handle_unsubscribe(self, topic: Any) -> None:
        if topic and not isinstance(topic, str):
            await self._send_error("Invalid 'topic' field")
            return
        if not topic or topic not in self._registry or self._registry.is_alias(topic):
            await self._send_system("unsubscribed", {"topic": topic})
            return
        for group in self._registry.remove(topic):
            if group not in set(self._registry.all_groups()):  # another topic may still use the group
                with contextlib.suppress(Exception):
                    await self.runtime.backend.unsubscribe(group, self)
        await self._send_system("unsubscribed", {"topic": topic})

    async def _handle_message(self, topic: Any, msg_type: Any, data: Any) -> None:
        if not topic:
            await self._send_error("Missing 'topic' field")
            return
        if not isinstance(topic, str) or topic not in self._registry or self._registry.is_alias(topic):
            await self._send_error("Not subscribed to this topic", code=p.ERR_NOT_SUBSCRIBED)
            return
        if not msg_type:
            await self._send_error("Missing 'type' field")
            return
        if not isinstance(msg_type, str):
            await self._send_error("Invalid 'type' field")
            return
        handler, _ = self._registry.get_handler(topic)
        hook = getattr(handler, "handle_message", None)
        if hook is not None:
            await self._guard("handle_message", hook, self, topic, msg_type, data)

    # ---- broadcast delivery -----------------------------------------------------------------------
    async def _event_loop(self) -> None:
        while True:
            event = await self._events.get()
            async with self._dispatch_lock:
                self._last_activity = time.monotonic()
                await self._dispatch_event(event)

    async def _dispatch_event(self, event: dict[str, Any]) -> None:
        group = event.get("group")
        topic = self._registry.find_topic_for_group(group) if group else None
        if topic is None:
            return
        handler, _ = self._registry.get_handler(topic)
        hook = getattr(handler, "handle_event", None)
        if hook is not None:
            await self._guard("handle_event", hook, self, topic, event, reply=False)

    # ---- outbound ----------------------------------------------------------------------------------
    async def send_to_client(self, topic: str, msg_type: str, data: Any = None) -> None:
        await self._send_bytes(p.pack_frame(topic, msg_type, data))

    async def _send_bytes(self, payload: bytes) -> None:
        if self._closed.is_set():
            return
        async with self._send_lock:
            try:
                await asyncio.wait_for(self.websocket.send_bytes(payload), self.settings.send_timeout)
            except (TimeoutError, asyncio.TimeoutError):
                logger.warning("ws_gateway.send_timeout", extra={"user_id": str(self._actor.id)})
                self._spawn(self.close(p.CLOSE_TRY_AGAIN))
            except Exception:  # noqa: BLE001 - peer already gone
                self._closed.set()

    async def _send_system(self, msg_type: str, data: Any = None) -> None:
        await self.send_to_client(p.SYSTEM_TOPIC, msg_type, data)

    async def _send_error(self, message: str, code: str = p.ERR_GENERIC) -> None:
        await self._send_system("error", {"code": code, "message": message})

    async def call_service(self, fn: Any, *args: Any, **kwargs: Any) -> Any:
        """Call a service function (async, or sync -> worker thread). ``AppError`` -> error frame, returns None."""
        try:
            if inspect.iscoroutinefunction(fn):
                return await fn(*args, **kwargs)
            return await maybe_await(await asyncio.to_thread(fn, *args, **kwargs))
        except AppError as exc:
            await self._send_error(exc.message, code=exc.code)
            return None

    # ---- heartbeat ---------------------------------------------------------------------------------
    async def _heartbeat_loop(self) -> None:
        s = self.settings
        while True:
            await asyncio.sleep(s.heartbeat_check_interval)
            idle = time.monotonic() - self._last_activity
            if idle > s.idle_timeout and not self._dispatch_lock.locked():
                logger.info(
                    "ws_gateway.idle_timeout", extra={"user_id": str(self._actor.id), "idle_seconds": int(idle)}
                )
                await self._send_system("closing", {"reason": "idle_timeout", "idle_seconds": int(idle)})
                await self.close(p.CLOSE_IDLE)
                return


GatewayConsumer = GatewayConnection  # Django name, for handler type hints
