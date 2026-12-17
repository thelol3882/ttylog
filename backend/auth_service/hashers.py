"""Django-compatible password hashing (so a project can switch backends on the same database).

Format: ``pbkdf2_sha256$<iterations>$<salt>$<base64 hash>`` - exactly Django's default hasher.
Verification also understands ``pbkdf2_sha1`` and (when the optional ``argon2-cffi`` / ``bcrypt``
packages are installed) Django's ``argon2$...`` / ``bcrypt_sha256$...`` / ``bcrypt$...`` encodings,
so existing Django users can still log in. Unusable passwords are ``"!" + random`` like Django's
``set_unusable_password`` and never verify.

PBKDF2 at ~1M iterations takes hundreds of milliseconds of CPU: the ``a*`` variants run in a worker
thread so they do not block the event loop. The OTP / recovery-code / MFA-token hashers
(``hash_reset_code`` / ``verify_reset_code`` in Django) are the same slow hasher on purpose.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import secrets

from auth_service.constants import PASSWORD_RESET_CODE_LENGTH

DEFAULT_ITERATIONS = 1_000_000
UNUSABLE_PREFIX = "!"
_SALT_ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def _salt() -> str:
    return "".join(secrets.choice(_SALT_ALPHABET) for _ in range(22))


def make_password(raw: str | None, *, iterations: int = DEFAULT_ITERATIONS) -> str:
    """Hash ``raw`` (``None`` -> an unusable password, like Django)."""
    if raw is None:
        return make_unusable_password()
    salt = _salt()
    digest = hashlib.pbkdf2_hmac("sha256", raw.encode(), salt.encode(), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${base64.b64encode(digest).decode('ascii').strip()}"


def make_unusable_password() -> str:
    return UNUSABLE_PREFIX + secrets.token_urlsafe(30)


def is_password_usable(encoded: str | None) -> bool:
    return bool(encoded) and not encoded.startswith(UNUSABLE_PREFIX)  # type: ignore[union-attr]


def check_password(raw: str | None, encoded: str | None) -> bool:
    """Constant-time verify. ``False`` for unusable / unknown-algorithm / malformed hashes."""
    if raw is None or not is_password_usable(encoded):
        return False
    assert encoded is not None
    algorithm = encoded.partition("$")[0]
    try:
        if algorithm in ("pbkdf2_sha256", "pbkdf2_sha1"):
            _, iterations, salt, b64 = encoded.split("$", 3)
            name = "sha256" if algorithm == "pbkdf2_sha256" else "sha1"
            digest = hashlib.pbkdf2_hmac(name, raw.encode(), salt.encode(), int(iterations))
            return hmac.compare_digest(base64.b64encode(digest).decode("ascii").strip(), b64)
        if algorithm == "argon2":
            import argon2  # optional

            try:
                return argon2.PasswordHasher().verify("$" + encoded.partition("$")[2], raw)
            except argon2.exceptions.VerifyMismatchError:
                return False
        if algorithm in ("bcrypt_sha256", "bcrypt"):
            import bcrypt  # optional

            data = encoded.partition("$")[2]
            pw = raw.encode()
            if algorithm == "bcrypt_sha256":
                pw = base64.b64encode(hashlib.sha256(pw).digest())
            return bcrypt.checkpw(pw, data.encode("ascii"))
    except (ValueError, ImportError):
        return False
    return False


async def amake_password(raw: str | None, *, iterations: int = DEFAULT_ITERATIONS) -> str:
    return await asyncio.to_thread(make_password, raw, iterations=iterations)


async def acheck_password(raw: str | None, encoded: str | None) -> bool:
    return await asyncio.to_thread(check_password, raw, encoded)


# --- short one-time secrets (OTP, reset, recovery, MFA login token) --------------------------
def generate_reset_code(length: int = PASSWORD_RESET_CODE_LENGTH) -> str:
    """Cryptographically random N-digit code (string, may have leading zeros)."""
    return f"{secrets.randbelow(10**length):0{length}d}"
