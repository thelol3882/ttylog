"""Web push channel. Importing it pulls in `pywebpush` / `py_vapid` / `requests` (required dependencies)."""

from __future__ import annotations

from notification_service.channels.web_push.addresses import WebPushAddress
from notification_service.channels.web_push.channel import WEB_PUSH_CHANNEL, WebPushChannel

__all__ = ["WEB_PUSH_CHANNEL", "WebPushAddress", "WebPushChannel"]
