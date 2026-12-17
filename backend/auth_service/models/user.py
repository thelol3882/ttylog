"""The identity: ``User`` (table ``auth_users``).

Django's package shipped an abstract ``AbstractAuthUser`` and made every host define a concrete
``User`` (swappable ``AUTH_USER_MODEL``). SQLAlchemy has no swappable user, so this package ships
the concrete default - ``User``, table ``auth_users`` (the table name of the Django README's
recipe) - built from ``AuthUserMixin``. Extend it by

* keeping host-specific columns in a 1:1 table keyed by ``users.id`` (recommended), or
* subclassing ``User`` (joined-table inheritance) in the host if you really need more columns.

Other packages never import this model; they use ``auth_service.public.AuthFacade``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, String
from sqlalchemy.orm import Mapped, mapped_column

from core.db import JSONType
from core.models import BaseModel, UTCDateTime

from auth_service.constants import ROLE_ADMIN, ROLE_CUSTOMER, ROLE_MANAGER


class AuthUserMixin:
    """Columns of Django's ``AbstractAuthUser`` (+ ``AbstractBaseUser`` / ``PermissionsMixin``).

    Django's ``groups`` / ``user_permissions`` M2M tables (django.contrib.auth) are not modelled.
    """

    password: Mapped[str] = mapped_column(String(128), default="")
    last_login: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    is_superuser: Mapped[bool] = mapped_column(Boolean, default=False)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(255), default="")
    # E.164 phone, validated at the schema layer with `phonenumbers`.
    phone: Mapped[str | None] = mapped_column(String(32), unique=True, index=True, default=None)
    roles: Mapped[list[str]] = mapped_column(JSONType, default=list)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    phone_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_staff: Mapped[bool] = mapped_column(Boolean, default=False)
    # Forces a password change on next login (e.g. after registration approval / admin reset).
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)

    @property
    def is_admin(self) -> bool:
        return ROLE_ADMIN in (self.roles or []) or bool(self.is_superuser)

    @property
    def is_manager(self) -> bool:
        return ROLE_MANAGER in (self.roles or [])

    @property
    def is_customer(self) -> bool:
        return ROLE_CUSTOMER in (self.roles or [])

    def __str__(self) -> str:
        return self.email


class User(AuthUserMixin, BaseModel):
    __tablename__ = "auth_users"

    def __init__(self, **kwargs: Any) -> None:
        # `default=` only applies at INSERT time; make a fresh instance usable straight away.
        kwargs.setdefault("roles", [])
        kwargs.setdefault("is_active", True)
        kwargs.setdefault("is_staff", False)
        kwargs.setdefault("is_superuser", False)
        kwargs.setdefault("email_verified", False)
        kwargs.setdefault("phone_verified", False)
        kwargs.setdefault("must_change_password", False)
        kwargs.setdefault("full_name", "")
        kwargs.setdefault("password", "")
        super().__init__(**kwargs)
