"""NotificationTypeSpec registrations for ttylog BBS events."""

from __future__ import annotations

from notification_service.registry import NotificationTypeSpec

TYPE_REPLY = "bbs.reply"
TYPE_MENTION = "bbs.mention"
TYPE_FOLLOW = "bbs.follow"
TYPE_LIKE = "bbs.like"

BBS_NOTIFICATION_TYPES: tuple[NotificationTypeSpec, ...] = (
    NotificationTypeSpec(type=TYPE_REPLY, group="social"),
    NotificationTypeSpec(type=TYPE_MENTION, group="social"),
    NotificationTypeSpec(type=TYPE_FOLLOW, group="social"),
    NotificationTypeSpec(type=TYPE_LIKE, group="social"),
)
