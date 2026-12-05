"""SQLite-backed per-user commute reminder scheduler, migrations, and push delivery."""

from __future__ import annotations

import asyncio
import json
import os
import random
import sqlite3
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status

from .gemini_pipeline import (
    auto_discover_traffic_and_notices,
    extract_structured_alerts,
    map_corridor,
)
from .rules_engine import evaluate_commute_rules
from .schemas import BriefingResponse, ReminderCreateRequest, ReminderItem

IST_TZ = ZoneInfo("Asia/Kolkata")
WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _resolve_db_path() -> Path:
    env_path = os.getenv("REMINDERS_DB_PATH", "").strip()
    if env_path:
        return Path(env_path)
    here = Path(__file__).resolve()
    if len(here.parents) >= 4 and (here.parents[3] / ".local_runner").is_dir():
        return here.parents[3] / ".local_runner" / "reminders.db"
    if len(here.parents) >= 3 and here.parents[2].name == "travelbuddy_local":
        return here.parents[2] / "reminders.db"
    return Path("/tmp/travelbuddy_reminders.db")


DB_PATH = _resolve_db_path()


def _get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                alerts_enabled INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reminders (
                id TEXT PRIMARY KEY,
                user_id TEXT,
                origin TEXT NOT NULL,
                destination TEXT NOT NULL,
                origin_address TEXT,
                origin_lat REAL,
                origin_lng REAL,
                dest_address TEXT,
                dest_lat REAL,
                dest_lng REAL,
                departure_time TEXT NOT NULL,
                time_window_minutes INTEGER NOT NULL DEFAULT 30,
                trigger_time TEXT NOT NULL,
                remind_before_minutes INTEGER NOT NULL,
                vehicle_type TEXT NOT NULL,
                weekly_off_json TEXT NOT NULL,
                ntfy_topic TEXT NOT NULL,
                ntfy_url TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                last_triggered_at TEXT,
                last_triggered_date TEXT,
                last_briefing_json TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS notifications_inbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT,
                reminder_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                verdict_code TEXT NOT NULL,
                maps_url TEXT NOT NULL,
                briefing_json TEXT NOT NULL
            )
            """
        )

        # Safe in-place SQLite column migrations for existing DBs
        rem_cols = {row["name"] for row in conn.execute("PRAGMA table_info(reminders)").fetchall()}
        if "user_id" not in rem_cols:
            conn.execute("ALTER TABLE reminders ADD COLUMN user_id TEXT")
        for col_stmt in (
            "ALTER TABLE reminders ADD COLUMN time_window_minutes INTEGER NOT NULL DEFAULT 30",
            "ALTER TABLE reminders ADD COLUMN origin_address TEXT",
            "ALTER TABLE reminders ADD COLUMN origin_lat REAL",
            "ALTER TABLE reminders ADD COLUMN origin_lng REAL",
            "ALTER TABLE reminders ADD COLUMN dest_address TEXT",
            "ALTER TABLE reminders ADD COLUMN dest_lat REAL",
            "ALTER TABLE reminders ADD COLUMN dest_lng REAL",
        ):
            try:
                conn.execute(col_stmt)
            except sqlite3.OperationalError:
                pass
        conn.execute("CREATE INDEX IF NOT EXISTS idx_reminders_user_id ON reminders(user_id)")

        notif_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(notifications_inbox)").fetchall()
        }
        if "user_id" not in notif_cols:
            conn.execute("ALTER TABLE notifications_inbox ADD COLUMN user_id TEXT")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_notifications_user_id ON notifications_inbox(user_id)"
        )

        conn.execute("UPDATE reminders SET vehicle_type = '4W' WHERE vehicle_type != '2W'")
        conn.commit()


def get_user_alerts_enabled(user_id: str) -> bool:
    init_db()
    with _get_conn() as conn:
        row = conn.execute("SELECT alerts_enabled FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        return False
    return bool(row["alerts_enabled"])


def set_user_alerts_enabled(user_id: str, enabled: bool) -> bool:
    init_db()
    with _get_conn() as conn:
        conn.execute(
            "UPDATE users SET alerts_enabled = ? WHERE id = ?",
            (1 if enabled else 0, user_id),
        )
        conn.commit()
    return bool(enabled)


def compute_trigger_time(departure_hhmm: str, before_mins: int) -> str:
    try:
        hh_s, mm_s = departure_hhmm.strip().split(":")
        total = int(hh_s) * 60 + int(mm_s) - int(before_mins)
    except Exception:
        total = 8 * 60 - int(before_mins)
    wrapped = total % (24 * 60)
    return f"{wrapped // 60:02d}:{wrapped % 60:02d}"


def _row_to_item(row: sqlite3.Row) -> ReminderItem:
    last_briefing = None
    if row["last_briefing_json"]:
        try:
            last_briefing = BriefingResponse.model_validate_json(row["last_briefing_json"])
        except Exception:
            last_briefing = None

    vtype = "2W" if str(row["vehicle_type"]).upper() == "2W" else "4W"
    return ReminderItem(
        id=row["id"],
        origin=row["origin"],
        destination=row["destination"],
        origin_address=row["origin_address"],
        origin_lat=row["origin_lat"],
        origin_lng=row["origin_lng"],
        dest_address=row["dest_address"],
        dest_lat=row["dest_lat"],
        dest_lng=row["dest_lng"],
        departure_time=row["departure_time"],
        time_window_minutes=int(row["time_window_minutes"] or 30),
        trigger_time=row["trigger_time"],
        remind_before_minutes=int(row["remind_before_minutes"]),
        vehicle_type=vtype,
        weekly_off=json.loads(row["weekly_off_json"] or "[]"),
        ntfy_topic=row["ntfy_topic"],
        ntfy_url=row["ntfy_url"],
        enabled=bool(row["enabled"]),
        last_triggered_at=row["last_triggered_at"],
        last_briefing=last_briefing,
    )


def list_reminders(user_id: str) -> list[ReminderItem]:
    init_db()
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM reminders WHERE user_id = ? ORDER BY trigger_time ASC",
            (user_id,),
        ).fetchall()
    return [_row_to_item(r) for r in rows]


def create_reminder(user_id: str, req: ReminderCreateRequest) -> ReminderItem:
    init_db()
    topic = (req.ntfy_topic or "").strip()
    if not topic:
        topic = f"travelbuddy-pune-{random.randint(1000, 9999)}"
    ntfy_url = f"https://ntfy.sh/{topic}"
    trigger_time = compute_trigger_time(req.departure_time, req.remind_before_minutes)
    rid = uuid.uuid4().hex[:12]
    vtype = "2W" if req.vehicle_type.strip().upper() == "2W" else "4W"
    tw = req.time_window_minutes if req.time_window_minutes in {15, 30, 45, 60} else 30

    with _get_conn() as conn:
        conn.execute(
            """
            INSERT INTO reminders (
                id, user_id, origin, destination, origin_address, origin_lat, origin_lng,
                dest_address, dest_lat, dest_lng, departure_time, time_window_minutes,
                trigger_time, remind_before_minutes, vehicle_type, weekly_off_json,
                ntfy_topic, ntfy_url, enabled
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
            """,
            (
                rid,
                user_id,
                req.origin.strip(),
                req.destination.strip(),
                req.origin_address,
                req.origin_lat,
                req.origin_lng,
                req.dest_address,
                req.dest_lat,
                req.dest_lng,
                req.departure_time.strip(),
                tw,
                trigger_time,
                int(req.remind_before_minutes),
                vtype,
                json.dumps(req.weekly_off),
                topic,
                ntfy_url,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM reminders WHERE id = ?", (rid,)).fetchone()
    return _row_to_item(row)


def get_reminder_for_user(reminder_id: str, user_id: str) -> sqlite3.Row:
    init_db()
    with _get_conn() as conn:
        row = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Reminder not found.",
        )
    if row["user_id"] != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to access this reminder.",
        )
    return row


def set_reminder_enabled(reminder_id: str, user_id: str, enabled: bool) -> ReminderItem:
    get_reminder_for_user(reminder_id, user_id)
    with _get_conn() as conn:
        conn.execute(
            "UPDATE reminders SET enabled = ? WHERE id = ? AND user_id = ?",
            (1 if enabled else 0, reminder_id, user_id),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
    return _row_to_item(row)


def delete_reminder(reminder_id: str, user_id: str) -> bool:
    get_reminder_for_user(reminder_id, user_id)
    with _get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM reminders WHERE id = ? AND user_id = ?",
            (reminder_id, user_id),
        )
        conn.commit()
        return cur.rowcount > 0


async def generate_full_briefing(
    origin: str,
    destination: str,
    departure_time: str,
    vehicle_type: str,
    time_window_minutes: int = 30,
    origin_address: str | None = None,
    origin_lat: float | None = None,
    origin_lng: float | None = None,
    dest_address: str | None = None,
    dest_lat: float | None = None,
    dest_lng: float | None = None,
) -> BriefingResponse:
    """Run corridor mapping, automated dual-stream discovery, and silent 2W/4W rules."""
    corridor = await map_corridor(
        origin,
        destination,
        origin_context=origin_address,
        dest_context=dest_address,
    )
    combined_intel, verified_sources = await auto_discover_traffic_and_notices(
        corridor,
        origin_context=origin_address,
        dest_context=dest_address,
    )
    candidate_alerts = await extract_structured_alerts(corridor, combined_intel)
    return evaluate_commute_rules(
        corridor=corridor,
        alerts=candidate_alerts,
        departure_time=departure_time,
        time_window_minutes=time_window_minutes,
        vehicle_type=vehicle_type,
        verified_sources=verified_sources,
        origin_address=origin_address,
        origin_lat=origin_lat,
        origin_lng=origin_lng,
        dest_address=dest_address,
        dest_lat=dest_lat,
        dest_lng=dest_lng,
    )


def _send_ntfy_push(
    ntfy_topic: str,
    title: str,
    body: str,
    priority: str,
    click_url: str,
) -> bool:
    try:
        ascii_title = title.encode("ascii", "ignore").decode("ascii").strip() or "TravelBuddy Commute Alert"
        req = urllib.request.Request(
            f"https://ntfy.sh/{ntfy_topic}",
            data=body.encode("utf-8"),
            method="POST",
            headers={
                "Title": ascii_title,
                "Priority": priority,
                "Click": click_url,
            },
        )
        with urllib.request.urlopen(req, timeout=6) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


async def execute_and_deliver_reminder(
    reminder_id: str,
    user_id: str | None = None,
    force_test: bool = False,
) -> dict[str, Any]:
    """Generate live briefing for a reminder, save to user inbox, and push via ntfy.sh."""
    init_db()
    if user_id is not None:
        row = get_reminder_for_user(reminder_id, user_id)
    else:
        with _get_conn() as conn:
            row = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
        if row is None:
            raise KeyError(f"Reminder '{reminder_id}' not found")

    owner_user_id = row["user_id"]
    item = _row_to_item(row)
    briefing = await generate_full_briefing(
        origin=item.origin,
        destination=item.destination,
        departure_time=item.departure_time,
        vehicle_type=item.vehicle_type,
        time_window_minutes=item.time_window_minutes,
        origin_address=item.origin_address,
        origin_lat=item.origin_lat,
        origin_lng=item.origin_lng,
        dest_address=item.dest_address,
        dest_lat=item.dest_lat,
        dest_lng=item.dest_lng,
    )

    title = f"TravelBuddy: {briefing.verdict_title}"
    body = (
        f"{item.origin} → {item.destination} ({briefing.departure_display}): "
        f"{briefing.arrival_sentence}. {briefing.alternate_suggestion}. {briefing.plain_reason}"
    )

    now_ist = datetime.now(IST_TZ)
    created_at = now_ist.isoformat(timespec="seconds")
    today_ymd = now_ist.strftime("%Y-%m-%d")
    briefing_json = briefing.model_dump_json()

    with _get_conn() as conn:
        conn.execute(
            """
            INSERT INTO notifications_inbox (
                user_id, reminder_id, created_at, title, body, verdict_code, maps_url, briefing_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                owner_user_id,
                item.id,
                created_at,
                title,
                body,
                briefing.verdict_code,
                briefing.google_maps_route_url,
                briefing_json,
            ),
        )
        conn.execute(
            """
            UPDATE reminders
            SET last_triggered_at = ?, last_triggered_date = ?, last_briefing_json = ?
            WHERE id = ?
            """,
            (created_at, today_ymd, briefing_json, item.id),
        )
        conn.commit()
        updated_row = conn.execute("SELECT * FROM reminders WHERE id = ?", (item.id,)).fetchone()

    priority = "high" if briefing.verdict_color in {"amber", "red"} else "default"
    push_sent = await asyncio.to_thread(
        _send_ntfy_push,
        item.ntfy_topic,
        title,
        body,
        priority,
        briefing.google_maps_route_url,
    )

    updated_item = _row_to_item(updated_row)
    return {
        "reminder": updated_item.model_dump(),
        "push_sent": push_sent,
        "force_test": force_test,
        "notification": {
            "reminder_id": item.id,
            "created_at": created_at,
            "title": title,
            "body": body,
            "verdict_code": briefing.verdict_code,
            "maps_url": briefing.google_maps_route_url,
        },
    }


def get_latest_notifications(user_id: str, since_id: int = 0) -> dict[str, Any]:
    init_db()
    with _get_conn() as conn:
        max_row = conn.execute(
            "SELECT COALESCE(MAX(id), 0) AS max_id FROM notifications_inbox WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        latest_id = int(max_row["max_id"]) if max_row else since_id

        if not get_user_alerts_enabled(user_id):
            return {"notifications": [], "latest_id": latest_id}

        rows = conn.execute(
            """
            SELECT id, reminder_id, created_at, title, body, verdict_code, maps_url
            FROM notifications_inbox
            WHERE user_id = ? AND id > ?
            ORDER BY id ASC
            LIMIT 20
            """,
            (user_id, since_id),
        ).fetchall()

    notifications = [
        {
            "id": r["id"],
            "reminder_id": r["reminder_id"],
            "created_at": r["created_at"],
            "title": r["title"],
            "body": r["body"],
            "verdict_code": r["verdict_code"],
            "maps_url": r["maps_url"],
        }
        for r in rows
    ]
    return {
        "notifications": notifications,
        "latest_id": latest_id,
    }


async def scheduler_loop() -> None:
    """Background loop checking per-user alerts toggle, IST minute, and weekly-off every 20s."""
    init_db()
    while True:
        try:
            now_ist = datetime.now(IST_TZ)
            weekday_short = WEEKDAY_NAMES[now_ist.weekday()]
            current_hhmm = now_ist.strftime("%H:%M")
            today_ymd = now_ist.strftime("%Y-%m-%d")

            with _get_conn() as conn:
                due_rows = conn.execute(
                    """
                    SELECT reminders.id, reminders.weekly_off_json, reminders.last_triggered_date
                    FROM reminders
                    JOIN users ON reminders.user_id = users.id
                    WHERE users.alerts_enabled = 1
                      AND reminders.enabled = 1
                      AND reminders.trigger_time = ?
                    """,
                    (current_hhmm,),
                ).fetchall()

            for row in due_rows:
                weekly_off = json.loads(row["weekly_off_json"] or "[]")
                if weekday_short in weekly_off:
                    continue
                if row["last_triggered_date"] == today_ymd:
                    continue
                try:
                    await execute_and_deliver_reminder(row["id"], user_id=None, force_test=False)
                except Exception:
                    pass
        except asyncio.CancelledError:
            raise
        except Exception:
            pass

        await asyncio.sleep(20)
