"""Test doubles for code that dispatches notifications (importable without pytest)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, ClassVar
from uuid import UUID

from core.db import SessionFactory
from notification_service.channels import base as channel_base
from notification_service.channels.base import ChannelOutcome, ChannelSpec, Disposition, Envelope
from notification_service.enqueue import JobRunner
from notification_service.runtime import NotificationHooks, Runtime, build_runtime
from notification_service.settings import NotificationsSettings

__all__ = [
    "EnqueuedJob",
    "FakeAddress",
    "FakeChannel",
    "InlineEnqueuer",
    "RecordingEnqueuer",
    "make_runtime",
    "make_settings",
]


@dataclass(frozen=True)
class EnqueuedJob:
    job: str
    kwargs: dict[str, Any]
    eta: datetime | None = None
    countdown: float | None = None
    queue: str | None = None


class RecordingEnqueuer:
    """Records every enqueue; runs nothing. `run_all(runtime)` replays them."""

    def __init__(self) -> None:
        self.calls: list[EnqueuedJob] = []

    async def enqueue(
        self,
        job: str,
        kwargs: dict[str, Any],
        *,
        eta: datetime | None = None,
        countdown: float | None = None,
        queue: str | None = None,
    ) -> None:
        self.calls.append(EnqueuedJob(job, dict(kwargs), eta, countdown, queue))

    def of(self, job: str) -> list[EnqueuedJob]:
        return [c for c in self.calls if c.job == job]


class InlineEnqueuer(RecordingEnqueuer):
    """Records AND runs the job immediately (ignoring eta/countdown) through `bind(runner)`: end-to-end tests."""

    def __init__(self) -> None:
        super().__init__()
        self._runner: JobRunner | None = None

    def bind(self, runner: JobRunner) -> None:
        self._runner = runner

    async def enqueue(self, job: str, kwargs: dict[str, Any], **kw: Any) -> None:
        await super().enqueue(job, kwargs, **kw)
        if self._runner is not None:
            await self._runner(job, kwargs)


def make_settings(**overrides: Any) -> NotificationsSettings:
    """Settings for tests: no env reads, a fixed VAPID pair when web push is wanted via `vapid=True`."""
    vapid = overrides.pop("vapid", False)
    values: dict[str, Any] = dict(overrides)
    if vapid:
        from notification_service.channels.web_push.testkit import (
            TEST_VAPID_PRIVATE_KEY,
            TEST_VAPID_PUBLIC_KEY,
            TEST_VAPID_SUBJECT,
        )

        values.setdefault("vapid_private_key", TEST_VAPID_PRIVATE_KEY)
        values.setdefault("vapid_public_key", TEST_VAPID_PUBLIC_KEY)
        values.setdefault("vapid_subject", TEST_VAPID_SUBJECT)
    return NotificationsSettings(_env_file=None, **values)  # type: ignore[call-arg]


def make_runtime(
    factory: SessionFactory,
    settings: NotificationsSettings | None = None,
    *,
    hooks: NotificationHooks | None = None,
    enqueuer: Any = None,
    **kwargs: Any,
) -> Runtime:
    """A runtime over `factory` with a `RecordingEnqueuer` unless another is given."""
    rt = build_runtime(
        factory,
        settings or make_settings(),
        hooks=hooks,
        enqueuer=enqueuer if enqueuer is not None else RecordingEnqueuer(),
        **kwargs,
    )
    if isinstance(rt.enqueuer, InlineEnqueuer):
        from notification_service.jobs import run_job

        runtime = rt

        async def _runner(name: str, kw: dict[str, Any]) -> object:
            return await run_job(runtime, name, kw)

        rt.enqueuer.bind(_runner)
    return rt


@dataclass(frozen=True, slots=True)
class FakeAddress:
    user_id: UUID | None
    key: str


class FakeChannel(channel_base.Channel[FakeAddress]):
    """A scriptable channel: every user has one address; `outcomes` is consumed one per `send` (the last
    repeats); `sent` records what was sent. Subclass or construct with a custom `spec` per test."""

    spec: ClassVar[ChannelSpec] = ChannelSpec(
        name="fake",
        label_i18n={"en": "Fake"},
        default_on_types=frozenset(),
        max_payload_bytes=1000,
        prunes_dead_addresses=True,
    )

    def __init__(
        self,
        *,
        name: str | None = None,
        default_on_types: frozenset[str] | None = None,
        outcomes: Sequence[Disposition | BaseException] = (Disposition.DELIVERED,),
        has_address: bool = True,
        quiet_hours_exempt: bool = False,
        user_configurable: bool = True,
        user_master_switch: bool = False,
        requires_settings: tuple[str, ...] = (),
    ) -> None:
        import dataclasses

        overrides: dict[str, Any] = {
            "quiet_hours_exempt": quiet_hours_exempt,
            "user_configurable": user_configurable,
            "user_master_switch": user_master_switch,
            "requires_settings": requires_settings,
        }
        if name is not None:
            overrides["name"] = name
        if default_on_types is not None:
            overrides["default_on_types"] = default_on_types
        self.spec = dataclasses.replace(type(self).spec, **overrides)  # per-instance spec
        self.outcomes = list(outcomes)
        self.has_address = has_address
        self.sent: list[Envelope[FakeAddress]] = []
        self.built: list[Mapping[str, Any] | None] = []
        self.forgotten: list[str] = []
        self.resolve_calls = 0

    async def resolve_addresses(self, user_ids: Sequence[UUID]) -> Mapping[UUID, Sequence[FakeAddress]]:
        self.resolve_calls += 1
        if not self.has_address:
            return {}
        return {uid: [FakeAddress(uid, f"{self.spec.name}-{uid}")] for uid in user_ids}

    def build(self, *, notification: Any, address: FakeAddress, lang: str, channel_data: Mapping[str, Any] | None = None) -> Envelope[FakeAddress]:
        self.built.append(channel_data)
        return Envelope(address=address, lang=lang, payload={"title": notification.title}, notification_id=notification.id, user_id=address.user_id)

    async def send(self, envelope: Envelope[FakeAddress]) -> ChannelOutcome:
        self.sent.append(envelope)
        nxt = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        if isinstance(nxt, BaseException):
            raise nxt
        return ChannelOutcome(
            address_key=envelope.address.key, disposition=nxt, notification_id=envelope.notification_id, provider_status="x"
        )

    async def forget_address(self, address_key: str, *, user_id: UUID | None = None) -> None:
        self.forgotten.append(address_key)
