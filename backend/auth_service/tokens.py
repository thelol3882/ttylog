"""SimpleJWT-compatible JWTs (PyJWT).

Claims mirror ``rest_framework_simplejwt`` + the Django ``CustomRefreshToken``:

    refresh: token_type="refresh", exp, iat, jti, user_id, session_family_id
    access:  token_type="access",  exp, iat, jti, user_id, refresh_jti, session_family_id (when known)

so tokens minted by the Django backend validate here and the other way round (HS256, same key).
Blacklisting is NOT done with simplejwt's ``token_blacklist`` tables: the ``RefreshTokenRecord``
ledger (status consumed/revoked) is the single source of truth - see ``services/refresh.py``.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import jwt

from core.config import get_core_settings

from auth_service.errors import AuthConfigError
from auth_service.settings import AuthSettings

ACCESS = "access"
REFRESH = "refresh"
TOKEN_TYPE_CLAIM = "token_type"
USER_ID_CLAIM = "user_id"
FAMILY_CLAIM = "session_family_id"
REFRESH_JTI_CLAIM = "refresh_jti"
_LEEWAY = 60  # seconds of clock skew tolerated for nbf / iat


class TokenError(Exception):
    """Signature / expiry / type / structure problem (maps to 401 ``token_not_valid``)."""


def hash_refresh_token(token: str) -> str:
    """SHA-256 hex digest of a raw refresh token (``RefreshTokenRecord.refresh_token_hash``).
    Never store the raw token."""
    return hashlib.sha256(token.encode()).hexdigest()


def signing_key(settings: AuthSettings) -> str:
    if settings.jwt_secret is not None and settings.jwt_secret.get_secret_value():
        return settings.jwt_secret.get_secret_value()
    core = get_core_settings()
    if core.debug and core.secret_key is not None and core.secret_key.get_secret_value():
        return core.secret_key.get_secret_value()  # DEV convenience only; never outside CORE_DEBUG
    raise AuthConfigError("Set AUTH_JWT_SECRET: no JWT signing key configured (CORE_SECRET_KEY is only a CORE_DEBUG fallback)")


def _encode(payload: dict[str, Any], settings: AuthSettings) -> str:
    return jwt.encode(payload, signing_key(settings), algorithm=settings.jwt_algorithm)


@dataclass(frozen=True)
class DecodedToken:
    """A verified (or, for ``unverified``, merely parsed) JWT payload."""

    payload: dict[str, Any]

    def __getitem__(self, key: str) -> Any:
        return self.payload[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.payload.get(key, default)

    @property
    def jti(self) -> str:
        return str(self.payload["jti"])

    @property
    def user_id(self) -> str:
        return str(self.payload[USER_ID_CLAIM])

    @property
    def family_id(self) -> str | None:
        value = self.payload.get(FAMILY_CLAIM)
        return str(value) if value else None

    @property
    def expires_at(self) -> datetime:
        return datetime.fromtimestamp(int(self.payload["exp"]), tz=UTC)


def _base_claims(token_type: str, user_id: uuid.UUID | str, now: datetime, lifetime_seconds: float,
                 settings: AuthSettings) -> dict[str, Any]:
    claims: dict[str, Any] = {
        TOKEN_TYPE_CLAIM: token_type,
        "exp": int(now.timestamp() + lifetime_seconds),
        "iat": int(now.timestamp()),
        "jti": uuid.uuid4().hex,
        USER_ID_CLAIM: str(user_id),
    }
    if settings.jwt_issuer:
        claims["iss"] = settings.jwt_issuer
    if settings.jwt_audience:
        claims["aud"] = settings.jwt_audience
    return claims


def new_refresh_claims(user_id: uuid.UUID | str, family_id: uuid.UUID | str, now: datetime,
                       settings: AuthSettings, *, absolute_expiry: datetime | None = None) -> dict[str, Any]:
    """``exp`` is capped at ``absolute_expiry``: a refresh JWT can never outlive its session's cap."""
    claims = _base_claims(REFRESH, user_id, now, settings.refresh_token_lifetime.total_seconds(), settings)
    if absolute_expiry is not None:
        claims["exp"] = min(claims["exp"], int(absolute_expiry.timestamp()))
    claims[FAMILY_CLAIM] = str(family_id)
    return claims


def encode_refresh(claims: dict[str, Any], settings: AuthSettings) -> str:
    return _encode(claims, settings)


def access_for_refresh(refresh_claims: dict[str, Any], now: datetime, settings: AuthSettings) -> tuple[str, dict[str, Any]]:
    """Mint the access token that belongs to ``refresh_claims`` (carries ``refresh_jti`` and, when
    present, ``session_family_id``). Returns (encoded, claims)."""
    claims = _base_claims(ACCESS, refresh_claims[USER_ID_CLAIM], now, settings.access_token_lifetime.total_seconds(), settings)
    claims[REFRESH_JTI_CLAIM] = str(refresh_claims["jti"])
    if refresh_claims.get(FAMILY_CLAIM):
        claims[FAMILY_CLAIM] = str(refresh_claims[FAMILY_CLAIM])
    return _encode(claims, settings), claims


def decode(raw: str, expected_type: str, settings: AuthSettings, *, now: datetime | None = None) -> DecodedToken:
    """Verify signature, expiry, token type and required claims. Raises ``TokenError``."""
    # exp / iat are checked below against the (injectable) clock, not the wall clock.
    options: dict[str, Any] = {
        "require": ["exp", "jti", USER_ID_CLAIM, TOKEN_TYPE_CLAIM],
        "verify_exp": False,
        "verify_iat": False,
        "verify_nbf": False,
    }
    kwargs: dict[str, Any] = {}
    if settings.jwt_audience:
        kwargs["audience"] = settings.jwt_audience
    else:
        options["verify_aud"] = False
    if settings.jwt_issuer:
        kwargs["issuer"] = settings.jwt_issuer
    try:
        payload = jwt.decode(
            raw, signing_key(settings), algorithms=[settings.jwt_algorithm], options=options, **kwargs
        )
    except jwt.PyJWTError as exc:
        raise TokenError("Token is invalid or expired") from exc
    if payload.get(TOKEN_TYPE_CLAIM) != expected_type:
        raise TokenError("Token has wrong type")
    current = int((now or datetime.now(UTC)).timestamp())
    try:
        exp = int(payload["exp"])
        nbf = int(payload["nbf"]) if "nbf" in payload else None
        iat = int(payload["iat"]) if "iat" in payload else None
    except (TypeError, ValueError, OverflowError) as exc:  # non-numeric claims: 401, never a 500
        raise TokenError("Token is invalid or expired") from exc
    if exp <= current or (nbf is not None and nbf > current + _LEEWAY) or (iat is not None and iat > current + _LEEWAY):
        raise TokenError("Token is invalid or expired")
    return DecodedToken(payload)


def decode_unverified(raw: str) -> DecodedToken | None:
    """Parse WITHOUT verifying (an already-rotated token still has a JTI to look up). ``None`` if it
    is not a JWT at all."""
    if not raw:
        return None
    try:
        return DecodedToken(jwt.decode(raw, options={"verify_signature": False, "verify_exp": False, "verify_aud": False}))
    except jwt.PyJWTError:
        return None
