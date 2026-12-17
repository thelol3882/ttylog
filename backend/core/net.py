"""Client-IP resolution behind trusted reverse proxies (same trust model as the Django side).

* `debug`: trust the first X-Forwarded-For entry (local dev).
* no trusted proxies configured: FAIL SAFE - use the TCP peer, ignore forwarded headers.
* peer not in trusted proxies: use the peer.
* peer trusted: prefer a valid CF-Connecting-IP, else walk X-Forwarded-For from the RIGHT and
  return the first hop that is not itself a trusted proxy.

Run uvicorn with `--no-proxy-headers` (or an empty `--forwarded-allow-ips`) so the ASGI peer
address is the real TCP peer; core does the header handling.
"""

from __future__ import annotations

import ipaddress
import logging
from collections.abc import Mapping
from functools import lru_cache
from typing import Any

from core.config import CoreSettings, get_core_settings

logger = logging.getLogger("core.net")

type _Net = ipaddress.IPv4Network | ipaddress.IPv6Network
type _Addr = ipaddress.IPv4Address | ipaddress.IPv6Address


def _parse_trusted(raw: tuple[str, ...]) -> tuple[list[_Net], list[_Addr]]:
    nets: list[_Net] = []
    addrs: list[_Addr] = []
    for item in raw:
        token = (item or "").strip()
        if not token:
            continue
        try:
            if "/" in token:
                nets.append(ipaddress.ip_network(token, strict=False))
            else:
                addrs.append(ipaddress.ip_address(token))
        except ValueError:
            logger.warning("net.trusted_proxies.invalid_entry", extra={"entry": token})
    return nets, addrs


def _trusted(addr: str, nets: list[_Net], addrs: list[_Addr]) -> bool:
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return False
    return ip in addrs or any(ip in n for n in nets)


def _valid_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True


@lru_cache(maxsize=1)
def _warn_unset_in_prod() -> None:
    logger.warning(
        "net.trusted_proxies.unset_in_production: CORE_TRUSTED_PROXIES is empty while CORE_DEBUG is off; "
        "forwarded headers are NOT trusted and the client IP is the TCP peer."
    )


def resolve_client_ip_from(
    remote_addr: str | None,
    headers: Mapping[str, str],
    *,
    trusted_proxies: tuple[str, ...] | list[str] = (),
    debug: bool = False,
) -> str | None:
    """Pure function. `headers` keys must be lower-case."""
    remote = remote_addr or ""
    forwarded = headers.get("x-forwarded-for", "") or ""
    if debug:
        if forwarded:
            return forwarded.split(",")[0].strip() or None
        return remote or None
    if not trusted_proxies:
        _warn_unset_in_prod()
        return remote or None
    nets, addrs = _parse_trusted(tuple(trusted_proxies))
    if not _trusted(remote, nets, addrs):
        return remote or None
    cf = (headers.get("cf-connecting-ip", "") or "").strip()
    if cf and _valid_ip(cf):
        return cf
    if forwarded:
        hops = [h.strip() for h in forwarded.split(",") if h.strip()]
        for hop in reversed(hops):
            if not _trusted(hop, nets, addrs):
                return hop
        if hops:
            return hops[-1]
    return remote or None


def lower_headers(pairs: Any) -> dict[str, str]:
    """Header pairs -> {lower-name: value}; repeated headers are joined with "," (so several
    `X-Forwarded-For` lines behave like one comma-separated line)."""
    out: dict[str, str] = {}
    for k, v in pairs:
        k = k.lower()
        out[k] = f"{out[k]},{v}" if k in out else v
    return out


def resolve_client_ip(request: Any, settings: CoreSettings | None = None) -> str | None:
    """From a Starlette `Request`/`HTTPConnection` (anything with `.client.host` and `.headers`)."""
    s = settings or get_core_settings()
    client = getattr(request, "client", None)
    headers = lower_headers(request.headers.items())
    return resolve_client_ip_from(
        client.host if client else None, headers, trusted_proxies=s.trusted_proxies, debug=s.debug
    )
