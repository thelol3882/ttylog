"""RecipientContactService - bulk contact-detail resolution for `EmailChannel.resolve_addresses`.

Django read the host user model's `EMAIL_FIELD` through `get_user_model()`. This package does not own a
users table, so the default reads the table named by `NOTIFICATIONS_USER_TABLE` (+
`NOTIFICATIONS_USER_PK_COLUMN` / `NOTIFICATIONS_USER_EMAIL_COLUMN`) with ONE query for any recipient
count and none for an empty list. A host whose addresses live elsewhere passes
`NotificationHooks.email_address_resolver` instead.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import Text, Uuid, column, select, table

from core.db import SessionFactory

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$")


class RecipientContactService:
    def __init__(self, session_factory: SessionFactory, get_settings: Any) -> None:
        self._factory = session_factory
        self._get_settings = get_settings

    async def emails_for(self, user_ids: Sequence[UUID]) -> dict[UUID, str]:
        """`{user_id: email}` for every id that has a non-empty address - one query, never one per
        recipient. An id with no matching row (or an empty address) is simply absent from the result."""
        ids = list(user_ids)
        s = self._get_settings()
        if not ids or not s.user_table:
            return {}
        for ident in (s.user_table, s.user_pk_column, s.user_email_column):
            if not _IDENT.match(ident):
                raise ValueError(f"invalid SQL identifier in NOTIFICATIONS_USER_* settings: {ident!r}")
        schema, _, name = s.user_table.rpartition(".")
        users = table(name, column(s.user_pk_column, Uuid()), column(s.user_email_column, Text()), schema=schema or None)
        pk, email = users.c[s.user_pk_column], users.c[s.user_email_column]
        async with self._factory() as session:
            rows = (await session.execute(select(pk, email).where(pk.in_(ids), email.is_not(None), email != ""))).all()
        return {row[0]: row[1] for row in rows}
