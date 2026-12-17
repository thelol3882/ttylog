"""Sign in with Apple identity-token verification (RS256 via Apple's JWKS, PyJWT).

FAIL-CLOSED: if the JWKS cannot be fetched or the signature cannot be checked, ``verify`` raises
``UnauthorizedError`` - it never falls back to accepting the token.

``APPLE_OAUTH_CLIENT_IDS`` lists every accepted audience: the native app's Bundle ID AND the web
flow's Services ID (one product, two structurally different ``aud`` values).

``email_verified`` / ``is_private_email`` arrive as JSON booleans in some issuances and as the
STRINGS ``"true"``/``"false"`` in others; ``bool("false")`` is ``True``, which would turn an
unverified claim into an account-takeover via the email auto-link path. ``_as_bool`` compares text.

``full_name`` is NEVER available from the identity token (Apple returns the name only in the
client-side authorization response, the very first time): the client must capture it itself.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import jwt

from core.errors import BadRequestError, UnauthorizedError

from auth_service.errors import AuthErrorCode as C
from auth_service.settings import AuthSettings
from auth_service.social.base import SocialIdentity, SocialProvider

logger = logging.getLogger(__name__)

_APPLE_ISSUER = "https://appleid.apple.com"
_APPLE_JWKS_URL = "https://appleid.apple.com/auth/keys"
_JWKS_CACHE_LIFESPAN_SECONDS = 3600

_jwk_client: jwt.PyJWKClient | None = None


def _get_jwk_client() -> jwt.PyJWKClient:
    """Process-wide lazily created JWKS client (cache hit/miss is fail-closed by construction)."""
    global _jwk_client
    if _jwk_client is None:
        _jwk_client = jwt.PyJWKClient(_APPLE_JWKS_URL, lifespan=_JWKS_CACHE_LIFESPAN_SECONDS)
    return _jwk_client


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() == "true"
    return bool(value)


class AppleProvider(SocialProvider):
    id = "apple"
    display_name = "Apple"
    email_trust = "verified"

    async def verify(self, credential: str, settings: AuthSettings) -> SocialIdentity:
        client_ids = list(settings.apple_oauth_client_ids)
        if not client_ids:
            raise BadRequestError("Apple Sign In is not configured on this server.", code=C.PROVIDER_NOT_CONFIGURED)
        try:
            signing_key = await asyncio.to_thread(_get_jwk_client().get_signing_key_from_jwt, credential)
        except jwt.PyJWTError as exc:
            logger.warning("social.apple.jwks_unavailable", extra={"reason": str(exc)})
            raise UnauthorizedError("Unable to verify Apple token signature.", code=C.INVALID_SOCIAL_TOKEN) from exc
        try:
            claims: dict[str, Any] = jwt.decode(
                credential,
                signing_key.key,
                algorithms=["RS256"],
                audience=client_ids,
                issuer=_APPLE_ISSUER,
                options={"require": ["exp", "iat", "sub", "iss"]},
            )
        except jwt.PyJWTError as exc:
            logger.info("social.apple.token_invalid", extra={"reason": str(exc)})
            raise UnauthorizedError("Invalid or expired Apple token.", code=C.INVALID_SOCIAL_TOKEN) from exc

        email = claims.get("email") or ""  # Apple omits it on repeat sign-ins
        raw = dict(claims)
        raw["is_private_email"] = _as_bool(claims.get("is_private_email", False))
        return SocialIdentity(
            provider=self.id,
            sub=claims["sub"],
            email=email,
            email_verified=_as_bool(claims.get("email_verified", False)),
            full_name="",
            raw=raw,
        )
