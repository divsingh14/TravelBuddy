"""FastAPI backend for TravelBuddy Pune (Live Autocomplete, 2W/4W Briefing & Alerts)."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .gemini_pipeline import GEMINI_API_KEY
from .places_service import autocomplete_pune_places, reverse_geocode_pune
from .reminder_scheduler import (
    create_reminder,
    delete_reminder,
    execute_and_deliver_reminder,
    generate_full_briefing,
    get_global_alerts_enabled,
    get_latest_notifications,
    init_db,
    list_reminders,
    scheduler_loop,
    set_global_alerts_enabled,
    set_reminder_enabled,
)
from .schemas import (
    AlertsSettingsPayload,
    BriefingRequest,
    BriefingResponse,
    ReminderCreateRequest,
    ReminderItem,
    ReminderTogglePayload,
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    task = asyncio.create_task(scheduler_loop())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="TravelBuddy Pune", lifespan=lifespan)

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
async def health() -> dict[str, Any]:
    return {"status": "ok", "gemini_configured": bool(GEMINI_API_KEY)}


@app.get("/api/places/autocomplete")
async def api_places_autocomplete(q: str = Query(default="")) -> list[dict[str, Any]]:
    return await autocomplete_pune_places(q)


@app.get("/api/places/reverse")
async def api_places_reverse(
    lat: float = Query(...),
    lng: float = Query(...),
) -> dict[str, Any]:
    return await reverse_geocode_pune(lat, lng)


@app.post("/api/briefing", response_model=BriefingResponse)
async def create_briefing(req: BriefingRequest) -> BriefingResponse:
    try:
        return await generate_full_briefing(
            origin=req.origin,
            destination=req.destination,
            departure_time=req.departure_time,
            vehicle_type=req.vehicle_type,
            time_window_minutes=req.time_window_minutes,
            origin_address=req.origin_address,
            origin_lat=req.origin_lat,
            origin_lng=req.origin_lng,
            dest_address=req.dest_address,
            dest_lat=req.dest_lat,
            dest_lng=req.dest_lng,
        )
    except Exception as exc:
        err_detail = str(exc).strip() or exc.__class__.__name__
        raise HTTPException(
            status_code=503,
            detail=f"Unable to fetch live commute update right now: {err_detail}",
        ) from exc


@app.get("/api/alerts/settings")
async def api_get_alerts_settings() -> dict[str, bool]:
    return {"alerts_enabled": get_global_alerts_enabled()}


@app.patch("/api/alerts/settings")
async def api_patch_alerts_settings(payload: AlertsSettingsPayload) -> dict[str, bool]:
    updated = set_global_alerts_enabled(payload.alerts_enabled)
    return {"alerts_enabled": updated}


@app.get("/api/reminders", response_model=list[ReminderItem])
async def api_list_reminders() -> list[ReminderItem]:
    return list_reminders()


@app.post("/api/reminders", response_model=ReminderItem)
async def api_create_reminder(req: ReminderCreateRequest) -> ReminderItem:
    return create_reminder(req)


@app.patch("/api/reminders/{reminder_id}", response_model=ReminderItem)
async def api_toggle_reminder(reminder_id: str, payload: ReminderTogglePayload) -> ReminderItem:
    updated = set_reminder_enabled(reminder_id, payload.enabled)
    if updated is None:
        raise HTTPException(status_code=404, detail="Reminder not found")
    return updated


@app.post("/api/reminders/{reminder_id}/trigger-now")
async def api_trigger_reminder_now(reminder_id: str) -> dict[str, Any]:
    try:
        return await execute_and_deliver_reminder(reminder_id, force_test=True)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Reminder delivery failed: {exc}") from exc


@app.delete("/api/reminders/{reminder_id}")
async def api_delete_reminder(reminder_id: str) -> dict[str, Any]:
    deleted = delete_reminder(reminder_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Reminder not found")
    return {"deleted": True, "id": reminder_id}


@app.get("/api/notifications/latest")
async def api_latest_notifications(since_id: int = Query(default=0, ge=0)) -> dict[str, Any]:
    return get_latest_notifications(since_id=since_id)
