"""WebPushAddress - the concrete `Address` for `WebPushChannel`, plus its bulk resolution."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

if TYPE_CHECKING:
    from notification_service.uow import NotificationsUoW


@dataclass(frozen=True, slots=True)
class WebPushAddress:
    """One browser/device push destination.

    `key` IS the row's stored `address_key` - never recomputed here, so the ledger, the idempotency guard
    and `forget_address()` can never disagree with the table. `scope` is the row's STORED column, carried
    through unchanged (written at registration via the scope clamp, not derived from a role check at send
    time, which would cost a second query per fan-out). `endpoint`/`p256dh`/`auth` are bearer material and
    are excluded from `repr`.
    """

    user_id: UUID | None
    key: str
    endpoint: str
    p256dh: str
    auth: str
    scope: str

    def __repr__(self) -> str:
        return f"WebPushAddress(user_id={self.user_id}, key={self.key}, scope={self.scope})"


async def resolve_addresses(
    uow_factory: Callable[[], NotificationsUoW], user_ids: Sequence[UUID]
) -> Mapping[UUID, Sequence[WebPushAddress]]:
    """Bulk-resolve every recipient's subscriptions in ONE query, ZERO for an empty list."""
    ids = list(user_ids)
    if not ids:
        return {}
    async with uow_factory() as uow:
        rows = await uow.subscriptions.resolve_for_users(ids)
    return {
        uid: [
            WebPushAddress(user_id=uid, key=address_key, endpoint=endpoint, p256dh=p256dh, auth=auth, scope=scope)
            for endpoint, p256dh, auth, address_key, scope in rows_for_user
        ]
        for uid, rows_for_user in rows.items()
    }
