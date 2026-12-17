"""Shared pytest fixtures for ttylog backend tests."""

from __future__ import annotations

import os
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from auth_service.settings import AuthSettings, get_auth_settings  # noqa: E402
from core.cache import MemoryCache  # noqa: E402
from core.config import CoreSettings, reset_core_settings  # noqa: E402
from core.testing import async_client, sqlite_session_factory  # noqa: E402
from notification_service.settings import get_notifications_settings  # noqa: E402
from ttylog.config import TtylogSettings, get_ttylog_settings  # noqa: E402
from ttylog.main import create_app  # noqa: E402
from ws_gateway.broadcast import InMemoryBroadcast  # noqa: E402
from ws_gateway.push import reset_default_publisher  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_settings() -> AsyncIterator[None]:
    os.environ.setdefault("AUTH_JWT_SECRET", "test-only-jwt-secret-of-at-least-32-chars")
    os.environ.setdefault("AUTH_PASSWORD_HASH_ITERATIONS", "1000")
    os.environ.setdefault("CORE_DEBUG", "true")
    os.environ.setdefault("CORE_PWNED_CHECK_ENABLED", "false")
    reset_core_settings()
    get_auth_settings.cache_clear()
    get_notifications_settings.cache_clear()
    get_ttylog_settings.cache_clear()
    reset_default_publisher()
    yield
    reset_core_settings()
    get_auth_settings.cache_clear()
    get_notifications_settings.cache_clear()
    get_ttylog_settings.cache_clear()
    reset_default_publisher()


@pytest.fixture
async def app():
    async with sqlite_session_factory() as factory:
        core_settings = CoreSettings(
            debug=True,
            secret_key="test-core-secret-key-32-characters-min",
            pwned_check_enabled=False,
        )
        ttylog_settings = TtylogSettings(
            base_domain="ttylog.test",
            base_scheme="https",
            public_web_port=443,
            email_domain="ttylog.local",
            outbox_mode="inline",
        )
        application = create_app(
            core_settings=core_settings,
            ttylog_settings=ttylog_settings,
            session_factory=factory,
            cache=MemoryCache(),
            ws_backend=InMemoryBroadcast(),
        )
        application.state.auth_settings = AuthSettings(
            jwt_secret="test-only-jwt-secret-of-at-least-32-chars",
            password_hash_iterations=1000,
        )
        yield application


@pytest.fixture
async def client(app):
    async with async_client(app) as c:
        yield c
