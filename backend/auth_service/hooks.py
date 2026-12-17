"""Host-provided delivery hooks (Django's ``AUTH_OTP_SENDER`` & co.).

auth never sends mail/SMS itself and does NOT import the messaging package: the host wires small
async callables (``Protocol`` types below) - e.g. thin adapters over ``messaging``'s providers.
An unset hook logs a warning at delivery time and no-ops (never fails the request).
"""

from __future__ import annotations

import logging
import secrets
import string
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Protocol

logger = logging.getLogger(__name__)


class OtpSender(Protocol):
    async def __call__(self, channel: str, recipient: str, code: str, lang: str) -> None:
        """``channel`` is ``"email"`` or ``"phone"``."""


class ResetEmailSender(Protocol):
    async def __call__(self, email: str, code: str, lang: str) -> None: ...


class TempPasswordSender(Protocol):
    async def __call__(self, email: str, temp_password: str, lang: str) -> None: ...


class SecurityAlertSender(Protocol):
    async def __call__(self, payload: dict[str, Any]) -> None:
        """payload: reason ("new_device" | "impossible_travel"), user_id, device_type, browser, os,
        ip_address ("" if unknown), occurred_at (ISO 8601 UTC); plus country/city ONLY for
        reason == "impossible_travel". Never contains a token or session id."""


def default_temp_password() -> str:
    """12-char random alphanumeric (Django's default ``generate_temp_password``)."""
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(12))


@dataclass
class AuthHooks:
    send_otp: OtpSender | None = None
    send_password_reset: ResetEmailSender | None = None
    send_temp_password: TempPasswordSender | None = None
    send_security_alert: SecurityAlertSender | None = None
    #: ``AUTH_GENERATE_TEMP_PASSWORD``: () -> str. Defaults to ``default_temp_password``.
    generate_temp_password: Callable[[], str] = default_temp_password


Awaitable  # re-exported for type hints in host code
