"""``WsGatewaySettings`` - the Django ``WS_*`` settings as env vars of the same names.

``WS_HEARTBEAT_CHECK_INTERVAL`` / ``WS_IDLE_TIMEOUT`` keep their unprefixed names (as in Django), the rest is
``WS_GATEWAY_*``. Resolver settings are dotted paths (callables can also be passed to ``install``).
"""

from __future__ import annotations

import importlib
from typing import Annotated, Any, Literal

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from core.config import state_settings


def import_string(dotted: str) -> Any:
    module_path, _, attr = dotted.rpartition(".")
    if not module_path:
        raise ImportError(f"{dotted!r} is not a dotted path")
    return getattr(importlib.import_module(module_path), attr)


class WsGatewaySettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="WS_GATEWAY_", extra="ignore", populate_by_name=True, hide_input_in_errors=True
    )

    heartbeat_check_interval: float = Field(
        30.0, validation_alias=AliasChoices("WS_HEARTBEAT_CHECK_INTERVAL", "heartbeat_check_interval")
    )
    idle_timeout: float = Field(300.0, validation_alias=AliasChoices("WS_IDLE_TIMEOUT", "idle_timeout"))
    rate_limit_per_sec: int = Field(
        30, validation_alias=AliasChoices("WS_GATEWAY_RATE_LIMIT_PER_SEC", "rate_limit_per_sec")
    )
    ticket_validator: str | None = None  # dotted path: (ticket) -> Actor | user id | None (sync or async)
    tenant_resolver: str | None = None  # dotted path: (actor, tenant_id_param) -> Any (sync or async)
    lang_resolver: str | None = None  # dotted path: (websocket, lang_param) -> str | None

    # --- new in the FastAPI port -------------------------------------------------------------
    max_frame_bytes: int = 1_048_576  # larger inbound frame -> close 1009
    max_subscriptions: int = 100  # per connection; over -> _system/error subscription_limit
    max_topic_length: int = 256
    event_queue_size: int = 256  # per-connection broadcast backlog; overflow -> close 1013 (slow consumer)
    handler_timeout: float = 0.0  # 0 = off; else a handler hook running longer is cancelled (error frame)
    send_timeout: float = 10.0  # one frame not accepted by the client within this -> close 1013
    allowed_origins: Annotated[tuple[str, ...], NoDecode] = ()  # empty = no Origin check (Django parity)
    allow_missing_origin: bool = True  # non-browser clients send no Origin
    broadcast: Literal["memory", "redis"] = "memory"
    redis_url: str | None = None  # falls back to CORE_REDIS_URL
    redis_prefix: str = "ws_gateway:"

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def _origins(cls, v: Any) -> Any:
        if isinstance(v, str):
            return tuple(p.strip() for p in v.split(",") if p.strip())
        return tuple(v) if isinstance(v, (list, set, frozenset)) else v


get_ws_gateway_settings = state_settings(WsGatewaySettings, "ws_gateway_settings")
