from __future__ import annotations

from fastapi import APIRouter, Depends

from core.permissions import CurrentActor

from auth_service.deps import ServicesDep, throttle
from auth_service.schemas import WsTicketOut

router = APIRouter()


@router.post("/ws-ticket/", dependencies=[Depends(throttle("ws_ticket", by="user"))], response_model=WsTicketOut)
async def ws_ticket(actor: CurrentActor, services: ServicesDep) -> WsTicketOut:
    """Bearer-authenticated -> ``{ticket, ttl_seconds}``; present it as ``?ticket=`` on the WebSocket."""
    t = await services.ws_tickets.issue(actor)
    return WsTicketOut(ticket=t.ticket, ttl_seconds=t.ttl_seconds)
