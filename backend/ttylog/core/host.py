"""Pure Host/subdomain and User-Agent parsing utilities."""

from __future__ import annotations

import re

_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?$")


def strip_port(host: str) -> str:
    value = host.strip().lower()
    if value.startswith("["):
        end = value.find("]")
        return value[1:end] if end != -1 else value
    return value.split(":", 1)[0]


def extract_subdomain(host: str | None, base_domain: str) -> str | None:
    """Return the first subdomain label for `<nick>.<base_domain>`, or None on root/www/IP."""
    if not host:
        return None
    hostname = strip_port(host)
    base = strip_port(base_domain)
    if not hostname or not base or hostname == base:
        return None
    suffix = f".{base}"
    if not hostname.endswith(suffix):
        return None
    sub = hostname[: -len(suffix)]
    if not sub or "." in sub or sub == "www":
        return None
    if not _LABEL_RE.match(sub):
        return None
    return sub


def is_curl_user_agent(user_agent: str | None) -> bool:
    if not user_agent:
        return False
    return user_agent.strip().lower().startswith("curl/")


def build_profile_url(
    nick: str,
    *,
    base_domain: str,
    scheme: str,
    web_port: int | None,
) -> str:
    default_port = 443 if scheme == "https" else 80
    port_part = f":{web_port}" if web_port and web_port != default_port else ""
    return f"{scheme}://{nick}.{base_domain}{port_part}"
