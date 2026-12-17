"""auth_service initial schema (Django-compatible table / column names).

Revision ID: auth_0001
Revises:
Create Date: 2026-11-01

Every table is created ONLY if it does not exist yet, so a database that was created by the Django
backend (`auth_users`, `auth_sessions`, ... same names and columns) is adopted without errors: run
`alembic upgrade heads` (or `alembic stamp auth_0001` if you prefer) after checking the schema. The
Django `django_migrations`, `token_blacklist_*` and `auth_users_groups/user_permissions` tables are
not touched and not needed.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "auth_0001"
down_revision = None
branch_labels = ("auth",)
depends_on = None

TABLES = ("auth_totp_devices", "auth_social_accounts", "auth_sessions", "auth_refresh_token_records", "auth_recovery_codes", "auth_password_setup_tokens", "auth_password_reset_codes", "auth_passkeys", "auth_mfa_login_tokens", "auth_login_attempts", "auth_users", "auth_otp_verify_attempts", "auth_otp_codes",)


def _create(name: str, *elements: sa.schema.SchemaItem) -> None:
    if sa.inspect(op.get_bind()).has_table(name):
        _existing.add(name)
        return
    op.create_table(name, *elements)


def _index(name: str, table: str, columns: list[str], unique: bool = False) -> None:
    if table in _existing:
        return
    op.create_index(name, table, columns, unique=unique)


_existing: set[str] = set()


def upgrade() -> None:
    _existing.clear()
    _create(
        "auth_otp_codes",
        sa.Column("destination", sa.String(128), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("code_hash", sa.String(255), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.SmallInteger(), nullable=False),
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
    )
    _index("ix_auth_otp_codes_destination", "auth_otp_codes", ["destination"], unique=False)
    _index("ix_auth_otp_codes_destination_channel_verified_at", "auth_otp_codes", ["destination", "channel", "verified_at"], unique=False)
    _create(
        "auth_otp_verify_attempts",
        sa.Column("destination", sa.String(128), nullable=False),
        sa.Column("ip_address", sa.String(45).with_variant(postgresql.INET(), "postgresql"), nullable=True),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
    )
    _index("ix_auth_otp_verify_attempts_destination", "auth_otp_verify_attempts", ["destination"], unique=False)
    _index("ix_auth_otp_verify_attempts_destination_created_at", "auth_otp_verify_attempts", ["destination", "created_at"], unique=False)
    _index("ix_auth_otp_verify_attempts_success", "auth_otp_verify_attempts", ["success"], unique=False)
    _create(
        "auth_users",
        sa.Column("password", sa.String(128), nullable=False),
        sa.Column("last_login", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_superuser", sa.Boolean(), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("full_name", sa.String(255), nullable=False),
        sa.Column("phone", sa.String(32), nullable=True),
        sa.Column("roles", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column("email_verified", sa.Boolean(), nullable=False),
        sa.Column("phone_verified", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("is_staff", sa.Boolean(), nullable=False),
        sa.Column("must_change_password", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
    )
    _index("ix_auth_users_email", "auth_users", ["email"], unique=True)
    _index("ix_auth_users_phone", "auth_users", ["phone"], unique=True)
    _create(
        "auth_login_attempts",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("auth_users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("ip_address", sa.String(45).with_variant(postgresql.INET(), "postgresql"), nullable=True),
        sa.Column("user_agent", sa.String(512), nullable=False),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("failure_reason", sa.String(64), nullable=False),
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
    )
    _index("ix_auth_login_attempts_email", "auth_login_attempts", ["email"], unique=False)
    _index("ix_auth_login_attempts_email_success", "auth_login_attempts", ["email", "success"], unique=False)
    _index("ix_auth_login_attempts_success", "auth_login_attempts", ["success"], unique=False)
    _index("ix_auth_login_attempts_user_id_created_at", "auth_login_attempts", ["user_id", "created_at"], unique=False)
    _create(
        "auth_mfa_login_tokens",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("auth_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(255), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
    )
    _index("ix_auth_mfa_login_tokens_user_id", "auth_mfa_login_tokens", ["user_id"], unique=False)
    _index("ix_auth_mfa_login_tokens_user_id_consumed_at", "auth_mfa_login_tokens", ["user_id", "consumed_at"], unique=False)
    _create(
        "auth_passkeys",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("auth_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("credential_id", sa.String(255), nullable=False),
        sa.Column("public_key", sa.String(), nullable=False),
        sa.Column("sign_count", sa.BigInteger(), nullable=False),
        sa.Column("transports", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column("aaguid", sa.String(64), nullable=False),
        sa.Column("backup_eligible", sa.Boolean(), nullable=False),
        sa.Column("backup_state", sa.Boolean(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
    )
    _index("ix_auth_passkeys_credential_id", "auth_passkeys", ["credential_id"], unique=True)
    _index("ix_auth_passkeys_user_id", "auth_passkeys", ["user_id"], unique=False)
    _create(
        "auth_password_reset_codes",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("auth_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code_hash", sa.String(255), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.SmallInteger(), nullable=False),
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
    )
    _index("ix_auth_password_reset_codes_user_id", "auth_password_reset_codes", ["user_id"], unique=False)
    _index("ix_auth_password_reset_codes_user_id_used_at", "auth_password_reset_codes", ["user_id", "used_at"], unique=False)
    _create(
        "auth_password_setup_tokens",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("auth_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(255), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("issued_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
    )
    _index("ix_auth_password_setup_tokens_token_hash", "auth_password_setup_tokens", ["token_hash"], unique=True)
    _index("ix_auth_password_setup_tokens_user_id", "auth_password_setup_tokens", ["user_id"], unique=False)
    _index("ix_auth_password_setup_tokens_user_id_used_at", "auth_password_setup_tokens", ["user_id", "used_at"], unique=False)
    _create(
        "auth_recovery_codes",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("auth_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code_hash", sa.String(255), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
    )
    _index("ix_auth_recovery_codes_user_id", "auth_recovery_codes", ["user_id"], unique=False)
    _index("ix_auth_recovery_codes_user_id_used_at", "auth_recovery_codes", ["user_id", "used_at"], unique=False)
    _create(
        "auth_refresh_token_records",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("auth_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("jti", sa.String(255), nullable=False),
        sa.Column("refresh_token_hash", sa.String(64), nullable=True),
        sa.Column("session_family_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
    )
    _index("ix_auth_refresh_token_records_expires_at", "auth_refresh_token_records", ["expires_at"], unique=False)
    _index("ix_auth_refresh_token_records_jti", "auth_refresh_token_records", ["jti"], unique=True)
    _index("ix_auth_refresh_token_records_refresh_token_hash", "auth_refresh_token_records", ["refresh_token_hash"], unique=False)
    _index("ix_auth_refresh_token_records_session_family_id", "auth_refresh_token_records", ["session_family_id"], unique=False)
    _index("ix_auth_refresh_token_records_session_family_id_status", "auth_refresh_token_records", ["session_family_id", "status"], unique=False)
    _index("ix_auth_refresh_token_records_status", "auth_refresh_token_records", ["status"], unique=False)
    _index("ix_auth_refresh_token_records_user_id", "auth_refresh_token_records", ["user_id"], unique=False)
    _index("ix_auth_refresh_token_records_user_id_status", "auth_refresh_token_records", ["user_id", "status"], unique=False)
    _create(
        "auth_sessions",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("auth_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("refresh_token_jti", sa.String(255), nullable=False),
        sa.Column("session_family_id", sa.Uuid(), nullable=False),
        sa.Column("device_type", sa.String(32), nullable=False),
        sa.Column("browser", sa.String(64), nullable=False),
        sa.Column("browser_version", sa.String(64), nullable=False),
        sa.Column("os", sa.String(64), nullable=False),
        sa.Column("os_version", sa.String(64), nullable=False),
        sa.Column("ip_address", sa.String(45).with_variant(postgresql.INET(), "postgresql"), nullable=True),
        sa.Column("country", sa.String(2), nullable=True),
        sa.Column("city", sa.String(128), nullable=True),
        sa.Column("last_activity", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("absolute_expiry", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoke_reason", sa.String(64), nullable=False),
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
    )
    _index("ix_auth_sessions_absolute_expiry", "auth_sessions", ["absolute_expiry"], unique=False)
    _index("ix_auth_sessions_expires_at", "auth_sessions", ["expires_at"], unique=False)
    _index("ix_auth_sessions_last_activity", "auth_sessions", ["last_activity"], unique=False)
    _index("ix_auth_sessions_refresh_token_jti", "auth_sessions", ["refresh_token_jti"], unique=True)
    _index("ix_auth_sessions_session_family_id", "auth_sessions", ["session_family_id"], unique=False)
    _index("ix_auth_sessions_session_family_id_is_active", "auth_sessions", ["session_family_id", "is_active"], unique=False)
    _index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"], unique=False)
    _index("ix_auth_sessions_user_id_is_active", "auth_sessions", ["user_id", "is_active"], unique=False)
    _create(
        "auth_social_accounts",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("auth_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("uid", sa.String(255), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("extra_data", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("provider", "uid", name="auth_social_unique_provider_uid"),
    )
    _index("ix_auth_social_accounts_provider_uid", "auth_social_accounts", ["provider", "uid"], unique=False)
    _index("ix_auth_social_accounts_user_id", "auth_social_accounts", ["user_id"], unique=False)
    _create(
        "auth_totp_devices",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("auth_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("secret", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_accepted_step", sa.BigInteger(), nullable=True),
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("user_id"),
    )


def downgrade() -> None:
    for name in TABLES:
        op.drop_table(name)
