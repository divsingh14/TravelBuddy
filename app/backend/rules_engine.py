"""Silent deterministic Python filtering, coordinate ETA math, and alternate route engine."""

from __future__ import annotations

import math
import re
import urllib.parse

from .places_service import estimate_route_minutes
from .schemas import BriefingResponse, CandidateAlert, CorridorProfile, SourceLink

IGNORED_TOKENS = {
    "road",
    "chowk",
    "pune",
    "bridge",
    "metro",
    "station",
    "nagar",
    "phase",
    "maharashtra",
}


def _parse_hhmm(time_str: str) -> tuple[int, int]:
    try:
        hh_s, mm_s = time_str.strip().split(":")
        hh = max(0, min(23, int(hh_s)))
        mm = max(0, min(59, int(mm_s)))
        return hh, mm
    except Exception:
        return 8, 0


def _format_12h(total_minutes: int) -> str:
    wrapped = total_minutes % (24 * 60)
    hh24 = wrapped // 60
    mm = wrapped % 60
    suffix = "AM" if hh24 < 12 else "PM"
    hh12 = hh24 % 12
    if hh12 == 0:
        hh12 = 12
    return f"{hh12}:{mm:02d} {suffix}"


def _shift_hhmm(hhmm: str, delta_minutes: int) -> str:
    hh, mm = _parse_hhmm(hhmm)
    total = (hh * 60 + mm + delta_minutes) % (24 * 60)
    return f"{total // 60:02d}:{total % 60:02d}"


def _matches_corridor(alert: CandidateAlert, corridor: CorridorProfile) -> bool:
    tokens: set[str] = set()
    for text in [corridor.origin, corridor.destination, *corridor.main_chowks]:
        for word in re.findall(r"[a-zA-Z0-9]+", text.lower()):
            if len(word) >= 4 and word not in IGNORED_TOKENS:
                tokens.add(word)

    if alert.is_corridor_match:
        return True

    j_lower = alert.exact_junction.lower()
    s_lower = alert.summary_en.lower()
    return any(tok in j_lower or tok in s_lower for tok in tokens)


def _filter_alerts_silently(
    corridor: CorridorProfile,
    alerts: list[CandidateAlert],
    dep_total_mins: int,
    time_window_minutes: int,
    vehicle_type: str,
) -> list[CandidateAlert]:
    vtype = "2W" if (vehicle_type or "").strip().upper() == "2W" else "4W"
    win_start_hr = max(0, (dep_total_mins - time_window_minutes) // 60)
    win_end_hr = min(24, math.ceil((dep_total_mins + time_window_minutes) / 60))
    if win_end_hr <= win_start_hr:
        win_end_hr = min(24, win_start_hr + 1)

    active: list[CandidateAlert] = []
    for alert in alerts:
        cat = alert.category.upper()

        # 1. 6-Hour Freshness & Departure Window Check
        if cat in {"BREAKDOWN", "ACCIDENT", "WATERLOGGING", "SLOWDOWN"} and alert.reported_hours_ago > 6:
            continue
        if alert.active_end_hour <= win_start_hr or alert.active_start_hour >= win_end_hr:
            continue

        # 2. Corridor Junction & Strict 2W / 4W Vehicle Filter
        if not _matches_corridor(alert, corridor):
            continue
        if vtype == "2W" and not alert.applies_to_2w:
            continue
        if vtype == "4W" and not alert.applies_to_4w:
            continue

        active.append(alert)

    return active


def _build_google_maps_directions_url(
    origin_param: str,
    dest_param: str,
    vehicle_type: str,
    waypoint: str | None = None,
) -> str:
    vtype = "2W" if (vehicle_type or "").strip().upper() == "2W" else "4W"
    travelmode = "two-wheeler" if vtype == "2W" else "driving"
    params: dict[str, str] = {
        "api": "1",
        "origin": origin_param if "pune" in origin_param.lower() else f"{origin_param}, Pune, Maharashtra",
        "destination": dest_param if "pune" in dest_param.lower() else f"{dest_param}, Pune, Maharashtra",
        "travelmode": travelmode,
    }
    if waypoint:
        params["waypoints"] = f"{waypoint}, Pune, Maharashtra"
    return f"https://www.google.com/maps/dir/?{urllib.parse.urlencode(params)}"


def evaluate_commute_rules(
    corridor: CorridorProfile,
    alerts: list[CandidateAlert],
    departure_time: str,
    time_window_minutes: int,
    vehicle_type: str,
    verified_sources: list[SourceLink],
    origin_address: str | None = None,
    origin_lat: float | None = None,
    origin_lng: float | None = None,
    dest_address: str | None = None,
    dest_lat: float | None = None,
    dest_lng: float | None = None,
) -> BriefingResponse:
    """Apply silent 2W/4W rules and compute coordinate-based arrival & alternate slot."""
    dep_hh, dep_mm = _parse_hhmm(departure_time)
    dep_total_mins = dep_hh * 60 + dep_mm
    dep_norm = f"{dep_hh:02d}:{dep_mm:02d}"
    tw = time_window_minutes if time_window_minutes in {15, 30, 45, 60} else 30
    vtype = "2W" if (vehicle_type or "").strip().upper() == "2W" else "4W"

    active_alerts = _filter_alerts_silently(corridor, alerts, dep_total_mins, tw, vtype)
    base_mins = estimate_route_minutes(
        origin_lat,
        origin_lng,
        dest_lat,
        dest_lng,
        vtype,
        dep_norm,
        origin_name=corridor.origin,
        dest_name=corridor.destination,
    )
    extra_delay = sum(min(max(0, a.delay_minutes), 30) for a in active_alerts[:2])
    estimated_minutes = base_mins + extra_delay

    departure_display = _format_12h(dep_total_mins)
    arrival_display = _format_12h(dep_total_mins + estimated_minutes)
    arrival_sentence = (
        f"You will arrive at {corridor.destination} around {arrival_display} ({estimated_minutes} mins)"
    )

    # Compare departure_time - time_window_minutes and + time_window_minutes
    earlier_hhmm = _shift_hhmm(dep_norm, -tw)
    later_hhmm = _shift_hhmm(dep_norm, tw)
    earlier_mins = estimate_route_minutes(
        origin_lat, origin_lng, dest_lat, dest_lng, vtype, earlier_hhmm, corridor.origin, corridor.destination
    )
    later_mins = estimate_route_minutes(
        origin_lat, origin_lng, dest_lat, dest_lng, vtype, later_hhmm, corridor.origin, corridor.destination
    )

    if earlier_mins <= later_mins:
        best_alt_hhmm, best_alt_mins = earlier_hhmm, earlier_mins
    else:
        best_alt_hhmm, best_alt_mins = later_hhmm, later_mins
    b_hh, b_mm = _parse_hhmm(best_alt_hhmm)
    best_alt_display = _format_12h(b_hh * 60 + b_mm)

    alt_route = corridor.alternate_routes[0] if corridor.alternate_routes else None
    red_alerts = [
        a
        for a in active_alerts
        if a.severity.upper() == "HIGH" or a.category.upper() in {"CLOSURE", "DIVERSION", "RALLY"}
    ]

    origin_maps_str = origin_address or corridor.origin
    dest_maps_str = dest_address or corridor.destination

    if red_alerts:
        top = red_alerts[0]
        verdict_code = "TAKE_ALTERNATE"
        verdict_title = "Take an Alternate Route"
        verdict_color = "red"
        alt_mins_est = max(15, base_mins + 5)
        if alt_route:
            alternate_suggestion = (
                f"Take {alt_route} (~{alt_mins_est} mins) — or depart at {best_alt_display} (~{best_alt_mins} mins)"
            )
        else:
            alternate_suggestion = f"Leave at {best_alt_display} (~{best_alt_mins} mins)"
        plain_reason = (
            f"Traffic update near {top.exact_junction}: {top.summary_en} "
            + (f"Switching to {alt_route} helps avoid the bottleneck." if alt_route else "Plan an alternate path.")
        )
        maps_url = _build_google_maps_directions_url(
            origin_maps_str, dest_maps_str, vtype, waypoint=alt_route
        )
    elif active_alerts:
        top = active_alerts[0]
        verdict_code = "DEPART_EARLY"
        verdict_title = "Depart 15–20 Mins Early"
        verdict_color = "amber"
        early_hhmm = _shift_hhmm(dep_norm, -min(20, tw))
        e_hh, e_mm = _parse_hhmm(early_hhmm)
        early_display = _format_12h(e_hh * 60 + e_mm)
        alternate_suggestion = (
            f"Leave at {early_display} to arrive on time — or alternate slot: {best_alt_display} (~{best_alt_mins} mins)"
        )
        plain_reason = (
            f"Moderate congestion near {top.exact_junction} may add ~{max(10, extra_delay)} mins to your trip. "
            f"{top.summary_en}"
        )
        maps_url = _build_google_maps_directions_url(origin_maps_str, dest_maps_str, vtype)
    else:
        verdict_code = "DEPART_USUAL"
        verdict_title = "Depart at Usual Time"
        verdict_color = "green"
        alternate_suggestion = f"Alternate slot ({tw}m window): {best_alt_display} (~{best_alt_mins} mins)"
        plain_reason = (
            "No road closures, traffic police diversions, or route disruptions affect your corridor right now."
        )
        maps_url = _build_google_maps_directions_url(origin_maps_str, dest_maps_str, vtype)

    return BriefingResponse(
        verdict_code=verdict_code,
        verdict_title=verdict_title,
        verdict_color=verdict_color,
        departure_display=departure_display,
        arrival_display=arrival_display,
        estimated_minutes=estimated_minutes,
        time_window_minutes=tw,
        arrival_sentence=arrival_sentence,
        alternate_suggestion=alternate_suggestion,
        plain_reason=plain_reason,
        google_maps_route_url=maps_url,
        verified_sources=verified_sources[:5],
    )
