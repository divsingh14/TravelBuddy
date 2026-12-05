"""FastAPI backend for TravelBuddy Pune (Auth, Autocomplete, 2W/4W Briefing & Alerts)."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .auth_service import (
    authenticate_user,
    clear_auth_cookie,
    create_access_token,
    get_current_user,
    register_user,
    set_auth_cookie,
)
from .gemini_pipeline import GEMINI_API_KEY
from .places_service import autocomplete_pune_places, reverse_geocode_pune
from .reminder_scheduler import (
    create_reminder,
    delete_reminder,
    execute_and_deliver_reminder,
    generate_full_briefing,
    get_latest_notifications,
    get_user_alerts_enabled,
    init_db,
    list_reminders,
    scheduler_loop,
    set_reminder_enabled,
    set_user_alerts_enabled,
)
from .schemas import (
    AlertsSettingsPayload,
    AuthLoginRequest,
    AuthRegisterRequest,
    AuthResponse,
    BriefingRequest,
    BriefingResponse,
    ReminderCreateRequest,
    ReminderItem,
    ReminderTogglePayload,
    UserPublic,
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


# ------------------------------------------------------------------
# Public Endpoints
# ------------------------------------------------------------------

@app.get("/")
async def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
async def health() -> dict[str, Any]:
    return {"status": "ok", "gemini_configured": bool(GEMINI_API_KEY)}


@app.post("/api/auth/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def api_auth_register(
    payload: AuthRegisterRequest,
    request: Request,
    response: Response,
) -> AuthResponse:
    user = register_user(payload.email, payload.password)
    token = create_access_token(user)
    set_auth_cookie(response, token, request)
    return AuthResponse(user=user, access_token=token)


@app.post("/api/auth/login", response_model=AuthResponse)
async def api_auth_login(
    payload: AuthLoginRequest,
    request: Request,
    response: Response,
) -> AuthResponse:
    user = authenticate_user(payload.email, payload.password)
    token = create_access_token(user)
    set_auth_cookie(response, token, request)
    return AuthResponse(user=user, access_token=token)


@app.post("/api/auth/logout")
async def api_auth_logout(response: Response) -> dict[str, str]:
    clear_auth_cookie(response)
    return {"status": "ok"}


# ------------------------------------------------------------------
# Protected Endpoints (Require Valid Session / Bearer Token)
# ------------------------------------------------------------------

@app.get("/api/auth/me", response_model=UserPublic)
async def api_auth_me(current_user: UserPublic = Depends(get_current_user)) -> UserPublic:
    return current_user


@app.get("/api/places/autocomplete")
async def api_places_autocomplete(
    q: str = Query(default=""),
    _: UserPublic = Depends(get_current_user),
) -> list[dict[str, Any]]:
    return await autocomplete_pune_places(q)


@app.get("/api/places/resolve")
async def api_places_resolve(
    q: str = Query(default=""),
    _: UserPublic = Depends(get_current_user),
) -> list[dict[str, Any]]:
    return await autocomplete_pune_places(q)


@app.get("/api/places/reverse")
async def api_places_reverse(
    lat: float = Query(...),
    lng: float = Query(...),
    _: UserPublic = Depends(get_current_user),
) -> dict[str, Any]:
    return await reverse_geocode_pune(lat, lng)


@app.post("/api/briefing", response_model=BriefingResponse)
async def create_briefing(
    req: BriefingRequest,
    _: UserPublic = Depends(get_current_user),
) -> BriefingResponse:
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
async def api_get_alerts_settings(
    current_user: UserPublic = Depends(get_current_user),
) -> dict[str, bool]:
    return {"alerts_enabled": get_user_alerts_enabled(current_user.id)}


@app.patch("/api/alerts/settings")
async def api_patch_alerts_settings(
    payload: AlertsSettingsPayload,
    current_user: UserPublic = Depends(get_current_user),
) -> dict[str, bool]:
    updated = set_user_alerts_enabled(current_user.id, payload.alerts_enabled)
    return {"alerts_enabled": updated}


@app.get("/api/reminders", response_model=list[ReminderItem])
async def api_list_reminders(
    current_user: UserPublic = Depends(get_current_user),
) -> list[ReminderItem]:
    return list_reminders(current_user.id)


@app.post("/api/reminders", response_model=ReminderItem)
async def api_create_reminder(
    req: ReminderCreateRequest,
    current_user: UserPublic = Depends(get_current_user),
) -> ReminderItem:
    return create_reminder(current_user.id, req)


@app.patch("/api/reminders/{reminder_id}", response_model=ReminderItem)
async def api_toggle_reminder(
    reminder_id: str,
    payload: ReminderTogglePayload,
    current_user: UserPublic = Depends(get_current_user),
) -> ReminderItem:
    return set_reminder_enabled(reminder_id, current_user.id, payload.enabled)


@app.post("/api/reminders/{reminder_id}/trigger-now")
async def api_trigger_reminder_now(
    reminder_id: str,
    current_user: UserPublic = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return await execute_and_deliver_reminder(
            reminder_id,
            user_id=current_user.id,
            force_test=True,
        )
    except HTTPException:
        raise
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        err_detail = str(exc).strip() or exc.__class__.__name__
        raise HTTPException(status_code=503, detail=f"Reminder delivery failed: {err_detail}") from exc


@app.delete("/api/reminders/{reminder_id}")
async def api_delete_reminder(
    reminder_id: str,
    current_user: UserPublic = Depends(get_current_user),
) -> dict[str, Any]:
    delete_reminder(reminder_id, current_user.id)
    return {"deleted": True, "id": reminder_id}


@app.get("/api/notifications/latest")
async def api_latest_notifications(
    since_id: int = Query(default=0, ge=0),
    current_user: UserPublic = Depends(get_current_user),
) -> dict[str, Any]:
    return get_latest_notifications(current_user.id, since_id=since_id)
