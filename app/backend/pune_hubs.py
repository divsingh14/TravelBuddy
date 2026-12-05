"""Canonical Pune commute hubs and baseline travel-time estimator."""

from __future__ import annotations

import math

PUNE_LOCATIONS: dict[str, tuple[float, float]] = {
    "Hinjewadi Phase 1": (18.5913, 73.7389),
    "Hinjewadi Phase 3": (18.5808, 73.6836),
    "Wakad Bridge": (18.5987, 73.7644),
    "Baner": (18.5590, 73.7868),
    "Aundh": (18.5580, 73.8075),
    "University Chowk": (18.5416, 73.8294),
    "Shivajinagar": (18.5314, 73.8446),
    "Civil Court Metro Station": (18.5262, 73.8542),
    "Swargate": (18.5018, 73.8636),
    "Katraj": (18.4529, 73.8652),
    "Kothrud": (18.5074, 73.8077),
    "Lohegaon Airport Road": (18.5821, 73.9197),
    "Viman Nagar": (18.5679, 73.9143),
    "Yerwada": (18.5529, 73.8797),
    "Koregaon Park": (18.5362, 73.8940),
    "Kharadi EON IT Park": (18.5515, 73.9515),
    "Magarpatta City": (18.5158, 73.9272),
    "Pimpri-Chinchwad (PCMC)": (18.6298, 73.7997),
}

POPULAR_PRESETS: list[dict[str, str]] = [
    {"origin": "Hinjewadi Phase 1", "destination": "Civil Court Metro Station"},
    {"origin": "Lohegaon Airport Road", "destination": "Koregaon Park"},
    {"origin": "Kharadi EON IT Park", "destination": "Shivajinagar"},
]


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _parse_minutes_of_day(departure_time_24h: str) -> int:
    try:
        hh, mm = departure_time_24h.strip().split(":")
        return int(hh) * 60 + int(mm)
    except Exception:
        return 8 * 60


def estimate_base_minutes(
    origin: str,
    destination: str,
    vehicle_type: str,
    departure_time_24h: str,
) -> int:
    """Estimate realistic baseline Pune commute duration in minutes."""
    c1 = PUNE_LOCATIONS.get(origin)
    c2 = PUNE_LOCATIONS.get(destination)
    if c1 and c2:
        straight_km = _haversine_km(c1[0], c1[1], c2[0], c2[1])
    else:
        straight_km = 10.0

    road_km = max(4.0, straight_km * 1.38)
    mins_of_day = _parse_minutes_of_day(departure_time_24h)
    vtype = (vehicle_type or "CAR").strip().upper()

    # Peak windows: 08:00-10:30 (480..630) and 17:30-20:30 (1050..1230)
    is_peak = (480 <= mins_of_day <= 630) or (1050 <= mins_of_day <= 1230)
    is_shoulder = (420 <= mins_of_day < 480) or (630 < mins_of_day <= 690) or (990 <= mins_of_day < 1050)

    if vtype == "2W":
        if is_peak:
            speed_kmh = 22.0
        elif is_shoulder:
            speed_kmh = 27.0
        else:
            speed_kmh = 31.0
    else:
        if is_peak:
            speed_kmh = 17.0
        elif is_shoulder:
            speed_kmh = 24.0
        else:
            speed_kmh = 28.0

    travel_mins = (road_km / speed_kmh) * 60.0 + 3.0
    return max(12, int(round(travel_mins)))
