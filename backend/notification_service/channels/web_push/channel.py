"""WebPushChannel - RFC 8030/8291/8292 web push, transported by `pywebpush` (see `send.py` for the status
-> Disposition table)."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from typing import Any, ClassVar
from uuid import UUID

from notification_service.channels import base as channel_base
from notification_service.channels.base import ChannelOutcome, Envelope, NotificationLike
from notification_service.channels.web_push import addresses as web_push_addresses
from notification_service.channels.web_push import payload as web_push_payload
from notification_service.channels.web_push import send as web_push_send
from notification_service.channels.web_push.addresses import WebPushAddress
from notification_service.channels.web_push.vapid import VapidAuthorizer

logger = logging.getLogger(__name__)

#: The channel's own registry name. A concrete channel legitimately names itself; the dispatch/delivery
#: spine must not (pinned by `tests/test_kit_purity.py`).
WEB_PUSH_CHANNEL = "web_push"

#: Kit default: English only. A host overriding it is expected to cover every language it supports.
_LABEL_I18N: dict[str, str] = {"en": "Push"}

#: Measured against PLAINTEXT, not the encrypted wire body. RFC 8030 §7.2 sets a 4096-byte FLOOR on the
#: ENCRYPTED body; aes128gcm overhead is a constant 103 bytes, so RFC 8291 §4 derives a 3993-octet plaintext
#: ceiling. We budget 2600 because bridged connections (e.g. Firefox-for-Android over FCM) cap data lower
#: and are indistinguishable from desktop ones at send time.
_MAX_PAYLOAD_BYTES = 2600


class WebPushChannel(channel_base.Channel[WebPushAddress]):
    """Web push delivery, transported by `pywebpush` in a worker thread.

    `default_on_types` ships EMPTY (the kit's "nothing is opted in until someone says so" posture). A host
    that wants an always-on posture overrides the INSTANCE spec before registering::

        channel = WebPushChannel(...)
        channel.spec = dataclasses.replace(channel.spec, default_on_types=frozenset(my_types))

    The real opt-in gate either way is "does this user have a subscription row": a user with no row is
    simply absent from `resolve_addresses()` and recorded SKIPPED downstream.

    `user_configurable=False` + `user_master_switch=True`: listed as a master-switch channel rather than a
    per-type matrix column. `requires_settings` includes `VAPID_SUBJECT` next to the keypair: `py_vapid`
    rejects a bare address or an `http://` URI locally and it must never be silently defaulted.
    """

    spec: ClassVar[channel_base.ChannelSpec] = channel_base.ChannelSpec(
        name=WEB_PUSH_CHANNEL,
        label_i18n=_LABEL_I18N,
        default_on_types=frozenset(),
        max_payload_bytes=_MAX_PAYLOAD_BYTES,
        user_configurable=False,
        user_master_switch=True,
        quiet_hours_exempt=False,
        prunes_dead_addresses=True,
        supports_transactional=False,
        requires_settings=("VAPID_PRIVATE_KEY", "VAPID_PUBLIC_KEY", "VAPID_SUBJECT"),
    )

    def __init__(
        self,
        uow_factory: Callable[[], Any],
        get_settings: Callable[[], Any],
        hooks: Any = None,
    ) -> None:
        self._uow_factory = uow_factory
        self._get_settings = get_settings
        self._hooks = hooks
        self.authorizer = VapidAuthorizer(get_settings)

    async def resolve_addresses(self, user_ids: Sequence[UUID]) -> Mapping[UUID, Sequence[WebPushAddress]]:
        return await web_push_addresses.resolve_addresses(self._uow_factory, user_ids)

    def build(
        self,
        *,
        notification: NotificationLike,
        address: WebPushAddress,
        lang: str,
        channel_data: Mapping[str, Any] | None = None,
    ) -> Envelope[WebPushAddress]:
        return web_push_payload.build(
            notification=notification,
            address=address,
            lang=lang,
            max_payload_bytes=self.spec.max_payload_bytes,
            channel_data=channel_data,
            target_url_fn=getattr(self._hooks, "web_push_target_url", None),
        )

    async def send(self, envelope: Envelope[WebPushAddress]) -> ChannelOutcome:
        s = self._get_settings()
        return await web_push_send.send(
            envelope, authorizer=self.authorizer, ttl=s.webpush_ttl_seconds, timeout=s.webpush_timeout_seconds
        )

    async def forget_address(self, address_key: str, *, user_id: UUID | None = None) -> None:
        """Idempotent. `user_id` is the owner captured at send time: if the endpoint was reassigned to another user
        meanwhile, the new owner's row is NOT deleted. Logged at INFO with the address_key only - secret-free by construction."""
        async with self._uow_factory() as uow:
            await uow.subscriptions.delete_by_address_key(address_key, user_id=user_id)
            await uow.commit()
        logger.info("notification.webpush_subscription_pruned", extra={"address_key": address_key})
