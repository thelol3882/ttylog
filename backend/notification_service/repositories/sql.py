"""SQLAlchemy adapters. Repositories flush, they never commit (the UoW commits)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime, time
from typing import Any
from uuid import UUID

from sqlalchemy import and_, delete, func, select, update
from sqlalchemy.exc import IntegrityError

from core.context import get_current_actor_id
from core.errors import ConflictError
from core.models import utcnow
from core.pagination import PageParams, apply_ordering, paginate_select
from core.repositories import SqlRepository
from notification_service.models import DeliveryAttempt, Notification, NotificationPreference, WebPushSubscription
from notification_service.repositories.protocols import NotificationDraft, NotificationFilter


def _insert_ignoring_conflicts(session: Any, model: type) -> Any:
    """Dialect-specific `INSERT ... ON CONFLICT DO NOTHING` (PostgreSQL in production, SQLite in tests)."""
    name = session.sync_session.get_bind().dialect.name
    if name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:  # pragma: no cover
        raise NotImplementedError(f"ON CONFLICT DO NOTHING is not supported on {name!r}")
    return insert(model).on_conflict_do_nothing()


class SqlNotificationRepository(SqlRepository[Notification]):
    model = Notification

    @staticmethod
    def _apply_filter(stmt: Any, flt: NotificationFilter) -> Any:
        if flt.is_read is not None:
            stmt = stmt.where(Notification.is_read.is_(flt.is_read))
        # `unread_only=false` is intentionally a no-op (NOT "read only"); clients use is_read=true for that.
        if flt.unread_only:
            stmt = stmt.where(Notification.is_read.is_(False))
        if flt.type:
            stmt = stmt.where(Notification.type == flt.type)
        return stmt

    async def page_for_user(
        self, user_id: UUID, flt: NotificationFilter, params: PageParams
    ) -> tuple[list[Notification], int, PageParams]:
        # `in_app=True` scopes to the recipient's inbox: the row is always written, even for a muted
        # recipient, so "row exists" is not the inbox filter.
        stmt = self._select().where(Notification.recipient_id == user_id, Notification.in_app.is_(True))
        stmt = self._apply_filter(stmt, flt)
        # Client `?ordering=` is ignored (Django view declared no ordering_fields): always -created_at.
        stmt = apply_ordering(stmt, None, {}, default=("-created_at",))
        return await paginate_select(self.session, stmt, params)

    async def page_all(
        self, flt: NotificationFilter, params: PageParams
    ) -> tuple[list[Notification], int, PageParams]:
        """Admin-side listing: every user's notifications, muted or not (NOT in_app-scoped)."""
        stmt = self._apply_filter(self._select(), flt)
        stmt = apply_ordering(stmt, None, {}, default=("-created_at",))
        return await paginate_select(self.session, stmt, params)

    async def get_for_user(self, user_id: UUID, notification_id: UUID) -> Notification | None:
        return await self.session.scalar(
            self._select().where(Notification.id == notification_id, Notification.recipient_id == user_id)
        )

    async def get_by_dedup_key(self, recipient_id: UUID, dedup_key: str) -> Notification | None:
        """The pre-existing row for a suppressed `(recipient, dedup_key)` pair. Deliberately NOT
        in_app-scoped: the row may carry in_app=False for a recipient who muted the type entirely."""
        return await self.session.scalar(
            self._select().where(Notification.recipient_id == recipient_id, Notification.dedup_key == dedup_key)
        )

    async def unread_snapshot_for_user(self, user_id: UUID, *, limit: int) -> tuple[list[Notification], int]:
        """`(latest `limit` unread rows newest first, TOTAL unread count)`: the count is not capped by
        `limit`, so the bell can show "99+" correctly."""
        unread = and_(
            Notification.recipient_id == user_id, Notification.is_read.is_(False), Notification.in_app.is_(True)
        )
        rows = (
            await self.session.scalars(
                self._select().where(unread).order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit)
            )
        ).all()
        total = await self.session.scalar(select(func.count()).select_from(Notification).where(unread))
        return list(rows), int(total or 0)

    async def bulk_insert(self, drafts: Sequence[NotificationDraft]) -> list[Notification]:
        """ONE `INSERT ... ON CONFLICT DO NOTHING` for the whole fan-out, each row its own copy; returns
        ONLY the rows that landed (one re-select), in draft order.

        `ON CONFLICT DO NOTHING` is load-bearing, not an optimisation: under at-least-once delivery two
        redeliveries of the same dispatch can both win a SELECT-then-INSERT race, and only the partial
        unique index on `(recipient_id, dedup_key)` closes that atomically. Because nothing is RETURNed for
        a skipped row, the re-select against the ids the caller generated is the only way to tell an insert
        from a dedup suppression."""
        if not drafts:
            return []
        actor = get_current_actor_id()
        now = utcnow()
        rows = [
            {
                "id": d.id,
                "recipient_id": d.recipient_id,
                "type": d.type,
                "title": d.title,
                "body": d.body,
                "data": d.data,
                "target_type": d.target_type,
                "target_id": d.target_id,
                "in_app": d.in_app,
                "is_read": False,
                "dedup_key": d.dedup_key,
                "group_key": d.group_key,
                "group_count": 1,
                "language": d.language,
                "version": 0,
                "created_at": now,
                "updated_at": now,
                "created_by": actor,
                "updated_by": actor,
            }
            for d in drafts
        ]
        await self.session.execute(_insert_ignoring_conflicts(self.session, Notification), rows)
        landed = {
            row.id: row
            for row in (
                await self.session.scalars(
                    self._select()
                    .where(Notification.id.in_([d.id for d in drafts]))
                    .execution_options(populate_existing=True)
                )
            ).all()
        }
        return [landed[d.id] for d in drafts if d.id in landed]

    def _group_lock_statement(self, *, recipient_id: UUID, group_key: str) -> Any:
        """The `SELECT ... FOR UPDATE` that `coalesce_into_open_group` locks the candidate row with. Split
        out so a test can assert the lock is REQUESTED. POSTGRES-ONLY protection (SQLite drops the clause)."""
        return (
            self._select()
            .where(
                Notification.recipient_id == recipient_id,
                Notification.group_key == group_key,
                Notification.is_read.is_(False),
                Notification.in_app.is_(True),
            )
            .order_by(Notification.created_at.desc())
            .limit(1)
            .with_for_update()
        )

    async def coalesce_into_open_group(
        self,
        *,
        recipient_id: UUID,
        group_key: str,
        title: str,
        body: str,
        data: dict[str, Any],
        target_type: str | None,
        target_id: UUID | None,
        language: str,
    ) -> Notification | None:
        """Bump an existing, unread, in-app row sharing `(recipient_id, group_key)` instead of inserting a
        new one. Returns the updated row, or None on a miss (the caller inserts a fresh draft).

        Pinned decisions: the match REQUIRES is_read=False and in_app=True (a read grouped row is never
        resurrected; a muted-bell recipient never coalesces); `created_at` is NEVER touched (the bell orders
        by it; `updated_at` carries recency); `language` is replaced with the newest event's; the count is
        bumped with an atomic `group_count = group_count + 1`. `FOR UPDATE` closes the concurrent-bump race
        on PostgreSQL. The FIRST-INSERT race (two concurrent dispatches that both find no unread row) is not
        closed here and yields two bell rows instead of one: degraded, never corrupt."""
        row = await self.session.scalar(self._group_lock_statement(recipient_id=recipient_id, group_key=group_key))
        if row is None:
            return None
        extra: dict[str, Any] = {}
        actor = get_current_actor_id()
        if actor is not None:
            extra["updated_by"] = actor
        await self.session.execute(
            update(Notification)
            .where(Notification.id == row.id)
            .values(
                group_count=Notification.group_count + 1,
                title=title,
                body=body,
                data=data,
                target_type=target_type,
                target_id=target_id,
                language=language,
                updated_at=utcnow(),
                **extra,
            )
            .execution_options(synchronize_session=False)
        )
        await self.session.refresh(row)
        return row

    async def for_delivery(self, notification_ids: Sequence[UUID]) -> list[Notification]:
        """Rows for the delivery layer in ONE query (`recipient_id` is a plain column: nothing lazy)."""
        ids = list(notification_ids)
        if not ids:
            return []
        return list((await self.session.scalars(self._select().where(Notification.id.in_(ids)))).all())

    async def types_for(self, notification_ids: Sequence[UUID]) -> dict[UUID, str]:
        ids = list(notification_ids)
        if not ids:
            return {}
        result = await self.session.execute(select(Notification.id, Notification.type).where(Notification.id.in_(ids)))
        return {row[0]: row[1] for row in result.all()}

    async def mark_read(self, notification: Notification) -> Notification:
        """Idempotent: re-calling on an already-read row leaves `read_at` / `updated_at` unchanged. Like
        Django's queryset `update`, it does not bump `version`."""
        if notification.is_read:
            return notification
        now = utcnow()
        await self.session.execute(
            update(Notification)
            .where(Notification.id == notification.id)
            .values(is_read=True, read_at=now, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        await self.session.refresh(notification)
        return notification

    async def mark_all_read_for_user(self, user_id: UUID) -> int:
        """Flip every unread INBOX row (in_app=True: a muted-channel row was never in the inbox, so it is
        neither counted nor mutated) to read; returns how many."""
        now = utcnow()
        result = await self.session.execute(
            update(Notification)
            .where(
                Notification.recipient_id == user_id,
                Notification.is_read.is_(False),
                Notification.in_app.is_(True),
            )
            .values(is_read=True, read_at=now, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        return int(result.rowcount or 0)  # type: ignore[attr-defined]


class SqlNotificationPreferenceRepository(SqlRepository[NotificationPreference]):
    model = NotificationPreference

    async def get_for_user(self, user_id: UUID) -> NotificationPreference | None:
        return await self.session.scalar(self._select().where(NotificationPreference.user_id == user_id))

    async def get_for_users(self, user_ids: Iterable[UUID]) -> dict[UUID, NotificationPreference]:
        """Bulk fetch keyed by user_id: an N-recipient dispatch costs ONE query regardless of N. Users
        without a row are absent (the caller fills defaults)."""
        ids = list(user_ids)
        if not ids:
            return {}
        rows = (await self.session.scalars(self._select().where(NotificationPreference.user_id.in_(ids)))).all()
        return {row.user_id: row for row in rows}

    async def save(
        self,
        *,
        user_id: UUID,
        version: int,
        channels: dict[str, Any] | None = None,
        channel_master: dict[str, Any] | None = None,
        quiet_hours_enabled: bool | None = None,
        quiet_hours_start: time | None = None,
        quiet_hours_end: time | None = None,
        timezone_name: str | None = None,
        language: str | None = None,
        default_timezone: str = "UTC",
    ) -> NotificationPreference:
        """Create-or-update the single row for `user_id` with optimistic locking.

        Only the provided (non-None) fields are written. A missing row reads as the synthetic version 0, so
        creating it is the first write and jumps straight to version 1 (a repeated PATCH(version=0) then
        conflicts). Updates go through `optimistic_update` (`UPDATE ... WHERE version = :v`), so two racing
        writers cannot both win. `timezone` falls back to the deployment default at creation time."""
        row = await self.get_for_user(user_id)
        provided: dict[str, Any] = {
            k: v
            for k, v in {
                "channels": channels,
                "channel_master": channel_master,
                "quiet_hours_enabled": quiet_hours_enabled,
                "quiet_hours_start": quiet_hours_start,
                "quiet_hours_end": quiet_hours_end,
                "timezone": timezone_name,
                "language": language,
            }.items()
            if v is not None
        }
        if row is None:
            new = NotificationPreference(
                user_id=user_id,
                channels=provided.get("channels", {}),
                channel_master=provided.get("channel_master", {}),
                quiet_hours_enabled=bool(provided.get("quiet_hours_enabled", False)),
                quiet_hours_start=provided.get("quiet_hours_start"),
                quiet_hours_end=provided.get("quiet_hours_end"),
                timezone=provided.get("timezone") or default_timezone,
                language=provided.get("language", ""),
                version=1,
            )
            try:
                async with self.session.begin_nested():
                    self.session.add(new)
                    await self.session.flush()
            except IntegrityError:
                raise ConflictError(
                    "Settings were modified elsewhere. Please refresh and try again.",
                    details={"expected_version": version, "current_version": 1},
                ) from None
            return new
        return await self.optimistic_update(row.id, version, provided)


class SqlWebPushSubscriptionRepository(SqlRepository[WebPushSubscription]):
    model = WebPushSubscription

    async def get_by_address_key(self, address_key: str) -> WebPushSubscription | None:
        return await self.session.scalar(self._select().where(WebPushSubscription.address_key == address_key))

    async def list_for_user(self, user_id: UUID) -> list[WebPushSubscription]:
        stmt = (
            self._select()
            .where(WebPushSubscription.user_id == user_id)
            .order_by(WebPushSubscription.created_at.desc(), WebPushSubscription.id.asc())
        )
        return list((await self.session.scalars(stmt)).all())

    async def upsert(
        self,
        *,
        user_id: UUID,
        endpoint: str,
        address_key: str,
        p256dh: str,
        auth: str,
        application_server_key: str,
        scope: str,
        user_agent: str,
    ) -> tuple[WebPushSubscription, bool]:
        """Create-or-REASSIGN the single row for `address_key`.

        `address_key` is the whole-table uniqueness key: if a different user already owns the row for this
        endpoint, this call REASSIGNS it (user included) rather than raising or creating a second row. The
        update is a single `UPDATE ... SET version = version + 1`, so concurrent re-registrations are safe."""
        values: dict[str, Any] = {
            "user_id": user_id,
            "endpoint": endpoint,
            "p256dh": p256dh,
            "auth": auth,
            "application_server_key": application_server_key,
            "scope": scope,
            "user_agent": user_agent,
            "last_seen_at": utcnow(),
        }
        actor = get_current_actor_id()
        for _ in range(2):
            result = await self.session.execute(
                update(WebPushSubscription)
                .where(WebPushSubscription.address_key == address_key)
                .values(
                    **values,
                    version=WebPushSubscription.version + 1,
                    updated_at=utcnow(),
                    **({"updated_by": actor} if actor is not None else {}),
                )
                .execution_options(synchronize_session=False)
            )
            if result.rowcount:  # type: ignore[attr-defined]
                row = await self.session.scalar(
                    self._select()
                    .where(WebPushSubscription.address_key == address_key)
                    .execution_options(populate_existing=True)
                )
                assert row is not None
                return row, False
            new = WebPushSubscription(address_key=address_key, **values)
            try:
                async with self.session.begin_nested():
                    self.session.add(new)
                    await self.session.flush()
            except IntegrityError:
                continue  # lost a creation race: the next loop iteration takes the UPDATE path
            return new, True
        raise ConflictError("Subscription was modified concurrently. Please retry.")

    async def delete_by_address_key(self, address_key: str, user_id: UUID | None = None) -> int:
        """Idempotent; returns the rows actually deleted (0 or 1)."""
        stmt = delete(WebPushSubscription).where(WebPushSubscription.address_key == address_key)
        if user_id is not None:  # owner-scoped: never delete a row reassigned to someone else
            stmt = stmt.where(WebPushSubscription.user_id == user_id)
        result = await self.session.execute(stmt)
        return int(result.rowcount or 0)  # type: ignore[attr-defined]

    async def delete_for_user(self, user_id: UUID, subscription_id: UUID) -> int:
        """Scoped delete: 0 (deletes nothing) when the row belongs to a different user, so the caller can
        answer 404 without ever checking ownership itself."""
        result = await self.session.execute(
            delete(WebPushSubscription).where(
                WebPushSubscription.id == subscription_id, WebPushSubscription.user_id == user_id
            )
        )
        return int(result.rowcount or 0)  # type: ignore[attr-defined]

    async def resolve_for_users(
        self, user_ids: Iterable[UUID]
    ) -> dict[UUID, list[tuple[str, str, str, str, str]]]:
        """`{user_id: [(endpoint, p256dh, auth, address_key, scope), ...]}` in EXACTLY ONE query for any
        recipient count and ZERO for an empty list."""
        ids = list(user_ids)
        if not ids:
            return {}
        result = await self.session.execute(
            select(
                WebPushSubscription.user_id,
                WebPushSubscription.endpoint,
                WebPushSubscription.p256dh,
                WebPushSubscription.auth,
                WebPushSubscription.address_key,
                WebPushSubscription.scope,
            )
            .where(WebPushSubscription.user_id.in_(ids))
            .order_by(WebPushSubscription.created_at, WebPushSubscription.id)
        )
        out: dict[UUID, list[tuple[str, str, str, str, str]]] = {}
        for uid, endpoint, p256dh, auth, address_key, scope in result.all():
            out.setdefault(uid, []).append((endpoint, p256dh, auth, address_key, scope))
        return out


class SqlDeliveryAttemptRepository(SqlRepository[DeliveryAttempt]):
    """Append-only operational data with its own lifecycle (write buffer, dead-letter replay, pruning)."""

    model = DeliveryAttempt

    async def record_many(self, rows: Sequence[DeliveryAttempt]) -> None:
        """The buffered ledger write: one flush of N rows (O(ceil(N/chunk)) statements, not O(N))."""
        if not rows:
            return
        self.session.add_all(list(rows))
        await self.session.flush()

    @staticmethod
    def _dead_letter(stmt: Any) -> Any:
        return stmt.where(DeliveryAttempt.disposition == "failed", DeliveryAttempt.replayed_at.is_(None))

    async def dead_letters(
        self,
        *,
        attempt_ids: Sequence[UUID] | None = None,
        channel: str | None = None,
        since: datetime | None = None,
        limit: int,
    ) -> list[DeliveryAttempt]:
        """`attempt_ids`, when given, is applied in SQL BEFORE `limit`: a row named explicitly must never be
        dropped just because it is not among the newest `limit` dead letters."""
        stmt = self._dead_letter(self._select())
        if attempt_ids is not None:
            stmt = stmt.where(DeliveryAttempt.id.in_(list(attempt_ids)))
        if channel is not None:
            stmt = stmt.where(DeliveryAttempt.channel == channel)
        if since is not None:
            stmt = stmt.where(DeliveryAttempt.occurred_at >= since)
        stmt = stmt.order_by(DeliveryAttempt.occurred_at.desc(), DeliveryAttempt.id.desc()).limit(limit)
        return list((await self.session.scalars(stmt)).all())

    async def mark_replayed(self, attempt_ids: Sequence[UUID], *, at: datetime) -> int:
        if not attempt_ids:
            return 0
        result = await self.session.execute(
            update(DeliveryAttempt)
            .where(DeliveryAttempt.id.in_(list(attempt_ids)))
            .values(replayed_at=at)
            .execution_options(synchronize_session=False)
        )
        return int(result.rowcount or 0)  # type: ignore[attr-defined]

    async def prune(
        self, *, ordinary_before: datetime, deadletter_before: datetime, batch_size: int
    ) -> tuple[int, int]:
        """Two BOUNDED deletes so neither takes a long lock (select a page of ids, delete by id).

        "Ordinary" rows are everything that is NOT an un-replayed dead letter: a dead letter, however old,
        survives the ordinary sweep and is only removed once it crosses the (always later) dead-letter
        horizon, whether or not it was eventually replayed."""
        ordinary_ids = list(
            (
                await self.session.scalars(
                    select(DeliveryAttempt.id)
                    .where(DeliveryAttempt.occurred_at < ordinary_before)
                    .where(~((DeliveryAttempt.disposition == "failed") & DeliveryAttempt.replayed_at.is_(None)))
                    .limit(batch_size)
                )
            ).all()
        )
        ordinary_deleted = 0
        if ordinary_ids:
            res = await self.session.execute(delete(DeliveryAttempt).where(DeliveryAttempt.id.in_(ordinary_ids)))
            ordinary_deleted = int(res.rowcount or 0)  # type: ignore[attr-defined]
        deadletter_ids = list(
            (
                await self.session.scalars(
                    self._dead_letter(select(DeliveryAttempt.id))
                    .where(DeliveryAttempt.occurred_at < deadletter_before)
                    .limit(batch_size)
                )
            ).all()
        )
        deadletter_deleted = 0
        if deadletter_ids:
            res = await self.session.execute(delete(DeliveryAttempt).where(DeliveryAttempt.id.in_(deadletter_ids)))
            deadletter_deleted = int(res.rowcount or 0)  # type: ignore[attr-defined]
        return ordinary_deleted, deadletter_deleted
