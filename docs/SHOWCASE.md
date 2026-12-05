# TravelBuddy — End-to-End Walkthrough & Showcase

See how **TravelBuddy** helps Pune commuters decide **when to leave**, **which route to take**, and **how to stay ahead of traffic disruptions** — all from a lightweight single-page web app.

> **Live Demo Reference:** Captured from [travelbuddy-332305104725.asia-south1.run.app](https://travelbuddy-332305104725.asia-south1.run.app/)

---

## End-to-End Annotated Demo Video (`1.44 MB`, 1280×800 MP4)

Watch the full interactive walkthrough with step-by-step instruction callout boxes, cursor click highlights, and live bottom narration:

- **[Download / Watch Full HD Demo Video (`travelbuddy-demo.mp4` — 1.44 MB)](assets/travelbuddy-demo.mp4)**

<video src="assets/travelbuddy-demo.mp4" controls width="100%"></video>

---

## Quick Preview (Animated GIF)

![TravelBuddy End-to-End Demo](assets/travelbuddy-demo.gif)

---

## Step-by-Step User Scenarios

### 1. Live Pune & PCMC Place Search (plus GPS & Recents)
Start typing any Pune neighborhood, IT park, chowk, or transit hub (minimum 2 characters) to get live categorized suggestions (`Area`, `Office`, `Transit`, `Mall`, `Society`, `College`, `Landmark`). Focusing an empty field also exposes **Use current location (GPS)** and your **Recent Searches**, and the `⇄` button swaps Source and Destination in one click.

![Live Pune Autocomplete](assets/01-autocomplete.png)

---

### 2. Configure Departure Time, Flexibility Window, Vehicle & Weekly Off
Set your planned **Departure Time**, **Time Window** (`15`, `30`, `45`, or `60` mins), **Vehicle Mode** (`Two-Wheeler` or `Four-Wheeler`), and **Weekly Off** days (`Sat`/`Sun` or any custom schedule) so daily reminders automatically pause on off-days. Settings persist in browser `localStorage` across visits.

![Commute Setup](assets/02-commute-setup.png)

---

### 3. Live Dual-Stream Briefing & Verified Sources (`Four-Wheeler`)
Clicking **Check** maps your Pune corridor chowks, scans live English traffic updates alongside Marathi/English Pune City Traffic Police circulars, applies deterministic `4W` filtering, and renders:
- A color-coded verdict banner (**Green:** `Depart at Usual Time`, **Amber:** `Depart 15–20 Mins Early`, **Red:** `Take an Alternate Route`)
- Estimated arrival time and trip duration (`8:30 AM → 9:20 AM (50m)`)
- Best alternate departure slot within your flexibility window (or an alternate bypass/bridge when a closure/diversion is active)
- A one-tap **Open in Google Maps** button (`travelmode=driving`) and collapsible **Sources** links

![Live 4W Briefing with Verified Sources](assets/03-live-briefing-4w.png)

---

### 4. Vehicle-Aware Routing & ETA (`Two-Wheeler` vs `Four-Wheeler`)
Switching to **Two-Wheeler (`2W`)** recalculates travel time using Pune `2W` speed profiles (`8:30 AM → 9:10 AM (40m)` vs `50m` for `4W`), ignores `4W`-only traffic restrictions where two-wheelers are exempt, and switches the Google Maps link to `travelmode=two-wheeler`.

![Two-Wheeler Mode Comparison](assets/04-two-wheeler-mode.png)

---

### 5. Save Daily IST Reminders (`ntfy.sh` Push)
Pick how early you want to be alerted (`15` mins to `2 hours` before departure), optionally enter a custom **Phone Push Topic** (or let TravelBuddy auto-generate one), and click **Save Daily Reminder**. Each reminder shows its computed IST trigger time (`Alert 8:00 AM`), a per-reminder pause/resume switch, and its [ntfy.sh](https://ntfy.sh) push channel link.

![Scheduled Daily Reminders](assets/05-scheduled-reminders.png)

---

### 6. Instant Test Alerts & Live In-App / Browser Notifications
Click **Test Alert Now** (or wait for the scheduled IST trigger) to run a fresh briefing in the background, push an alert to your `ntfy.sh` mobile/desktop channel, and display a live in-app notification toast (plus native browser Notification popup when enabled) with a direct **Open route in Google Maps** link. You can also pause all alerts globally at any time using the **Alerts Enabled** master switch in the header.

![Live Notification Toast](assets/06-live-alert-toast.png)
