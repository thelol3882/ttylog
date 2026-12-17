"""EmailChannel - a host-agnostic, transactional-capable email channel.

Consumes only `registry.Message`; rendering and transport are both hooks (`NotificationHooks.email_renderer`,
`.email_transport`). The default transport is the FastAPI `messaging` package's facade, reached lazily.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any, ClassVar
from uuid import UUID

from notification_service.channels import base as channel_base
from notification_service.channels.base import ChannelOutcome, Envelope, NotificationLike
from notification_service.channels.email import addresses as email_addresses
from notification_service.channels.email import payload as email_payload
from notification_service.channels.email import send as email_send
from notification_service.channels.email.addresses import EmailAddress
from notification_service.registry import Message

#: The channel's own registry name (see the note on `WEB_PUSH_CHANNEL`).
EMAIL_CHANNEL = "email"

_LABEL_I18N: dict[str, str] = {"en": "Email"}

#: A sanity rail, not a protocol limit: keeps a runaway render from growing without bound.
_MAX_PAYLOAD_BYTES = 64_000


class EmailChannel(channel_base.Channel[EmailAddress]):
    """Email delivery. `default_on_types` ships EMPTY (opt-in); override the INSTANCE spec to change it
    (`dataclasses.replace(channel.spec, default_on_types=...)`). `requires_settings=()` because the default
    transport degrades to a console provider under debug."""

    spec: ClassVar[channel_base.ChannelSpec] = channel_base.ChannelSpec(
        name=EMAIL_CHANNEL,
        label_i18n=_LABEL_I18N,
        default_on_types=frozenset(),
        max_payload_bytes=_MAX_PAYLOAD_BYTES,
        user_configurable=True,
        quiet_hours_exempt=False,
        prunes_dead_addresses=False,
        supports_transactional=True,
        requires_settings=(),
    )

    def __init__(
        self,
        *,
        types: Any = None,
        hooks: Any = None,
        default_transport: Callable[..., Any] | None = None,
        address_resolver: Callable[..., Any] | None = None,
    ) -> None:
        self._types = types
        self._hooks = hooks
        self._default_transport = default_transport
        self._default_resolver = address_resolver

    # -- seams (re-read on every call, so a test/host can swap them) ---------------------

    def resolve_renderer(self) -> Callable[..., Any] | None:
        """The HTML renderer, or None if the deployment opts out of HTML (text-only email)."""
        return getattr(self._hooks, "email_renderer", None)

    def resolve_transport(self) -> Callable[..., Any]:
        """`async (*, recipient, subject, body, html_body=None) -> None`, raising on hard failure."""
        transport = getattr(self._hooks, "email_transport", None) or self._default_transport
        if transport is None:
            raise RuntimeError("no email transport configured: set NotificationHooks.email_transport or vendor `messaging`")
        return transport

    def _address_resolver(self) -> Callable[..., Any] | None:
        return getattr(self._hooks, "email_address_resolver", None) or self._default_resolver

    # -- Channel ----------------------------------------------------------------------

    async def resolve_addresses(self, user_ids: Sequence[UUID]) -> Mapping[UUID, Sequence[EmailAddress]]:
        return await email_addresses.resolve_addresses(self._address_resolver(), user_ids)

    def address_for_value(self, value: str) -> EmailAddress:
        return email_addresses.address_for_value(value)

    def build(
        self,
        *,
        notification: NotificationLike,
        address: EmailAddress,
        lang: str,
        channel_data: Mapping[str, Any] | None = None,
        type_spec: Any = None,
    ) -> Envelope[EmailAddress]:
        return email_payload.build(
            notification=notification,
            address=address,
            lang=lang,
            max_payload_bytes=self.spec.max_payload_bytes,
            channel_data=channel_data,
            type_spec=type_spec if type_spec is not None else self._type_spec(notification.type),
        )

    def _type_spec(self, type_: str) -> Any:
        if self._types is not None:
            return self._types.get_or_default(type_)
        from notification_service.registry import NotificationTypeSpec

        return NotificationTypeSpec(type=type_)

    def build_transactional(self, *, address: EmailAddress, content: Message, lang: str) -> Envelope[EmailAddress]:
        return email_payload.build_transactional(
            address=address, content=content, lang=lang, max_payload_bytes=self.spec.max_payload_bytes
        )

    async def send(self, envelope: Envelope[EmailAddress]) -> ChannelOutcome:
        try:
            transport = self.resolve_transport()
        except Exception as exc:  # noqa: BLE001 - contract: send() never raises
            return ChannelOutcome(
                address_key=envelope.address.key,
                disposition=channel_base.Disposition.FAILED,
                notification_id=envelope.notification_id,
                provider_status="unconfigured",
                detail=type(exc).__name__,
            )
        return await email_send.send(envelope, renderer=self.resolve_renderer(), transport=transport)
