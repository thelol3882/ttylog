"""Domain events published by the profiles module (IDs only)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class ProfileRegistered:
    user_id: UUID


@dataclass(frozen=True)
class ProfileBioUpdated:
    user_id: UUID
