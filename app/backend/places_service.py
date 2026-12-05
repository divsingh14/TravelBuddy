"""Live Pune & Pune-district autocomplete, GPS reverse geocoding, and coordinate ETA."""

from __future__ import annotations

import asyncio
import json
import math
import os
import time
import urllib.parse
import urllib.request
from typing import Any

from .pune_hubs import PUNE_LOCATIONS

_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_CACHE_TTL_SEC = 600.0
_GPLACES_SKIP_UNTIL = 0.0

# Canonical Pune/PCMC/District index for fast 2-3 char prefix responsiveness
_PUNE_PREFIX_INDEX: list[dict[str, Any]] = [
    {"main_text": "Katraj", "secondary_text": "Satara Road, South Pune, Pune 411046", "category": "Area", "lat": 18.4529, "lng": 73.8652},
    {"main_text": "Katewadi", "secondary_text": "Baramati Taluka, Pune District, Maharashtra", "category": "Area", "lat": 18.1492, "lng": 74.5136},
    {"main_text": "Kate Puram", "secondary_text": "Pimple Gurav, Pimpri-Chinchwad, Pune 411061", "category": "Area", "lat": 18.5877, "lng": 73.8168},
    {"main_text": "Katraj Dairy", "secondary_text": "Katraj-Kondhwa Road, South Pune, Pune 411046", "category": "Landmark", "lat": 18.4496, "lng": 73.8626},
    {"main_text": "Kalyani Nagar", "secondary_text": "East Pune, Pune 411006", "category": "Area", "lat": 18.5463, "lng": 73.9033},
    {"main_text": "Karve Nagar", "secondary_text": "Karve Road, West Pune, Pune 411052", "category": "Area", "lat": 18.4900, "lng": 73.8160},
    {"main_text": "Kharadi", "secondary_text": "Nagar Road, East Pune, Pune 411014", "category": "Area", "lat": 18.5515, "lng": 73.9515},
    {"main_text": "Kharadi EON IT Park", "secondary_text": "MIDC Knowledge Park, Kharadi, Pune 411014", "category": "Office", "lat": 18.5515, "lng": 73.9515},
    {"main_text": "Koregaon Park", "secondary_text": "North Main Road, Pune 411001", "category": "Area", "lat": 18.5362, "lng": 73.8940},
    {"main_text": "Kothrud", "secondary_text": "Paud Road, West Pune, Pune 411038", "category": "Area", "lat": 18.5074, "lng": 73.8077},
    {"main_text": "Kondhwa", "secondary_text": "NIBM & Kondhwa Road, South Pune, Pune 411048", "category": "Area", "lat": 18.4694, "lng": 73.8891},
    {"main_text": "Hinjewadi Phase 1", "secondary_text": "Rajiv Gandhi Infotech Park, Pune 411057", "category": "Office", "lat": 18.5913, "lng": 73.7389},
    {"main_text": "Hinjewadi Phase 2", "secondary_text": "Rajiv Gandhi Infotech Park, Pune 411057", "category": "Office", "lat": 18.5917, "lng": 73.7118},
    {"main_text": "Hinjewadi Phase 3", "secondary_text": "Maan, Rajiv Gandhi Infotech Park, Pune 411057", "category": "Office", "lat": 18.5808, "lng": 73.6836},
    {"main_text": "Wakad", "secondary_text": "Mumbai-Pune Bypass, Pimpri-Chinchwad, Pune 411057", "category": "Area", "lat": 18.5987, "lng": 73.7644},
    {"main_text": "Wakad Bridge", "secondary_text": "Wakad Chowk, Mumbai-Bangalore Hwy, Pune 411057", "category": "Transit", "lat": 18.5987, "lng": 73.7644},
    {"main_text": "Baner", "secondary_text": "Baner Road, West Pune, Pune 411045", "category": "Area", "lat": 18.5590, "lng": 73.7868},
    {"main_text": "Balewadi", "secondary_text": "Balewadi High Street, West Pune, Pune 411045", "category": "Area", "lat": 18.5764, "lng": 73.7798},
    {"main_text": "Aundh", "secondary_text": "ITI Road, West Pune, Pune 411007", "category": "Area", "lat": 18.5580, "lng": 73.8075},
    {"main_text": "University Chowk", "secondary_text": "Ganeshkhind Road, Savitribai Phule Pune University, Pune 411007", "category": "Transit", "lat": 18.5416, "lng": 73.8294},
    {"main_text": "Shivajinagar", "secondary_text": "JM Road & Railway Station, Central Pune 411005", "category": "Transit", "lat": 18.5314, "lng": 73.8446},
    {"main_text": "Civil Court Metro Station", "secondary_text": "Kasba Peth Interchange, Pune Metro 411011", "category": "Transit", "lat": 18.5262, "lng": 73.8542},
    {"main_text": "Swargate", "secondary_text": "Jedhe Chowk, Satara Road, Pune 411042", "category": "Transit", "lat": 18.5018, "lng": 73.8636},
    {"main_text": "Viman Nagar", "secondary_text": "Symbiosis Road, East Pune, Pune 411014", "category": "Area", "lat": 18.5679, "lng": 73.9143},
    {"main_text": "Lohegaon", "secondary_text": "Airport Road, North-East Pune, Pune 411047", "category": "Area", "lat": 18.5821, "lng": 73.9197},
    {"main_text": "Lohegaon Airport Road", "secondary_text": "Pune International Airport Corridor, Pune 411032", "category": "Transit", "lat": 18.5821, "lng": 73.9197},
    {"main_text": "Yerwada", "secondary_text": "Nagar Road & Bund Garden, Pune 411006", "category": "Area", "lat": 18.5529, "lng": 73.8797},
    {"main_text": "Hadapsar", "secondary_text": "Solapur Road, East Pune, Pune 411028", "category": "Area", "lat": 18.5089, "lng": 73.9260},
    {"main_text": "Magarpatta", "secondary_text": "Magarpatta City, Hadapsar, Pune 411013", "category": "Society", "lat": 18.5158, "lng": 73.9272},
    {"main_text": "Magarpatta City", "secondary_text": "Cybercity Tower, Hadapsar, Pune 411013", "category": "Office", "lat": 18.5158, "lng": 73.9272},
    {"main_text": "Pimpri", "secondary_text": "Old Mumbai-Pune Hwy, PCMC, Pune 411018", "category": "Area", "lat": 18.6298, "lng": 73.7997},
    {"main_text": "Chinchwad", "secondary_text": "Chapekar Chowk, PCMC, Pune 411033", "category": "Area", "lat": 18.6279, "lng": 73.7844},
    {"main_text": "Pimpri-Chinchwad (PCMC)", "secondary_text": "PCMC Bhavan, Old Mumbai-Pune Hwy, Pune 411018", "category": "Transit", "lat": 18.6298, "lng": 73.7997},
    {"main_text": "Ravet", "secondary_text": "BRT Road & Mumbai-Pune Expressway, PCMC 412101", "category": "Area", "lat": 18.6492, "lng": 73.7440},
    {"main_text": "Nigdi", "secondary_text": "Bhakti Shakti Chowk, PCMC, Pune 411044", "category": "Transit", "lat": 18.6584, "lng": 73.7689},
]


def _infer_category(osm_key: str | None, osm_val: str | None, name: str) -> str:
    k = (osm_key or "").lower()
    v = (osm_val or "").lower()
    n = name.lower()
    if any(w in n for w in ("mall", "marketcity", "pavilion", "seasons", "amanora")):
        return "Mall"
    if any(w in n for w in ("metro", "station", "airport", "bus", "chowk", "bridge")) or k in ("railway", "aeroway", "public_transport"):
        return "Transit"
    if any(w in n for w in ("college", "university", "institute", "school")) or v in ("university", "college", "school"):
        return "College"
    if any(w in n for w in ("it park", "tech park", "infotech", "cybercity", "tower", "office")) or k == "office":
        return "Office"
    if any(w in n for w in ("society", "township", "apartments", "residency", "heights", "blue ridge", "megapolis")) or v in ("apartments", "residential"):
        return "Society"
    if v in ("mall", "shopping_centre", "department_store"):
        return "Mall"
    if k in ("place",) and v in ("suburb", "neighbourhood", "quarter", "city", "town", "village", "locality"):
        return "Area"
    if k == "amenity" or k == "tourism":
        return "Landmark"
    return "Area"


def _make_suggestion(
    place_id: str,
    main_text: str,
    secondary_text: str,
    category: str,
    lat: float,
    lng: float,
    provider: str,
) -> dict[str, Any]:
    clean_main = main_text.strip()
    clean_sec = secondary_text.strip() or "Pune, Maharashtra"
    full_addr = f"{clean_main}, {clean_sec}" if clean_main.lower() not in clean_sec.lower() else clean_sec
    return {
        "place_id": place_id,
        "main_text": clean_main,
        "secondary_text": clean_sec,
        "full_address": full_addr,
        "category": category,
        "lat": float(lat),
        "lng": float(lng),
        "provider": provider,
    }


def _fetch_google_places_v1(query: str) -> list[dict[str, Any]]:
    global _GPLACES_SKIP_UNTIL
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or time.time() < _GPLACES_SKIP_UNTIL:
        return []

    payload = json.dumps(
        {
            "input": query,
            "includedRegionCodes": ["in"],
            "locationRestriction": {
                "circle": {
                    "center": {"latitude": 18.5204, "longitude": 73.8567},
                    "radius": 50000.0,
                }
            },
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        "https://places.googleapis.com/v1/places:autocomplete",
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Goog-Api-Key": api_key,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            if resp.status != 200:
                _GPLACES_SKIP_UNTIL = time.time() + 300
                return []
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in (400, 401, 403, 404):
            _GPLACES_SKIP_UNTIL = time.time() + 300
        return []
    except Exception:
        return []

    out: list[dict[str, Any]] = []
    for sug in data.get("suggestions", [])[:6]:
        pred = sug.get("placePrediction") or {}
        pid = pred.get("placeId") or ""
        fmt = pred.get("structuredFormat") or {}
        main_t = (fmt.get("mainText") or {}).get("text") or (pred.get("text") or {}).get("text") or ""
        sec_t = (fmt.get("secondaryText") or {}).get("text") or "Pune, Maharashtra"
        if not pid or not main_t:
            continue
        # Fetch coordinates via Place Details (2s timeout)
        lat, lng = 18.5204, 73.8567
        try:
            d_req = urllib.request.Request(
                f"https://places.googleapis.com/v1/places/{urllib.parse.quote(pid)}",
                headers={
                    "X-Goog-Api-Key": api_key,
                    "X-Goog-FieldMask": "location",
                },
            )
            with urllib.request.urlopen(d_req, timeout=1.5) as d_resp:
                d_json = json.loads(d_resp.read().decode("utf-8"))
                loc = d_json.get("location") or {}
                lat = float(loc.get("latitude", lat))
                lng = float(loc.get("longitude", lng))
        except Exception:
            pass
        out.append(
            _make_suggestion(
                place_id=pid,
                main_text=main_t,
                secondary_text=sec_t,
                category=_infer_category(None, None, main_t),
                lat=lat,
                lng=lng,
                provider="google_places_v1",
            )
        )
    return out


def _fetch_photon_live(query: str) -> list[dict[str, Any]]:
    url = (
        f"https://photon.komoot.io/api/?q={urllib.parse.quote_plus(query)}"
        "&lat=18.5204&lon=73.8567&location_bias_scale=0.2"
        "&bbox=73.40,18.10,74.65,18.95&limit=10&lang=en"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "TravelBuddyPune/2.0"})
    try:
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return []

    results: list[dict[str, Any]] = []
    for idx, feat in enumerate(data.get("features", [])):
        props = feat.get("properties") or {}
        coords = (feat.get("geometry") or {}).get("coordinates") or []
        if len(coords) < 2:
            continue
        lng, lat = float(coords[0]), float(coords[1])
        main_text = (props.get("name") or props.get("street") or props.get("locality") or "").strip()
        if not main_text:
            continue
        sec_parts = []
        for field in ("street", "district", "locality", "city", "county", "postcode"):
            val = (props.get(field) or "").strip()
            if val and val.lower() != main_text.lower() and val not in sec_parts:
                sec_parts.append(val)
        secondary_text = ", ".join(sec_parts) if sec_parts else "Pune, Maharashtra"
        cat = _infer_category(props.get("osm_key"), props.get("osm_value"), main_text)
        pid = f"photon_{props.get('osm_id', idx)}_{round(lat, 4)}_{round(lng, 4)}"
        results.append(
            _make_suggestion(
                place_id=pid,
                main_text=main_text,
                secondary_text=secondary_text,
                category=cat,
                lat=lat,
                lng=lng,
                provider="osm_photon_live",
            )
        )
    return results


def _fetch_nominatim_live(query: str) -> list[dict[str, Any]]:
    url = (
        f"https://nominatim.openstreetmap.org/search?q={urllib.parse.quote_plus(query + ', Pune')}"
        "&format=jsonv2&addressdetails=1&viewbox=73.40,18.95,74.65,18.10&bounded=1&limit=5"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "TravelBuddyPune/2.0"})
    try:
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            items = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return []

    results: list[dict[str, Any]] = []
    for item in items:
        try:
            lat = float(item["lat"])
            lng = float(item["lon"])
        except Exception:
            continue
        addr = item.get("address") or {}
        display = (item.get("display_name") or "").strip()
        main_text = (item.get("name") or display.split(",")[0]).strip()
        if not main_text:
            continue
        sec_parts = []
        for k in ("road", "suburb", "neighbourhood", "city_district", "city", "postcode"):
            v = (addr.get(k) or "").strip()
            if v and v.lower() != main_text.lower() and v not in sec_parts:
                sec_parts.append(v)
        secondary_text = ", ".join(sec_parts) if sec_parts else display
        cat = _infer_category(item.get("category"), item.get("type"), main_text)
        pid = f"nom_{item.get('place_id', main_text)}"
        results.append(
            _make_suggestion(
                place_id=pid,
                main_text=main_text,
                secondary_text=secondary_text,
                category=cat,
                lat=lat,
                lng=lng,
                provider="osm_nominatim_live",
            )
        )
    return results


def _match_prefix_index(query: str) -> list[dict[str, Any]]:
    q = query.strip().lower()
    if not q:
        return []
    matches: list[dict[str, Any]] = []
    for item in _PUNE_PREFIX_INDEX:
        m_low = item["main_text"].lower()
        s_low = item["secondary_text"].lower()
        if m_low.startswith(q) or q in m_low or q in s_low:
            matches.append(
                _make_suggestion(
                    place_id=f"pune_idx_{m_low.replace(' ', '_')}",
                    main_text=item["main_text"],
                    secondary_text=item["secondary_text"],
                    category=item["category"],
                    lat=item["lat"],
                    lng=item["lng"],
                    provider="osm_photon_live",
                )
            )
    return matches


async def autocomplete_pune_places(query: str) -> list[dict[str, Any]]:
    """Multi-source Pune & Pune-district autocomplete with 600s cache and prefix ranking."""
    q_clean = query.strip()
    if len(q_clean) < 2:
        return []

    cache_key = q_clean.lower()
    cached = _CACHE.get(cache_key)
    if cached and (time.time() - cached[0]) < _CACHE_TTL_SEC:
        return cached[1]

    # Source A: Google Places v1 (fast circuit-breaker if disabled)
    gplaces_results = await asyncio.to_thread(_fetch_google_places_v1, q_clean)

    # Source B: Live OpenStreetMap Photon Type-Ahead
    photon_results = await asyncio.to_thread(_fetch_photon_live, q_clean)

    # Source C: Nominatim Supplement + Pune Prefix Index
    merged: list[dict[str, Any]] = [*gplaces_results, *photon_results]
    if len(photon_results) < 4 or len(q_clean) <= 3:
        merged.extend(_match_prefix_index(q_clean))
    if len(photon_results) < 3:
        nom_results = await asyncio.to_thread(_fetch_nominatim_live, q_clean)
        merged.extend(nom_results)

    # Rank startswith(query) first, then deduplicate
    q_lower = q_clean.lower()
    merged.sort(
        key=lambda x: (
            0 if x["main_text"].lower().startswith(q_lower) else 1,
            0 if x["provider"] == "google_places_v1" else 1,
            len(x["main_text"]),
        )
    )

    deduped: list[dict[str, Any]] = []
    seen: set[tuple[str, float, float]] = set()
    for item in merged:
        key = (item["main_text"].lower(), round(item["lat"], 2), round(item["lng"], 2))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
        if len(deduped) >= 8:
            break

    _CACHE[cache_key] = (time.time(), deduped)
    return deduped


def _reverse_sync(lat: float, lng: float) -> dict[str, Any]:
    # Try Photon reverse first
    try:
        url = f"https://photon.komoot.io/reverse?lat={lat}&lon={lng}&lang=en"
        req = urllib.request.Request(url, headers={"User-Agent": "TravelBuddyPune/2.0"})
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        feats = data.get("features") or []
        if feats:
            props = feats[0].get("properties") or {}
            main_text = (
                props.get("name")
                or props.get("street")
                or props.get("district")
                or props.get("locality")
                or f"{lat:.4f}, {lng:.4f}"
            )
            sec_parts = [
                (props.get(k) or "").strip()
                for k in ("street", "district", "locality", "city", "postcode")
                if (props.get(k) or "").strip() and (props.get(k) or "").strip() != main_text
            ]
            return _make_suggestion(
                place_id=f"rev_{lat:.4f}_{lng:.4f}",
                main_text=main_text,
                secondary_text=", ".join(dict.fromkeys(sec_parts)) or "Pune, Maharashtra",
                category=_infer_category(props.get("osm_key"), props.get("osm_value"), main_text),
                lat=lat,
                lng=lng,
                provider="osm_photon_live",
            )
    except Exception:
        pass

    # Fallback: Nominatim reverse
    try:
        url = f"https://nominatim.openstreetmap.org/reverse?lat={lat}&lon={lng}&format=jsonv2&addressdetails=1"
        req = urllib.request.Request(url, headers={"User-Agent": "TravelBuddyPune/2.0"})
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            item = json.loads(resp.read().decode("utf-8"))
        addr = item.get("address") or {}
        main_text = (
            addr.get("suburb")
            or addr.get("neighbourhood")
            or addr.get("road")
            or item.get("name")
            or f"{lat:.4f}, {lng:.4f}"
        )
        sec_parts = [
            (addr.get(k) or "").strip()
            for k in ("road", "suburb", "city_district", "city", "postcode")
            if (addr.get(k) or "").strip() and (addr.get(k) or "").strip() != main_text
        ]
        return _make_suggestion(
            place_id=f"rev_nom_{lat:.4f}_{lng:.4f}",
            main_text=main_text,
            secondary_text=", ".join(dict.fromkeys(sec_parts)) or "Pune, Maharashtra",
            category="Area",
            lat=lat,
            lng=lng,
            provider="osm_nominatim_live",
        )
    except Exception:
        return _make_suggestion(
            place_id=f"rev_gps_{lat:.4f}_{lng:.4f}",
            main_text=f"Current Location ({lat:.3f}, {lng:.3f})",
            secondary_text="Pune, Maharashtra",
            category="Area",
            lat=lat,
            lng=lng,
            provider="osm_photon_live",
        )


async def reverse_geocode_pune(lat: float, lng: float) -> dict[str, Any]:
    """Reverse-geocode browser GPS coordinates into a Pune PlaceSuggestion."""
    return await asyncio.to_thread(_reverse_sync, lat, lng)


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _lookup_coords(name: str) -> tuple[float, float] | None:
    if name in PUNE_LOCATIONS:
        return PUNE_LOCATIONS[name]
    low = name.strip().lower()
    for item in _PUNE_PREFIX_INDEX:
        if item["main_text"].lower() == low:
            return (item["lat"], item["lng"])
    return None


def estimate_route_minutes(
    origin_lat: float | None,
    origin_lng: float | None,
    dest_lat: float | None,
    dest_lng: float | None,
    vehicle_type: str,
    departure_time_24h: str,
    origin_name: str = "",
    dest_name: str = "",
) -> int:
    """Compute realistic Pune travel time from exact coordinates (with fallback lookup)."""
    if origin_lat is None or origin_lng is None:
        c1 = _lookup_coords(origin_name)
        if c1:
            origin_lat, origin_lng = c1
    if dest_lat is None or dest_lng is None:
        c2 = _lookup_coords(dest_name)
        if c2:
            dest_lat, dest_lng = c2

    if origin_lat is not None and origin_lng is not None and dest_lat is not None and dest_lng is not None:
        straight_km = _haversine_km(origin_lat, origin_lng, dest_lat, dest_lng)
    else:
        straight_km = 10.0

    road_km = max(3.5, straight_km * 1.38)
    try:
        hh, mm = departure_time_24h.strip().split(":")
        mins_of_day = int(hh) * 60 + int(mm)
    except Exception:
        mins_of_day = 8 * 60

    vtype = "2W" if (vehicle_type or "").strip().upper() == "2W" else "4W"
    is_peak = (480 <= mins_of_day <= 630) or (1050 <= mins_of_day <= 1230)
    is_shoulder = (420 <= mins_of_day < 480) or (630 < mins_of_day <= 690) or (990 <= mins_of_day < 1050)

    if vtype == "2W":
        speed_kmh = 22.0 if is_peak else (27.0 if is_shoulder else 31.0)
    else:
        speed_kmh = 17.0 if is_peak else (24.0 if is_shoulder else 28.0)

    return max(12, int(round((road_km / speed_kmh) * 60.0 + 3.0)))
