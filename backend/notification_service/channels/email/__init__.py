from __future__ import annotations

from notification_service.channels.email.addresses import EmailAddress
from notification_service.channels.email.channel import EMAIL_CHANNEL, EmailChannel
from notification_service.channels.email.payload import EmailPayload

__all__ = ["EMAIL_CHANNEL", "EmailAddress", "EmailChannel", "EmailPayload"]
