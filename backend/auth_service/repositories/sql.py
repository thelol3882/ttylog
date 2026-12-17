"""SQLAlchemy adapters for the repository Protocols."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError

from core.errors import ConflictError
from core.pagination import PageParams, apply_ordering, paginate_select
from core.repositories import SqlRepository

from auth_service.constants import (
    REFRESH_RECORD_STATUS_ACTIVE,
    REFRESH_RECORD_STATUS_CONSUMED,
    REFRESH_RECORD_STATUS_REVOKED,
    ROLE_ADMIN,
)
from auth_service.errors import AuthErrorCode
from auth_service.models import (
    LoginAttempt,
    MFALoginToken,
    OTPCode,
    OTPVerifyAttempt,
    Passkey,
    PasswordResetCode,
    PasswordSetupToken,
    RecoveryCode,
    RefreshTokenRecord,
    Session,
    SocialAccount,
    TOTPDevice,
    User,
)


def _uuid(value: str | UUID) -> UUID:
    return value if isinstance(value, UUID) else UUID(str(value))


class SqlUserRepository(SqlRepository[User]):
    model = User

    async def get_by_email(self, email: str) -> User | None:
        return await self.session.scalar(self._select().where(User.email == (email or "").lower()))

    async def find_id_by_email(self, email: str) -> UUID | None:
        stmt = select(User.id).where(func.lower(User.email) == (email or "").lower()).limit(1)
        return await self.session.scalar(stmt)

    async def get_by_phone(self, phone: str) -> User | None:
        return await self.session.scalar(self._select().where(User.phone == phone))

    async def email_exists(self, email: str) -> bool:
        return (await self.session.scalar(select(User.id).where(User.email == (email or "").lower()).limit(1))) is not None

    async def create_user(self, *, email: str, password_hash: str, **fields: Any) -> User:
        user = User(email=email.strip().lower(), password=password_hash, **fields)
        try:
            async with self.session.begin_nested():
                self.session.add(user)
                await self.session.flush()
        except IntegrityError as exc:
            raise ConflictError(
                "A user with that email or phone already exists", code=AuthErrorCode.EMAIL_TAKEN
            ) from exc
        return user

    async def list_all(self) -> list[User]:
        return list((await self.session.scalars(self._select().order_by(User.created_at.desc(), User.id))).all())

    async def list_with_role(self, role: str) -> list[User]:
        role = (role or "").strip()
        users = await self.list_all()
        if not role:
            return users
        return [u for u in users if role in (u.roles or []) or (role == ROLE_ADMIN and u.is_superuser)]

    async def list_active_for_role_fanout(self) -> list[User]:
        return list((await self.session.scalars(self._select().where(User.is_active.is_(True)))).all())

    async def count_active_admins(self) -> int:
        users = (await self.session.scalars(self._select().where(User.is_active.is_(True)))).all()
        return sum(1 for u in users if ROLE_ADMIN in (u.roles or []) or u.is_superuser)

    async def search(self, q: str, *, is_active: bool | None = None) -> list[User]:
        stmt = self._select().order_by(User.created_at.desc(), User.id)
        if is_active is not None:
            stmt = stmt.where(User.is_active.is_(is_active))
        q = (q or "").strip()
        if q:
            like = f"%{q.lower()}%"
            stmt = stmt.where(or_(func.lower(User.email).like(like), func.lower(User.full_name).like(like)))
        return list((await self.session.scalars(stmt)).all())

    async def set_password(self, user: User, password_hash: str, *, must_change_password: bool) -> None:
        user.password = password_hash
        user.must_change_password = must_change_password
        await self.session.flush()

    async def touch(self, user: User, **fields: Any) -> None:
        for key, value in fields.items():
            setattr(user, key, value)
        await self.session.flush()


class SqlSessionRepository(SqlRepository[Session]):
    model = Session

    async def page_active_for_user(self, user_id: UUID, params: PageParams, now: datetime) -> tuple[list[Session], int, PageParams]:
        stmt = self._select().where(Session.user_id == user_id, Session.is_active.is_(True), Session.expires_at > now)
        stmt = apply_ordering(stmt, None, {}, default=("-last_activity",))
        return await paginate_select(self.session, stmt, params)

    async def get_active_for_user(self, user_id: UUID, session_id: UUID) -> Session | None:
        stmt = self._select().where(Session.id == session_id, Session.user_id == user_id, Session.is_active.is_(True))
        return await self.session.scalar(stmt)

    async def get_by_jti(self, jti: str) -> Session | None:
        return await self.session.scalar(self._select().where(Session.refresh_token_jti == jti))

    def _prior(self, user_id: UUID, exclude_session_id: UUID):  # type: ignore[no-untyped-def]
        return self._select().where(Session.user_id == user_id, Session.id != exclude_session_id)

    async def list_prior_for_user(self, user_id: UUID, *, exclude_session_id: UUID) -> list[Session]:
        return list((await self.session.scalars(self._prior(user_id, exclude_session_id))).all())

    async def has_prior_for_user(self, user_id: UUID, *, exclude_session_id: UUID) -> bool:
        stmt = self._prior(user_id, exclude_session_id).limit(1)
        return (await self.session.scalar(stmt)) is not None

    async def list_prior_matching(
        self, user_id: UUID, *, exclude_session_id: UUID, device_type: str, browser: str, os: str
    ) -> list[Session]:
        stmt = self._prior(user_id, exclude_session_id).where(
            Session.device_type == device_type, Session.browser == browser, Session.os == os
        )
        return list((await self.session.scalars(stmt)).all())

    async def get_last_session_before(self, user_id: UUID, *, exclude_session_id: UUID) -> Session | None:
        """Most recently CREATED session (not ``last_activity``: a refresh must not masquerade as a login)."""
        stmt = self._prior(user_id, exclude_session_id).order_by(Session.created_at.desc(), Session.id.desc()).limit(1)
        return await self.session.scalar(stmt)

    async def create(self, **fields: Any) -> Session:
        return await self.add(Session(**fields))

    async def deactivate(self, session: Session, now: datetime, reason: str = "") -> None:
        session.is_active = False
        if reason:
            session.revoke_reason = reason
        session.revoked_at = session.revoked_at or now
        await self.session.flush()

    async def deactivate_by_jti(self, jti: str, now: datetime) -> int:
        result = await self.session.execute(
            update(Session)
            .where(Session.refresh_token_jti == jti)
            .values(is_active=False, revoked_at=now, revoke_reason="logout", updated_at=now)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount  # type: ignore[attr-defined]

    async def update_jti(
        self, old_jti: str, new_jti: str, *, now: datetime, ip_address: str | None = None, expires_at: datetime | None = None
    ) -> int:
        values: dict[str, Any] = {"refresh_token_jti": new_jti, "last_activity": now, "updated_at": now}
        if ip_address is not None:
            values["ip_address"] = ip_address
        if expires_at is not None:
            values["expires_at"] = expires_at
        result = await self.session.execute(
            update(Session).where(Session.refresh_token_jti == old_jti).values(**values).execution_options(synchronize_session=False)
        )
        return result.rowcount  # type: ignore[attr-defined]

    async def revoke_family(self, family_id: str | UUID, now: datetime, *, reason: str = "reuse_detected") -> int:
        result = await self.session.execute(
            update(Session)
            .where(Session.session_family_id == _uuid(family_id), Session.is_active.is_(True))
            .values(is_active=False, revoked_at=now, revoke_reason=reason, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount  # type: ignore[attr-defined]

    def _user_active(self, user_id: UUID, except_family_id: str | None):  # type: ignore[no-untyped-def]
        cond = [Session.user_id == user_id, Session.is_active.is_(True)]
        if except_family_id:
            cond.append(Session.session_family_id != _uuid(except_family_id))
        return cond

    async def active_family_ids_for_user(self, user_id: UUID, *, except_family_id: str | None = None) -> list[str]:
        stmt = select(Session.session_family_id).where(*self._user_active(user_id, except_family_id)).distinct()
        return [str(f) for f in (await self.session.scalars(stmt)).all()]

    async def revoke_all_for_user(self, user_id: UUID, now: datetime, *, reason: str, except_family_id: str | None = None) -> int:
        result = await self.session.execute(
            update(Session)
            .where(*self._user_active(user_id, except_family_id))
            .values(is_active=False, revoked_at=now, revoke_reason=reason, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount  # type: ignore[attr-defined]

    async def list_all_for_user_id(self, user_id: UUID) -> list[Session]:
        stmt = self._select().where(Session.user_id == user_id).order_by(Session.last_activity.desc(), Session.id)
        return list((await self.session.scalars(stmt)).all())

    async def set_location(self, session: Session, *, country: str | None, city: str | None) -> None:
        session.country = country
        session.city = city
        await self.session.flush()


class SqlRefreshTokenRecordRepository(SqlRepository[RefreshTokenRecord]):
    model = RefreshTokenRecord

    async def create(
        self, *, user_id: UUID, jti: str, session_family_id: UUID | str, expires_at: datetime,
        refresh_token_hash: str | None = None, status: str = REFRESH_RECORD_STATUS_ACTIVE,
    ) -> RefreshTokenRecord:
        record = RefreshTokenRecord(
            user_id=user_id,
            jti=jti,
            session_family_id=_uuid(session_family_id),
            expires_at=expires_at,
            status=status,
            refresh_token_hash=refresh_token_hash,
        )
        try:
            async with self.session.begin_nested():  # a duplicate jti must not poison the transaction
                self.session.add(record)
                await self.session.flush()
        except IntegrityError as exc:
            raise ConflictError("Refresh token record already exists", code="conflict") from exc
        return record

    async def get_by_jti(self, jti: str) -> RefreshTokenRecord | None:
        return await self.session.scalar(self._select().where(RefreshTokenRecord.jti == jti))

    async def mark_consumed(self, jti: str, now: datetime) -> int:
        """Atomic claim: ``active`` -> ``consumed``. 0 rows = not found / already consumed / revoked.
        Guarded on ``status=active`` so a ``revoked`` record can never be downgraded by a racing rotation."""
        result = await self.session.execute(
            update(RefreshTokenRecord)
            .where(RefreshTokenRecord.jti == jti, RefreshTokenRecord.status == REFRESH_RECORD_STATUS_ACTIVE)
            .values(status=REFRESH_RECORD_STATUS_CONSUMED, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount  # type: ignore[attr-defined]

    async def revoke_jti(self, jti: str, now: datetime) -> int:
        result = await self.session.execute(
            update(RefreshTokenRecord)
            .where(RefreshTokenRecord.jti == jti)
            .values(status=REFRESH_RECORD_STATUS_REVOKED, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount  # type: ignore[attr-defined]

    async def revoke_family(self, family_id: str | UUID, now: datetime) -> int:
        result = await self.session.execute(
            update(RefreshTokenRecord)
            .where(RefreshTokenRecord.session_family_id == _uuid(family_id))
            .values(status=REFRESH_RECORD_STATUS_REVOKED, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount  # type: ignore[attr-defined]

    async def revoke_all_for_user(self, user_id: UUID, now: datetime, *, except_family_id: str | None = None) -> int:
        cond = [RefreshTokenRecord.user_id == user_id, RefreshTokenRecord.status != REFRESH_RECORD_STATUS_REVOKED]
        if except_family_id:
            cond.append(RefreshTokenRecord.session_family_id != _uuid(except_family_id))
        result = await self.session.execute(
            update(RefreshTokenRecord)
            .where(*cond)
            .values(status=REFRESH_RECORD_STATUS_REVOKED, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount  # type: ignore[attr-defined]

    async def family_for_jti(self, jti: str) -> str | None:
        family = await self.session.scalar(select(RefreshTokenRecord.session_family_id).where(RefreshTokenRecord.jti == jti))
        return None if family is None else str(family)

    async def family_for_refresh_hash(self, refresh_token_hash: str) -> str | None:
        stmt = select(RefreshTokenRecord.session_family_id).where(RefreshTokenRecord.refresh_token_hash == refresh_token_hash).limit(1)
        family = await self.session.scalar(stmt)
        return None if family is None else str(family)

    async def delete_expired(self, now: datetime) -> int:
        result = await self.session.execute(
            delete(RefreshTokenRecord).where(RefreshTokenRecord.expires_at < now).execution_options(synchronize_session=False)
        )
        return result.rowcount  # type: ignore[attr-defined]


class SqlPasswordResetCodeRepository(SqlRepository[PasswordResetCode]):
    model = PasswordResetCode

    async def latest_unused_for_user(self, user_id: UUID) -> PasswordResetCode | None:
        stmt = (
            self._select()
            .where(PasswordResetCode.user_id == user_id, PasswordResetCode.used_at.is_(None))
            .order_by(PasswordResetCode.created_at.desc(), PasswordResetCode.id.desc())
            .limit(1)
        )
        return await self.session.scalar(stmt)

    async def invalidate_active_for_user(self, user_id: UUID, now: datetime) -> int:
        result = await self.session.execute(
            update(PasswordResetCode)
            .where(PasswordResetCode.user_id == user_id, PasswordResetCode.used_at.is_(None))
            .values(used_at=now, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount  # type: ignore[attr-defined]

    async def create(self, *, user_id: UUID, code_hash: str, expires_at: datetime) -> PasswordResetCode:
        return await self.add(PasswordResetCode(user_id=user_id, code_hash=code_hash, expires_at=expires_at))

    async def mark_used(self, code: PasswordResetCode, now: datetime) -> None:
        code.used_at = now
        await self.session.flush()

    async def increment_attempts(self, code: PasswordResetCode) -> None:
        code.attempts = (code.attempts or 0) + 1
        await self.session.flush()


class SqlOTPCodeRepository(SqlRepository[OTPCode]):
    model = OTPCode

    async def latest_unverified_for(self, *, destination: str, channel: str) -> OTPCode | None:
        stmt = (
            self._select()
            .where(OTPCode.destination == destination, OTPCode.channel == channel, OTPCode.verified_at.is_(None))
            .order_by(OTPCode.created_at.desc(), OTPCode.id.desc())
            .limit(1)
        )
        return await self.session.scalar(stmt)

    async def invalidate_active_for(self, *, destination: str, channel: str, now: datetime) -> int:
        """Mark every still-unverified OTP for this destination as verified-now."""
        result = await self.session.execute(
            update(OTPCode)
            .where(OTPCode.destination == destination, OTPCode.channel == channel, OTPCode.verified_at.is_(None))
            .values(verified_at=now, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount  # type: ignore[attr-defined]

    async def create(self, *, destination: str, channel: str, code_hash: str, expires_at: datetime) -> OTPCode:
        return await self.add(OTPCode(destination=destination, channel=channel, code_hash=code_hash, expires_at=expires_at))

    async def mark_verified(self, otp: OTPCode, now: datetime) -> None:
        otp.verified_at = now
        await self.session.flush()

    async def increment_attempts(self, otp: OTPCode) -> None:
        otp.attempts = (otp.attempts or 0) + 1
        await self.session.flush()


class SqlOTPVerifyAttemptRepository(SqlRepository[OTPVerifyAttempt]):
    model = OTPVerifyAttempt

    async def record(self, *, destination: str, ip_address: str | None, success: bool) -> OTPVerifyAttempt:
        return await self.add(OTPVerifyAttempt(destination=destination, ip_address=ip_address, success=bool(success)))


class SqlLoginAttemptRepository(SqlRepository[LoginAttempt]):
    model = LoginAttempt

    async def record(
        self, *, user_id: UUID | None, email: str, ip_address: str | None, user_agent: str, success: bool, failure_reason: str
    ) -> LoginAttempt:
        return await self.add(
            LoginAttempt(
                user_id=user_id,
                email=(email or "").lower()[:254],
                ip_address=ip_address,
                user_agent=(user_agent or "")[:512],
                success=bool(success),
                failure_reason=(failure_reason or "")[:64],
            )
        )


class SqlPasswordSetupTokenRepository(SqlRepository[PasswordSetupToken]):
    model = PasswordSetupToken

    async def get_by_hash(self, token_hash: str) -> PasswordSetupToken | None:
        return await self.session.scalar(self._select().where(PasswordSetupToken.token_hash == token_hash))

    async def invalidate_active_for_user(self, user_id: UUID, now: datetime) -> int:
        result = await self.session.execute(
            update(PasswordSetupToken)
            .where(PasswordSetupToken.user_id == user_id, PasswordSetupToken.used_at.is_(None))
            .values(used_at=now, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount  # type: ignore[attr-defined]

    async def create(self, *, user_id: UUID, token_hash: str, expires_at: datetime, issued_by: UUID | None) -> PasswordSetupToken:
        return await self.add(
            PasswordSetupToken(user_id=user_id, token_hash=token_hash, expires_at=expires_at, issued_by=issued_by)
        )

    async def mark_used(self, token: PasswordSetupToken, now: datetime) -> None:
        token.used_at = now
        await self.session.flush()


class SqlSocialAccountRepository(SqlRepository[SocialAccount]):
    model = SocialAccount

    async def get_by_provider_uid(self, provider: str, uid: str) -> SocialAccount | None:
        return await self.session.scalar(self._select().where(SocialAccount.provider == provider, SocialAccount.uid == uid))

    async def create(self, *, user_id: UUID, provider: str, uid: str, email: str, extra_data: dict[str, Any]) -> SocialAccount:
        account = SocialAccount(user_id=user_id, provider=provider, uid=uid, email=email, extra_data=dict(extra_data))
        try:
            async with self.session.begin_nested():
                self.session.add(account)
                await self.session.flush()
        except IntegrityError as exc:
            raise ConflictError("This social account is already linked") from exc
        return account

    async def list_for_user(self, user_id: UUID) -> list[SocialAccount]:
        stmt = self._select().where(SocialAccount.user_id == user_id).order_by(SocialAccount.created_at.desc())
        return list((await self.session.scalars(stmt)).all())

    async def exists_for_user(self, user_id: UUID) -> bool:
        return (await self.session.scalar(select(SocialAccount.id).where(SocialAccount.user_id == user_id).limit(1))) is not None


class SqlTOTPDeviceRepository(SqlRepository[TOTPDevice]):
    model = TOTPDevice

    async def get_for_user(self, user_id: UUID) -> TOTPDevice | None:
        return await self.session.scalar(self._select().where(TOTPDevice.user_id == user_id))

    async def start_enrolment(self, *, user_id: UUID, secret: str) -> TOTPDevice:
        """Create (or reset) the unconfirmed device: one row per user; resets enabled /
        confirmed_at / last_accepted_step so a stale confirmation can never carry over."""
        device = await self.get_for_user(user_id)
        if device is None:
            device = TOTPDevice(user_id=user_id, secret=secret, enabled=False)
            self.session.add(device)
        else:
            device.secret = secret
            device.enabled = False
            device.confirmed_at = None
            device.last_accepted_step = None
        await self.session.flush()
        return device

    async def confirm(self, device: TOTPDevice, *, step: int, now: datetime) -> None:
        """Proof of possession only; does NOT enable TOTP (that is ``activate``)."""
        device.confirmed_at = now
        device.last_accepted_step = step
        await self.session.flush()

    async def activate(self, device: TOTPDevice) -> None:
        device.enabled = True
        await self.session.flush()

    async def update_last_accepted_step(self, device: TOTPDevice, *, step: int) -> None:
        device.last_accepted_step = step
        await self.session.flush()

    async def delete_for_user(self, user_id: UUID) -> None:
        await self.session.execute(delete(TOTPDevice).where(TOTPDevice.user_id == user_id).execution_options(synchronize_session=False))


class SqlRecoveryCodeRepository(SqlRepository[RecoveryCode]):
    model = RecoveryCode

    async def list_unused_for(self, user_id: UUID) -> list[RecoveryCode]:
        stmt = self._select().where(RecoveryCode.user_id == user_id, RecoveryCode.used_at.is_(None)).order_by(RecoveryCode.id)
        return list((await self.session.scalars(stmt)).all())

    async def count_unused_for(self, user_id: UUID) -> int:
        stmt = select(func.count()).select_from(RecoveryCode).where(RecoveryCode.user_id == user_id, RecoveryCode.used_at.is_(None))
        return int(await self.session.scalar(stmt) or 0)

    async def replace_for_user(self, *, user_id: UUID, code_hashes: list[str]) -> None:
        """Delete-then-create: old codes must never stay redeemable once a new batch exists."""
        await self.session.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user_id).execution_options(synchronize_session=False))
        self.session.add_all(RecoveryCode(user_id=user_id, code_hash=h) for h in code_hashes)
        await self.session.flush()

    async def consume(self, code: RecoveryCode, now: datetime) -> bool:
        """Atomic single-use claim (``WHERE used_at IS NULL``): two racing redemptions cannot both win."""
        result = await self.session.execute(
            update(RecoveryCode)
            .where(RecoveryCode.id == code.id, RecoveryCode.used_at.is_(None))
            .values(used_at=now, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount == 1  # type: ignore[attr-defined]


class SqlMFALoginTokenRepository(SqlRepository[MFALoginToken]):
    model = MFALoginToken

    async def create(self, *, user_id: UUID, token_hash: str, expires_at: datetime) -> MFALoginToken:
        return await self.add(MFALoginToken(user_id=user_id, token_hash=token_hash, expires_at=expires_at))

    async def consume(self, token: MFALoginToken, now: datetime) -> bool:
        """The single-use guarantee: a concurrent second redemption sees 0 updated rows."""
        result = await self.session.execute(
            update(MFALoginToken)
            .where(MFALoginToken.id == token.id, MFALoginToken.consumed_at.is_(None))
            .values(consumed_at=now, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount == 1  # type: ignore[attr-defined]


class SqlPasskeyRepository(SqlRepository[Passkey]):
    model = Passkey

    async def page_for_user(self, user_id: UUID, params: PageParams, ordering: str | None) -> tuple[list[Passkey], int, PageParams]:
        stmt = self._select().where(Passkey.user_id == user_id)
        stmt = apply_ordering(stmt, None, {}, default=("-created_at",))  # client ordering ignored (Django: no ordering_fields)
        return await paginate_select(self.session, stmt, params)

    async def list_for_user(self, user_id: UUID) -> list[Passkey]:
        stmt = self._select().where(Passkey.user_id == user_id).order_by(Passkey.created_at.desc(), Passkey.id)
        return list((await self.session.scalars(stmt)).all())

    async def count_for_user(self, user_id: UUID) -> int:
        stmt = select(func.count()).select_from(Passkey).where(Passkey.user_id == user_id)
        return int(await self.session.scalar(stmt) or 0)

    async def get_for_user(self, user_id: UUID, passkey_id: UUID) -> Passkey | None:
        """Scoped lookup - the ownership check every management endpoint uses."""
        return await self.session.scalar(self._select().where(Passkey.id == passkey_id, Passkey.user_id == user_id))

    async def get_by_credential_id(self, credential_id: str) -> Passkey | None:
        return await self.session.scalar(self._select().where(Passkey.credential_id == credential_id))

    async def create(self, **fields: Any) -> Passkey:
        return await self.add(Passkey(**fields))

    async def record_use(self, passkey: Passkey, *, sign_count: int, backup_state: bool, now: datetime) -> None:
        passkey.sign_count = sign_count
        passkey.backup_state = backup_state
        passkey.last_used_at = now
        await self.session.flush()

    async def delete(self, passkey: Passkey) -> None:
        await self.session.delete(passkey)
        await self.session.flush()
