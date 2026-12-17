"""VAPID (RFC 8292) key material - load, expose, cross-check, generate.

Web push authenticates the server to a push service with a JWT signed by a P-256 keypair; the browser is
handed the public half (as `applicationServerKey`) when it subscribes. A `VAPID_PUBLIC_KEY` that does not
match the private key fails every subscription ever created against it with a 401 from the push service -
silently, for every user, all at once - the moment either half is rotated without the other. That is why
`assert_keypair_consistent` is a first-class function (called from `check_configuration` / the CLI `check`
command), not folded into `load_private_key`.

Encoding: unpadded base64url of the raw PKCS#8 DER (private) and of the raw 65-byte uncompressed P-256
point (public). Not PEM: a single token is one env-safe line.

SECURITY: no function here may return, log, `repr` or embed the private scalar (or any DER/PEM encoding
of it) in an exception message. Every `NotificationsConfigError` names only the misconfigured *setting*.
"""

from __future__ import annotations

import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from notification_service.errors import NotificationsConfigError

#: RFC 8292 mandates NIST P-256 (secp256r1 / prime256v1).
_CURVE = ec.SECP256R1()


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def load_private_key(private_key_b64url: str) -> ec.EllipticCurvePrivateKey:
    """Decode and load `VAPID_PRIVATE_KEY` (unpadded base64url PKCS#8 DER, P-256). Raises
    `NotificationsConfigError` naming the setting, never its value."""
    raw = (private_key_b64url or "").strip()
    if not raw:
        raise NotificationsConfigError(
            "VAPID_PRIVATE_KEY is not set. Generate a keypair with "
            "`python -m notification_service.cli generate-vapid-keys` and set VAPID_PRIVATE_KEY and "
            "VAPID_PUBLIC_KEY from its output."
        )
    try:
        der = _b64url_decode(raw)
    except Exception as exc:
        raise NotificationsConfigError("VAPID_PRIVATE_KEY is not valid base64url.") from exc
    try:
        private_key = serialization.load_der_private_key(der, password=None)
    except Exception as exc:
        raise NotificationsConfigError("VAPID_PRIVATE_KEY does not decode to a valid PKCS#8 DER private key.") from exc
    if not isinstance(private_key, ec.EllipticCurvePrivateKey):
        raise NotificationsConfigError("VAPID_PRIVATE_KEY must be an elliptic curve private key.")
    if private_key.curve.name != _CURVE.name:
        raise NotificationsConfigError(
            f"VAPID_PRIVATE_KEY must be on the {_CURVE.name} (P-256) curve, got {private_key.curve.name!r}."
        )
    return private_key


def assert_keypair_consistent(private_key_b64url: str, public_key: str) -> None:
    """Raise unless `VAPID_PUBLIC_KEY` decodes to the same P-256 point as the public key derived from
    `VAPID_PRIVATE_KEY`. Compares decoded *points* (the private key loader is lenient about stray
    whitespace/padding, so comparing strings would blame a cosmetic difference for a "mismatch" and send an
    operator off to regenerate a correct keypair). Never returns or logs either key."""
    private_key = load_private_key(private_key_b64url)
    derived_point = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.X962, format=serialization.PublicFormat.UncompressedPoint
    )
    derived_b64url = _b64url_encode(derived_point)
    try:
        configured_point = _b64url_decode(public_key)
    except Exception as exc:
        raise NotificationsConfigError("VAPID_PUBLIC_KEY is not valid base64url.") from exc
    if configured_point != derived_point:
        raise NotificationsConfigError(
            "VAPID_PUBLIC_KEY does not match the public key derived from VAPID_PRIVATE_KEY. Regenerate both "
            "together with `python -m notification_service.cli generate-vapid-keys` and set them as a pair."
        )
    if public_key != derived_b64url:
        # Same point, different string: whitespace or padding. `applicationServerKey` needs the exact
        # unpadded token, so this still fails - just not with a message that implies a bad keypair.
        raise NotificationsConfigError(
            "VAPID_PUBLIC_KEY encodes the correct key, but is not exactly the unpadded base64url token "
            "`generate-vapid-keys` produced (stray whitespace or padding). Copy it verbatim."
        )


def generate_keypair() -> tuple[str, str]:
    """A fresh `(private_b64url, public_b64url)` pair in the encoding above."""
    private_key = ec.generate_private_key(ec.SECP256R1())
    der = private_key.private_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    point = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.X962, format=serialization.PublicFormat.UncompressedPoint
    )
    return _b64url_encode(der), _b64url_encode(point)
