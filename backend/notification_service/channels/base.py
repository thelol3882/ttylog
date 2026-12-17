"""THE ENTIRE SHARED CHANNEL CONTRACT (async port).

Imports nothing from `notification_service` outside `channels/` and nothing from any other package.
`NotificationLike` is a Protocol carrying exactly the attributes a channel's `build()` reads, so this
module never names a concrete model.

Differences from the Django contract: `resolve_addresses`, `send` and `forget_address` are `async`
(they do I/O); `build` / `build_transactional` / `address_for_value` stay sync and pure;
`is_configured(settings)` takes the settings object (there is no global `django.conf.settings`).
"""

from __future__ import annotations

import inspect
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, ClassVar, Final, Protocol, runtime_checkable
from uuid import UUID

#: Reserved preference key. `in_app` is NOT a transport (it is the notification row plus a best-effort
#: realtime push); it is resolved by the same preference resolver but never a registered Channel.
IN_APP_CHANNEL: Final[str] = "in_app"


class Disposition(StrEnum):
    """The whole outcome vocabulary. Five words, closed set. `services/delivery.py` is the only module
    that decides what each of these means."""

    DELIVERED = "delivered"  # transport accepted it
    RETRY = "retry"  # transient; the spine re-enqueues with backoff
    FAILED = "failed"  # permanent for this message; never retried
    ADDRESS_GONE = "address_gone"  # permanent for this ADDRESS; prune it
    SKIPPED = "skipped"  # deliberately not sent (duplicate, rate limited)


@runtime_checkable
class Address(Protocol):
    """The only two things the SPINE knows about a destination."""

    @property
    def user_id(self) -> UUID | None:
        """Owning user, or None for a user-less transactional recipient."""

    @property
    def key(self) -> str:
        """Stable, unique-within-channel identity. Used as the idempotency-guard key, the
        `DeliveryAttempt.address_key` ledger column and the argument to `forget_address()`.
        MUST be stable across restarts and MUST NOT contain a secret (it is logged and persisted)."""


@runtime_checkable
class NotificationLike(Protocol):
    """The ONLY thing this package knows about "a notification" in a channel."""

    id: UUID
    type: str
    title: str
    body: str
    data: Mapping[str, Any]
    language: str
    group_key: str | None
    target_type: str | None
    target_id: UUID | None


@dataclass(frozen=True, slots=True)
class Envelope[AddressT]:
    """One rendered message for one (notification, address) pair. `payload` is opaque to the spine;
    it is never persisted or logged. `notification_id` is None for a transactional send."""

    address: AddressT
    lang: str
    payload: Any
    notification_id: UUID | None = None
    user_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class ChannelOutcome:
    """Self-describing, because it outlives the call: it is the row the delivery ledger writes."""

    address_key: str
    disposition: Disposition
    notification_id: UUID | None = None
    provider_status: str = ""  # verbatim: "410", "UNREGISTERED", "250"
    retry_after_s: int | None = None  # verbatim; the spine clamps it
    detail: str = ""  # short, loggable, secret-free


@dataclass(frozen=True, slots=True)
class ChannelSpec:
    """One channel, fully declared as data (constructed once, as a class attribute)."""

    name: str
    label_i18n: Mapping[str, str]
    default_on_types: frozenset[str]  # type values ON by default
    max_payload_bytes: int  # asserted by the conformance suite
    user_configurable: bool = True  # False => absent from the settings matrix
    user_master_switch: bool = False  # whole-channel on/off even when not a matrix column
    quiet_hours_exempt: bool = False  # True only for passive/pull channels
    prunes_dead_addresses: bool = False  # True => must override forget_address
    supports_transactional: bool = False  # True => must override build_transactional + address_for_value
    requires_settings: tuple[str, ...] = field(default_factory=tuple)  # NotificationsSettings fields (UPPER_CASE ok)


class ChannelContractError(TypeError):
    """A channel's declaration contradicts its implementation."""


class Channel[AddressT](ABC):
    """A delivery channel, generic over its own concrete Address type.

    Contract (enforced by `tests/test_channel_conformance.py`):

    1. `send()` NEVER raises for a transport failure: network down, 401, 429, 410 are `ChannelOutcome`s.
       An exception that does escape is a bug: the spine catches it, marks that envelope FAILED, releases
       its guard and continues with the next one.
    2. `send()` never reads preferences, quiet hours or the ledger.
    3. `build()` is pure: no DB write, no network, no clock. It runs at SEND time inside the job.
    4. `resolve_addresses()` costs at most ONE query for the whole recipient list, zero for an empty list.
    """

    spec: ClassVar[ChannelSpec]

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        if inspect.isabstract(cls):
            return  # an intentionally abstract intermediate class declares no spec
        cls.validate_declaration()

    @classmethod
    def validate_declaration(cls, spec: ChannelSpec | None = None) -> None:
        """Declaration vs implementation. Raises ChannelContractError. `registry.register()` calls it again
        with `channel.spec` so an instance that overrides `spec` is checked too."""
        if spec is None:
            spec = cls.__dict__.get("spec", getattr(cls, "spec", None))
        if not isinstance(spec, ChannelSpec):
            raise ChannelContractError(f"{cls.__name__} must declare a ChannelSpec")
        if not spec.name or spec.name == IN_APP_CHANNEL:
            raise ChannelContractError(
                f"{cls.__name__}: {spec.name!r} is not a usable channel name "
                f"({IN_APP_CHANNEL!r} is reserved for the inbox row)"
            )
        if spec.max_payload_bytes < 1:
            raise ChannelContractError(f"{cls.__name__}: max_payload_bytes must be >= 1")
        if spec.prunes_dead_addresses and cls.forget_address is Channel.forget_address:
            raise ChannelContractError(
                f"{cls.__name__} declares prunes_dead_addresses=True but does not override forget_address()"
            )
        if spec.supports_transactional and (
            cls.build_transactional is Channel.build_transactional
            or cls.address_for_value is Channel.address_for_value
        ):
            raise ChannelContractError(
                f"{cls.__name__} declares supports_transactional=True but does not override "
                f"build_transactional() and address_for_value()"
            )

    # -- configuration ----------------------------------------------------------------

    def is_configured(self, settings: Any) -> bool:
        """Usable in THIS deployment? Default: every setting named in `requires_settings` is present and
        non-empty. False = "not allowlisted", so a half-wired deploy degrades instead of raising per
        recipient per fan-out."""
        for name in self.spec.requires_settings:
            value = getattr(settings, name.lower(), None)
            if hasattr(value, "get_secret_value"):
                value = value.get_secret_value()
            if not value:
                return False
        return True

    # -- addressing -------------------------------------------------------------------

    @abstractmethod
    async def resolve_addresses(self, user_ids: Sequence[UUID]) -> Mapping[UUID, Sequence[AddressT]]:
        """Bulk-resolve destinations (<= 1 query, 0 for an empty list). A user with no destination is
        simply absent from the mapping ("unreachable" is SKIPPED downstream, never an error)."""

    def address_for_value(self, value: str) -> AddressT | None:
        """Wrap a raw recipient string for a user-less transactional send. Default None = unsupported."""
        return None

    async def forget_address(self, address_key: str, *, user_id: UUID | None = None) -> None:
        """Retire a destination the provider reported permanently dead. Idempotent; called with
        `Address.key`, never the address value. Legal no-op only when `prunes_dead_addresses=False`."""
        return None

    # -- rendering --------------------------------------------------------------------

    @abstractmethod
    def build(
        self,
        *,
        notification: NotificationLike,
        address: AddressT,
        lang: str,
        channel_data: Mapping[str, Any] | None = None,
    ) -> Envelope[AddressT]:
        """Render one notification for one destination, in one language. Pure. Owns this channel's size
        budget (`channels.text.fit_text`), escaping and deep-link construction. `channel_data` is
        render-only material (OTP code, temporary password): never persisted, broadcast or logged."""

    def build_transactional(self, *, address: AddressT, content: Any, lang: str) -> Envelope[AddressT] | None:
        """Render for a recipient that has no notification row. Default None = unsupported."""
        return None

    # -- transport --------------------------------------------------------------------

    @abstractmethod
    async def send(self, envelope: Envelope[AddressT]) -> ChannelOutcome:
        """Deliver exactly one envelope. No retry loop (the spine owns backoff). Never raises for a
        transport condition: classify it into a Disposition."""
