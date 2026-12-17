"""Repository Protocols (services depend on these) and the plain data carried across them."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, time
from typing import Any, Protocol
from uuid import UUID

from core.models import uuid7
from core.pagination import PageParams
from notification_service.models import DeliveryAttempt, Notification, NotificationPreference, WebPushSubscription


@dataclass(frozen=True, slots=True)
class NotificationDraft:
    """One row-to-be for `NotificationRepository.bulk_insert`.

    Each draft carries its OWN rendered copy (a fan-out across three languages writes three different
    title/body sets) and its own client-side `id` (uuid7), generated at construction so the caller can
    tell which drafts landed and which were suppressed by the dedup unique index.
    """

    recipient_id: UUID
    type: str
    title: str
    body: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    target_type: str | None = None
    target_id: UUID | None = None
    in_app: bool = True
    dedup_key: str | None = None
    group_key: str | None = None
    language: str = ""
    id: UUID = field(default_factory=uuid7)


@dataclass(frozen=True, slots=True)
class NotificationFilter:
    """The list endpoint's django-filter FilterSet: `is_read`, `unread_only`, `type`."""

    is_read: bool | None = None
    unread_only: bool = False
    type: str | None = None


class NotificationRepository(Protocol):
    async def page_for_user(
        self, user_id: UUID, flt: NotificationFilter, params: PageParams
    ) -> tuple[list[Notification], int, PageParams]: ...
    async def page_all(
        self, flt: NotificationFilter, params: PageParams
    ) -> tuple[list[Notification], int, PageParams]: ...
    async def get_for_user(self, user_id: UUID, notification_id: UUID) -> Notification | None: ...
    async def get_by_id(self, notification_id: UUID) -> Notification | None: ...
    async def get_by_dedup_key(self, recipient_id: UUID, dedup_key: str) -> Notification | None: ...
    async def unread_snapshot_for_user(self, user_id: UUID, *, limit: int) -> tuple[list[Notification], int]: ...
    async def bulk_insert(self, drafts: Sequence[NotificationDraft]) -> list[Notification]: ...
    async def coalesce_into_open_group(
        self,
        *,
        recipient_id: UUID,
        group_key: str,
        title: str,
        body: str,
        data: dict[str, Any],
        target_type: str | None,
        target_id: UUID | None,
        language: str,
    ) -> Notification | None: ...
    async def for_delivery(self, notification_ids: Sequence[UUID]) -> list[Notification]: ...
    async def types_for(self, notification_ids: Sequence[UUID]) -> dict[UUID, str]: ...
    async def mark_read(self, notification: Notification) -> Notification: ...
    async def mark_all_read_for_user(self, user_id: UUID) -> int: ...


class NotificationPreferenceRepository(Protocol):
    async def get_for_user(self, user_id: UUID) -> NotificationPreference | None: ...
    async def get_for_users(self, user_ids: Iterable[UUID]) -> dict[UUID, NotificationPreference]: ...
    async def save(
        self,
        *,
        user_id: UUID,
        version: int,
        channels: dict[str, Any] | None = None,
        channel_master: dict[str, Any] | None = None,
        quiet_hours_enabled: bool | None = None,
        quiet_hours_start: time | None = None,
        quiet_hours_end: time | None = None,
        timezone_name: str | None = None,
        language: str | None = None,
        default_timezone: str = "UTC",
    ) -> NotificationPreference: ...


class WebPushSubscriptionRepository(Protocol):
    async def get_by_address_key(self, address_key: str) -> WebPushSubscription | None: ...
    async def list_for_user(self, user_id: UUID) -> list[WebPushSubscription]: ...
    async def upsert(
        self,
        *,
        user_id: UUID,
        endpoint: str,
        address_key: str,
        p256dh: str,
        auth: str,
        application_server_key: str,
        scope: str,
        user_agent: str,
    ) -> tuple[WebPushSubscription, bool]: ...
    async def delete_by_address_key(self, address_key: str, user_id: UUID | None = None) -> int: ...
    async def delete_for_user(self, user_id: UUID, subscription_id: UUID) -> int: ...
    async def resolve_for_users(
        self, user_ids: Iterable[UUID]
    ) -> dict[UUID, list[tuple[str, str, str, str, str]]]: ...


class DeliveryAttemptRepository(Protocol):
    async def record_many(self, rows: Sequence[DeliveryAttempt]) -> None: ...
    async def dead_letters(
        self,
        *,
        attempt_ids: Sequence[UUID] | None = None,
        channel: str | None = None,
        since: datetime | None = None,
        limit: int,
    ) -> list[DeliveryAttempt]: ...
    async def mark_replayed(self, attempt_ids: Sequence[UUID], *, at: datetime) -> int: ...
    async def prune(
        self, *, ordinary_before: datetime, deadletter_before: datetime, batch_size: int
    ) -> tuple[int, int]: ...
