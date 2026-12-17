"""Short-lived single-use tickets for WebSocket authentication.

A browser ``WebSocket`` cannot send an ``Authorization`` header and a long-lived JWT in the URL leaks
into access logs, so: ``POST /ws-ticket/`` (Bearer) mints a 32-byte random ticket stored in the
cache with a ``WS_TICKET_TTL_SECONDS`` TTL (default 15 s); the WS handshake presents ``?ticket=``
and the server consumes it (delete-on-read, single use). Consumed by the actor resolver
(``authentication.py``) and by the facade (``public.AuthFacade.consume_ws_ticket``).
"""

from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass
from uuid import UUID

from core.permissions import Actor

from auth_service.cache_keys import ws_ticket_key
from auth_service.context import ServiceContext

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WsTicket:
    ticket: str
    ttl_seconds: int


class WsTicketService:
    def __init__(self, ctx: ServiceContext) -> None:
        self.ctx = ctx
        self.ttl_seconds = int(ctx.settings.ws_ticket_ttl_seconds)

    async def issue(self, actor: Actor) -> WsTicket:
        ticket = secrets.token_urlsafe(32)
        await self.ctx.cache.set(ws_ticket_key(ticket), str(actor.id), timeout=self.ttl_seconds)
        logger.info("auth.ws_ticket.issued", extra={"actor_id": str(actor.id), "ttl": self.ttl_seconds})
        return WsTicket(ticket=ticket, ttl_seconds=self.ttl_seconds)

    async def consume(self, ticket: str) -> UUID | None:
        """Pop the ticket and return its user id; ``None`` if unknown / expired / already consumed."""
        if not ticket:
            return None
        key = ws_ticket_key(ticket)
        raw = await self.ctx.cache.pop(key)  # atomic GETDEL: of two consumers only one wins
        if raw is None:
            return None
        try:
            return UUID(str(raw))
        except (TypeError, ValueError):
            logger.warning("auth.ws_ticket.invalid_payload", extra={"payload_type": type(raw).__name__})
            return None
