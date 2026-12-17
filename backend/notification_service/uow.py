"""Unit of Work for the notifications domain: one per service method, `commit()` explicit."""

from __future__ import annotations

from typing import Protocol, Self

from sqlalchemy.ext.asyncio import AsyncSession

from core.uow import SqlUnitOfWork
from notification_service.repositories.protocols import (
    DeliveryAttemptRepository,
    NotificationPreferenceRepository,
    NotificationRepository,
    WebPushSubscriptionRepository,
)
from notification_service.repositories.sql import (
    SqlDeliveryAttemptRepository,
    SqlNotificationPreferenceRepository,
    SqlNotificationRepository,
    SqlWebPushSubscriptionRepository,
)


class NotificationsUoW(Protocol):
    notifications: NotificationRepository
    preferences: NotificationPreferenceRepository
    subscriptions: WebPushSubscriptionRepository
    ledger: DeliveryAttemptRepository

    async def __aenter__(self) -> Self: ...
    async def __aexit__(self, *exc: object) -> None: ...
    async def commit(self) -> None: ...


class SqlNotificationsUoW(SqlUnitOfWork):
    notifications: NotificationRepository
    preferences: NotificationPreferenceRepository
    subscriptions: WebPushSubscriptionRepository
    ledger: DeliveryAttemptRepository

    def _init_repositories(self, session: AsyncSession) -> None:
        self.notifications = SqlNotificationRepository(session)
        self.preferences = SqlNotificationPreferenceRepository(session)
        self.subscriptions = SqlWebPushSubscriptionRepository(session)
        self.ledger = SqlDeliveryAttemptRepository(session)
