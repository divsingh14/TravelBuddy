"""Pydantic v2 schemas for TravelBuddy Pune (2W/4W, live places, alerts settings)."""

from __future__ import annotations

from pydantic import BaseModel


class SourceLink(BaseModel):
    title: str
    uri: str
    source_type: str  # "maps" or "web"


class CorridorLLMOutput(BaseModel):
    main_chowks: list[str]
    alternate_routes: list[str]


class CorridorProfile(BaseModel):
    route_key: str
    origin: str
    destination: str
    main_chowks: list[str]
    alternate_routes: list[str]
    maps_links: list[SourceLink]


class CandidateAlert(BaseModel):
    title: str
    category: str  # "CLOSURE", "DIVERSION", "RALLY", "BREAKDOWN", "ACCIDENT", "WATERLOGGING", "SLOWDOWN"
    exact_junction: str
    summary_en: str
    reported_hours_ago: int
    active_start_hour: int
    active_end_hour: int
    delay_minutes: int
    is_corridor_match: bool
    applies_to_2w: bool
    applies_to_4w: bool
    severity: str  # "HIGH", "MEDIUM", "LOW"


class AlertExtractionList(BaseModel):
    alerts: list[CandidateAlert]


class BriefingRequest(BaseModel):
    origin: str
    destination: str
    origin_address: str | None = None
    origin_lat: float | None = None
    origin_lng: float | None = None
    dest_address: str | None = None
    dest_lat: float | None = None
    dest_lng: float | None = None
    departure_time: str  # "HH:MM" 24h format, e.g. "07:30"
    time_window_minutes: int = 30  # 15, 30, 45, or 60
    vehicle_type: str  # Strictly "2W" or "4W"
    weekly_off: list[str] = []


class BriefingResponse(BaseModel):
    verdict_code: str  # "DEPART_USUAL", "DEPART_EARLY", "TAKE_ALTERNATE"
    verdict_title: str
    verdict_color: str  # "green", "amber", "red"
    departure_display: str
    arrival_display: str
    estimated_minutes: int
    time_window_minutes: int
    arrival_sentence: str
    alternate_suggestion: str
    plain_reason: str
    google_maps_route_url: str
    verified_sources: list[SourceLink]


class ReminderCreateRequest(BaseModel):
    origin: str
    destination: str
    origin_address: str | None = None
    origin_lat: float | None = None
    origin_lng: float | None = None
    dest_address: str | None = None
    dest_lat: float | None = None
    dest_lng: float | None = None
    departure_time: str  # "HH:MM" 24h format, e.g. "07:30"
    time_window_minutes: int = 30
    remind_before_minutes: int
    vehicle_type: str  # Strictly "2W" or "4W"
    weekly_off: list[str] = []
    ntfy_topic: str | None = None


class ReminderItem(BaseModel):
    id: str
    origin: str
    destination: str
    origin_address: str | None = None
    origin_lat: float | None = None
    origin_lng: float | None = None
    dest_address: str | None = None
    dest_lat: float | None = None
    dest_lng: float | None = None
    departure_time: str
    time_window_minutes: int
    trigger_time: str
    remind_before_minutes: int
    vehicle_type: str
    weekly_off: list[str]
    ntfy_topic: str
    ntfy_url: str
    enabled: bool
    last_triggered_at: str | None = None
    last_briefing: BriefingResponse | None = None


class AlertsSettingsPayload(BaseModel):
    alerts_enabled: bool


class ReminderTogglePayload(BaseModel):
    enabled: bool


class AuthRegisterRequest(BaseModel):
    email: str
    password: str


class AuthLoginRequest(BaseModel):
    email: str
    password: str


class UserPublic(BaseModel):
    id: str
    email: str
    alerts_enabled: bool
    created_at: str


class AuthResponse(BaseModel):
    user: UserPublic
    access_token: str
    token_type: str = "bearer"
