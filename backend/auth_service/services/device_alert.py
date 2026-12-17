"""New-device login alert - "is this new?" detection + the per-user delivery rate limit.

A session is "new" when no PRIOR session of the same user matches device_type + browser family +
OS family + IP network (/24 v4, /48 v6). Versions are ignored (auto-updates must not alert);
missing IP data on either side is skipped, never a mismatch. A user's first-ever login never
alerts. The rate limit is per user per window and falls OPEN (alert is sent) on a cache outage:
on an outage prefer the action that protects the user.
"""

from __future__ import annotations

import ipaddress

from auth_service.cache_keys import new_device_alert_counter_key
from auth_service.context import ServiceContext
from auth_service.models import Session
from auth_service.uow import AuthUoW

_IPV4_PREFIX = 24
_IPV6_PREFIX = 48


def _network_key(ip: str) -> str | None:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return None
    prefix = _IPV4_PREFIX if addr.version == 4 else _IPV6_PREFIX
    return str(ipaddress.ip_network(f"{addr}/{prefix}", strict=False))


def _same_network(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return True
    na, nb = _network_key(a), _network_key(b)
    if na is None or nb is None:
        return True
    return na == nb


def _fingerprint_matches(candidate: Session, session: Session) -> bool:
    return (
        candidate.device_type == session.device_type
        and candidate.browser == session.browser
        and candidate.os == session.os
        and _same_network(candidate.ip_address, session.ip_address)
    )


async def is_new_device(uow: AuthUoW, session: Session) -> bool:
    """``False`` both for a matching prior fingerprint and for "no prior session at all"."""
    if not await uow.sessions.has_prior_for_user(session.user_id, exclude_session_id=session.id):
        return False
    candidates = await uow.sessions.list_prior_matching(
        session.user_id,
        exclude_session_id=session.id,
        device_type=session.device_type,
        browser=session.browser,
        os=session.os,
    )
    return not any(_fingerprint_matches(c, session) for c in candidates)


async def alert_allowed(ctx: ServiceContext, user_id: str) -> bool:
    cfg = ctx.settings.new_device_alert
    new_value = await ctx.cache.seed_and_incr(new_device_alert_counter_key(str(user_id)), int(cfg.window_minutes) * 60)
    if new_value is None:
        return True
    return new_value <= int(cfg.max_per_window)
