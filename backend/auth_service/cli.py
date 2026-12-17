"""``python -m auth_service.cli <command>`` (argparse). There were no Django management commands;
these are the operator tools a FastAPI host needs.

    cleanup-refresh-tokens           hard-delete expired refresh-token ledger rows (cron: hourly/daily)
    run-job NAME                     run a job by name (cleanup-refresh-tokens)
    create-user --email E --password P [--full-name N] [--role R]... [--staff] [--superuser]
                                     (--superuser also grants the admin role, like create_superuser)
    reencrypt-totp [--check]         re-encrypt TOTPDevice.secret under the CURRENT "totp" key. Rotation is
                                     a mandatory three steps: deploy [new, old] -> run this -> `--check`
                                     reports 0 -> only then drop `old` (irreversible data loss otherwise)

Database: ``CORE_DATABASE_URL`` / ``DATABASE_URL``.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select, text, update

from core.cli import open_session_factory, run_async
from core.config import get_core_settings
from core.errors import ValidationError as CoreValidationError
from core.password_validators import validate_password
from core.crypto import decrypt_text, encrypt_text, get_primary_key, is_encrypted

from auth_service import jobs
from auth_service.constants import ROLE_ADMIN
from auth_service.hashers import make_password
from auth_service.models import TOTPDevice, User
from auth_service.settings import AuthSettings

PURPOSE = "totp"


async def _cleanup() -> int:
    async with open_session_factory() as factory:
        deleted = await jobs.cleanup_expired_refresh_token_records(factory)
    print(f"deleted {deleted} expired refresh token record(s)")
    return 0


async def _create_user(args: argparse.Namespace) -> int:
    password = args.password or getpass.getpass("Password: ")
    roles = list(args.role or [])
    if "superuser" in roles:
        print("'superuser' is reserved: use --superuser (sets is_superuser)", file=sys.stderr)
        return 1
    settings = AuthSettings()
    unknown = [r for r in roles if r not in settings.roles]
    if unknown:
        print(f"unknown role(s) {unknown}; allowed (AUTH_ROLES): {list(settings.roles)}", file=sys.stderr)
        return 1
    if args.superuser and ROLE_ADMIN not in roles:
        roles.append(ROLE_ADMIN)
    email = args.email.strip().lower()
    try:  # same policy as every user-chosen password (length, common, numeric, similarity, HIBP)
        await validate_password(password, user_attrs={"email": email, "full_name": args.full_name}, settings=get_core_settings())
    except CoreValidationError as exc:
        print(f"password rejected: {exc.message}", file=sys.stderr)
        return 1
    async with open_session_factory() as factory, factory() as session:
        if await session.scalar(select(User.id).where(User.email == email)):
            print(f"user {email} already exists", file=sys.stderr)
            return 1
        session.add(
            User(
                email=email,
                password=make_password(password, iterations=settings.password_hash_iterations),
                full_name=args.full_name or "",
                roles=roles,
                is_staff=bool(args.staff or args.superuser),
                is_superuser=bool(args.superuser),
                email_verified=bool(args.superuser),
            )
        )
        await session.commit()
    print(f"created {email}")
    return 0


def _on_primary_key(raw: str) -> bool:
    if not is_encrypted(raw):
        return False
    try:
        Fernet(get_primary_key(PURPOSE, get_core_settings()).encode()).decrypt(raw[3:].encode())
    except InvalidToken:
        return False
    return True


async def _reencrypt_totp(check: bool) -> int:
    """Idempotent, batched, leaves ``updated_at`` untouched. ``--check`` writes nothing."""
    pending = 0
    async with open_session_factory() as factory, factory() as session:
        table = TOTPDevice.__table__
        # the TypeDecorator decrypts on read; fetch the RAW column to see what is on disk
        raw_rows = (await session.execute(text("select id, secret from auth_totp_devices"))).all()
        for row_id, raw in raw_rows:
            if _on_primary_key(raw):
                continue
            pending += 1
            if check:
                continue
            plain = decrypt_text(raw, purpose=PURPOSE)
            await session.execute(
                update(table)
                .where(table.c.id == UUID(str(row_id)))
                .values(secret=encrypt_text(plain, purpose=PURPOSE), updated_at=table.c.updated_at)  # keep updated_at
            )
        if not check:
            await session.commit()
    print(f"{pending} row(s) {'still need' if check else 'were re-encrypted to'} the current key")
    return 1 if (check and pending) else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="auth_service")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("cleanup-refresh-tokens")
    rj = sub.add_parser("run-job")
    rj.add_argument("name", choices=["cleanup-refresh-tokens"])
    cu = sub.add_parser("create-user")
    cu.add_argument("--email", required=True)
    cu.add_argument("--password")
    cu.add_argument("--full-name", default="")
    cu.add_argument("--role", action="append")
    cu.add_argument("--staff", action="store_true")
    cu.add_argument("--superuser", action="store_true")
    rt = sub.add_parser("reencrypt-totp")
    rt.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    if args.cmd in ("cleanup-refresh-tokens", "run-job"):
        return run_async(_cleanup)
    if args.cmd == "create-user":
        return run_async(lambda: _create_user(args))
    return run_async(lambda: _reencrypt_totp(args.check))


if __name__ == "__main__":
    raise SystemExit(main())
