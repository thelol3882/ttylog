"""``GatewayRuntime`` (what ``install`` builds) and ``serve`` (the handshake + connection driver)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from starlette.requests import HTTPConnection
from starlette.websockets import WebSocket

from core.context import (
    reset_current_actor_email,
    reset_current_actor_id,
    set_current_actor_email,
    set_current_actor_id,
)
from core.permissions import Actor

from ws_gateway import protocol as p
from ws_gateway.auth import actor_from_ticket, get_query_param, maybe_await, origin_allowed
from ws_gateway.broadcast import BroadcastBackend
from ws_gateway.consumer import GatewayConnection
from ws_gateway.push import GatewayPublisher
from ws_gateway.settings import WsGatewaySettings
from ws_gateway.topics import HandlerRegistry

logger = logging.getLogger(__name__)


@dataclass
class GatewayRuntime:
    settings: WsGatewaySettings
    backend: BroadcastBackend
    handlers: HandlerRegistry
    publisher: GatewayPublisher
    ticket_validator: Any = None  # (ticket) -> Actor | user id | None
    actor_resolver: Any = None  # (websocket) -> Actor | None ; replaces the ticket flow entirely
    tenant_resolver: Any = None  # (actor, tenant_id_param) -> Any
    lang_resolver: Any = None  # (websocket, lang_param) -> str | None
    connections: set[GatewayConnection] = field(default_factory=set)

    async def close_all(self, code: int = p.CLOSE_GOING_AWAY) -> None:
        for conn in list(self.connections):
            await conn.close(code)


def get_runtime(conn: HTTPConnection) -> GatewayRuntime:
    runtime = getattr(conn.app.state, "ws_gateway", None)
    if runtime is None:
        raise RuntimeError("ws_gateway is not installed; call ws_gateway.install(app)")
    return runtime


async def authenticate(websocket: WebSocket, rt: GatewayRuntime) -> Actor | None:
    try:
        if rt.actor_resolver is not None:
            return await maybe_await(rt.actor_resolver(websocket))
        return await actor_from_ticket(websocket, rt.ticket_validator)
    except Exception:  # noqa: BLE001 - fail closed
        logger.exception("ws_gateway.auth.failed")
        return None


async def serve(websocket: WebSocket, rt: GatewayRuntime) -> None:
    s = rt.settings
    if not origin_allowed(websocket, s.allowed_origins, s.allow_missing_origin):
        logger.warning("ws_gateway.origin_rejected", extra={"origin": websocket.headers.get("origin")})
        await websocket.close(code=p.CLOSE_FORBIDDEN)
        return
    actor = await authenticate(websocket, rt)
    if actor is None:  # rejected during the handshake (HTTP 403), like Channels' close-before-accept
        await websocket.close(code=p.CLOSE_UNAUTHENTICATED)
        return
    tenant = None
    lang = get_query_param(websocket.scope, "lang")
    try:
        if rt.tenant_resolver is not None:
            tenant = await maybe_await(rt.tenant_resolver(actor, get_query_param(websocket.scope, "tenant_id")))
        if rt.lang_resolver is not None:
            lang = await maybe_await(rt.lang_resolver(websocket, lang))
    except Exception:  # noqa: BLE001 - a resolver that raises rejects the connection
        logger.warning("ws_gateway.resolver_rejected", exc_info=True, extra={"user_id": str(actor.id)})
        await websocket.close(code=p.CLOSE_FORBIDDEN)
        return
    conn = GatewayConnection(websocket, runtime=rt, actor=actor, tenant=tenant, lang=lang)
    id_tok = set_current_actor_id(actor.id)
    mail_tok = set_current_actor_email(actor.email)
    await websocket.accept()
    rt.connections.add(conn)
    try:
        await conn.run()
    finally:
        rt.connections.discard(conn)
        reset_current_actor_email(mail_tok)
        reset_current_actor_id(id_tok)
