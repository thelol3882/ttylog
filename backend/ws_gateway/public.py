"""What other packages import from the gateway (never its internals):

    from ws_gateway.public import TopicHandler, get_registry, GatewayPublisher, get_publisher, push_to_group
"""

from __future__ import annotations

from typing import Any

from ws_gateway.consumer import GatewayConnection, GatewayConsumer
from ws_gateway.handler import TopicHandler
from ws_gateway.push import GatewayPublisher, get_publisher, push_to_group
from ws_gateway.topics import HandlerRegistry


def get_registry(app: Any) -> HandlerRegistry:
    """The handler registry of ``app`` (created on demand, so a package may register before ``install``)."""
    registry = getattr(app.state, "ws_gateway_registry", None)
    if registry is None:
        registry = app.state.ws_gateway_registry = HandlerRegistry()
    return registry


__all__ = [
    "GatewayConnection", "GatewayConsumer", "GatewayPublisher", "HandlerRegistry", "TopicHandler",
    "get_publisher", "get_registry", "push_to_group",
]
