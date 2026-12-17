"""Typed events published by auth (frozen dataclasses; delivered after the request succeeded).

Django used ``EventBus.emit("auth.new_device_login", ...)`` strings and Celery tasks; here each
event is a dataclass. Delivery-style events (OTP / reset / temp-password codes) are consumed by
the package's own background subscribers, which call the host's ``AuthHooks`` senders.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

from auth_service.constants import SECURITY_ALERT_REASON_NEW_DEVICE


@dataclass(frozen=True)
class NewDeviceLogin:
    """``auth.new_device_login`` - also re-published with reason=impossible_travel."""

    user_id: UUID
    session_id: UUID
    reason: str = SECURITY_ALERT_REASON_NEW_DEVICE


@dataclass(frozen=True)
class SessionIssued:
    """``auth.session_issued`` - every login; drives geo enrichment + impossible-travel."""

    session_id: UUID


@dataclass(frozen=True)
class OtpIssued:
    channel: str  # "email" | "phone"
    recipient: str
    code: str = field(repr=False)
    lang: str = "en"


@dataclass(frozen=True)
class PasswordResetCodeIssued:
    email: str
    code: str = field(repr=False)
    lang: str = "en"


@dataclass(frozen=True)
class AdminTempPasswordIssued:
    email: str
    temp_password: str = field(repr=False)
    lang: str = "en"


# --- staff lifecycle (``staff.*`` in Django) ----------------------------------------------
@dataclass(frozen=True)
class StaffUserCreated:
    actor_id: UUID
    user_id: UUID
    email: str
    roles: list[str]
    send_invite: bool


@dataclass(frozen=True)
class StaffRolesUpdated:
    actor_id: UUID
    user_id: UUID
    before_roles: list[str]
    after_roles: list[str]


@dataclass(frozen=True)
class StaffUserDeactivated:
    actor_id: UUID
    user_id: UUID


@dataclass(frozen=True)
class StaffUserActivated:
    actor_id: UUID
    user_id: UUID
