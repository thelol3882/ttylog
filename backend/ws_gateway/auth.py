"""Handshake helpers: ticket parsing, actor/tenant/lang resolution, Origin check.

Auth is single-use ticket only (``?ticket=``, minted by auth's ``POST /ws-ticket/``); there is no token path.
The default validator is ``auth_service.public`` (``AuthFacade.consume_ws_ticket_actor``), imported lazily.
"""

from __future__ import annotations

import inspect
import logging
from typing import Any
from urllib.parse import parse_qs
from uuid import UUID

from starlette.websockets import WebSocket

from core.permissions import Actor

logger = logging.getLogger(__name__)


async def maybe_await(value: Any) -> Any:
    return await value if inspect.isawaitable(value) else value


def get_query_param(scope: dict, name: str) -> str | None:
    params = parse_qs(scope.get("query_string", b"").decode("utf-8", "replace"))
    values = params.get(name, [])
    return values[0] if values else None


def parse_ticket(scope: dict) -> str | None:
    """Exactly one non-empty ``ticket`` value; duplicates are a smuggling attempt -> None."""
    values = parse_qs(scope.get("query_string", b"").decode("utf-8", "replace")).get("ticket", [])
    if len(values) != 1 or not values[0]:
        return None
    return values[0]


def _facade(websocket: WebSocket) -> Any:
    """``auth_service.public.get_auth_facade`` (lazy import); falls back to ``app.state.auth_facade`` - the very
    attribute it reads - so a host/test that sets a facade works even if auth is vendored under another path."""
    try:
        from auth_service.public import get_auth_facade
    except ImportError:
        facade = getattr(websocket.app.state, "auth_facade", None)
        if facade is None:
            raise RuntimeError(
                "auth_service is not importable and app.state.auth_facade is unset; vendor auth or pass "
                "ticket_validator=/WS_GATEWAY_TICKET_VALIDATOR"
            ) from None
        return facade
    return get_auth_facade(websocket)


async def actor_from_ticket(websocket: WebSocket, validator: Any | None) -> Actor | None:
    ticket = parse_ticket(websocket.scope)
    if ticket is None:
        return None
    if validator is None:
        actor = await _facade(websocket).consume_ws_ticket_actor(ticket)
    else:
        result = await maybe_await(validator(ticket))
        if result is None or isinstance(result, Actor):
            actor = result
        else:  # a user id, as in Django: load the (active) user through auth's facade
            try:
                user_id = result if isinstance(result, UUID) else UUID(str(result))
            except ValueError:
                return None
            actor = await _facade(websocket).actor_for_user_id(user_id)
    if actor is None:
        logger.info("ws_gateway.auth.ticket_rejected", extra={"path": websocket.scope.get("path", "")})
    return actor


def origin_allowed(websocket: WebSocket, allowed: tuple[str, ...], allow_missing: bool) -> bool:
    if not allowed:
        return True
    origin = websocket.headers.get("origin")
    if not origin:
        return allow_missing
    if "*" in allowed:
        return True
    norm = origin.strip().rstrip("/").lower()
    return norm in {a.strip().rstrip("/").lower() for a in allowed}
