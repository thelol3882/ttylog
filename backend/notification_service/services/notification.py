"""NotificationService - dispatch + read APIs for in-app notifications.

Two flavours of methods:

* **Dispatch** (`dispatch`, `dispatch_many`, `dispatch_role`, `broadcast`) - system actions, no `actor`
  argument (`broadcast` is the exception: a permissioned admin action).
* **User-facing reads** (`list_for_actor`, `get_for_actor`, `mark_read`, `mark_all_read`) - accept `actor`
  and enforce that the user touches their own data.

ONE WRITE PATH. The four dispatch methods are thin pass-throughs to `NotificationService._dispatch` - there
is no second implementation that can skip the preference gate. Nothing is enqueued inline: every job is
enqueued from `_after_commit`, which runs only AFTER the unit of work committed, so a client can never
observe a "created" push for a row whose transaction later rolled back.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Iterable, Iterator
from datetime import datetime
from typing import TYPE_CHECKING, Any, cast
from uuid import UUID

from core.errors import NotFoundError, ValidationError
from core.models import utcnow
from core.pagination import PageParams
from notification_service import realtime
from notification_service.channels.base import IN_APP_CHANNEL, Disposition
from notification_service.errors import NotificationsConfigError
from notification_service.events import AllNotificationsRead, NotificationRead, NotificationsDispatched
from notification_service.models import Notification
from notification_service.permissions import NotificationPermissions
from notification_service.registry import Message, compose_dedup_key, compose_group_key
from notification_service.repositories.protocols import NotificationDraft, NotificationFilter
from notification_service.runtime import maybe_await
from notification_service.services.delivery import bypass_muted_decisions
from notification_service.services.inapp import default_payload
from notification_service.services.ledger import build_attempt
from notification_service.services.preference_service import PreferenceResolver, Resolution
from notification_service.services.ratelimit import consume

if TYPE_CHECKING:
    from core.permissions import Actor
    from notification_service.runtime import Runtime

logger = logging.getLogger(__name__)


class NotificationService:
    def __init__(self, runtime: Runtime) -> None:
        self.rt = runtime

    # -- Dispatch (system actions, no actor) ------------------------------------------

    async def dispatch(
        self,
        *,
        recipient_id: UUID,
        type: str,
        title: str,
        body: str = "",
        data: dict[str, Any] | None = None,
        target_type: str | None = None,
        target_id: UUID | None = None,
        dedup_key: str | None = None,
        channel_data: dict[str, Any] | None = None,
        send_realtime: bool = True,
        respect_preferences: bool = True,
    ) -> Notification:
        """Create one notification for one recipient (a thin pass-through to `_dispatch`). On dedup
        suppression this returns the pre-existing row for `(recipient_id, dedup_key)` rather than None."""
        landed, coalesced, resolved_dedup_key = await self._dispatch(
            [recipient_id],
            type,
            title=title,
            body=body,
            data=data,
            target_type=target_type,
            target_id=target_id,
            dedup_key=dedup_key,
            channel_data=channel_data,
            send_realtime=send_realtime,
            respect_preferences=respect_preferences,
        )
        if landed:
            return landed[0]
        if coalesced:
            return coalesced[0]
        if resolved_dedup_key is not None:
            async with self.rt.uow_factory() as uow:
                existing = await uow.notifications.get_by_dedup_key(recipient_id, resolved_dedup_key)
            if existing is not None:
                return existing
        raise NotFoundError("Notification was suppressed but no existing row was found.")  # pragma: no cover

    async def dispatch_many(
        self,
        *,
        recipient_ids: Iterable[UUID],
        type: str,
        title: str,
        body: str = "",
        data: dict[str, Any] | None = None,
        target_type: str | None = None,
        target_id: UUID | None = None,
        dedup_key: str | None = None,
        channel_data: dict[str, Any] | None = None,
        send_realtime: bool = True,
        respect_preferences: bool = True,
    ) -> list[Notification]:
        """Fan-out one logical notification to many recipients. `respect_preferences` (default True)
        applies each recipient's per-type channel preferences (including the `in_app` axis) BEFORE the
        insert; an admin broadcast passes False so an operator override always lands - but the channel
        ALLOWLIST is never bypassable."""
        landed, coalesced, _ = await self._dispatch(
            recipient_ids,
            type,
            title=title,
            body=body,
            data=data,
            target_type=target_type,
            target_id=target_id,
            dedup_key=dedup_key,
            channel_data=channel_data,
            send_realtime=send_realtime,
            respect_preferences=respect_preferences,
        )
        return landed + coalesced

    async def dispatch_role(
        self,
        *,
        role: str,
        type: str,
        title: str,
        body: str = "",
        data: dict[str, Any] | None = None,
        target_type: str | None = None,
        target_id: UUID | None = None,
        dedup_key: str | None = None,
        channel_data: dict[str, Any] | None = None,
        send_realtime: bool = True,
        respect_preferences: bool = True,
    ) -> list[Notification]:
        """Notify every recipient `hooks.role_resolver` returns for *role*. Raises
        `NotificationsConfigError` - naming the hook - when no resolver is configured. A host's resolver is
        free to fold in additional audience rules (e.g. always including superusers): host policy."""
        resolver = self.rt.hooks.role_resolver
        if resolver is None:
            raise NotificationsConfigError(
                "dispatch_role() requires NotificationHooks.role_resolver (NOTIFICATIONS_ROLE_RESOLVER) to be "
                "configured: a callable (role: str) -> Iterable[user_id] | None."
            )
        # Validate up-front so callers get a typed 400 even when the role lookup happens to be empty.
        await self._validate_type(type)

        recipient_ids = sorted((await maybe_await(resolver(role))) or ())
        if not recipient_ids:
            logger.warning("notification.dispatch_role.no_recipients", extra={"role": role, "type": type})
            return []
        return await self.dispatch_many(
            recipient_ids=recipient_ids,
            type=type,
            title=title,
            body=body,
            data=data,
            target_type=target_type,
            target_id=target_id,
            dedup_key=dedup_key,
            channel_data=channel_data,
            send_realtime=send_realtime,
            respect_preferences=respect_preferences,
        )

    # -- the one write path -----------------------------------------------------------

    async def _dispatch(
        self,
        recipient_ids: Iterable[UUID],
        type: str,
        *,
        title: str,
        body: str = "",
        data: dict[str, Any] | None = None,
        target_type: str | None = None,
        target_id: UUID | None = None,
        dedup_key: str | None = None,
        channel_data: dict[str, Any] | None = None,
        send_realtime: bool = True,
        respect_preferences: bool = True,
    ) -> tuple[list[Notification], list[Notification], str | None]:
        """The single core every public dispatch method funnels through.

        THE SUPPRESSION ORDER, normative, FIRST-MATCH-WINS: (1) preferences -> `in_app` + per-channel
        `send`/`defer_until`; (2) dedup -> the partial unique index; (3) grouping -> a coalesced event
        creates no row and enqueues no outbound channel; (4) rate limit; (5) presence. Steps 4-5 are
        evaluated in `_after_commit`, per (landed row, channel) pair.

        Returns `(landed, coalesced, resolved_dedup_key)`."""
        rt = self.rt
        await self._validate_type(type)

        ids = list(recipient_ids)
        if not ids:
            return [], [], None

        payload_data = data or {}
        spec = rt.types.get_or_default(type)
        now = utcnow()
        now_ts = now.timestamp()
        resolved_dedup_key = dedup_key if dedup_key is not None else compose_dedup_key(spec, payload_data, now_ts)
        resolved_group_key = compose_group_key(spec, payload_data, now_ts)
        grouping_enabled = resolved_group_key is not None and rt.settings.grouping_enabled

        messages_by_lang: dict[str, Message] = {}

        def _message_for(lang: str) -> Message:
            if spec.copy is None:
                return Message(title=title, body=body)
            if lang not in messages_by_lang:
                messages_by_lang[lang] = spec.copy(payload_data, lang)
            return messages_by_lang[lang]

        async with rt.uow_factory() as uow:
            resolutions = await PreferenceResolver(rt).resolve(ids, type, now, uow=uow)
            if not respect_preferences:
                resolutions = bypass_muted_decisions(resolutions)

            coalesced: list[Notification] = []
            drafts: list[NotificationDraft] = []
            for uid in ids:
                resolution = resolutions[uid]
                message = _message_for(resolution.language)

                if grouping_enabled and resolution.in_app:
                    bumped = await uow.notifications.coalesce_into_open_group(
                        recipient_id=uid,
                        group_key=cast(str, resolved_group_key),
                        title=message.title,
                        body=message.body,
                        data=payload_data,
                        target_type=target_type,
                        target_id=target_id,
                        language=resolution.language,
                    )
                    if bumped is not None:
                        coalesced.append(bumped)
                        continue

                drafts.append(
                    NotificationDraft(
                        recipient_id=uid,
                        type=type,
                        title=message.title,
                        body=message.body,
                        data=payload_data,
                        target_type=target_type,
                        target_id=target_id,
                        in_app=resolution.in_app,
                        dedup_key=resolved_dedup_key,
                        group_key=resolved_group_key,
                        language=resolution.language,
                    )
                )

            landed = await uow.notifications.bulk_insert(drafts)
            landed_ids = {row.id for row in landed}

            # The suppression records go out as ONE batched write in the SAME transaction (the PROPAGATION.md
            # defect: igadin's copy costs SAVEPOINT+INSERT+RELEASE per suppressed recipient, O(3N) on a
            # heavily-deduped role fan-out). A dedup collision is visible as a SKIPPED record, not an
            # invisible drop. Pinned by tests: statement count is independent of recipient count.
            suppressed = [
                build_attempt(
                    notification_id=draft.id,
                    recipient_id=draft.recipient_id,
                    channel=IN_APP_CHANNEL,
                    address_key=str(draft.recipient_id),
                    attempt=1,
                    disposition=Disposition.SKIPPED,
                    detail="dedup_suppressed",
                )
                for draft in drafts
                if draft.id not in landed_ids
            ]
            if suppressed:
                await uow.ledger.record_many(suppressed)
            await uow.commit()

        logger.info(
            "notification.dispatched",
            extra={"type": type, "recipient_count": len(landed), "coalesced_count": len(coalesced)},
        )
        await self._after_commit(
            resolutions,
            landed,
            coalesced,
            spec=spec,
            send_realtime=send_realtime,
            channel_data=channel_data,
            respect_preferences=respect_preferences,
        )
        if rt.events is not None and (landed or coalesced):
            rt.events.publish(
                NotificationsDispatched(
                    type=type,
                    landed_ids=tuple(n.id for n in landed),
                    coalesced_ids=tuple(n.id for n in coalesced),
                )
            )
        return landed, coalesced, resolved_dedup_key

    async def _validate_type(self, type_value: str) -> None:
        fn = self.rt.hooks.known_types
        if fn is None:
            return
        known = await maybe_await(fn())
        if known is None:
            return
        if type_value not in known:
            raise ValidationError(
                f"Unknown notification type {type_value!r}. Register it, or configure NotificationHooks.known_types "
                f"to accept it.",
                details={"type": type_value},
            )

    async def _after_commit(
        self,
        resolutions: dict[UUID, Resolution],
        landed: list[Notification],
        coalesced: list[Notification],
        *,
        spec: Any,
        send_realtime: bool,
        channel_data: dict[str, Any] | None,
        respect_preferences: bool,
    ) -> None:
        """Runs only after the unit of work committed.

        Guard is `if not landed and not coalesced: return` (NOT `if not landed`): the ordinary
        single-recipient grouping case is exactly one recipient whose event coalesced, leaving `landed == []`.

        In order:

        1. When `send_realtime`: `push_batch` for every `in_app=True` row across BOTH `landed` and
           `coalesced`, chunked to `fanout_chunk`.
        2. `coalesced` rows enqueue NO outbound channel. Instead, for every channel where the recipient's
           preference decision says `send`, record ONE SKIPPED/`grouped` ledger row.
        3. For each currently enabled channel, over `landed` ONLY: partition into "send now" and
           "deferred[eta]" per that recipient's resolved `ChannelDecision`, dropping `send=False`. Per
           (row, channel) pair, first-match-wins: rate limit, then presence.

        Enqueues are O(channels x ceil(N / chunk)), never O(N)."""
        from notification_service.jobs import JOB_DELIVER_BATCH, JOB_PUSH_BATCH

        rt = self.rt
        if not landed and not coalesced:
            return

        chunk_size = rt.settings.fanout_chunk
        now = utcnow()

        if send_realtime:
            in_app_ids = [str(n.id) for n in (*landed, *coalesced) if n.in_app]
            for chunk in _chunked(in_app_ids, chunk_size):
                await rt.enqueue(JOB_PUSH_BATCH, {"notification_ids": chunk})

        channel_names = list(rt.enabled_channels())

        async with rt.ledger.batch():
            # Coalesced rows: no outbound send, one SKIPPED/'grouped' record per channel the recipient
            # would otherwise have received.
            for notification in coalesced:
                resolution = resolutions.get(notification.recipient_id)
                if resolution is None:
                    continue
                for name in channel_names:
                    decision = resolution.decisions.get(name)
                    if decision is None or not decision.send:
                        continue
                    await self._skip(notification, name, "grouped")

            # Rate limiting: consumed ONCE per landed row (not once per channel).
            row_within_budget: dict[UUID, bool] = {}
            if spec.rate_limit is not None and rt.settings.rate_limit_enabled:
                for notification in landed:
                    row_within_budget[notification.id] = await consume(
                        rt.cache, user_id=notification.recipient_id, limit=spec.rate_limit, now=now
                    )

            # Presence: consulted ONCE for the whole batch of landed recipients - never per channel.
            suppress_channels = set(rt.settings.presence_suppress_channels)
            online_ids: set[UUID] = set()
            presence_reader = rt.hooks.presence_reader
            if presence_reader is not None and suppress_channels & set(channel_names):
                online_ids = set(await maybe_await(presence_reader({n.recipient_id for n in landed})))

            for name in channel_names:
                immediate: list[str] = []
                deferred: dict[datetime, list[str]] = defaultdict(list)
                for notification in landed:
                    resolution = resolutions.get(notification.recipient_id)
                    if resolution is None:
                        continue
                    decision = resolution.decisions.get(name)
                    if decision is None or not decision.send:
                        continue

                    required = name in spec.required_channels

                    if not required and notification.id in row_within_budget and not row_within_budget[notification.id]:
                        await self._skip(notification, name, "rate_limited")
                        continue

                    if (
                        not required
                        and decision.defer_until is None
                        and name in suppress_channels
                        and notification.in_app
                        and notification.recipient_id in online_ids
                    ):
                        await self._skip(notification, name, "recipient_present")
                        continue

                    if decision.defer_until is not None:
                        deferred[decision.defer_until.replace(second=0, microsecond=0)].append(str(notification.id))
                    else:
                        immediate.append(str(notification.id))

                kwargs_base = {
                    "channel": name,
                    "attempt": 1,
                    "hops": 0,
                    "channel_data": channel_data,
                    "respect_preferences": respect_preferences,
                }
                for chunk in _chunked(immediate, chunk_size):
                    await rt.enqueue(JOB_DELIVER_BATCH, {**kwargs_base, "notification_ids": chunk})
                for eta, ids_at_eta in deferred.items():
                    for chunk in _chunked(ids_at_eta, chunk_size):
                        await rt.enqueue(JOB_DELIVER_BATCH, {**kwargs_base, "notification_ids": chunk}, eta=eta)

    async def _skip(self, notification: Notification, channel: str, detail: str) -> None:
        await self.rt.ledger.record(
            notification_id=notification.id,
            recipient_id=notification.recipient_id,
            channel=channel,
            address_key="",
            attempt=1,
            disposition=Disposition.SKIPPED,
            detail=detail,
        )

    # -- User-facing reads (actor-scoped) ---------------------------------------------

    async def list_for_actor(
        self, actor: Actor, flt: NotificationFilter, params: PageParams
    ) -> tuple[list[Notification], int, PageParams]:
        async with self.rt.uow_factory() as uow:
            return await uow.notifications.page_for_user(actor.id, flt, params)

    async def get_for_actor(self, *, actor: Actor, notification_id: UUID) -> Notification:
        async with self.rt.uow_factory() as uow:
            notification = await uow.notifications.get_for_user(actor.id, notification_id)
        if notification is None:
            raise NotFoundError("Notification not found")
        return notification

    async def mark_read(self, *, actor: Actor, notification_id: UUID) -> Notification:
        async with self.rt.uow_factory() as uow:
            notification = await uow.notifications.get_for_user(actor.id, notification_id)
            if notification is None:
                raise NotFoundError("Notification not found")
            was_unread = not notification.is_read
            notification = await uow.notifications.mark_read(notification)
            await uow.commit()
        if was_unread:
            await self._push_state_event(actor.id, "notification.read", {"id": str(notification.id)})
            if self.rt.events is not None:
                self.rt.events.publish(NotificationRead(user_id=actor.id, notification_id=notification.id))
        return notification

    async def unread_snapshot_for_actor(self, *, actor: Actor, limit: int) -> dict[str, Any]:
        """Build the realtime snapshot payload (unread rows + total count) via `hooks.in_app_serializer`."""
        async with self.rt.uow_factory() as uow:
            rows, total = await uow.notifications.unread_snapshot_for_user(actor.id, limit=limit)
        serializer = self.rt.hooks.in_app_serializer
        if serializer is not None:
            results = await maybe_await(serializer(rows))
        else:
            results = [default_payload(row) for row in rows]
        return {"results": results, "unread_count": total}

    async def mark_all_read(self, *, actor: Actor) -> int:
        async with self.rt.uow_factory() as uow:
            updated = await uow.notifications.mark_all_read_for_user(actor.id)
            await uow.commit()
        if updated:
            await self._push_state_event(actor.id, "notification.all_read", {"updated": updated})
            if self.rt.events is not None:
                self.rt.events.publish(AllNotificationsRead(user_id=actor.id, updated=updated))
        return updated

    # -- Admin reads / broadcast ------------------------------------------------------

    async def _check_permission(self, actor: Actor, permission: str) -> None:
        check = self.rt.hooks.permission_check
        if check is None:
            from core.permissions import require_admin

            require_admin(actor)  # the default has no per-permission axis
        else:
            await maybe_await(check(actor, permission))

    async def list_all_for_admin(
        self, *, actor: Actor, flt: NotificationFilter, params: PageParams
    ) -> tuple[list[Notification], int, PageParams]:
        """Every user's notifications, unfiltered by recipient (not in_app-scoped)."""
        await self._check_permission(actor, NotificationPermissions.VIEW_ALL)
        async with self.rt.uow_factory() as uow:
            return await uow.notifications.page_all(flt, params)

    async def get_for_admin(self, *, actor: Actor, notification_id: UUID) -> Notification:
        await self._check_permission(actor, NotificationPermissions.VIEW_ALL)
        async with self.rt.uow_factory() as uow:
            notification = await uow.notifications.get_by_id(notification_id)
        if notification is None:
            raise NotFoundError("Notification not found")
        return notification

    async def broadcast(
        self,
        *,
        actor: Actor,
        recipient: UUID | None = None,
        recipients: Iterable[UUID] | None = None,
        role: str | None = None,
        type: str,
        title: str,
        body: str = "",
        data: dict[str, Any] | None = None,
        send_realtime: bool = True,
    ) -> list[Notification]:
        """Admin broadcast - exactly one of recipient/recipients/role. Always `respect_preferences=False`,
        so an operator override lands regardless of the recipient's own preference matrix (the channel
        allowlist is still never bypassable)."""
        await self._check_permission(actor, NotificationPermissions.DISPATCH)

        provided = [recipient is not None, recipients is not None, role is not None]
        if sum(provided) != 1:
            raise ValidationError("Exactly one of 'recipient', 'recipients', or 'role' must be provided.")

        await self._validate_type(type)

        if recipient is not None:
            notification = await self.dispatch(
                recipient_id=recipient,
                type=type,
                title=title,
                body=body,
                data=data,
                send_realtime=send_realtime,
                respect_preferences=False,
            )
            return [notification]

        if recipients is not None:
            recipient_list = list(recipients)
            if not recipient_list:
                raise ValidationError("'recipients' must contain at least one user id.")
            return await self.dispatch_many(
                recipient_ids=recipient_list,
                type=type,
                title=title,
                body=body,
                data=data,
                send_realtime=send_realtime,
                respect_preferences=False,
            )

        return await self.dispatch_role(
            role=cast(str, role),
            type=type,
            title=title,
            body=body,
            data=data,
            send_realtime=send_realtime,
            respect_preferences=False,
        )

    # -- realtime state-event push (inline, unlike "created") -------------------------

    async def _push_state_event(self, user_id: UUID, msg_type: str, data: dict[str, Any]) -> None:
        """Best-effort realtime push for a state change (`notification.read` / `notification.all_read`).
        `mark_read`/`mark_all_read` stay inline: single, user-initiated, no fan-out. Failures are swallowed
        by `realtime.publish` (a broker hiccup must not roll back the persisted row)."""
        await realtime.publish(self.rt.hooks, user_id, msg_type, data)


def _chunked(seq: list[str], size: int) -> Iterator[list[str]]:
    size = max(size, 1)
    for i in range(0, len(seq), size):
        yield seq[i : i + size]
