"""`notification_service` - fan-out notifications + web push (FastAPI).

Vendored as `backend/notification_service/`, imported as `notification_service`. Nothing heavy is imported
eagerly beyond the router/installer; import the submodule you need (`from notification_service.public import
NotificationsFacade`, `from notification_service.registry import NotificationTypeSpec`). See README.md.
"""

from __future__ import annotations

from notification_service.install import install
from notification_service.routers import router

__all__ = ["install", "router"]
