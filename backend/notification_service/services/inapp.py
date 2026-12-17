"""InAppService - owns the realtime-push envelope for a `notification.created`-shaped push.

Split out of `services/delivery.py` so delivery's product coupling stays minimal: delivery knows nothing
about a row serializer or a group/topic naming scheme, and this module knows nothing about channels,
idempotency or retry. The one thing they share is the ledger, so a broker outage on the realtime push is as
visible as a transport failure - never a silently discarded bool. Called from a job (`push_batch`), never
inline from the request path - see `services/notification.py::_after_commit`.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any
from uuid import UUID

from notification_service import realtime
from notification_service.channels.base import IN_APP_CHANNEL, Disposition
from notification_service.runtime import maybe_await

if TYPE_CHECKING:
    from notification_service.models import Notification
    from notification_service.runtime import Runtime

logger = logging.getLogger(__name__)

#: Wire event types for the realtime push (the WS `msg_type`).
WS_MSG_NOTIFICATION_CREATED = "notification.created"
#: Pushed instead of `notification.created` when a landed row is a coalesced group bump (`group_count > 1`).
WS_MSG_NOTIFICATION_UPDATED = "notification.updated"


def default_payload(notification: Notification) -> dict[str, Any]:
    return {
        "id": str(notification.id),
        "type": notification.type,
        "title": notification.title,
        "body": notification.body,
        "created_at": notification.created_at.isoformat(),
        "is_read": notification.is_read,
        "group_count": notification.group_count,
    }


class InAppService:
    """Best-effort realtime push for already-committed `Notification` rows."""

    def __init__(self, runtime: Runtime) -> None:
        self.rt = runtime

    async def push_batch(self, notification_ids: Sequence[UUID]) -> None:
        """Load and push every row in `notification_ids` - one query. Wrapped in `ledger.batch()` so a chunk
        of `fanout_chunk` rows costs ONE ledger write instead of one INSERT per row."""
        async with self.rt.uow_factory() as uow:
            rows = await uow.notifications.for_delivery(notification_ids)
        async with self.rt.ledger.batch():
            for row in rows:
                await self.push(row)

    async def push(self, notification: Notification) -> bool:
        """Push one notification over the realtime seam and record the outcome as DELIVERED/FAILED on
        channel `"in_app"`, so a channel-layer outage shows up in the ledger instead of vanishing."""
        rt = self.rt
        uid = notification.recipient_id
        msg_type = WS_MSG_NOTIFICATION_UPDATED if notification.group_count > 1 else WS_MSG_NOTIFICATION_CREATED
        if rt.hooks.in_app_serializer is not None:
            payload: dict[str, Any] = (await maybe_await(rt.hooks.in_app_serializer([notification])))[0]
        else:
            payload = default_payload(notification)
        delivered = await realtime.publish(rt.hooks, uid, msg_type, payload)
        await rt.ledger.record(
            notification_id=notification.id,
            recipient_id=notification.recipient_id,
            channel=IN_APP_CHANNEL,
            address_key=str(uid),
            attempt=1,
            disposition=Disposition.DELIVERED if delivered else Disposition.FAILED,
            detail="" if delivered else "channel_layer_unavailable",
        )
        return delivered
