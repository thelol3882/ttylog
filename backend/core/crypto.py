"""Purpose-scoped symmetric encryption at rest (same semantics as the Django side).

Token format `v1:<fernet token>`. Keys: `CoreSettings.encryption_keys` = purpose -> ordered
list (first encrypts, rest only decrypt = rotation). A purpose is looked up alone: a missing
purpose raises `CryptoConfigError`, it NEVER falls back to another purpose's key. With
`CORE_DEBUG=true` and no key, a dev key derived from `secret_key` + purpose is used (purposes
still isolated) and a warning is logged.

Rotation (mandatory 3 steps): deploy `[new, old]`; re-encrypt every row of that purpose; verify
zero rows remain on `old`; only then drop `old` (irreversible data loss otherwise).
"""

from __future__ import annotations

import base64
import hashlib
import logging
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from sqlalchemy import Text
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeDecorator

from core.config import CoreSettings, get_core_settings

logger = logging.getLogger(__name__)

CIPHER_PREFIX = "v1:"
_DEV_FALLBACK_SECRET = "core-insecure-dev-secret"


class CryptoConfigError(RuntimeError):
    """No usable key for a purpose (misconfiguration, not a client error)."""


def _dev_key(secret: str, purpose: str) -> str:
    digest = hashlib.sha256(f"{secret}:{purpose}".encode()).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii")


@lru_cache(maxsize=None)
def _warn_dev_key(purpose: str) -> None:  # once per purpose per process
    logger.warning(
        "core.crypto.dev_key_fallback: no key for purpose %r; deriving a DEV key. NEVER in production.", purpose
    )


def _resolve_keys(purpose: str, settings: CoreSettings) -> tuple[str, ...]:
    raw = settings.encryption_keys.get(purpose) or []
    keys = tuple(k.get_secret_value().strip() for k in raw if k.get_secret_value().strip())
    if keys:
        return keys
    if not settings.debug:
        raise CryptoConfigError(
            f"CORE_ENCRYPTION_KEYS has no key configured for purpose {purpose!r}. Generate one with "
            "`python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\"`. "
            "(A different purpose's key is never substituted.)"
        )
    _warn_dev_key(purpose)
    secret = settings.secret_key.get_secret_value() if settings.secret_key else _DEV_FALLBACK_SECRET
    return (_dev_key(secret, purpose),)


@lru_cache(maxsize=256)
def _build(keys: tuple[str, ...]) -> MultiFernet:
    return MultiFernet([Fernet(k.encode()) for k in keys])


def get_cipher(purpose: str, settings: CoreSettings | None = None) -> MultiFernet:
    """Cached by the resolved key tuple, so changing settings never serves a stale cipher."""
    return _build(_resolve_keys(purpose, settings or get_core_settings()))


def get_primary_key(purpose: str, settings: CoreSettings | None = None) -> str:
    """Raw encrypting key (for re-encryption sweeps: `Fernet(primary).decrypt` succeeds only
    for rows already on the current key)."""
    return _resolve_keys(purpose, settings or get_core_settings())[0]


def is_encrypted(value: object) -> bool:
    return isinstance(value, str) and value.startswith(CIPHER_PREFIX)


def encrypt_text(plain: str, *, purpose: str, settings: CoreSettings | None = None) -> str:
    """Idempotent: an already-prefixed value is returned unchanged."""
    if is_encrypted(plain):
        return plain
    token = get_cipher(purpose, settings).encrypt(plain.encode()).decode("ascii")
    return f"{CIPHER_PREFIX}{token}"


def decrypt_text(token: str, *, purpose: str, settings: CoreSettings | None = None) -> str:
    """Un-prefixed values are returned as-is (legacy plaintext rows). Raises InvalidToken for
    corrupt tokens, unknown keys or a different purpose."""
    if not is_encrypted(token):
        return token
    payload = token[len(CIPHER_PREFIX):]
    try:
        return get_cipher(purpose, settings).decrypt(payload.encode("ascii")).decode()
    except InvalidToken:
        logger.error("core.crypto.decrypt_failed", extra={"purpose": purpose, "token_prefix": payload[:8]})
        raise


class EncryptedText(TypeDecorator[str]):
    """TEXT column encrypted at rest: `mapped_column(EncryptedText(purpose="totp"))`.
    `purpose` is required (no default) so each column states its key space."""

    impl = Text
    cache_ok = True

    def __init__(self, purpose: str) -> None:
        if not purpose:
            raise ValueError("EncryptedText requires a non-empty purpose")
        self.purpose = purpose
        super().__init__()

    def process_bind_param(self, value: str | None, dialect: Dialect) -> str | None:
        if value is None or value == "":
            return value
        return encrypt_text(value, purpose=self.purpose)

    def process_result_value(self, value: str | None, dialect: Dialect) -> str | None:
        if value is None or not is_encrypted(value):
            return value
        return decrypt_text(value, purpose=self.purpose)
