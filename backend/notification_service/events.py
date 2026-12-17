"""Events this package publishes (typed frozen dataclasses; delivered after commit via `rt.events`).

Django published nothing on its event bus (realtime goes through the publisher seam); these are additive
conveniences for host subscribers.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class NotificationsDispatched:
    """One `dispatch*` call landed rows (`landed_ids`) and/or bumped existing grouped rows (`coalesced_ids`)."""

    type: str
    landed_ids: tuple[UUID, ...]
    coalesced_ids: tuple[UUID, ...]


@dataclass(frozen=True)
class NotificationRead:
    user_id: UUID
    notification_id: UUID


@dataclass(frozen=True)
class AllNotificationsRead:
    user_id: UUID
    updated: int
