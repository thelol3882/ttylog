"""Test helpers (importable without pytest): an in-process ASGI WebSocket client + a fake auth facade."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import msgpack
from fastapi import FastAPI

from core.permissions import Actor
from core.testing import make_app, make_settings

from ws_gateway.install import install
from ws_gateway.settings import WsGatewaySettings

pack = msgpack.packb


def unpack(data: bytes) -> Any:
    return msgpack.unpackb(data, raw=False)


class WebsocketCommunicator:
    """Drives the ASGI app in the test's own event loop (so tests can publish / await without threads)."""

    def __init__(self, app: Any, path: str = "/ws/", headers: list[tuple[bytes, bytes]] | None = None) -> None:
        path, _, query = path.partition("?")
        self.app = app
        self.scope = {
            "type": "websocket", "asgi": {"version": "3.0"}, "http_version": "1.1", "scheme": "ws",
            "path": path, "raw_path": path.encode(), "root_path": "", "query_string": query.encode(),
            "headers": [(b"host", b"test"), *(headers or [])], "client": ("127.0.0.1", 50000),
            "server": ("test", 80), "subprotocols": [],
        }
        self._in: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._out: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._task: asyncio.Task[None] | None = None
        self.close_code: int | None = None

    async def _send(self, message: dict[str, Any]) -> None:
        if message["type"] == "websocket.close":
            self.close_code = message.get("code", 1000)
            await self._in.put({"type": "websocket.disconnect", "code": self.close_code})
        await self._out.put(message)

    async def connect(self, timeout: float = 2.0) -> tuple[bool, int | None]:
        await self._in.put({"type": "websocket.connect"})
        self._task = asyncio.ensure_future(self.app(self.scope, self._in.get, self._send))
        message = await asyncio.wait_for(self._out.get(), timeout)
        if message["type"] == "websocket.accept":
            return True, None
        return False, message.get("code", 1000)

    async def send_bytes(self, data: bytes) -> None:
        await self._in.put({"type": "websocket.receive", "bytes": data})

    async def send_text(self, data: str) -> None:
        await self._in.put({"type": "websocket.receive", "text": data})

    async def send_frame(self, obj: Any) -> None:
        await self.send_bytes(pack(obj))

    async def receive(self, timeout: float = 1.0) -> dict[str, Any]:
        return await asyncio.wait_for(self._out.get(), timeout)

    async def receive_frame(self, timeout: float = 1.0) -> dict[str, Any]:
        while True:
            message = await self.receive(timeout)
            if message["type"] == "websocket.send":
                return unpack(message["bytes"])
            if message["type"] == "websocket.close":
                raise AssertionError(f"socket closed with {message.get('code')}")

    async def receive_nothing(self, timeout: float = 0.1) -> bool:
        try:
            await asyncio.wait_for(self._out.get(), timeout)
        except (TimeoutError, asyncio.TimeoutError):
            return True
        return False

    async def disconnect(self, code: int = 1000) -> None:
        if self._task is None:
            return
        if not self._task.done():
            await self._in.put({"type": "websocket.disconnect", "code": code})
        await asyncio.wait_for(self._task, 2.0)  # re-raises an exception the app raised


class FakeAuthFacade:
    """Stands in for ``auth_service.public.AuthFacade`` (single-use tickets)."""

    def __init__(self) -> None:
        self.tickets: dict[str, uuid.UUID] = {}
        self.actors: dict[uuid.UUID, Actor] = {}
        self.inactive: set[uuid.UUID] = set()

    def issue(self, actor: Actor) -> str:
        ticket = uuid.uuid4().hex
        self.tickets[ticket] = actor.id
        self.actors[actor.id] = actor
        return ticket

    async def consume_ws_ticket(self, ticket: str) -> uuid.UUID | None:
        return self.tickets.pop(ticket, None)

    async def actor_for_user_id(self, user_id: uuid.UUID) -> Actor | None:
        return None if user_id in self.inactive else self.actors.get(user_id)

    async def consume_ws_ticket_actor(self, ticket: str) -> Actor | None:
        user_id = await self.consume_ws_ticket(ticket)
        return None if user_id is None else await self.actor_for_user_id(user_id)


def make_gateway_app(settings: WsGatewaySettings | None = None, **install_kwargs: Any) -> tuple[FastAPI, FakeAuthFacade]:
    """core + gateway (in-memory broadcast) + a fake auth facade at ``app.state.auth_facade``."""
    app = make_app(settings=make_settings())
    facade = FakeAuthFacade()
    app.state.auth_facade = facade
    install(app, settings or WsGatewaySettings(), **install_kwargs)
    return app, facade
