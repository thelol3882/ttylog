"""Impossible-travel detection between two consecutive logins (detect-only; nothing is blocked).

Velocity, not "country changed" (VPNs / carriers would cry wolf): great-circle distance between the
two logins' resolved locations over the elapsed time must exceed ``IMPOSSIBLE_VELOCITY_KMH``.
Unknown location on either side -> not flagged. A coarse-location floor (``_NEGLIGIBLE_DISTANCE_KM``)
short-circuits before any time arithmetic.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from auth_service.models import Session
from auth_service.services.geoip import GeoPoint, resolve_ip_geolocation

_EARTH_RADIUS_KM = 6371.0
IMPOSSIBLE_VELOCITY_KMH = 1200.0
_NEGLIGIBLE_DISTANCE_KM = 50.0
_MIN_INTERVAL_HOURS = 1.0 / 60


def _check_distance_floor_above_velocity_breakeven(
    negligible_distance_km: float, impossible_velocity_kmh: float, min_interval_hours: float
) -> None:
    """The floor must exceed velocity * min-interval or it silently stops doing anything. A real
    raise (not ``assert``): must hold under ``python -O``."""
    breakeven = impossible_velocity_kmh * min_interval_hours
    if negligible_distance_km <= breakeven:
        raise RuntimeError(
            "_NEGLIGIBLE_DISTANCE_KM must exceed IMPOSSIBLE_VELOCITY_KMH * _MIN_INTERVAL_HOURS "
            f"(_NEGLIGIBLE_DISTANCE_KM={negligible_distance_km}, break-even={breakeven})."
        )


_check_distance_floor_above_velocity_breakeven(_NEGLIGIBLE_DISTANCE_KM, IMPOSSIBLE_VELOCITY_KMH, _MIN_INTERVAL_HOURS)


@dataclass(frozen=True)
class ImpossibleTravelResult:
    flagged: bool
    distance_km: float = 0.0
    hours: float = 0.0
    velocity_kmh: float = 0.0


def _haversine_km(a: GeoPoint, b: GeoPoint) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a.latitude, a.longitude, b.latitude, b.longitude))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * _EARTH_RADIUS_KM * math.asin(math.sqrt(min(1.0, h)))


def check_impossible_travel(session: Session, previous: Session | None, geoip_path: str) -> ImpossibleTravelResult:
    if previous is None:
        return ImpossibleTravelResult(flagged=False)
    here = resolve_ip_geolocation(session.ip_address, geoip_path)
    there = resolve_ip_geolocation(previous.ip_address, geoip_path)
    if here is None or there is None:
        return ImpossibleTravelResult(flagged=False)
    distance_km = _haversine_km(here, there)
    if distance_km <= _NEGLIGIBLE_DISTANCE_KM:
        return ImpossibleTravelResult(flagged=False)
    elapsed = abs((session.created_at - previous.created_at).total_seconds())
    hours = max(elapsed / 3600.0, _MIN_INTERVAL_HOURS)
    velocity = distance_km / hours
    if velocity <= IMPOSSIBLE_VELOCITY_KMH:
        return ImpossibleTravelResult(flagged=False)
    return ImpossibleTravelResult(flagged=True, distance_km=distance_km, hours=hours, velocity_kmh=velocity)
