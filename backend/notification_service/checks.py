"""Configuration checks (the Django `manage.py check` extension, tag `notifications`).

Two invariants, both Error level - a half-wired allowlist is either a channel nobody can ever reach or (for
web push) every subscriber getting 401'd the moment a send is attempted:

1. Every name in `NOTIFICATIONS_CHANNELS` names a *registered* `Channel` (a typo'd channel name fails
   loudly instead of silently sending nothing) and every allowlisted channel reports `is_configured()`.
2. When `"web_push"` is allowlisted: `VAPID_SUBJECT` names a `mailto:` or `https:` contact per RFC 8292 and
   the public key matches the private key.

Ids keep the Django namespace `notification_service.*` (E001-E004, W014).

Run them with `python -m notification_service.cli check` (exit code 1 on any error) and/or let
`install(app)` run them at startup (`check_on_startup`).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from notification_service.channels.registry import ChannelRegistry
from notification_service.channels.web_push.channel import WEB_PUSH_CHANNEL
from notification_service.errors import NotificationsConfigError
from notification_service.keys import assert_keypair_consistent
from notification_service.settings import NotificationsSettings


@dataclass(frozen=True, slots=True)
class CheckMessage:
    level: Literal["error", "warning"]
    id: str
    message: str
    hint: str = ""

    def __str__(self) -> str:
        text = f"{self.level.upper()} {self.id}: {self.message}"
        return f"{text}\n    HINT: {self.hint}" if self.hint else text


def check_notification_channels(settings: NotificationsSettings, channels: ChannelRegistry) -> list[CheckMessage]:
    """Every allowlisted channel name is registered and configured; a `"web_push"` allowlisting additionally
    requires a consistent, RFC-8292-shaped VAPID configuration."""
    messages: list[CheckMessage] = []
    allowlisted = list(settings.channels)
    registered = channels.all_channels()

    for name in allowlisted:
        channel = registered.get(name)
        if channel is None:
            messages.append(
                CheckMessage(
                    "error",
                    "notification_service.E001",
                    f"NOTIFICATIONS_CHANNELS names {name!r}, but no Channel is registered for it.",
                    "Register it at wiring time, or remove it from NOTIFICATIONS_CHANNELS.",
                )
            )
            continue
        if not channel.is_configured(settings):
            messages.append(
                CheckMessage(
                    "error",
                    "notification_service.E002",
                    f"Notification channel {name!r} is allowlisted in NOTIFICATIONS_CHANNELS but is not "
                    f"configured (requires_settings={channel.spec.requires_settings!r}).",
                    "Set the missing settings, or remove the channel from NOTIFICATIONS_CHANNELS.",
                )
            )

    if WEB_PUSH_CHANNEL in allowlisted:
        messages.extend(_check_web_push(settings))
    messages.extend(_check_presence_gate(settings, allowlisted))
    return messages


def _check_presence_gate(settings: NotificationsSettings, allowlisted: list[str]) -> list[CheckMessage]:
    """WARNING (not Error - a valid, deliberate posture) when the presence-suppression gate is inert: no
    channel named in `NOTIFICATIONS_PRESENCE_SUPPRESS_CHANNELS` is actually enabled. Never fires on the
    defaults (both lists are empty)."""
    suppress = list(settings.presence_suppress_channels)
    if not suppress or any(name in allowlisted for name in suppress):
        return []
    return [
        CheckMessage(
            "warning",
            "notification_service.W014",
            f"Presence suppression is configured for {suppress!r} (NOTIFICATIONS_PRESENCE_SUPPRESS_CHANNELS) "
            f"but NOTIFICATIONS_CHANNELS is {allowlisted!r} - none of those channels are enabled, so a "
            f"present recipient's push is never suppressed.",
            "Enable a channel from NOTIFICATIONS_PRESENCE_SUPPRESS_CHANNELS in NOTIFICATIONS_CHANNELS, or "
            "ignore this if presence suppression is not needed yet.",
        )
    ]


def _check_web_push(settings: NotificationsSettings) -> list[CheckMessage]:
    """RFC 8292 `VAPID_SUBJECT` shape + private/public keypair consistency."""
    messages: list[CheckMessage] = []
    subject = (settings.vapid_subject or "").strip()
    if not (subject.startswith("mailto:") or subject.startswith("https:")):
        messages.append(
            CheckMessage(
                "error",
                "notification_service.E003",
                "VAPID_SUBJECT must start with 'mailto:' or 'https:' (RFC 8292) when 'web_push' is allowlisted "
                "in NOTIFICATIONS_CHANNELS.",
                "Set VAPID_SUBJECT to e.g. 'mailto:ops@example.com'.",
            )
        )
    try:
        assert_keypair_consistent(settings.vapid_private_key.get_secret_value(), settings.vapid_public_key)
    except NotificationsConfigError as exc:
        # The exception's own contract guarantees the message never contains the private scalar.
        messages.append(CheckMessage("error", "notification_service.E004", str(exc)))
    return messages


def raise_on_errors(messages: list[CheckMessage]) -> None:
    errors = [m for m in messages if m.level == "error"]
    if errors:
        raise NotificationsConfigError("notification_service configuration errors:\n" + "\n".join(str(m) for m in errors))
