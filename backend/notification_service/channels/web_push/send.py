"""WebPushChannel's transport, over `pywebpush`.

`pywebpush` is blocking (it encrypts with `cryptography` and POSTs with `requests`), so the whole send runs
in a worker thread (`asyncio.to_thread`) and never blocks the event loop. Its transport is hard-wired to
`requests`, so the repo's `httpx` is not usable on this path. (`pywebpush` is "currently maintained by a
single person" and its `http-ece` dependency has had no release since 2024-08; we use it anyway: it is the
chosen library and the aes128gcm round-trip works.)

THE STATUS -> DISPOSITION TABLE (normative). `pywebpush.webpush()` raises `WebPushException` for any
`status_code > 202`, and the exception carries the full `requests.Response`:
  200, 201, 202                -> DELIVERED
  404, 410                     -> ADDRESS_GONE (the ONLY two that prune)
  429, 500, 502, 503, 504, 406 -> RETRY (406 is an observed, undocumented intermittent from WNS hosts)
  400, 401, 403, 413           -> FAILED, NEVER ADDRESS_GONE (Apple returns 403 - not 401 - for EVERY auth
                                  failure; if 403 pruned, one mistyped VAPID_PRIVATE_KEY would forget every
                                  Safari subscriber in a single fan-out, and re-subscribing needs a fresh
                                  user gesture per browser)
  any other 4xx                -> FAILED
  any other 5xx                -> RETRY
  requests.Timeout / ConnectionError / TooManyRedirects -> RETRY
  py_vapid.VapidException      -> FAILED "vapid_error" (NOT a WebPushException; fires locally, pre-network)
  WebPushException, response None -> FAILED "malformed_subscription"
  anything else                -> FAILED "unclassified", logged
"""

from __future__ import annotations

import asyncio
import logging
import threading
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

import requests
from py_vapid import VapidException
from pywebpush import WebPushException, webpush

from notification_service.channels.base import ChannelOutcome, Disposition
from notification_service.channels.web_push.payload import serialize

if TYPE_CHECKING:
    from notification_service.channels.base import Envelope
    from notification_service.channels.web_push.addresses import WebPushAddress
    from notification_service.channels.web_push.vapid import VapidAuthorizer

logger = logging.getLogger(__name__)

#: Short, loggable, secret-free - `ChannelOutcome.detail`'s own contract.
_DETAIL_MAX = 200

#: Exactly two statuses prune - see the module docstring's table.
_PRUNE_STATUSES = frozenset({404, 410})

#: Explicitly transient statuses. Any OTHER 5xx also retries (checked separately).
_RETRY_STATUSES = frozenset({429, 500, 502, 503, 504, 406})

_thread_local = threading.local()


def _get_session() -> requests.Session:
    """One `requests.Session` per worker thread - the sole seam `WebPushTestKit.induce()` patches.
    `requests.Session` is not documented as thread-safe, so thread-local storage (never one shared
    module-level session) is correct for the `to_thread` pool."""
    session = getattr(_thread_local, "session", None)
    if session is None:
        session = requests.Session()
        _thread_local.session = session
    return session


def _origin(endpoint: str) -> str:
    """`scheme://netloc`, no trailing slash - what the VAPID JWT's `aud` claim is signed against."""
    parts = urlsplit(endpoint)
    return f"{parts.scheme}://{parts.netloc}"


def _detail_from_response(response: Any) -> str:
    """`errno` (autopush - an INTEGER in the JSON body) or `reason` (Apple - `BadJwtToken`,
    `VapidPkHashMismatch`, ...), falling back to the raw response text. `str()` is load-bearing:
    `ChannelOutcome.detail` is typed `str`. NEVER includes the endpoint, p256dh or auth: this function only
    reads what the provider sent back, never the request we made."""
    try:
        body = response.json()
    except ValueError:
        return str(response.text)[:_DETAIL_MAX]
    value: Any = None
    if isinstance(body, dict):
        value = body.get("errno")
        if value is None:
            value = body.get("reason")
    if value is None:
        value = response.text
    return str(value)[:_DETAIL_MAX]


def _retry_after_seconds(response: Any) -> int | None:
    """Parse `Retry-After` ONLY when it is non-negative delta-seconds; an HTTP-date is left None rather than
    misparsed to 0. The spine clamps whatever survives to `MAX_BACKOFF_S`."""
    raw = response.headers.get("Retry-After")
    if raw is None:
        return None
    try:
        value = int(raw)
    except ValueError:
        return None
    return value if value >= 0 else None


def send_blocking(
    envelope: Envelope[WebPushAddress], *, authorizer: VapidAuthorizer, ttl: int, timeout: int
) -> ChannelOutcome:
    """Deliver exactly one web-push envelope (BLOCKING; run it in a thread). Never raises."""
    address = envelope.address
    origin = _origin(address.endpoint)

    try:
        auth_header = authorizer.authorization_header(origin)
    except (VapidException, ValueError, TypeError) as exc:
        # NOT all subclasses of WebPushException - must be caught here or they escape the "send() never
        # raises" contract. VapidException: malformed VAPID_SUBJECT or unparseable origin. ValueError/
        # TypeError: `cryptography`'s DER loader for a malformed or EMPTY VAPID_PRIVATE_KEY (a fresh deploy
        # before its keys are set). Never logs `str(exc)`: the message describes key material.
        logger.error("notification.webpush_vapid_error", extra={"notification_id": str(envelope.notification_id)})
        return ChannelOutcome(
            address_key=address.key,
            disposition=Disposition.FAILED,
            notification_id=envelope.notification_id,
            provider_status="vapid_error",
            detail=type(exc).__name__,
        )

    try:
        response = webpush(
            subscription_info={"endpoint": address.endpoint, "keys": {"p256dh": address.p256dh, "auth": address.auth}},
            data=serialize(envelope.payload),
            vapid_private_key=None,
            vapid_claims=None,
            ttl=ttl,
            timeout=(3.05, timeout),
            headers={"Authorization": auth_header, "Urgency": "normal"},
            requests_session=_get_session(),
        )
    except WebPushException as exc:
        return _classify_webpush_exception(exc, envelope)
    except (requests.Timeout, requests.ConnectionError, requests.TooManyRedirects) as exc:
        return ChannelOutcome(
            address_key=address.key,
            disposition=Disposition.RETRY,
            notification_id=envelope.notification_id,
            provider_status=type(exc).__name__,
        )
    except Exception as exc:  # noqa: BLE001 - contract: send() never raises
        # `detail` is `type(exc).__name__`, NEVER `str(exc)`: an exception from deep in requests/pywebpush
        # routinely embeds the request URL, and the endpoint is the bearer capability `Address.key` warns
        # about - `detail` is persisted to the ledger and re-logged on every future read.
        logger.exception("notification.webpush_send_unclassified", extra={"notification_id": str(envelope.notification_id)})
        return ChannelOutcome(
            address_key=address.key,
            disposition=Disposition.FAILED,
            notification_id=envelope.notification_id,
            provider_status="unclassified",
            detail=type(exc).__name__,
        )

    return ChannelOutcome(
        address_key=address.key,
        disposition=Disposition.DELIVERED,
        notification_id=envelope.notification_id,
        provider_status=str(response.status_code),
    )


async def send(
    envelope: Envelope[WebPushAddress], *, authorizer: VapidAuthorizer, ttl: int, timeout: int
) -> ChannelOutcome:
    """Async wrapper: the blocking send runs off the event loop."""
    return await asyncio.to_thread(send_blocking, envelope, authorizer=authorizer, ttl=ttl, timeout=timeout)


def _classify_webpush_exception(exc: WebPushException, envelope: Envelope[WebPushAddress]) -> ChannelOutcome:
    address = envelope.address
    response = exc.response
    if response is None:
        # Raised from WebPusher.__init__ for a missing endpoint/key or a p256dh that does not decode to 65
        # bytes. Registration-time validation makes this unreachable; classifying it keeps the ledger clean
        # if a row is ever hand-edited.
        return ChannelOutcome(
            address_key=address.key,
            disposition=Disposition.FAILED,
            notification_id=envelope.notification_id,
            provider_status="malformed_subscription",
        )

    status = response.status_code
    detail = _detail_from_response(response)

    if status in _PRUNE_STATUSES:
        return ChannelOutcome(
            address_key=address.key,
            disposition=Disposition.ADDRESS_GONE,
            notification_id=envelope.notification_id,
            provider_status=str(status),
            detail=detail,
        )

    if status in _RETRY_STATUSES or 500 <= status < 600:
        return ChannelOutcome(
            address_key=address.key,
            disposition=Disposition.RETRY,
            notification_id=envelope.notification_id,
            provider_status=str(status),
            retry_after_s=_retry_after_seconds(response),
            detail=detail,
        )

    # 400, 401, 403, 413 and every other 4xx: FAILED, never ADDRESS_GONE.
    if status in (401, 403):
        logger.error(
            "notification.webpush_send_failed",
            extra={
                "notification_id": str(envelope.notification_id),
                "provider_status": status,
                "detail": "vapid_auth_rejected",
            },
        )
    return ChannelOutcome(
        address_key=address.key,
        disposition=Disposition.FAILED,
        notification_id=envelope.notification_id,
        provider_status=str(status),
        detail="payload_too_large" if status == 413 else detail,
    )
