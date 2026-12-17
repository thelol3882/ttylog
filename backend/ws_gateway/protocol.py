"""Wire protocol constants + MessagePack codec (identical frames to the Django consumer).

Server -> client frames are always ``{topic, type, data}``; control-plane frames use ``topic="_system"``.
"""

from __future__ import annotations

import datetime
import decimal
from typing import Any
from uuid import UUID

import msgpack

SYSTEM_TOPIC = "_system"

# _system/error codes
ERR_GENERIC = "error"
ERR_UNKNOWN_TOPIC = "unknown_topic"
ERR_PERMISSION_DENIED = "permission_denied"
ERR_NOT_SUBSCRIBED = "not_subscribed"
ERR_RATE_LIMITED = "rate_limited"
ERR_SUBSCRIPTION_LIMIT = "subscription_limit"  # new (not in Django)

# close codes
CLOSE_GOING_AWAY = 1001
CLOSE_TOO_BIG = 1009  # new: frame over WS_GATEWAY_MAX_FRAME_BYTES
CLOSE_TRY_AGAIN = 1013  # new: slow consumer (backpressure)
CLOSE_UNAUTHENTICATED = 4401
CLOSE_FORBIDDEN = 4403  # new: origin / tenant rejected
CLOSE_IDLE = 4408


def msgpack_default(obj: Any) -> str:
    """UUID -> str, datetime/date/time -> isoformat, Decimal -> str (exact money)."""
    if isinstance(obj, UUID):
        return str(obj)
    if isinstance(obj, (datetime.datetime, datetime.date, datetime.time)):
        return obj.isoformat()
    if isinstance(obj, decimal.Decimal):
        return str(obj)
    raise TypeError(f"Unknown type: {type(obj)}")


_msgpack_default = msgpack_default  # Django name


def pack(obj: Any) -> bytes:
    return msgpack.packb(obj, default=msgpack_default)


def pack_frame(topic: str, msg_type: str, data: Any = None) -> bytes:
    return pack({"topic": topic, "type": msg_type, "data": data})


def unpack(raw: bytes, *, max_len: int | None = None) -> Any:
    limit = max_len or len(raw) or 1
    return msgpack.unpackb(
        raw, raw=False, max_str_len=limit, max_bin_len=limit,
        max_array_len=limit, max_map_len=limit, max_ext_len=limit,
    )
