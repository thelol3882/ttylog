"""The single WebSocket endpoint: ``/ws/?ticket=<ticket>[&tenant_id=<id>][&lang=<code>]`` (mount-relative)."""

from typing import Annotated

from fastapi import APIRouter, Depends, WebSocket

from ws_gateway.gateway import GatewayRuntime, get_runtime, serve

router = APIRouter(tags=["ws-gateway"])


@router.websocket("/ws/")
async def gateway_socket(websocket: WebSocket, runtime: Annotated[GatewayRuntime, Depends(get_runtime)]) -> None:
    await serve(websocket, runtime)
