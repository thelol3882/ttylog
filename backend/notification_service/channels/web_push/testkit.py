"""WebPushChannel's ChannelTestKit - every registered channel must ship one (see channels/README.md's
"test-kit requirement"): `make_test_address(user)`, `scripted_transport_failures()` and `induce(failure)`.

Two things cannot be checked generically: a REAL `Address` (a valid `p256dh`/`auth` pair) and what a real
provider's failure modes look like on the wire, so this kit patches `requests.Session` (via `send._get_session`),
not `pywebpush` itself: a genuine encrypted payload and a genuine `WebPushException` reach the channel's own
classifier instead of the test only reading back its own script.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import patch

import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from notification_service.channels.base import Disposition
from notification_service.channels.web_push.addresses import WebPushAddress

#: Fixed, committed P-256 test keypair (unpadded base64url - PKCS#8 DER for the private half, the raw
#: uncompressed point for the public half). Generated once, never rotated, never used outside tests.
TEST_VAPID_PRIVATE_KEY = (
    "MIGHAgEAMBMGByqGSM49AgEGCCqGSM49AwEHBG0wawIBAQQg277qw_9H0ZAlLGlvgzCbYcw3"
    "8VnizQmrm22pnWIz4PmhRANCAATI32RBS7HfDSMV8DboH3TDfZHBfx91X3s5A9HpqKexnUr"
    "8WKSCZTO88xlo2_YfTBv8gU4_dDKnxl1WdiEktlQ1"
)
TEST_VAPID_PUBLIC_KEY = (
    "BMjfZEFLsd8NIxXwNugfdMN9kcF_H3VfezkD0emop7GdSvxYpIJlM7zzGWjb9h9MG_yBTj9"
    "0MqfGXVZ2ISS2VDU"
)
TEST_VAPID_SUBJECT = "mailto:ops@example.com"


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


class _FakeResponse:
    """Just enough of `requests.Response` for the classifier (`.status_code`, `.headers`, `.json()`,
    `.text`) PLUS `.reason`, which nothing in `send.py` reads but `pywebpush.webpush()` itself does when it
    builds `WebPushException`'s message."""

    def __init__(
        self,
        status_code: int,
        *,
        headers: dict[str, str] | None = None,
        json_body: Any = None,
        text: str | None = None,
        reason: str = "",
    ) -> None:
        self.status_code = status_code
        self.headers = headers or {}
        self._json_body = json_body
        # Real provider bodies are exercised here, not a hardcoded "": a JSON body serializes to `.text`;
        # an explicit *text* covers a provider that returns a raw (non-JSON) error string.
        if text is not None:
            self.text = text
        elif json_body is not None:
            self.text = json.dumps(json_body)
        else:
            self.text = ""
        self.reason = reason

    def json(self) -> Any:
        if self._json_body is None:
            raise ValueError("no JSON body")
        return self._json_body


class _FakeSession:
    """Stands in for `requests.Session`: pywebpush only ever calls `.post()` on the session it is handed."""

    def __init__(self, outcome: _FakeResponse | BaseException) -> None:
        self._outcome = outcome

    def post(self, *args: Any, **kwargs: Any) -> _FakeResponse:
        if isinstance(self._outcome, BaseException):
            raise self._outcome
        return self._outcome


_LONG_PROVIDER_TEXT = (
    "Service Unavailable: the push endpoint's upstream host is temporarily "
    "unable to accept requests for this subscription; please retry after "
    "applying exponential backoff to avoid overloading the origin service."
)

#: `(scripted transport outcome, expected Disposition)`. pywebpush raises for ANY status > 202, including
#: 204 - never script a 204 expecting DELIVERED. Real, non-empty bodies throughout (a mix of `json_body`
#: and raw `text`) so the "detail never contains a secret" assertion is not vacuous.
_SCRIPTED_FAILURES: tuple[tuple[_FakeResponse | BaseException, Disposition], ...] = (
    (_FakeResponse(200), Disposition.DELIVERED),
    (_FakeResponse(201), Disposition.DELIVERED),
    (_FakeResponse(404, json_body={"errno": 103, "reason": "NotFound"}), Disposition.ADDRESS_GONE),
    (_FakeResponse(410, json_body={"errno": 106, "reason": "unsubscribed"}), Disposition.ADDRESS_GONE),
    (_FakeResponse(400, json_body={"reason": "BadJwtToken"}), Disposition.FAILED),
    (_FakeResponse(403, json_body={"reason": "VapidPkHashMismatch"}), Disposition.FAILED),
    (_FakeResponse(413, text=_LONG_PROVIDER_TEXT), Disposition.FAILED),
    (_FakeResponse(429, headers={"Retry-After": "30"}, json_body={"reason": "TooManyRequests"}), Disposition.RETRY),
    (_FakeResponse(503, text=_LONG_PROVIDER_TEXT), Disposition.RETRY),
    (requests.ConnectionError("connection refused"), Disposition.RETRY),
    (requests.Timeout("read timed out"), Disposition.RETRY),
    # All three RETRY-classified exceptions from the normative table are scripted, not just two.
    (requests.TooManyRedirects("too many redirects"), Disposition.RETRY),
)


@dataclass
class WebPushTestKit:
    """`make_test_address` / `scripted_transport_failures` / `induce` for `WebPushChannel`. The runtime under
    test must be configured with the `TEST_VAPID_*` constants above."""

    channel: Any = None
    failures: tuple[tuple[_FakeResponse | BaseException, Disposition], ...] = field(default_factory=lambda: _SCRIPTED_FAILURES)

    def make_test_address(self, user: Any) -> WebPushAddress:
        """Generates a REAL P-256 keypair so the conformance suite drives pywebpush's genuine aes128gcm
        encryption rather than a stub."""
        uid = getattr(user, "id", None)
        receiver_key = ec.generate_private_key(ec.SECP256R1())
        p256dh = _b64url(
            receiver_key.public_key().public_bytes(
                encoding=serialization.Encoding.X962, format=serialization.PublicFormat.UncompressedPoint
            )
        )
        auth = _b64url(os.urandom(16))
        endpoint = f"https://fcm.googleapis.com/wp/{uuid.uuid4().hex}"
        key = hashlib.sha256(endpoint.encode("utf-8")).hexdigest()[:32]
        return WebPushAddress(user_id=uid, key=key, endpoint=endpoint, p256dh=p256dh, auth=auth, scope="admin")

    def scripted_transport_failures(self) -> Sequence[tuple[_FakeResponse | BaseException, Disposition]]:
        return self.failures

    @contextmanager
    def induce(self, failure: _FakeResponse | BaseException) -> Iterator[None]:
        """(a) clears the channel's signed-header cache on entry and exit so a header signed in one test
        never leaks into the next; (b) patches `send._get_session` to return a fake session whose `.post()`
        plays back *failure*. Patches the SESSION, not `pywebpush.webpush()` itself, on purpose (module
        docstring)."""
        authorizer = getattr(self.channel, "authorizer", None)
        if authorizer is not None:
            authorizer.reset_cache()
        try:
            with patch(
                "notification_service.channels.web_push.send._get_session", return_value=_FakeSession(failure)
            ):
                yield
        finally:
            if authorizer is not None:
                authorizer.reset_cache()
