(() => {
  const PROFILE_KEY_PREFIX = "tb_consumer_profile_v3_";
  const SINCE_ID_KEY_PREFIX = "tb_notif_since_id_v1_";

  const el = {
    authView: document.getElementById("authView"),
    appView: document.getElementById("appView"),
    authTabs: document.getElementById("authTabs"),
    loginTabBtn: document.getElementById("loginTabBtn"),
    registerTabBtn: document.getElementById("registerTabBtn"),
    authForm: document.getElementById("authForm"),
    authEmail: document.getElementById("authEmail"),
    authPassword: document.getElementById("authPassword"),
    confirmPasswordWrap: document.getElementById("confirmPasswordWrap"),
    authConfirmPassword: document.getElementById("authConfirmPassword"),
    authError: document.getElementById("authError"),
    authSubmitBtn: document.getElementById("authSubmitBtn"),
    userEmailLabel: document.getElementById("userEmailLabel"),
    logoutBtn: document.getElementById("logoutBtn"),
    masterAlertsToggle: document.getElementById("masterAlertsToggle"),
    alertsStatusBadge: document.getElementById("alertsStatusBadge"),
    originInput: document.getElementById("originInput"),
    originClearBtn: document.getElementById("originClearBtn"),
    originSubtitle: document.getElementById("originSubtitle"),
    originDropdown: document.getElementById("originDropdown"),
    destInput: document.getElementById("destInput"),
    destClearBtn: document.getElementById("destClearBtn"),
    destSubtitle: document.getElementById("destSubtitle"),
    destDropdown: document.getElementById("destDropdown"),
    swapBtn: document.getElementById("swapBtn"),
    departureTime: document.getElementById("departureTime"),
    timeWindowSelect: document.getElementById("timeWindowSelect"),
    vehiclePills: document.getElementById("vehiclePills"),
    weeklyOffPills: document.getElementById("weeklyOffPills"),
    checkCommuteBtn: document.getElementById("checkCommuteBtn"),
    errorBanner: document.getElementById("errorBanner"),
    errorText: document.getElementById("errorText"),
    retryBtn: document.getElementById("retryBtn"),
    verdictCard: document.getElementById("verdictCard"),
    verdictBanner: document.getElementById("verdictBanner"),
    verdictTitle: document.getElementById("verdictTitle"),
    timePill: document.getElementById("timePill"),
    arrivalSentence: document.getElementById("arrivalSentence"),
    alternateSuggestion: document.getElementById("alternateSuggestion"),
    plainReason: document.getElementById("plainReason"),
    mapsRouteLink: document.getElementById("mapsRouteLink"),
    sourcesDetails: document.getElementById("sourcesDetails"),
    sourcesList: document.getElementById("sourcesList"),
    remindBeforeSelect: document.getElementById("remindBeforeSelect"),
    ntfyTopicInput: document.getElementById("ntfyTopicInput"),
    saveReminderBtn: document.getElementById("saveReminderBtn"),
    remindersList: document.getElementById("remindersList"),
    liveToast: document.getElementById("liveToast"),
    toastTitle: document.getElementById("toastTitle"),
    toastBody: document.getElementById("toastBody"),
    toastMaps: document.getElementById("toastMaps"),
    toastCloseBtn: document.getElementById("toastCloseBtn"),
  };

  function defaultState() {
    return {
      origin: {
        main_text: "Hinjewadi Phase 1",
        secondary_text: "Rajiv Gandhi Infotech Park, Pune 411057",
        full_address: "Hinjewadi Phase 1, Rajiv Gandhi Infotech Park, Pune 411057",
        lat: 18.5913,
        lng: 73.7389,
      },
      destination: {
        main_text: "Civil Court Metro Station",
        secondary_text: "Kasba Peth Interchange, Pune Metro 411011",
        full_address: "Civil Court Metro Station, Kasba Peth Interchange, Pune Metro 411011",
        lat: 18.5262,
        lng: 73.8542,
      },
      departure_time: "07:30",
      time_window_minutes: 30,
      vehicle_type: "4W",
      weekly_off: ["Sat", "Sun"],
      alertsEnabled: true,
    };
  }

  let currentUser = null;
  let authMode = "login"; // "login" | "register"
  let pollTimer = null;
  let state = defaultState();
  let sinceId = 0;

  function recentKey() {
    return currentUser ? `travelbuddy_recent_${currentUser.email}` : "travelbuddy_recent_anon";
  }

  function profileKey() {
    return currentUser ? `${PROFILE_KEY_PREFIX}${currentUser.email}` : `${PROFILE_KEY_PREFIX}anon`;
  }

  function sinceIdKey() {
    return currentUser ? `${SINCE_ID_KEY_PREFIX}${currentUser.email}` : `${SINCE_ID_KEY_PREFIX}anon`;
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function format12h(hhmm) {
    const [hhS, mmS] = (hhmm || "07:30").split(":");
    const hh = Number(hhS);
    const suffix = hh < 12 ? "AM" : "PM";
    const hh12 = hh % 12 === 0 ? 12 : hh % 12;
    return `${hh12}:${mmS} ${suffix}`;
  }

  function showAuthView(errorMessage = "") {
    currentUser = null;
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
    el.appView.classList.add("hidden");
    el.verdictCard.classList.add("hidden");
    el.errorBanner.classList.add("hidden");
    el.liveToast.classList.add("hidden");
    el.authView.classList.remove("hidden");
    if (errorMessage) {
      el.authError.textContent = errorMessage;
      el.authError.classList.remove("hidden");
    } else {
      el.authError.classList.add("hidden");
    }
  }

  async function apiFetch(url, options = {}) {
    const res = await fetch(url, {
      ...options,
      credentials: "same-origin",
    });
    if (res.status === 401) {
      showAuthView("Session expired. Please log in again.");
      throw new Error("Session expired");
    }
    return res;
  }

  function setAuthMode(mode) {
    authMode = mode;
    el.loginTabBtn.classList.toggle("active", mode === "login");
    el.registerTabBtn.classList.toggle("active", mode === "register");
    el.authError.classList.add("hidden");
    if (mode === "register") {
      el.confirmPasswordWrap.classList.remove("hidden");
      el.authConfirmPassword.required = true;
      el.authPassword.autocomplete = "new-password";
      el.authSubmitBtn.textContent = "Create Account";
    } else {
      el.confirmPasswordWrap.classList.add("hidden");
      el.authConfirmPassword.required = false;
      el.authConfirmPassword.value = "";
      el.authPassword.autocomplete = "current-password";
      el.authSubmitBtn.textContent = "Log In";
    }
  }

  function loadProfile() {
    state = defaultState();
    sinceId = Number(localStorage.getItem(sinceIdKey()) || "0");
    try {
      const raw = localStorage.getItem(profileKey());
      if (raw) {
        const saved = JSON.parse(raw);
        if (saved.origin && saved.origin.main_text) state.origin = saved.origin;
        if (saved.destination && saved.destination.main_text) state.destination = saved.destination;
        if (saved.departure_time) state.departure_time = saved.departure_time;
        if (saved.time_window_minutes) state.time_window_minutes = Number(saved.time_window_minutes);
        if (saved.vehicle_type === "2W" || saved.vehicle_type === "4W") state.vehicle_type = saved.vehicle_type;
        if (Array.isArray(saved.weekly_off)) state.weekly_off = saved.weekly_off;
      }
    } catch (_) {}
  }

  function saveProfile() {
    try {
      localStorage.setItem(
        profileKey(),
        JSON.stringify({
          origin: state.origin,
          destination: state.destination,
          departure_time: state.departure_time,
          time_window_minutes: state.time_window_minutes,
          vehicle_type: state.vehicle_type,
          weekly_off: state.weekly_off,
        })
      );
    } catch (_) {}
  }

  function getRecentPlaces() {
    try {
      const raw = localStorage.getItem(recentKey());
      return raw ? JSON.parse(raw) : [];
    } catch (_) {
      return [];
    }
  }

  function pushRecentPlace(place) {
    if (!place || !place.main_text) return;
    try {
      const prev = getRecentPlaces().filter(
        (p) => p.main_text.toLowerCase() !== place.main_text.toLowerCase()
      );
      const next = [place, ...prev].slice(0, 5);
      localStorage.setItem(recentKey(), JSON.stringify(next));
    } catch (_) {}
  }

  function syncControlsFromState() {
    el.originInput.value = state.origin.main_text || "";
    el.originSubtitle.textContent = state.origin.secondary_text
      ? `\u{1F4CD} ${state.origin.secondary_text}`
      : "";
    el.destInput.value = state.destination.main_text || "";
    el.destSubtitle.textContent = state.destination.secondary_text
      ? `\u{1F4CD} ${state.destination.secondary_text}`
      : "";
    el.departureTime.value = state.departure_time;
    el.timeWindowSelect.value = String(state.time_window_minutes);

    Array.from(el.vehiclePills.querySelectorAll("button")).forEach((b) => {
      b.classList.toggle("active", b.dataset.vehicle === state.vehicle_type);
    });
    Array.from(el.weeklyOffPills.querySelectorAll("button")).forEach((b) => {
      b.classList.toggle("off", state.weekly_off.includes(b.dataset.day));
    });
  }

  function renderMasterAlertsUI() {
    const on = Boolean(state.alertsEnabled);
    el.masterAlertsToggle.classList.toggle("on", on);
    el.masterAlertsToggle.setAttribute("aria-checked", on ? "true" : "false");
    if (on) {
      el.alertsStatusBadge.textContent = "Alerts Enabled";
      el.alertsStatusBadge.className =
        "text-xs font-semibold px-2.5 py-1 rounded-full bg-emerald-100 text-emerald-800";
    } else {
      el.alertsStatusBadge.textContent = "Alerts Disabled";
      el.alertsStatusBadge.className =
        "text-xs font-semibold px-2.5 py-1 rounded-full bg-slate-200 text-slate-600";
    }
  }

  async function loadAlertsSettings() {
    try {
      const res = await apiFetch("/api/alerts/settings");
      if (!res.ok) return;
      const data = await res.json();
      state.alertsEnabled = Boolean(data.alerts_enabled);
      renderMasterAlertsUI();
    } catch (_) {}
  }

  async function toggleMasterAlerts() {
    const nextVal = !state.alertsEnabled;
    state.alertsEnabled = nextVal;
    renderMasterAlertsUI();

    if (nextVal && "Notification" in window && Notification.permission === "default") {
      try {
        Notification.requestPermission().catch(() => {});
      } catch (_) {}
    }

    try {
      const res = await apiFetch("/api/alerts/settings", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ alerts_enabled: nextVal }),
      });
      if (res.ok) {
        const data = await res.json();
        state.alertsEnabled = Boolean(data.alerts_enabled);
        renderMasterAlertsUI();
      }
    } catch (_) {}
  }

  function setupAutocomplete(fieldKey, inputEl, clearBtn, subtitleEl, dropdownEl) {
    let debounceTimer = null;
    let abortCtrl = null;
    let currentItems = [];
    let highlightIdx = -1;

    function closeDropdown() {
      dropdownEl.classList.add("hidden");
      dropdownEl.innerHTML = "";
      currentItems = [];
      highlightIdx = -1;
    }

    function applySelection(item) {
      state[fieldKey] = {
        main_text: item.main_text,
        secondary_text: item.secondary_text || "Pune, Maharashtra",
        full_address: item.full_address || `${item.main_text}, Pune, Maharashtra`,
        lat: item.lat ?? null,
        lng: item.lng ?? null,
      };
      inputEl.value = item.main_text;
      subtitleEl.textContent = item.secondary_text ? `\u{1F4CD} ${item.secondary_text}` : "";
      pushRecentPlace(state[fieldKey]);
      saveProfile();
      closeDropdown();
    }

    function renderDropdown(items, includeGpsAndRecent) {
      dropdownEl.innerHTML = "";
      currentItems = [];
      highlightIdx = -1;

      if (includeGpsAndRecent) {
        const gpsRow = document.createElement("div");
        gpsRow.className = "tb-sug-item flex items-center justify-between text-xs font-semibold text-blue-700";
        gpsRow.innerHTML = '<span>\u{1F4CD} Use current location</span><span class="text-[10px] text-slate-400">GPS</span>';
        gpsRow.addEventListener("mousedown", (e) => {
          e.preventDefault();
          if (!navigator.geolocation) {
            subtitleEl.textContent = "Geolocation not supported in this browser";
            closeDropdown();
            return;
          }
          subtitleEl.textContent = "Detecting current location...";
          closeDropdown();
          navigator.geolocation.getCurrentPosition(
            async (pos) => {
              try {
                const res = await apiFetch(
                  `/api/places/reverse?lat=${pos.coords.latitude}&lng=${pos.coords.longitude}`
                );
                const place = await res.json();
                applySelection(place);
              } catch (_) {
                subtitleEl.textContent = "Could not detect location";
              }
            },
            () => {
              subtitleEl.textContent = "Location permission denied";
            },
            { timeout: 6000 }
          );
        });
        dropdownEl.appendChild(gpsRow);

        const recents = getRecentPlaces();
        if (recents.length > 0) {
          const hdr = document.createElement("div");
          hdr.className = "px-3 py-1.5 text-[10px] font-bold uppercase tracking-wider text-slate-400 bg-slate-50 border-b border-slate-100";
          hdr.textContent = "\u{1F552} Recent Searches";
          dropdownEl.appendChild(hdr);
          items = recents;
        }
      }

      if (!items || items.length === 0) {
        if (!includeGpsAndRecent) {
          const empty = document.createElement("div");
          empty.className = "px-3 py-2.5 text-xs text-slate-400";
          empty.textContent = "No matching Pune locations found";
          dropdownEl.appendChild(empty);
        }
        dropdownEl.classList.remove("hidden");
        return;
      }

      items.forEach((item, idx) => {
        currentItems.push(item);
        const row = document.createElement("div");
        row.className = "tb-sug-item";
        row.dataset.idx = String(idx);
        row.innerHTML = `
          <div class="flex items-center justify-between gap-2">
            <span class="text-xs font-bold text-slate-900 truncate">${escapeHtml(item.main_text)}</span>
            <span class="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-slate-100 text-slate-500 shrink-0">${escapeHtml(
              item.category || "Area"
            )}</span>
          </div>
          <div class="text-[11px] text-slate-500 truncate mt-0.5">${escapeHtml(item.secondary_text || "")}</div>
        `;
        row.addEventListener("mousedown", (e) => {
          e.preventDefault();
          applySelection(item);
        });
        dropdownEl.appendChild(row);
      });

      dropdownEl.classList.remove("hidden");
    }

    async function fetchSuggestions(query) {
      if (abortCtrl) abortCtrl.abort();
      abortCtrl = new AbortController();
      try {
        const res = await apiFetch(`/api/places/autocomplete?q=${encodeURIComponent(query)}`, {
          signal: abortCtrl.signal,
        });
        if (!res.ok) return;
        const items = await res.json();
        renderDropdown(items, false);
      } catch (err) {
        if (err.name !== "AbortError") closeDropdown();
      }
    }

    inputEl.addEventListener("focus", () => {
      const q = inputEl.value.trim();
      if (!q) {
        renderDropdown([], true);
      } else if (q.length >= 2) {
        fetchSuggestions(q);
      }
    });

    inputEl.addEventListener("input", () => {
      const q = inputEl.value.trim();
      state[fieldKey].main_text = inputEl.value;
      state[fieldKey].lat = null;
      state[fieldKey].lng = null;
      state[fieldKey].full_address = inputEl.value;
      subtitleEl.textContent = "";
      clearTimeout(debounceTimer);
      if (!q) {
        renderDropdown([], true);
        return;
      }
      if (q.length < 2) {
        closeDropdown();
        return;
      }
      debounceTimer = setTimeout(() => fetchSuggestions(q), 200);
    });

    inputEl.addEventListener("keydown", (e) => {
      if (dropdownEl.classList.contains("hidden")) return;
      const rows = Array.from(dropdownEl.querySelectorAll(".tb-sug-item[data-idx]"));
      if (e.key === "ArrowDown") {
        e.preventDefault();
        if (rows.length === 0) return;
        highlightIdx = (highlightIdx + 1) % rows.length;
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        if (rows.length === 0) return;
        highlightIdx = (highlightIdx - 1 + rows.length) % rows.length;
      } else if (e.key === "Enter") {
        if (highlightIdx >= 0 && currentItems[highlightIdx]) {
          e.preventDefault();
          applySelection(currentItems[highlightIdx]);
        }
        return;
      } else if (e.key === "Escape") {
        closeDropdown();
        return;
      } else {
        return;
      }
      rows.forEach((r, i) => r.classList.toggle("highlighted", i === highlightIdx));
    });

    inputEl.addEventListener("blur", () => {
      setTimeout(closeDropdown, 150);
    });

    clearBtn.addEventListener("click", () => {
      inputEl.value = "";
      state[fieldKey] = { main_text: "", secondary_text: "", full_address: "", lat: null, lng: null };
      subtitleEl.textContent = "";
      saveProfile();
      inputEl.focus();
    });
  }

  function renderBriefing(data) {
    el.verdictCard.classList.remove("hidden");
    const colorCls =
      data.verdict_color === "red"
        ? "tb-verdict-red"
        : data.verdict_color === "amber"
        ? "tb-verdict-amber"
        : "tb-verdict-green";
    el.verdictBanner.className = `rounded-2xl p-4 mb-3.5 ${colorCls}`;
    el.verdictTitle.textContent = data.verdict_title;
    el.timePill.textContent = `${data.departure_display} → ${data.arrival_display} (${data.estimated_minutes}m)`;
    el.arrivalSentence.textContent = data.arrival_sentence;
    el.alternateSuggestion.textContent = data.alternate_suggestion;
    el.plainReason.textContent = data.plain_reason;
    el.mapsRouteLink.href = data.google_maps_route_url;

    el.sourcesList.innerHTML = "";
    const sources = data.verified_sources || [];
    if (sources.length === 0) {
      el.sourcesDetails.classList.add("hidden");
    } else {
      el.sourcesDetails.classList.remove("hidden");
      el.sourcesDetails.open = false;
      sources.forEach((s) => {
        const li = document.createElement("li");
        li.innerHTML = `<a href="${escapeHtml(s.uri)}" target="_blank" rel="noopener" class="text-blue-600 hover:underline">${escapeHtml(s.title)}</a>`;
        el.sourcesList.appendChild(li);
      });
    }
  }

  async function checkCommute() {
    const originText = el.originInput.value.trim();
    const destText = el.destInput.value.trim();
    if (!originText || !destText) {
      el.errorText.textContent = "Please select both a Source and Destination in Pune.";
      el.errorBanner.classList.remove("hidden");
      return;
    }
    state.origin.main_text = originText;
    state.destination.main_text = destText;
    state.departure_time = el.departureTime.value || "07:30";
    state.time_window_minutes = Number(el.timeWindowSelect.value || "30");
    saveProfile();

    el.errorBanner.classList.add("hidden");
    el.checkCommuteBtn.disabled = true;
    el.checkCommuteBtn.textContent = "Checking live Pune traffic & notices...";

    try {
      const res = await apiFetch("/api/briefing", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          origin: state.origin.main_text,
          destination: state.destination.main_text,
          origin_address: state.origin.full_address || state.origin.main_text,
          origin_lat: state.origin.lat,
          origin_lng: state.origin.lng,
          dest_address: state.destination.full_address || state.destination.main_text,
          dest_lat: state.destination.lat,
          dest_lng: state.destination.lng,
          departure_time: state.departure_time,
          time_window_minutes: state.time_window_minutes,
          vehicle_type: state.vehicle_type,
          weekly_off: state.weekly_off,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${res.status}`);
      }
      const data = await res.json();
      renderBriefing(data);
    } catch (err) {
      if (err.message !== "Session expired") {
        el.errorText.textContent = `Could not check commute (${err.message}).`;
        el.errorBanner.classList.remove("hidden");
      }
    } finally {
      el.checkCommuteBtn.disabled = false;
      el.checkCommuteBtn.textContent = "Check";
    }
  }

  async function loadReminders() {
    try {
      const res = await apiFetch("/api/reminders");
      const items = await res.json();
      el.remindersList.innerHTML = "";
      if (!items.length) {
        el.remindersList.innerHTML =
          '<div class="text-slate-400 text-xs">No scheduled reminders yet. Save one above to receive daily pre-departure alerts.</div>';
        return;
      }

      items.forEach((r) => {
        const card = document.createElement("div");
        card.className = `rounded-xl border border-slate-200 bg-slate-50 p-3 transition-opacity ${
          r.enabled ? "" : "opacity-60"
        }`;
        const offText = r.weekly_off && r.weekly_off.length ? `Off: ${r.weekly_off.join(", ")}` : "Daily";
        const modeLabel = r.vehicle_type === "2W" ? "Two-Wheeler" : "Four-Wheeler";
        card.innerHTML = `
          <div class="flex items-center justify-between gap-2 mb-1">
            <span class="font-bold text-slate-900 truncate">${escapeHtml(r.origin)} &rarr; ${escapeHtml(r.destination)}</span>
            <div class="flex items-center gap-2 shrink-0">
              <span class="px-2 py-0.5 rounded-full bg-slate-200 text-slate-800 font-semibold">${
                r.enabled ? `Alert ${escapeHtml(format12h(r.trigger_time))}` : "Paused"
              }</span>
              <button type="button" role="switch" aria-checked="${r.enabled ? "true" : "false"}"
                data-toggle-id="${escapeHtml(r.id)}" data-enabled="${r.enabled ? "1" : "0"}"
                class="tb-switch ${r.enabled ? "on" : ""}">
                <span class="tb-switch-knob"></span>
              </button>
            </div>
          </div>
          <div class="text-[11px] text-slate-600 mb-2">
            Departs ${escapeHtml(format12h(r.departure_time))} (&plusmn;${r.time_window_minutes}m) &middot; ${modeLabel} &middot; ${escapeHtml(offText)}
          </div>
          <div class="flex flex-wrap items-center justify-between gap-2">
            <a href="${escapeHtml(r.ntfy_url)}" target="_blank" rel="noopener" class="text-[11px] text-blue-600 hover:underline truncate max-w-[230px]">
              Push channel: ${escapeHtml(r.ntfy_topic)}
            </a>
            <div class="flex gap-1.5">
              <button type="button" class="tb-secondary-btn py-1 px-2.5 text-[11px]" data-trigger-id="${escapeHtml(r.id)}">Test Alert Now</button>
              <button type="button" class="tb-secondary-btn py-1 px-2.5 text-[11px] text-red-700" data-delete-id="${escapeHtml(r.id)}">Delete</button>
            </div>
          </div>
        `;
        el.remindersList.appendChild(card);
      });
    } catch (_) {}
  }

  async function saveReminder() {
    el.saveReminderBtn.disabled = true;
    el.saveReminderBtn.textContent = "Saving reminder...";
    try {
      const res = await apiFetch("/api/reminders", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          origin: el.originInput.value.trim() || state.origin.main_text,
          destination: el.destInput.value.trim() || state.destination.main_text,
          origin_address: state.origin.full_address || state.origin.main_text,
          origin_lat: state.origin.lat,
          origin_lng: state.origin.lng,
          dest_address: state.destination.full_address || state.destination.main_text,
          dest_lat: state.destination.lat,
          dest_lng: state.destination.lng,
          departure_time: el.departureTime.value || state.departure_time,
          time_window_minutes: Number(el.timeWindowSelect.value || state.time_window_minutes),
          remind_before_minutes: Number(el.remindBeforeSelect.value || "30"),
          vehicle_type: state.vehicle_type,
          weekly_off: state.weekly_off,
          ntfy_topic: el.ntfyTopicInput.value.trim() || null,
        }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      el.ntfyTopicInput.value = "";
      await loadReminders();
    } catch (err) {
      if (err.message !== "Session expired") {
        alert(`Could not save reminder: ${err.message}`);
      }
    } finally {
      el.saveReminderBtn.disabled = false;
      el.saveReminderBtn.textContent = "Save Daily Reminder";
    }
  }

  function showNotificationBanner(notif) {
    if (!state.alertsEnabled) return;
    el.toastTitle.textContent = notif.title;
    el.toastBody.textContent = notif.body;
    el.toastMaps.href = notif.maps_url || "#";
    el.liveToast.classList.remove("hidden");

    if ("Notification" in window && Notification.permission === "granted") {
      try {
        const n = new Notification(notif.title, { body: notif.body });
        if (notif.maps_url) {
          n.onclick = () => window.open(notif.maps_url, "_blank", "noopener");
        }
      } catch (_) {}
    }
  }

  async function pollNotifications() {
    if (!currentUser || !state.alertsEnabled) return;
    try {
      const res = await apiFetch(`/api/notifications/latest?since_id=${sinceId}`);
      if (!res.ok) return;
      const data = await res.json();
      const list = data.notifications || [];
      if (typeof data.latest_id === "number" && data.latest_id > sinceId) {
        sinceId = data.latest_id;
        localStorage.setItem(sinceIdKey(), String(sinceId));
      }
      if (list.length > 0) {
        showNotificationBanner(list[list.length - 1]);
      }
    } catch (_) {}
  }

  async function enterAppSession(user) {
    currentUser = user;
    el.userEmailLabel.textContent = user.email;
    loadProfile();
    state.alertsEnabled = Boolean(user.alerts_enabled);
    syncControlsFromState();
    renderMasterAlertsUI();

    el.authView.classList.add("hidden");
    el.appView.classList.remove("hidden");

    await Promise.all([loadAlertsSettings(), loadReminders(), pollNotifications()]);
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(pollNotifications, 8000);
  }

  async function handleAuthSubmit(evt) {
    evt.preventDefault();
    el.authError.classList.add("hidden");
    const email = el.authEmail.value.trim();
    const password = el.authPassword.value;

    if (authMode === "register" && password !== el.authConfirmPassword.value) {
      el.authError.textContent = "Passwords do not match.";
      el.authError.classList.remove("hidden");
      return;
    }

    el.authSubmitBtn.disabled = true;
    el.authSubmitBtn.textContent = authMode === "register" ? "Creating account..." : "Logging in...";
    const endpoint = authMode === "register" ? "/api/auth/register" : "/api/auth/login";

    try {
      const res = await fetch(endpoint, {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      el.authPassword.value = "";
      el.authConfirmPassword.value = "";
      await enterAppSession(data.user);
    } catch (err) {
      el.authError.textContent = err.message;
      el.authError.classList.remove("hidden");
    } finally {
      el.authSubmitBtn.disabled = false;
      el.authSubmitBtn.textContent = authMode === "register" ? "Create Account" : "Log In";
    }
  }

  async function handleLogout() {
    try {
      await fetch("/api/auth/logout", {
        method: "POST",
        credentials: "same-origin",
      });
    } catch (_) {}
    state = defaultState();
    showAuthView();
  }

  async function bootstrapSession() {
    try {
      const res = await fetch("/api/auth/me", { credentials: "same-origin" });
      if (res.ok) {
        const user = await res.json();
        await enterAppSession(user);
      } else {
        showAuthView();
      }
    } catch (_) {
      showAuthView();
    }
  }

  // Auth event bindings
  el.authTabs.addEventListener("click", (evt) => {
    const btn = evt.target.closest("button[data-auth-tab]");
    if (!btn) return;
    setAuthMode(btn.dataset.authTab);
  });
  el.authForm.addEventListener("submit", handleAuthSubmit);
  el.logoutBtn.addEventListener("click", handleLogout);

  // App event bindings
  el.masterAlertsToggle.addEventListener("click", toggleMasterAlerts);

  el.swapBtn.addEventListener("click", () => {
    const prev = state.origin;
    state.origin = state.destination;
    state.destination = prev;
    saveProfile();
    syncControlsFromState();
  });

  el.departureTime.addEventListener("change", () => {
    if (el.departureTime.value) {
      state.departure_time = el.departureTime.value;
      saveProfile();
    }
  });

  el.timeWindowSelect.addEventListener("change", () => {
    state.time_window_minutes = Number(el.timeWindowSelect.value || "30");
    saveProfile();
  });

  el.vehiclePills.addEventListener("click", (evt) => {
    const btn = evt.target.closest("button[data-vehicle]");
    if (!btn) return;
    state.vehicle_type = btn.dataset.vehicle;
    saveProfile();
    syncControlsFromState();
  });

  el.weeklyOffPills.addEventListener("click", (evt) => {
    const btn = evt.target.closest("button[data-day]");
    if (!btn) return;
    const day = btn.dataset.day;
    if (state.weekly_off.includes(day)) {
      state.weekly_off = state.weekly_off.filter((d) => d !== day);
    } else {
      state.weekly_off = [...state.weekly_off, day];
    }
    saveProfile();
    syncControlsFromState();
  });

  el.checkCommuteBtn.addEventListener("click", checkCommute);
  el.retryBtn.addEventListener("click", checkCommute);
  el.saveReminderBtn.addEventListener("click", saveReminder);

  el.remindersList.addEventListener("click", async (evt) => {
    const toggleBtn = evt.target.closest("button[data-toggle-id]");
    if (toggleBtn) {
      const rid = toggleBtn.dataset.toggleId;
      const nextEnabled = toggleBtn.dataset.enabled !== "1";
      await apiFetch(`/api/reminders/${rid}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: nextEnabled }),
      });
      await loadReminders();
      return;
    }

    const triggerBtn = evt.target.closest("button[data-trigger-id]");
    if (triggerBtn) {
      const rid = triggerBtn.dataset.triggerId;
      triggerBtn.disabled = true;
      triggerBtn.textContent = "Triggering...";
      try {
        const res = await apiFetch(`/api/reminders/${rid}/trigger-now`, { method: "POST" });
        const result = await res.json();
        if (!res.ok) throw new Error(result.detail || `HTTP ${res.status}`);
        if (result.reminder && result.reminder.last_briefing) {
          renderBriefing(result.reminder.last_briefing);
        }
        await pollNotifications();
        await loadReminders();
      } catch (err) {
        if (err.message !== "Session expired") {
          alert(`Test trigger failed: ${err.message}`);
        }
      } finally {
        triggerBtn.disabled = false;
        triggerBtn.textContent = "Test Alert Now";
      }
      return;
    }

    const delBtn = evt.target.closest("button[data-delete-id]");
    if (delBtn) {
      const rid = delBtn.dataset.deleteId;
      await apiFetch(`/api/reminders/${rid}`, { method: "DELETE" });
      await loadReminders();
    }
  });

  el.toastCloseBtn.addEventListener("click", () => {
    el.liveToast.classList.add("hidden");
  });

  // Boot
  setupAutocomplete("origin", el.originInput, el.originClearBtn, el.originSubtitle, el.originDropdown);
  setupAutocomplete("destination", el.destInput, el.destClearBtn, el.destSubtitle, el.destDropdown);
  bootstrapSession();
})();
