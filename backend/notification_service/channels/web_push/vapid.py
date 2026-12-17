"""`VapidAuthorizer`: signs our own VAPID (RFC 8292) JWT with `py_vapid` and hands `send.py` a ready
`Authorization` header, cached per (origin, public-key fingerprint).

We sign ourselves rather than letting `pywebpush.webpush()` sign (`vapid_claims=None` at the call site):
`webpush()` MUTATES the claims dict it is handed and stamps `aud` onto it only when the key is falsy.
A fan-out iterates many origins in one loop (Chrome + Firefox + Safari on three push-service origins), and
one reused claims dict would send the FIRST origin's `aud` to every later origin - a 401/403 from every
non-first browser family. Claims are therefore built fresh per signature.
"""

from __future__ import annotations

import hashlib
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

from py_vapid import Vapid

#: RFC 8292 §2: `exp` must be within 24h of signing. 12h matches pywebpush's own default lifetime.
_TOKEN_LIFETIME_S: Final[int] = 12 * 3600

#: Re-sign once less than this much of the lifetime remains (after 6h). RFC 8292 §5 encourages token reuse
#: so the push service can cache validation; Apple: "Don't refresh your JWT more frequently than once per
#: hour". ECDSA signing is randomized, so re-signing per send would present N distinct tokens to one origin.
_REFRESH_MARGIN_S: Final[int] = 6 * 3600


@dataclass(frozen=True, slots=True)
class _CachedHeader:
    header: str
    signed_at: float


class VapidAuthorizer:
    def __init__(self, get_settings: Callable[[], Any]) -> None:
        self._get_settings = get_settings
        self._lock = threading.Lock()
        # Keyed on (origin, sha256(VAPID_PUBLIC_KEY)[:16]): a key rotation invalidates exactly the entries
        # signed under the old key, with no separate invalidation call.
        self._cache: dict[tuple[str, str], _CachedHeader] = {}

    def _sign(self, origin: str) -> str:
        """Sign a FRESH JWT for *origin*, right now. `Vapid.from_string` decodes the unpadded base64url
        PKCS#8 DER private key directly. RFC 8292 §3.2 requires the signing key to differ from the ECDH key
        encrypting the body: pywebpush generates a fresh ephemeral ECDH keypair per message."""
        s = self._get_settings()
        vapid = Vapid.from_string(s.vapid_private_key.get_secret_value())
        claims = {"sub": s.vapid_subject, "aud": origin, "exp": int(time.time()) + _TOKEN_LIFETIME_S}
        return vapid.sign(claims)["Authorization"]

    def authorization_header(self, origin: str) -> str:
        """The `Authorization` header for a push POST to *origin* (`scheme://netloc`, no trailing slash:
        `py_vapid` rejects `https://fcm.googleapis.com/` locally)."""
        fingerprint = hashlib.sha256(self._get_settings().vapid_public_key.encode("utf-8")).hexdigest()[:16]
        key = (origin, fingerprint)
        now = time.time()
        with self._lock:
            cached = self._cache.get(key)
            if cached is not None and (now - cached.signed_at) < (_TOKEN_LIFETIME_S - _REFRESH_MARGIN_S):
                return cached.header
            header = self._sign(origin)
            self._cache[key] = _CachedHeader(header=header, signed_at=now)
            return header

    def reset_cache(self) -> None:
        """Test-only: force the next call to re-sign."""
        with self._lock:
            self._cache.clear()
