"""RBAC permission catalog owned by notification_service (CONTRACT.md §3.2).

Default namespace claim: app label minus `_service` = `notification`. Own-notification self-service carries
no permission (CONTRACT.md Q1). The default `NotificationHooks.permission_check` has no per-permission axis
and just requires an admin role; a host wires its RBAC check there.
"""

from __future__ import annotations

from typing import Final


class NotificationPermissions:
    VIEW_ALL: Final = "notification.view_all"
    DISPATCH: Final = "notification.dispatch"


PERMISSIONS = [
    (
        NotificationPermissions.VIEW_ALL,
        "View all notifications",
        "Admin list/detail across every user (own notifications stay ownership-scoped).",
    ),
    (NotificationPermissions.DISPATCH, "Dispatch notifications"),
]
