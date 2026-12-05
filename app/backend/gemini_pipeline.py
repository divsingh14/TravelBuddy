"""Automated dual-stream Gemini traffic & Marathi circular discovery (no CNG)."""

from __future__ import annotations

import asyncio
import email.utils
import os
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable, Coroutine
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypeVar

from dotenv import load_dotenv
from google import genai
from google.genai import types

from .schemas import (
    AlertExtractionList,
    CandidateAlert,
    CorridorLLMOutput,
    CorridorProfile,
    SourceLink,
)

T = TypeVar("T")

MODEL_PRIORITY = [
    "gemini-4-hydrogen",
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.8-flash",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash",
]
DEFAULT_MODEL = "gemini-3.5-flash-lite"
ACTIVE_MODEL: str | None = None
EXHAUSTED_MODELS: set[str] = set()
AVAILABLE_CANDIDATES: list[str] = []
CORRIDOR_MEM_CACHE: dict[str, CorridorProfile] = {}

_current_path = Path(__file__).resolve()
for parent in list(_current_path.parents)[:5]:
    for env_name in (".env.local", ".env"):
        candidate = parent / env_name
        if candidate.is_file():
            load_dotenv(candidate, override=False)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
_http_opts = types.HttpOptions(
    timeout=20000,
    retry_options=types.HttpRetryOptions(attempts=1),
)
client = (
    genai.Client(api_key=GEMINI_API_KEY, http_options=_http_opts)
    if GEMINI_API_KEY
    else genai.Client(http_options=_http_opts)
)


def _get_candidate_models() -> list[str]:
    global AVAILABLE_CANDIDATES
    if AVAILABLE_CANDIDATES:
        return [m for m in AVAILABLE_CANDIDATES if m not in EXHAUSTED_MODELS] or [DEFAULT_MODEL]

    env_model = os.getenv("GEMINI_MODEL_FAST", "").strip()
    try:
        available = {
            (getattr(m, "name", "") or "").removeprefix("models/")
            for m in client.models.list()
            if getattr(m, "name", None)
        }
    except Exception:
        AVAILABLE_CANDIDATES = [env_model] if env_model else list(MODEL_PRIORITY)
        return [m for m in AVAILABLE_CANDIDATES if m not in EXHAUSTED_MODELS] or [DEFAULT_MODEL]

    ordered: list[str] = []
    if env_model and env_model in available:
        ordered.append(env_model)
    for candidate in MODEL_PRIORITY:
        if candidate in available and candidate not in ordered:
            ordered.append(candidate)
    if not ordered:
        ordered = [DEFAULT_MODEL]
    AVAILABLE_CANDIDATES = ordered
    return [m for m in AVAILABLE_CANDIDATES if m not in EXHAUSTED_MODELS] or [DEFAULT_MODEL]


def resolve_active_model() -> str:
    """Query client.models.list() once and cache the preferred active Flash model."""
    global ACTIVE_MODEL
    if ACTIVE_MODEL and ACTIVE_MODEL not in EXHAUSTED_MODELS:
        return ACTIVE_MODEL
    ACTIVE_MODEL = _get_candidate_models()[0]
    return ACTIVE_MODEL


def _is_non_retryable_tool_or_tier_error(exc: Exception) -> bool:
    msg = str(exc).upper()
    markers = (
        "400",
        "403",
        "404",
        "429",
        "RESOURCE_EXHAUSTED",
        "INVALID_ARGUMENT",
        "PERMISSION_DENIED",
        "FAILED_PRECONDITION",
        "UNSUPPORTED",
        "FREE TIER",
        "FREE_TIER",
        "BILLING",
        "GROUNDING",
        "NOT_FOUND",
    )
    return any(marker in msg for marker in markers)


def _should_failover_model(exc: Exception) -> bool:
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return True
    msg = str(exc).upper()
    return any(
        m in msg
        for m in ("429", "RESOURCE_EXHAUSTED", "404", "NOT_FOUND", "503", "504", "DEADLINE_EXCEEDED", "UNAVAILABLE", "TIMEOUT")
    )


async def call_with_retry(
    coro_factory: Callable[[], Coroutine[Any, Any, T]],
    timeout_sec: float = 10.0,
) -> T:
    """Run an async Gemini call with 1 retry on transient network errors."""
    try:
        return await asyncio.wait_for(coro_factory(), timeout=timeout_sec)
    except Exception as exc:
        if _is_non_retryable_tool_or_tier_error(exc):
            raise
        await asyncio.sleep(0.5)
        return await asyncio.wait_for(coro_factory(), timeout=timeout_sec)


async def call_model_with_failover(
    coro_for_model: Callable[[str], Coroutine[Any, Any, T]],
    timeout_sec: float = 18.0,
) -> T:
    """Execute a Gemini call, failing over automatically if a model hits 429/404/5xx."""
    global ACTIVE_MODEL
    candidates = _get_candidate_models()
    last_exc: Exception | None = None
    for model_name in candidates:
        try:
            ACTIVE_MODEL = model_name
            return await asyncio.wait_for(coro_for_model(model_name), timeout=timeout_sec)
        except Exception as exc:
            last_exc = exc
            if _should_failover_model(exc):
                EXHAUSTED_MODELS.add(model_name)
                continue
            raise
    if last_exc:
        raise last_exc
    raise RuntimeError("No Gemini models available")


def _extract_maps_links(response: Any) -> list[SourceLink]:
    links: list[SourceLink] = []
    seen: set[str] = set()
    candidates = getattr(response, "candidates", None) or []
    if not candidates:
        return links
    grounding = getattr(candidates[0], "grounding_metadata", None)
    chunks = getattr(grounding, "grounding_chunks", None) or []
    for chunk in chunks:
        maps_info = getattr(chunk, "maps", None)
        uri = getattr(maps_info, "uri", None) if maps_info else None
        title = getattr(maps_info, "title", None) if maps_info else None
        if uri and uri not in seen:
            seen.add(uri)
            links.append(SourceLink(title=title or "Google Maps Place", uri=uri, source_type="maps"))
    return links


def _extract_web_links(response: Any, cap: int = 5) -> list[SourceLink]:
    links: list[SourceLink] = []
    seen: set[str] = set()
    candidates = getattr(response, "candidates", None) or []
    if not candidates:
        return links
    grounding = getattr(candidates[0], "grounding_metadata", None)
    chunks = getattr(grounding, "grounding_chunks", None) or []
    for chunk in chunks:
        web_info = getattr(chunk, "web", None)
        uri = getattr(web_info, "uri", None) if web_info else None
        title = getattr(web_info, "title", None) if web_info else None
        if uri and uri not in seen:
            seen.add(uri)
            links.append(SourceLink(title=title or uri, uri=uri, source_type="web"))
            if len(links) >= cap:
                break
    return links


def _build_geo_bridge_links(llm_out: CorridorLLMOutput) -> list[SourceLink]:
    places = list(llm_out.main_chowks[:4])
    if llm_out.alternate_routes:
        places.append(llm_out.alternate_routes[0])

    links: list[SourceLink] = []
    seen: set[str] = set()
    for place in places:
        clean = place.strip()
        if not clean or clean in seen:
            continue
        seen.add(clean)
        query = urllib.parse.quote_plus(f"{clean}, Pune, Maharashtra")
        links.append(
            SourceLink(
                title=clean,
                uri=f"https://www.google.com/maps/search/?api=1&query={query}",
                source_type="maps",
            )
        )
    return links


async def map_corridor(
    origin: str,
    destination: str,
    origin_context: str | None = None,
    dest_context: str | None = None,
) -> CorridorProfile:
    """Map Pune commute chowks and alternate routes (cached by route_key)."""
    o_ctx = (origin_context or origin).strip()
    d_ctx = (dest_context or destination).strip()
    route_key = f"{o_ctx.lower()}::{d_ctx.lower()}"
    if route_key in CORRIDOR_MEM_CACHE:
        return CORRIDOR_MEM_CACHE[route_key]

    model = resolve_active_model()
    maps_prompt = (
        f"Map the primary Pune road commute corridor from '{o_ctx}' to '{d_ctx}' in Pune, Maharashtra. "
        "List the main traffic chowks and junctions along this route and 1-2 practical alternate bridges or bypass roads."
    )

    maps_links: list[SourceLink] = []
    structured: CorridorLLMOutput | None = None

    # Attempt A: Native Google Maps Grounding
    try:
        raw_resp = await call_with_retry(
            lambda: client.aio.models.generate_content(
                model=model,
                contents=maps_prompt,
                config=types.GenerateContentConfig(
                    tools=[types.Tool(google_maps=types.GoogleMaps())],
                    tool_config=types.ToolConfig(
                        retrieval_config=types.RetrievalConfig(
                            lat_lng=types.LatLng(latitude=18.5204, longitude=73.8567)
                        )
                    ),
                ),
            ),
            timeout_sec=8.0,
        )
        maps_links = _extract_maps_links(raw_resp)
        if maps_links and (raw_resp.text or "").strip():
            struct_resp = await call_model_with_failover(
                lambda m: client.aio.models.generate_content(
                    model=m,
                    contents=(
                        f"Extract structured Pune corridor chowks and alternate routes for '{o_ctx}' to '{d_ctx}':\n\n"
                        f"{raw_resp.text}"
                    ),
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=CorridorLLMOutput,
                    ),
                )
            )
            structured = CorridorLLMOutput.model_validate_json(struct_resp.text)
    except Exception:
        maps_links = []
        structured = None

    # Attempt B: Fast Structured Geo Bridge
    if structured is None or not maps_links:
        bridge_prompt = (
            f"Map the realistic Pune commute corridor from '{o_ctx}' to '{d_ctx}' in Pune district, Maharashtra.\n"
            "Provide:\n"
            "- main_chowks: 4 to 6 real Pune chowks/junctions/bridges along the primary route\n"
            "- alternate_routes: 1 to 2 practical alternate roads or bypasses in Pune."
        )
        bridge_resp = await call_model_with_failover(
            lambda m: client.aio.models.generate_content(
                model=m,
                contents=bridge_prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=CorridorLLMOutput,
                ),
            )
        )
        structured = CorridorLLMOutput.model_validate_json(bridge_resp.text)
        if not maps_links:
            maps_links = _build_geo_bridge_links(structured)

    profile = CorridorProfile(
        route_key=route_key,
        origin=origin.strip(),
        destination=destination.strip(),
        main_chowks=structured.main_chowks,
        alternate_routes=structured.alternate_routes,
        maps_links=maps_links,
    )
    CORRIDOR_MEM_CACHE[route_key] = profile
    return profile


def _fetch_rss_entries(urls: list[str], limit: int = 8) -> tuple[list[dict[str, Any]], list[SourceLink]]:
    now_utc = datetime.now(timezone.utc)
    entries: list[dict[str, Any]] = []
    links: list[SourceLink] = []
    seen_uris: set[str] = set()

    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                xml_bytes = resp.read()
            root = ET.fromstring(xml_bytes)
        except Exception:
            continue

        for item in root.findall("./channel/item"):
            if len(entries) >= limit:
                break
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub_date_raw = (item.findtext("pubDate") or "").strip()
            source_el = item.find("source")
            source_name = (
                (source_el.text or "").strip()
                if source_el is not None and source_el.text
                else "Google News"
            )

            hours_ago = 12
            if pub_date_raw:
                try:
                    dt = email.utils.parsedate_to_datetime(pub_date_raw)
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    delta_hours = (now_utc - dt.astimezone(timezone.utc)).total_seconds() / 3600.0
                    hours_ago = max(0, int(round(delta_hours)))
                except Exception:
                    hours_ago = 12

            if title and link:
                entries.append(
                    {
                        "title": title,
                        "source": source_name,
                        "hours_ago": hours_ago,
                    }
                )
                if link not in seen_uris:
                    seen_uris.add(link)
                    display_title = f"{source_name}: {title}" if source_name not in title else title
                    links.append(SourceLink(title=display_title[:110], uri=link, source_type="web"))
        if len(entries) >= limit:
            break

    return entries, links


async def _scan_stream(
    search_prompt: str,
    rss_urls: list[str],
    summarize_instruction: str,
) -> tuple[str, list[SourceLink]]:
    """Run a single discovery stream with Google Search grounding + live RSS bridge."""
    model = resolve_active_model()

    # Attempt A: Native Google Search Grounding
    try:
        search_resp = await call_with_retry(
            lambda: client.aio.models.generate_content(
                model=model,
                contents=search_prompt,
                config=types.GenerateContentConfig(
                    tools=[types.Tool(google_search=types.GoogleSearch())],
                ),
            ),
            timeout_sec=8.0,
        )
        links = _extract_web_links(search_resp, cap=5)
        raw_text = (search_resp.text or "").strip()
        if raw_text and links:
            return raw_text, links
    except Exception:
        pass

    # Attempt B: Live Google News RSS Bridge
    entries, rss_links = await asyncio.to_thread(_fetch_rss_entries, rss_urls, 8)
    if entries:
        headlines_block = "\n".join(
            f"- [{e['hours_ago']}h ago | {e['source']}] {e['title']}" for e in entries
        )
    else:
        headlines_block = "No recent live headlines returned for this query."

    try:
        summary_resp = await call_model_with_failover(
            lambda m: client.aio.models.generate_content(
                model=m,
                contents=f"{summarize_instruction}\n\nLIVE HEADLINES:\n{headlines_block}",
            )
        )
        summary_text = (summary_resp.text or "").strip() or headlines_block
    except Exception:
        summary_text = headlines_block
    return summary_text, rss_links[:5]


async def auto_discover_traffic_and_notices(
    corridor: CorridorProfile,
    origin_context: str | None = None,
    dest_context: str | None = None,
) -> tuple[str, list[SourceLink]]:
    """Run live English traffic scan and Marathi/English Traffic Police scan concurrently."""
    o_ctx = (origin_context or corridor.origin).strip()
    d_ctx = (dest_context or corridor.destination).strip()
    top_chowks = ", ".join(corridor.main_chowks[:4])

    stream1_prompt = (
        f"Search live Pune road disruptions, closures, breakdowns, accidents, waterlogging, and rallies "
        f"in the last 24 hours across '{o_ctx}', '{d_ctx}', and {top_chowks}. "
        "Include approximate hours ago for every item, or confirm no active disruptions exist."
    )
    q_s1_a = urllib.parse.quote_plus(f'Pune traffic OR "{corridor.origin}" OR "{corridor.destination}" when:2d')
    q_s1_b = urllib.parse.quote_plus('Pune traffic jam OR waterlogging OR breakdown OR road diversion when:2d')
    stream1_rss = [
        f"https://news.google.com/rss/search?q={q_s1_a}&hl=en-IN&gl=IN&ceid=IN:en",
        f"https://news.google.com/rss/search?q={q_s1_b}&hl=en-IN&gl=IN&ceid=IN:en",
    ]
    stream1_summarize = (
        f"Analyze live Pune traffic headlines for '{o_ctx}' to '{d_ctx}' (chowks: {top_chowks}). "
        "Preserve exact hours_ago numbers. If no concrete active disruption affects this corridor, clearly state no active route disruption appears."
    )

    stream2_prompt = (
        'Search official Pune City Traffic Police advisories, press notes, VIP diversions, and Marathi traffic notices '
        '("पुणे वाहतूक पोलीस" OR "वाहतुकीत बदल" OR "Pune Traffic Police" diversion closure) from the last 24 hours. '
        "Translate any Marathi advisories into clear English naming exact chowks, active hours, vehicle restrictions (2-wheelers vs 4-wheelers), and alternate routes."
    )
    q_s2_mr = urllib.parse.quote_plus('"पुणे वाहतूक" OR "पुणे ट्रॅफिक" OR "वाहतुकीत बदल" when:2d')
    q_s2_en = urllib.parse.quote_plus('"Pune Traffic Police" OR "traffic diversion Pune" OR "road closed Pune" when:2d')
    stream2_rss = [
        f"https://news.google.com/rss/search?q={q_s2_mr}&hl=mr&gl=IN&ceid=IN:mr",
        f"https://news.google.com/rss/search?q={q_s2_en}&hl=en-IN&gl=IN&ceid=IN:en",
    ]
    stream2_summarize = (
        "Translate any Marathi Pune traffic headlines into English and summarize any official Pune Traffic Police "
        "diversions, VIP movements, or road closures with exact hours_ago timestamps and affected junctions. "
        "If none appear, clearly state no official traffic police diversion notice appears."
    )

    (intel1, links1), (intel2, links2) = await asyncio.gather(
        _scan_stream(stream1_prompt, stream1_rss, stream1_summarize),
        _scan_stream(stream2_prompt, stream2_rss, stream2_summarize),
    )

    combined_intel = (
        f"[STREAM 1 — CORRIDOR TRAFFIC]\n{intel1}\n\n"
        f"[STREAM 2 — PUNE TRAFFIC POLICE & MARATHI CIRCULARS]\n{intel2}"
    )

    merged_links: list[SourceLink] = []
    seen: set[str] = set()
    for link in [*links1, *links2]:
        if link.uri not in seen:
            seen.add(link.uri)
            merged_links.append(link)
            if len(merged_links) >= 5:
                break

    return combined_intel, merged_links


async def extract_structured_alerts(
    corridor: CorridorProfile,
    combined_intel: str,
) -> list[CandidateAlert]:
    """Convert combined traffic and Marathi notice intel into structured CandidateAlerts."""
    prompt = (
        f"Convert the live Pune traffic intelligence below into structured CandidateAlert entries.\n"
        f"Corridor Origin: {corridor.origin}\n"
        f"Corridor Destination: {corridor.destination}\n"
        f"Corridor Chowks: {', '.join(corridor.main_chowks)}\n\n"
        f"DISCOVERED INTELLIGENCE:\n{combined_intel}\n\n"
        "Strict rules:\n"
        "- Extract ONLY concrete active closures, diversions, rallies, breakdowns, accidents, waterlogging, or slowdowns.\n"
        "- Do NOT invent incidents if headlines indicate normal flow or unrelated news (return alerts: [] honestly).\n"
        "- category MUST be one of: CLOSURE, DIVERSION, RALLY, BREAKDOWN, ACCIDENT, WATERLOGGING, SLOWDOWN.\n"
        "- severity MUST be HIGH, MEDIUM, or LOW.\n"
        "- active_start_hour in 0..23, active_end_hour in 1..24 (0 and 24 if all day).\n"
        "- delay_minutes: realistic integer extra minutes (e.g. 10 to 40).\n"
        "- Set applies_to_2w and applies_to_4w accurately (e.g. if 2-wheelers are exempt, applies_to_2w=False, applies_to_4w=True).\n"
        "- Set is_corridor_match=True ONLY if exact_junction lies on or directly feeds the corridor origin, destination, or main_chowks."
    )
    resp = await call_model_with_failover(
        lambda m: client.aio.models.generate_content(
            model=m,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=AlertExtractionList,
            ),
        )
    )
    parsed = AlertExtractionList.model_validate_json(resp.text)
    return parsed.alerts
