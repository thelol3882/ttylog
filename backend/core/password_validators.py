"""Have I Been Pwned breached-password check via k-anonymity (async, FAIL-OPEN).

Only the first 5 hex chars of the SHA-1 ever leave the process. Any HIBP/network failure means
"no opinion" (logged); other password rules still apply. A cache outage means "ask HIBP",
never "skip the check".
"""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import re
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
from collections.abc import Collection, Mapping

import httpx

from core.cache import Cache, cache_failures
from core.config import CoreSettings, get_core_settings
from core.errors import ValidationError

logger = logging.getLogger(__name__)

HIBP_RANGE_URL = "https://api.pwnedpasswords.com/range/{prefix}"
_CACHE_PREFIX = "pwned_pw:range:"
HELP_TEXT = "This password has appeared in a known data breach and can't be used. Please choose a different password."


async def _fetch_range(prefix: str, settings: CoreSettings, client: httpx.AsyncClient | None) -> dict[str, int] | None:
    url = HIBP_RANGE_URL.format(prefix=prefix)
    try:
        if client is not None:
            response = await client.get(url, timeout=settings.pwned_check_timeout)
        else:
            async with httpx.AsyncClient() as c:
                response = await c.get(url, timeout=settings.pwned_check_timeout)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        logger.warning("auth.pwned_password.hibp_request_failed", extra={"prefix": prefix, "error": str(exc)})
        return None
    suffixes: dict[str, int] = {}
    for line in response.text.splitlines():
        raw_suffix, _, raw_count = line.partition(":")
        raw_suffix = raw_suffix.strip()
        if not raw_suffix:
            continue
        try:
            suffixes[raw_suffix] = int(raw_count.strip())
        except ValueError:
            continue
    return suffixes


async def breach_count(
    password: str,
    *,
    cache: Cache | None = None,
    client: httpx.AsyncClient | None = None,
    settings: CoreSettings | None = None,
) -> int | None:
    """Times `password` appears in the corpus; None = check unavailable (caller fails open)."""
    s = settings or get_core_settings()
    sha1 = hashlib.sha1(password.encode(), usedforsecurity=False).hexdigest().upper()
    prefix, suffix = sha1[:5], sha1[5:]
    suffixes: dict[str, int] | None = None
    if cache is not None:
        try:
            cached = await cache.get(_CACHE_PREFIX + prefix)
            loaded = json.loads(cached) if cached else None
            suffixes = loaded if isinstance(loaded, dict) else None
        except (*cache_failures(), ValueError):
            logger.warning("auth.pwned_password.cache_read_failed", extra={"prefix": prefix})
    if suffixes is None:
        suffixes = await _fetch_range(prefix, s, client)
        if suffixes is None:
            return None
        if cache is not None:
            try:
                await cache.set(_CACHE_PREFIX + prefix, json.dumps(suffixes), s.pwned_check_cache_ttl)
            except cache_failures():
                logger.warning("auth.pwned_password.cache_write_failed", extra={"prefix": prefix})
    return suffixes.get(suffix, 0)


async def assert_password_not_pwned(
    password: str,
    *,
    cache: Cache | None = None,
    client: httpx.AsyncClient | None = None,
    settings: CoreSettings | None = None,
) -> None:
    """Raise core ValidationError(code="password_pwned") if breached; otherwise return."""
    s = settings or get_core_settings()
    if not s.pwned_check_enabled:
        return
    count = await breach_count(password, cache=cache, client=client, settings=s)
    if count is None:
        return  # fail open
    if count >= s.pwned_check_threshold:
        raise ValidationError(HELP_TEXT, code="password_pwned", details={"count": count})


# --- full policy: Django's AUTH_PASSWORD_VALIDATORS + HIBP in one call -----------------

_COMMON_FILE = Path(__file__).parent / "data" / "common-passwords.txt.gz"


@lru_cache(maxsize=1)
def common_passwords_set() -> frozenset[str]:
    """Django's 20k common-passwords list (data/common-passwords.txt.gz, BSD), loaded on first use."""
    with gzip.open(_COMMON_FILE, "rt", encoding="utf-8") as fh:
        return frozenset(line.strip() for line in fh)


def _exceeds_maximum_length_ratio(password: str, max_similarity: float, value: str) -> bool:
    """Django's shortcut: skip a tiny attribute part inside a long password (cheap pre-filter)."""
    pwd_len = len(password)
    return pwd_len >= 10 * len(value) and len(value) < max_similarity / 2 * pwd_len


def _similar_attr(password: str, value: str, max_similarity: float = 0.7) -> bool:
    """UserAttributeSimilarityValidator: password vs the value and each non-word-separated part of it."""
    pw, v = password.lower(), value.lower()
    for part in [*re.split(r"\W+", v), v]:
        if _exceeds_maximum_length_ratio(pw, max_similarity, part):
            continue
        if SequenceMatcher(a=pw, b=part).quick_ratio() >= max_similarity:
            return True
    return False


async def validate_password(
    password: str,
    *,
    user_attrs: Mapping[str, str | None] | None = None,
    common_passwords: Collection[str] | None = None,
    cache: Cache | None = None,
    client: httpx.AsyncClient | None = None,
    settings: CoreSettings | None = None,
) -> None:
    """Django `validate_password` equivalent: minimum length (`CORE_PASSWORD_MIN_LENGTH`, 8), common
    password, entirely numeric, similarity to `user_attrs` (e.g. {"username": ..., "email": ...}), and
    the HIBP breach check (fail-open). All messages are joined into ONE
    `ValidationError(" ".join(msgs), code="password_too_weak")` - what auth's services raise today."""
    s = settings or get_core_settings()
    msgs: list[str] = []
    if len(password) < s.password_min_length:
        msgs.append(f"This password is too short. It must contain at least {s.password_min_length} characters.")
    if password.lower().strip() in (common_passwords_set() if common_passwords is None else common_passwords):
        msgs.append("This password is too common.")
    if password.isdigit():
        msgs.append("This password is entirely numeric.")
    for label, value in (user_attrs or {}).items():  # label = verbose name, e.g. "email address"
        if value and isinstance(value, str) and _similar_attr(password, value):
            msgs.append(f"The password is too similar to the {label.replace('_', ' ')}.")
            # Django raises on the FIRST similar attribute only
            break
    if s.pwned_check_enabled:
        count = await breach_count(password, cache=cache, client=client, settings=s)
        if count is not None and count >= s.pwned_check_threshold:
            msgs.append(HELP_TEXT)
    if msgs:
        raise ValidationError(" ".join(msgs), code="password_too_weak")
