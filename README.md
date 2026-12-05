# TravelBuddy — Pune Daily Commute Assistant

**Live Public App (Google Cloud Run — `asia-south1`):** https://travelbuddy-332305104725.asia-south1.run.app

**TravelBuddy** is a Pune-focused commute briefing and daily alert web application built with **FastAPI**, **Google Gemini (`google-genai`)**, **SQLite**, and a lightweight **HTML/Tailwind/Vanilla JS** frontend.

Given an origin, destination, departure time, flexibility window, and vehicle mode (`2W` Two-Wheeler or `4W` Four-Wheeler), TravelBuddy maps the commute corridor, scans live English traffic reports and Marathi/English Pune City Traffic Police circulars, applies deterministic vehicle- and time-specific filtering, and returns an actionable verdict (**Depart at Usual Time**, **Depart 15–20 Mins Early**, or **Take an Alternate Route**) with Google Maps navigation links and optional daily push reminders via [ntfy.sh](https://ntfy.sh).

> **See it in action:** [End-to-End Walkthrough, Demo Video, GIF & Snapshots](docs/SHOWCASE.md)

---

## Table of Contents

- [Features](#features)
- [Architecture & How It Works](#architecture--how-it-works)
- [Project Structure](#project-structure)
- [Configuration & Environment Variables](#configuration--environment-variables)
- [Running Locally](#running-locally)
- [API Reference](#api-reference)
- [Deploying to Different Environments](#deploying-to-different-environments)
  - [1. Docker (Local or Any Container Host)](#1-docker-local-or-any-container-host)
  - [2. Google Cloud Run](#2-google-cloud-run)
  - [3. Render / Railway / Fly.io (Container PaaS)](#3-render--railway--flyio-container-paas)
  - [4. Linux VPS / VM (systemd + Nginx)](#4-linux-vps--vm-systemd--nginx)
- [Operational Notes & Caveats](#operational-notes--caveats)

---

## Features

- **Pune & PCMC Live Autocomplete + GPS Reverse Geocoding**
  - Combines Google Places API v1 (optional, with automatic 5-minute circuit-breaker fallback), OpenStreetMap **Photon**, OpenStreetMap **Nominatim**, and a built-in Pune/PCMC prefix index.
  - Supports browser geolocation (`Use current location`), recent search history (`localStorage`), and quick origin/destination swapping.
- **Automated Dual-Stream Traffic & Circular Discovery (Gemini)**
  - **Corridor Mapping:** Uses Gemini with Google Maps Grounding (anchored to Pune `18.5204, 73.8567`) and structured JSON fallback to identify `4–6` key chowks/junctions and `1–2` alternate bypasses/bridges.
  - **Stream 1 (Corridor Traffic):** Scans live Pune road disruptions (closures, diversions, rallies, breakdowns, accidents, waterlogging, slowdowns) via Gemini Google Search Grounding, with automatic fallback to live Google News India RSS feeds.
  - **Stream 2 (Pune Traffic Police & Marathi Circulars):** Searches official Pune City Traffic Police advisories and Marathi circulars (`पुणे वाहतूक पोलीस`, `वाहतुकीत बदल`) via Search Grounding and Marathi/English Google News RSS, translating them into English with exact junction names, active hours, and `2W`/`4W` restrictions.
  - **Automatic Model Failover:** Queries `client.models.list()` and automatically fails over across prioritized Gemini models (`gemini-4-hydrogen`, `gemini-3.5-flash-lite`, `gemini-3.6-flash`, `gemini-3.8-flash`, `gemini-3.1-flash-lite`, `gemini-2.5-flash`) on `429`, `404`, or `5xx` errors.
- **Deterministic `2W` vs `4W` Rules & ETA Engine**
  - Filters out stale incidents (`> 6` hours old for transient incidents), non-overlapping active hours, off-corridor notices, and alerts that don't apply to the selected vehicle (`2W` vs `4W`).
  - Estimates travel duration from coordinates (Haversine distance × `1.38` road factor) using IST peak/shoulder/off-peak speed profiles (`22/27/31 km/h` for `2W`, `17/24/28 km/h` for `4W`) plus active incident delays.
  - Evaluates `departure_time ± time_window_minutes` (`15`, `30`, `45`, or `60` mins) to recommend a better departure slot or an alternate route waypoint in Google Maps (`travelmode=two-wheeler` or `driving`).
- **Scheduled Daily IST Reminders & Push Alerts**
  - SQLite-backed daily reminder scheduler running in `Asia/Kolkata` (IST) every 20 seconds.
  - Supports per-reminder `weekly_off` days (e.g., `Sat`, `Sun`), global master alerts toggle, per-reminder pause/resume, manual `"Test Alert Now"` triggers, mobile/desktop push via `ntfy.sh`, and live in-app toast + browser Notification popups.

---

## Architecture & How It Works

```text
Browser UI (app/static/index.html + app/static/app.js)
   │
   ├── GET  /api/places/autocomplete ──▶ places_service.py (Google Places v1 -> OSM Photon -> Prefix Index -> Nominatim)
   ├── GET  /api/places/reverse      ──▶ places_service.py (OSM Photon -> Nominatim -> Coordinate fallback)
   ├── POST /api/briefing            ──▶ reminder_scheduler.generate_full_briefing()
   │                                       ├── 1. map_corridor()                     [Gemini Maps Grounding / JSON Bridge]
   │                                       ├── 2. auto_discover_traffic_and_notices() [Concurrent Search Grounding / News RSS]
   │                                       ├── 3. extract_structured_alerts()        [Structured CandidateAlert JSON]
   │                                       └── 4. evaluate_commute_rules()           [Silent 2W/4W filter + ETA + Verdict]
   │
   └── Reminders & Alerts API        ──▶ reminder_scheduler.py (SQLite + Background asyncio loop every 20s)
                                           ├── Delivers to notifications_inbox (polled every 8s by UI)
                                           └── Pushes to https://ntfy.sh/<topic>
```

---

## Project Structure

```text
TravelBuddy/
├── .gitignore                        # Ignores .env*, venvs, __pycache__, *.db
├── README.md                         # Project documentation
├── docs/
│   ├── SHOWCASE.md                   # End-to-end user walkthrough with GIF & snapshots
│   └── assets/                       # Lightweight demo GIF and UI screenshots
└── app/
    ├── Dockerfile                    # Python 3.11-slim container running Uvicorn on $PORT (default 8080)
    ├── requirements.txt              # Python dependencies
    ├── backend/
    │   ├── __init__.py
    │   ├── main.py                   # FastAPI app, lifespan scheduler startup, static mount & API routes
    │   ├── schemas.py                # Pydantic v2 request/response and LLM extraction schemas
    │   ├── gemini_pipeline.py        # Gemini client, model failover, Maps/Search grounding, RSS & alert extraction
    │   ├── places_service.py         # Multi-source Pune autocomplete, reverse geocoding & coordinate ETA math
    │   ├── pune_hubs.py              # Canonical Pune coordinates, presets & baseline hub estimator
    │   ├── rules_engine.py           # Deterministic 2W/4W filtering, alternate slot comparison & verdict builder
    │   └── reminder_scheduler.py     # SQLite schema/migrations, IST scheduler loop, ntfy.sh push & inbox store
    └── static/
        ├── index.html                # Single-page UI (Tailwind CSS CDN + custom styles)
        └── app.js                    # Client state, localStorage persistence, autocomplete, polling & reminders UI
```

---

## Configuration & Environment Variables

`gemini_pipeline.py` automatically searches up to 5 parent directories for `.env.local` and `.env` (loaded via `python-dotenv` with `override=False`), so you can place your `.env` file in either `TravelBuddy/.env` or `TravelBuddy/app/.env`.

| Variable | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `GEMINI_API_KEY` | **Yes** | `""` | Google Gemini API key used by `google-genai`. Also attempted for Google Places API v1 autocomplete (gracefully skipped if Places API is not enabled on the key). |
| `GEMINI_MODEL_FAST` | No | Auto-selected | Preferred Gemini model name (e.g., `gemini-3.5-flash-lite`). Checked against `client.models.list()` before falling back to `MODEL_PRIORITY`. |
| `REMINDERS_DB_PATH` | No | `/tmp/travelbuddy_reminders.db` | Path to the SQLite database storing `reminders`, `notifications_inbox`, and `app_settings`. **Set this to a persistent path in production** (unless the grandparent directory is named `travelbuddy_local`, in which case it defaults to `reminders.db` there). |
| `PORT` | No | `8080` | HTTP port used by `app/Dockerfile` (`uvicorn ... --port ${PORT:-8080}`). |

Example `.env` file:

```env
GEMINI_API_KEY=your_gemini_api_key_here
# Optional: override preferred model
# GEMINI_MODEL_FAST=gemini-3.5-flash-lite
# Optional: persist reminders locally instead of /tmp
REMINDERS_DB_PATH=./reminders.db
```

---

## Running Locally

### Prerequisites

- **Python 3.11+** (tested with `python:3.11-slim` in `app/Dockerfile`)
- A **Google Gemini API key** (`GEMINI_API_KEY`)
- Outbound internet access (for Gemini API, Google News RSS, OpenStreetMap Photon/Nominatim, Tailwind CDN, and `ntfy.sh` push alerts)

### Step-by-Step Setup

1. **Clone the repository and enter the project directory:**
   ```bash
   git clone <your-repo-url>
   cd TravelBuddy
   ```

2. **Create and activate a virtual environment:**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate   # On Windows: .venv\Scripts\activate
   ```

3. **Install dependencies:**
   ```bash
   pip install -r app/requirements.txt
   ```

4. **Configure environment variables:**
   Create a `.env` file in the repository root (`TravelBuddy/.env`) or inside `app/.env`:
   ```bash
   cat <<'EOF' > .env
   GEMINI_API_KEY=your_gemini_api_key_here
   REMINDERS_DB_PATH=./reminders.db
   EOF
   ```

5. **Start the FastAPI server (from inside `app/`):**
   ```bash
   cd app
   uvicorn backend.main:app --host 127.0.0.1 --port 8080 --reload
   ```
   > Running from `app/` with `backend.main:app` matches `app/Dockerfile` and ensures `app/backend` relative imports and `app/static` file paths resolve cleanly.

6. **Open the application:**
   - Web UI: [http://127.0.0.1:8080](http://127.0.0.1:8080)
   - Health check: [http://127.0.0.1:8080/health](http://127.0.0.1:8080/health)
   - Interactive API docs (Swagger): [http://127.0.0.1:8080/docs](http://127.0.0.1:8080/docs)

---

## API Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Serves the single-page frontend (`app/static/index.html`). |
| `GET` | `/health` | Health check returning `{"status": "ok"}`. |
| `GET` | `/api/places/autocomplete?q=<query>` | Multi-source Pune/PCMC autocomplete (min 2 chars, cached 600s). |
| `GET` | `/api/places/reverse?lat=<lat>&lng=<lng>` | Reverse-geocodes GPS coordinates to a Pune place suggestion. |
| `POST` | `/api/briefing` | Runs corridor mapping, dual-stream live discovery, alert extraction, and `2W`/`4W` rules. |
| `GET` | `/api/alerts/settings` | Returns global alerts toggle state (`{"alerts_enabled": bool}`). |
| `PATCH` | `/api/alerts/settings` | Enables or disables all scheduled alerts globally (`{"alerts_enabled": bool}`). |
| `GET` | `/api/reminders` | Lists all scheduled reminders ordered by `trigger_time`. |
| `POST` | `/api/reminders` | Creates a new daily commute reminder (auto-generates `ntfy_topic` if omitted). |
| `PATCH` | `/api/reminders/{reminder_id}` | Toggles a single reminder (`{"enabled": bool}`). |
| `POST` | `/api/reminders/{reminder_id}/trigger-now` | Immediately runs a live briefing for the reminder, stores an inbox alert, and sends an `ntfy.sh` push. |
| `DELETE` | `/api/reminders/{reminder_id}` | Deletes a reminder by ID. |
| `GET` | `/api/notifications/latest?since_id=<id>` | Polls new in-app notifications (returns empty list when global alerts are disabled). |

---

## Deploying to Different Environments

> **Important before deploying:** Because the IST reminder scheduler runs inside the FastAPI `lifespan` background loop and SQLite is used for storage, always run **1 container instance / 1 Uvicorn worker** (`--workers 1`, which is the default in `app/Dockerfile`) to prevent duplicate `ntfy.sh` notifications and SQLite lock contention.

### 1. Docker (Local or Any Container Host)

Build the image using `app/` as the Docker build context:

```bash
docker build -t travelbuddy-pune ./app
```

Run the container with a mounted volume for SQLite persistence:

```bash
docker run -d \
  --name travelbuddy \
  -p 8080:8080 \
  -e GEMINI_API_KEY="your_gemini_api_key_here" \
  -e REMINDERS_DB_PATH="/data/reminders.db" \
  -v travelbuddy_data:/data \
  --restart unless-stopped \
  travelbuddy-pune
```

Verify the container is healthy:

```bash
curl http://localhost:8080/health
```

---

### 2. Google Cloud Run

`app/Dockerfile` already binds to `0.0.0.0:${PORT:-8080}`, making it ready for Cloud Run.

1. **Authenticate and configure your GCP project:**
   ```bash
   gcloud auth login
   gcloud config set project YOUR_GCP_PROJECT_ID
   ```

2. **Deploy directly from `./app`:**
   ```bash
   gcloud run deploy travelbuddy-pune \
     --source ./app \
     --region asia-south1 \
     --allow-unauthenticated \
     --max-instances 1 \
     --set-env-vars "GEMINI_API_KEY=your_gemini_api_key_here"
   ```
   *(Replace `GEMINI_API_KEY` inline env var with Cloud Secret Manager `--set-secrets` in production.)*

3. **Cloud Run Considerations for Scheduled Reminders:**
   - **Always-on scheduler:** Cloud Run scales to zero by default, which pauses the in-process `scheduler_loop()`. If you rely on automatic daily IST push reminders, set `--min-instances 1` and `--no-cpu-throttling` (or trigger reminders externally via Cloud Scheduler calling `POST /api/reminders/{id}/trigger-now`).
   - **Persistence:** Cloud Run's `/tmp` is ephemeral across container restarts. For durable reminders across deployments, mount a Cloud Storage bucket volume (via Cloud Run volume mounts) and point `REMINDERS_DB_PATH` to that mount path, or replace the SQLite layer with a managed database.

---

### 3. Render / Railway / Fly.io (Container PaaS)

Because the Dockerfile and `requirements.txt` live inside `app/`, configure the build context/root directory to `app`:

- **Render (Web Service — Docker):**
  - **Root Directory:** `app`
  - **Dockerfile Path:** `Dockerfile` (resolved inside `app/`)
  - **Health Check Path:** `/health`
  - **Environment Variables:**
    - `GEMINI_API_KEY`: `<your-key>`
    - `REMINDERS_DB_PATH`: `/var/data/reminders.db`
  - **Persistent Disk:** Attach a small disk (e.g., 1 GB) mounted at `/var/data` so reminders survive redeploys. Set instance count to `1`.

- **Railway:**
  - Set **Root Directory** to `app` (Railway automatically detects `app/Dockerfile` and injects `PORT`).
  - Add a **Volume** mounted at `/data`.
  - Set `GEMINI_API_KEY` and `REMINDERS_DB_PATH=/data/reminders.db`.

- **Fly.io:**
  - From `app/`, run `fly launch --no-deploy` (uses `app/Dockerfile`, internal port `8080`).
  - Create a persistent volume (`fly volumes create tb_data --region bom --size 1`) and mount it at `/data` in `fly.toml`:
    ```toml
    [env]
      REMINDERS_DB_PATH = "/data/reminders.db"

    [[mounts]]
      source = "tb_data"
      destination = "/data"
    ```
  - Set the secret and deploy:
    ```bash
    fly secrets set GEMINI_API_KEY="your_gemini_api_key_here"
    fly deploy
    ```

---

### 4. Linux VPS / VM (systemd + Nginx)

For an Ubuntu/Debian VM (e.g., EC2, DigitalOcean Droplet, GCE):

1. **Install Python 3.11+, git, and Nginx, then clone into `/opt/travelbuddy`:**
   ```bash
   sudo apt-get update && sudo apt-get install -y python3 python3-venv python3-pip nginx git
   sudo git clone <your-repo-url> /opt/travelbuddy
   cd /opt/travelbuddy
   python3 -m venv .venv
   .venv/bin/pip install -r app/requirements.txt
   ```

2. **Create `/opt/travelbuddy/.env`:**
   ```env
   GEMINI_API_KEY=your_gemini_api_key_here
   REMINDERS_DB_PATH=/opt/travelbuddy/data/reminders.db
   ```
   ```bash
   sudo mkdir -p /opt/travelbuddy/data
   ```

3. **Create a `systemd` unit (`/etc/systemd/system/travelbuddy.service`):**
   ```ini
   [Unit]
   Description=TravelBuddy Pune FastAPI Service
   After=network.target

   [Service]
   User=www-data
   Group=www-data
   WorkingDirectory=/opt/travelbuddy/app
   EnvironmentFile=/opt/travelbuddy/.env
   ExecStart=/opt/travelbuddy/.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8080 --workers 1
   Restart=always
   RestartSec=5

   [Install]
   WantedBy=multi-user.target
   ```
   Enable and start the service:
   ```bash
   sudo chown -R www-data:www-data /opt/travelbuddy/data
   sudo systemctl daemon-reload
   sudo systemctl enable --now travelbuddy
   ```

4. **Configure Nginx reverse proxy (`/etc/nginx/sites-available/travelbuddy`):**
   ```nginx
   server {
       listen 80;
       server_name your-domain.com;

       location / {
           proxy_pass http://127.0.0.1:8080;
           proxy_set_header Host $host;
           proxy_set_header X-Real-IP $remote_addr;
           proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
           proxy_set_header X-Forwarded-Proto $scheme;
       }
   }
   ```
   Enable the site and add HTTPS via Certbot (`sudo certbot --nginx -d your-domain.com`), which is also required by browsers for **Geolocation (`navigator.geolocation`)** and **Web Notifications** on non-localhost domains.

---

## Operational Notes & Caveats

- **HTTPS for Geolocation & Browser Notifications:** Modern browsers restrict `navigator.geolocation` and the `Notification` API to `localhost` / `127.0.0.1` or `HTTPS` origins. Always terminate TLS (HTTPS) in non-local deployments.
- **Timezone:** All scheduled reminders and `notifications_inbox` timestamps run explicitly in `Asia/Kolkata` (`IST`), regardless of the host server's system timezone.
- **Google Maps & Search Grounding Availability:** If your `GEMINI_API_KEY` tier/project does not permit Google Maps Grounding or Google Search Grounding tools, `gemini_pipeline.py` automatically falls back to structured Gemini geo-mapping and live Google News RSS feeds.
- **Google Places API v1:** `places_service.py` checks `GEMINI_API_KEY` against `places.googleapis.com/v1`. If the key returns `400`/`401`/`403`/`404` (e.g., Places API is not enabled in that Google Cloud project), it skips Google Places for 5 minutes and relies on OpenStreetMap Photon, Nominatim, and the built-in Pune prefix index.
- **OpenStreetMap Rate Limits:** Photon and Nominatim requests use a custom `User-Agent: TravelBuddyPune/2.0` header and an in-memory 600-second autocomplete cache (`_CACHE`) to minimize external calls.