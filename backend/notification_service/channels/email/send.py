"""EmailChannel's transport - reaches its renderer and its transport through callables the channel hands
in, never a module-scope import of a copy layer or `messaging`. Translates the transport's "raise on hard
failure" contract into the never-raises `Disposition` vocabulary."""

from __future__ import annotations

import inspect
import logging
import smtplib
from collections.abc import Awaitable, Callable, Mapping
from typing import TYPE_CHECKING, Any

from notification_service.channels.base import ChannelOutcome, Disposition

if TYPE_CHECKING:
    from notification_service.channels.base import Envelope
    from notification_service.channels.email.addresses import EmailAddress
    from notification_service.channels.email.payload import EmailPayload

logger = logging.getLogger(__name__)

#: Short, loggable, secret-free - `ChannelOutcome.detail`'s own contract.
_DETAIL_MAX = 200

type EmailRenderer = Callable[[str, Mapping[str, Any], str], Awaitable[str] | str]
type EmailTransport = Callable[..., Awaitable[None]]


def _detail(exc: BaseException) -> str:
    """Exception class (+ SMTP code) only: `str(exc)` carries the recipient address, and `detail` is persisted."""
    code = getattr(exc, "smtp_code", None)
    return (f"{type(exc).__name__} {code}" if code else type(exc).__name__)[:_DETAIL_MAX]


async def send(
    envelope: Envelope[EmailAddress], *, renderer: EmailRenderer | None, transport: EmailTransport
) -> ChannelOutcome:
    """Deliver one email, classifying every rendering or transport failure into a `Disposition`:

    * a RAISING renderer -> FAILED "render_error" (a content bug, never retried). A renderer that is
      `None` is NOT this case: the deployment chose text-only, so the email goes out without HTML.
    * `SMTPRecipientsRefused` -> FAILED "550".
    * `SMTPServerDisconnected` / `SMTPConnectError` -> RETRY (caught ahead of `SMTPResponseException`,
      of which `SMTPConnectError` is a subclass).
    * `SMTPResponseException` -> RETRY for a 4xx code, FAILED for 5xx.
    * `OSError` / `TimeoutError` -> RETRY (listed last: `smtplib.SMTPException` subclasses `OSError`).
    * anything else -> FAILED, logged, never re-raised.
    * success -> DELIVERED "250".
    """
    payload: EmailPayload = envelope.payload
    html_body: str | None = None
    try:
        if payload.template:
            if renderer is None:
                logger.warning("notification.email_renderer_unset", extra={"template": payload.template})
            else:
                rendered = renderer(payload.template, payload.context, envelope.lang)
                html_body = await rendered if inspect.isawaitable(rendered) else rendered
    except Exception as exc:  # noqa: BLE001 - contract: send() never raises
        logger.exception("notification.email_render_failed", extra={"notification_id": str(envelope.notification_id)})
        return ChannelOutcome(
            address_key=envelope.address.key,
            disposition=Disposition.FAILED,
            notification_id=envelope.notification_id,
            provider_status="render_error",
            detail=_detail(exc),
        )

    key, nid = envelope.address.key, envelope.notification_id
    try:
        await transport(
            recipient=envelope.address.value, subject=payload.subject, body=payload.text_body, html_body=html_body
        )
    except smtplib.SMTPRecipientsRefused as exc:
        return ChannelOutcome(address_key=key, disposition=Disposition.FAILED, notification_id=nid, provider_status="550", detail=_detail(exc))
    except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError) as exc:
        return ChannelOutcome(
            address_key=key, disposition=Disposition.RETRY, notification_id=nid, provider_status=type(exc).__name__, detail=_detail(exc)
        )
    except smtplib.SMTPResponseException as exc:
        disposition = Disposition.RETRY if 400 <= exc.smtp_code < 500 else Disposition.FAILED
        return ChannelOutcome(
            address_key=key, disposition=disposition, notification_id=nid, provider_status=str(exc.smtp_code), detail=_detail(exc)
        )
    except (OSError, TimeoutError) as exc:
        return ChannelOutcome(
            address_key=key, disposition=Disposition.RETRY, notification_id=nid, provider_status=type(exc).__name__, detail=_detail(exc)
        )
    except Exception as exc:  # noqa: BLE001 - contract: send() never raises
        logger.exception("notification.email_send_unclassified", extra={"notification_id": str(nid)})
        return ChannelOutcome(address_key=key, disposition=Disposition.FAILED, notification_id=nid, detail=_detail(exc))

    return ChannelOutcome(address_key=key, disposition=Disposition.DELIVERED, notification_id=nid, provider_status="250")
