"""Local MaxMind GeoLite2 IP geolocation (``geoip2.database.Reader``; no third-party API).

Every failure mode (no ``GEOIP_PATH``, missing/corrupt file, ``geoip2`` not installed, unresolvable
IP) degrades to "unknown" (``None``) and never raises into the login path. A broken database logs
once per process. Operator notes: ``pip install geoip2``, download the binary ``GeoLite2-City.mmdb``
and set ``GEOIP_PATH`` (file, or directory containing it); refresh it weekly and restart.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

logger = logging.getLogger(__name__)

CITY_DB_NAME = "GeoLite2-City.mmdb"


@dataclass(frozen=True)
class GeoPoint:
    country: str | None
    city: str | None
    latitude: float
    longitude: float


def _build_reader(path: str) -> Any:
    """May raise for any reason; split from ``_reader`` so tests can monkeypatch construction."""
    import geoip2.database

    if not path:
        raise LookupError("GEOIP_PATH is not configured")
    if os.path.isdir(path):
        path = os.path.join(path, CITY_DB_NAME)
    return geoip2.database.Reader(path)


@lru_cache(maxsize=8)
def _reader(path: str) -> Any | None:
    try:
        return _build_reader(path)
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "GeoIP database unavailable - location resolution disabled",
            extra={"event": "auth.geoip.unavailable", "reason": str(exc)},
        )
        return None


def resolve_ip_geolocation(ip: str | None, path: str) -> GeoPoint | None:
    """Coarse location for ``ip`` or ``None`` (never raises)."""
    if not ip:
        return None
    reader = _reader(path)
    if reader is None:
        return None
    try:
        record = reader.city(ip)
        lat, lon = record.location.latitude, record.location.longitude
        if lat is None or lon is None:
            return None
        return GeoPoint(
            country=record.country.iso_code or None,
            city=record.city.name or None,
            latitude=float(lat),
            longitude=float(lon),
        )
    except Exception as exc:  # noqa: BLE001
        logger.debug("GeoIP lookup failed", extra={"event": "auth.geoip.lookup_failed", "error": str(exc)})
        return None
