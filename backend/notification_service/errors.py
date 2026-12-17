"""Package errors. All HTTP-facing failures reuse core codes (`not_found`, `conflict`, `validation_error`,
`throttled`, ...), exactly like the Django version, so no new wire code is introduced."""

from __future__ import annotations

from enum import StrEnum


class NotificationErrorCode(StrEnum):
    """Codes owned by this package. None: the Django package raised only core codes."""


class NotificationsConfigError(RuntimeError):
    """Misconfiguration (the Django `ImproperlyConfigured`): e.g. `dispatch_role` without a role resolver."""
