"""The channel contract - public surface. Nothing here imports a concrete channel package
(`web_push`, `email`): those are imported by `install.py` / `runtime.py`."""

from __future__ import annotations

from notification_service.channels.base import (
    IN_APP_CHANNEL,
    Address,
    Channel,
    ChannelContractError,
    ChannelOutcome,
    ChannelSpec,
    Disposition,
    Envelope,
    NotificationLike,
)
from notification_service.channels.registry import ChannelRegistry
from notification_service.channels.text import fit_text

__all__ = [
    "IN_APP_CHANNEL",
    "Address",
    "Channel",
    "ChannelContractError",
    "ChannelOutcome",
    "ChannelRegistry",
    "ChannelSpec",
    "Disposition",
    "Envelope",
    "NotificationLike",
    "fit_text",
]
