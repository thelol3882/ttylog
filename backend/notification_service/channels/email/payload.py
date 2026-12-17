# ══════════════════════════════════════════════════════════════════════
# notification_service/channels/email/payload.py
#
# EmailChannel's build() / build_transactional() — pure rendering, no DB
# write, no network call, no `timezone.now()` (see `channels/base.py`'s
# `Channel` docstring, point 3).
#
# `EmailPayload` is a plain, host-neutral IR — no `EmailContent`, no
# import of anything email-copy-shaped. This module reaches `Message`
# through `notification_service.registry` — the kit's registry ships it
# directly (see `registry.py`'s module docstring for why the kit never
# needed igadin's `copy_ir.py` split).
# ══════════════════════════════════════════════════════════════════════
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from notification_service.channels.base import Envelope
from notification_service.channels.text import fit_text
from notification_service.registry import Message, NotificationTypeSpec

if TYPE_CHECKING:
    from collections.abc import Mapping
    from uuid import UUID

    from notification_service.channels.base import NotificationLike
    from notification_service.channels.email.addresses import EmailAddress

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class EmailPayload:
    """`Envelope.payload` for `EmailChannel`. `text_body` is load-bearing:
    `tests_db/test_channel_conformance.py` and any host-side conformance
    budget check duck-type `getattr(payload, "text_body", None)` — never
    drop this attribute.

    `template == ""` means "no HTML" — `send.py`'s `if payload.template:`
    guard treats an empty string and a `None` `Message.email_template`
    identically.
    """

    subject: str
    text_body: str
    template: str = ""
    context: Mapping[str, Any] = field(default_factory=dict)


def _payload_from_message(
    message: Message,
    *,
    max_payload_bytes: int,
    notification_id: UUID | None,
    type_name: str,
) -> EmailPayload:
    """One conversion, used by both `build()` and `build_transactional()`.

    `email_subject`/`email_text_body` win when set; otherwise falls back
    to the bell `title`/`body` — the exact contract `Message`'s own
    docstring documents.
    """
    subject = message.email_subject or message.title
    text = message.email_text_body or message.body
    template = message.email_template or ""

    fitted_body, was_truncated = fit_text(text, max_payload_bytes)
    if was_truncated:
        logger.warning(
            "notification.email_body_truncated",
            extra={
                "notification_id": str(notification_id),
                "type": type_name,
                "budget_bytes": max_payload_bytes,
            },
        )

    return EmailPayload(
        subject=subject,
        text_body=fitted_body,
        template=template,
        context=dict(message.context),
    )


def build(
    *,
    notification: NotificationLike,
    address: EmailAddress,
    lang: str,
    max_payload_bytes: int,
    channel_data: Mapping[str, Any] | None = None,
    type_spec: NotificationTypeSpec | None = None,
) -> Envelope[EmailAddress]:
    """Render one notification for one `EmailAddress`.

    `NotificationTypeSpec.copy` is `None` for any type a host hasn't
    written email copy for yet, so this sometimes takes the fallback
    branch below: `notification.title`/`notification.body` verbatim, no
    HTML template — an email never fails just because `copy=` is
    unregistered. Once a type registers `copy()` with an
    `email_template`, that `Message`'s own `email_subject`/
    `email_text_body`/`email_template`/`context` wins instead — falling
    back to `title`/`body` only if those two fields are left `None`.

    `channel_data` is accepted (it is on the normative `Channel.build()`
    signature) but unused today: no kit-registered type needs render-only
    secret material the way an SMS phone-OTP transactional path might.
    Keeping the parameter here — rather than dropping it from this
    function's signature — is what lets a future type lean on it without
    a signature change.
    """
    if type_spec is None:
        type_spec = NotificationTypeSpec(type=notification.type)
    # `(data, lang)`, never `(data)`: `NotificationTypeSpec.copy` renders
    # per RECIPIENT language, so dropping `lang` here would hand every
    # recipient of this send the copy function's own default language
    # regardless of their preference.
    message = (
        type_spec.copy(notification.data, lang)
        if type_spec.copy is not None
        else Message(title=notification.title, body=notification.body)
    )

    payload = _payload_from_message(
        message,
        max_payload_bytes=max_payload_bytes,
        notification_id=notification.id,
        type_name=notification.type,
    )
    return Envelope(
        address=address,
        lang=lang,
        payload=payload,
        notification_id=notification.id,
        user_id=address.user_id,
    )


def build_transactional(
    *, address: EmailAddress, content: Message, lang: str, max_payload_bytes: int
) -> Envelope[EmailAddress]:
    """Wrap a caller-supplied, already-localized `Message` — an OTP or
    reset code, an invite, a password-setup magic link.

    `content` already IS the resolved copy: when its
    `email_subject`/`email_text_body` are left `None`,
    `_payload_from_message` falls back to `content.title`/`content.body`,
    which for a transactional caller already ARE the subject/text body.
    `notification_id=None` since there is no notification row behind a
    transactional send.
    """
    payload = _payload_from_message(
        content,
        max_payload_bytes=max_payload_bytes,
        notification_id=None,
        type_name="transactional",
    )
    return Envelope(
        address=address,
        lang=lang,
        payload=payload,
        notification_id=None,
        user_id=address.user_id,
    )
