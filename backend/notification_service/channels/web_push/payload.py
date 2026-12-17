# ══════════════════════════════════════════════════════════════════════
# notification_service/channels/web_push/payload.py
#
# WebPushChannel's build() — pure rendering, no DB write, no network
# call, no `timezone.now()` — plus `serialize()`, the ONE JSON encoding
# shared by `build()` (to measure) and `send.py` (to transmit).
# ══════════════════════════════════════════════════════════════════════
from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

from notification_service.channels.base import Envelope
from notification_service.channels.text import fit_text

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from notification_service.channels.base import NotificationLike
    from notification_service.channels.web_push.addresses import WebPushAddress

logger = logging.getLogger(__name__)

#: The title gets a fixed budget; whatever remains (after the skeleton's
#: own overhead) goes to the body. See `build()`'s budget algorithm.
_TITLE_BUDGET = 200

#: Headroom for the fitted TITLE's own JSON string-escaping, reserved out
#: of the body's share of the budget.
_HEADROOM = 64


def serialize(payload: dict[str, Any]) -> str:
    """THE ONE serializer. Called by both `build()` (to measure the
    budget) and `send.py` (to transmit), so measured bytes and
    transmitted bytes can never drift apart.

    `ensure_ascii=False` is not cosmetic: `ensure_ascii=True` escapes
    non-Latin scripts to 6-byte `\\uXXXX` sequences and would blow the
    payload budget by roughly 3x on real copy. Compact separators
    (`(",", ":")`, no spaces after `,`/`:`) shave a further few bytes per
    key/value.
    """
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def build(
    *,
    notification: NotificationLike,
    address: WebPushAddress,
    lang: str,
    max_payload_bytes: int,
    channel_data: Mapping[str, Any] | None = None,
    target_url_fn: Callable[[Any, str], str] | None = None,
) -> Envelope[WebPushAddress]:
    """Render one notification as a web-push JSON payload (v1, frozen
    shape): ``{"v", "id", "type", "title", "body", "url", "tag", "lang"}``.

    Pure — no DB write, no network call, no `timezone.now()`.

    `lang` in the assembled payload is `notification.language` FIRST,
    falling back to the *lang* argument only when the row's own language
    is blank. `title`/`body` are the row's copy verbatim, rendered at
    DISPATCH time into `notification.language`. This field describes the
    language the copy IS IN, not the recipient's current preference at
    send time — a browser service worker has no locale-resolution runtime
    of its own, so shipping pre-localized copy on the wire is the only
    mechanism that works for it at all.

    Budget algorithm, in this order: build the skeleton with an empty
    title/body and measure its serialized overhead; give the title a
    fixed 200-byte budget; give the body whatever remains after the
    overhead, the title budget and a 64-byte headroom; fit each field to
    its budget with `channels.text.fit_text` and log a WARNING for either
    field's `was_truncated` flag. Finally, re-measure the ASSEMBLED
    payload with `serialize()`; if it still exceeds `max_payload_bytes`,
    blank `body`, log at ERROR, and return anyway — a push service's 413
    is unretryable and would otherwise burn the whole attempt budget
    re-sending identical, still-too-large bytes.

    `url` comes from `NotificationHooks.web_push_target_url` (`target_url_fn`,
    `(notification, scope) -> str`), defaulting to `"/"`.

    `channel_data` is accepted (it is on the normative `Channel.build()`
    signature) but unused: web push has no render-only-secret use case.
    """
    notification_id = str(notification.id)
    url = target_url_fn(notification, address.scope) if target_url_fn is not None else "/"
    effective_lang = notification.language or lang

    skeleton: dict[str, Any] = {
        "v": 1,
        "id": notification_id,
        "type": notification.type,
        "title": "",
        "body": "",
        "url": url,
        # A grouped notification's push replaces its predecessor in the OS
        # tray instead of stacking one toast per event.
        "tag": notification.group_key or notification_id,
        "lang": effective_lang,
    }
    overhead = len(serialize(skeleton).encode("utf-8"))
    title_budget = _TITLE_BUDGET
    body_budget = max(0, max_payload_bytes - overhead - title_budget - _HEADROOM)

    title, title_truncated = fit_text(notification.title, title_budget)
    body, body_truncated = fit_text(notification.body, body_budget)
    if title_truncated:
        logger.warning(
            "notification.webpush_truncated",
            extra={"notification_id": notification_id, "field": "title"},
        )
    if body_truncated:
        logger.warning(
            "notification.webpush_truncated",
            extra={"notification_id": notification_id, "field": "body"},
        )

    payload = {**skeleton, "title": title, "body": body}
    wire_bytes = len(serialize(payload).encode("utf-8"))
    if wire_bytes > max_payload_bytes:
        logger.error(
            "notification.webpush_payload_over_budget",
            extra={
                "notification_id": notification_id,
                "bytes": wire_bytes,
                "max_payload_bytes": max_payload_bytes,
            },
        )
        payload["body"] = ""

    return Envelope(
        address=address,
        lang=effective_lang,
        payload=payload,
        notification_id=notification.id,
        user_id=address.user_id,
    )
