"""Request metadata for ``Session`` rows: client IP + parsed User-Agent."""

from __future__ import annotations

from dataclasses import dataclass

from starlette.requests import HTTPConnection
from user_agents import parse as parse_ua

from core.net import resolve_client_ip


@dataclass(frozen=True)
class RequestMeta:
    """Snapshot of a client request used to populate ``Session`` rows."""

    ip_address: str | None
    user_agent: str
    device_type: str
    browser: str
    browser_version: str
    os: str
    os_version: str


def parse_user_agent(ua_string: str) -> tuple[str, str, str, str, str]:
    ua = parse_ua(ua_string or "")
    if ua.is_mobile:
        device_type = "mobile"
    elif ua.is_tablet:
        device_type = "tablet"
    elif ua.is_pc:
        device_type = "desktop"
    elif ua.is_bot:
        device_type = "bot"
    else:
        device_type = "unknown"
    return (
        device_type,
        (ua.browser.family or "")[:64],
        (ua.browser.version_string or "")[:64],
        (ua.os.family or "")[:64],
        (ua.os.version_string or "")[:64],
    )


def extract_request_meta(conn: HTTPConnection) -> RequestMeta:
    """IP via core's trusted-proxy resolution (``CORE_TRUSTED_PROXIES``) - NOT a blind first
    ``X-Forwarded-For`` entry like the Django helper - plus the parsed User-Agent."""
    ua_string = conn.headers.get("user-agent", "") or ""
    device_type, browser, browser_version, os_, os_version = parse_user_agent(ua_string)
    return RequestMeta(
        ip_address=resolve_client_ip(conn),
        user_agent=ua_string[:512],
        device_type=device_type,
        browser=browser,
        browser_version=browser_version,
        os=os_,
        os_version=os_version,
    )
