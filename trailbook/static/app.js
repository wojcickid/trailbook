// Trailbook frontend: no framework, one module. Views: setup wizard, dashboard, activities, settings.

const $ = (sel, root = document) => root.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

let status = null;
let strings = {};
let lang = "en";
let units = "metric";

// ---------- i18n ----------

async function loadLanguage(code) {
  lang = code;
  strings = await (await fetch(`/static/i18n/${code}.json?v=${document.documentElement.dataset.version}`)).json();
  document.documentElement.lang = code;
  document.querySelectorAll("[data-i18n]").forEach((el) => (el.textContent = t(el.dataset.i18n)));
}
function t(key, vars = {}) {
  return (strings[key] ?? key).replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");
}
// like t(), but some variables are trusted HTML (links); everything else is escaped
function th(key, html = {}) {
  return esc(strings[key] ?? key).replace(/\{(\w+)\}/g, (_, k) => html[k] ?? "");
}
const browserLanguage = () => ((navigator.language || "en").toLowerCase().startsWith("pl") ? "pl" : "en");

// ---------- formatting (units aware) ----------

const nf = (v, digits = 1) => Number(v).toLocaleString(lang, { maximumFractionDigits: digits, minimumFractionDigits: digits });
const KM_PER_MI = 1.609344;
function distance(m, digits = 1) {
  return units === "imperial" ? `${nf(m / 1000 / KM_PER_MI, digits)} mi` : `${nf(m / 1000, digits)} km`;
}
// no elevation for swimming and for activities without a distance
const climb = (a) => (a.group === "swim" || !a.distance ? "–" : elevation(a.elevation_gain));
// swimming is counted in metres (yards), everything else in km (mi); no distance → dash
function distanceOf(m, group, digits = 1) {
  if (!m) return "–";
  if (group === "swim") return units === "imperial" ? `${nf(m * 1.09361, 0)} yd` : `${nf(m, 0)} m`;
  return distance(m, digits);
}
function elevation(m) {
  return units === "imperial" ? `${nf(m * 3.28084, 0)} ft` : `${nf(m, 0)} m`;
}
function duration(s) {
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}` : `${m}:${String(sec).padStart(2, "0")}`;
}
function hours(s) {
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return `${h} h ${String(m).padStart(2, "0")}`;
}
const SPEED_SPORTS = new Set(["Ride", "GravelRide", "MountainBikeRide", "EBikeRide", "VirtualRide", "Velomobile", "Handcycle", "InlineSkate", "NordicSki", "AlpineSki", "BackcountrySki", "Kayaking", "Rowing", "Canoeing"]);
const mmss = (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60) === 60 ? 0 : Math.round(s % 60)).padStart(2, "0")}`;
// running and walking get a pace (min/km), swimming min/100 m, wheels and skis a speed (km/h)
function pace(metres, seconds, sport, group) {
  if (!metres || !seconds) return "–";
  if (group === "swim") return units === "imperial" ? `${mmss(seconds / (metres * 1.09361 / 100))} /100 yd` : `${mmss(seconds / (metres / 100))} /100 m`;
  if (group === "ride" || SPEED_SPORTS.has(sport)) {
    const kmh = metres / 1000 / (seconds / 3600);
    return units === "imperial" ? `${nf(kmh / KM_PER_MI)} mph` : `${nf(kmh)} km/h`;
  }
  const per = units === "imperial" ? seconds / (metres / 1000 / KM_PER_MI) : seconds / (metres / 1000);
  const m = Math.floor(per / 60), s = Math.round(per % 60);
  return `${m}:${String(s === 60 ? 0 : s).padStart(2, "0")} /${units === "imperial" ? "mi" : "km"}`;
}
const date = (iso, opts = { day: "numeric", month: "short", year: "numeric" }) => new Date(iso).toLocaleDateString(lang, opts);
const dateTime = (iso) => new Date(iso).toLocaleString(lang, { weekday: "short", day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
const SPORT_ICON = {
  Run: "🏃", TrailRun: "⛰️", VirtualRun: "🏃", Walk: "🚶", Hike: "🥾", Swim: "🏊", Ride: "🚴", MountainBikeRide: "🚵",
  GravelRide: "🚴", EBikeRide: "🚴", EMountainBikeRide: "🚵", VirtualRide: "🚴", WeightTraining: "🏋️", Workout: "💪",
  Yoga: "🧘", AlpineSki: "⛷️", BackcountrySki: "⛷️", NordicSki: "⛷️", Snowboard: "🏂", Rowing: "🚣", Kayaking: "🛶",
  RockClimbing: "🧗", Tennis: "🎾", Soccer: "⚽",
};
const icon = (sport) => SPORT_ICON[sport] || "•";
const GROUP_ICON = { run: "🏃", walk: "🚶", ride: "🚴", swim: "🏊", other: "💪", all: "∑" };
const GROUP_ORDER = ["run", "walk", "ride", "swim", "other"];
// Re-rendering a view rebuilds the chip row; keep its horizontal scroll so a tapped chip stays in place.
function keepChipScroll() {
  const x = $(".chips")?.scrollLeft || 0;
  return () => { const row = $(".chips"); if (row) row.scrollLeft = x; };
}
// on first render, scroll the chip row so the selected group is visible (without moving the page)
function revealChip() {
  const row = $(".chips"), chip = row?.querySelector(".chip.on");
  if (!chip) return;
  const left = chip.offsetLeft - row.offsetLeft, right = left + chip.offsetWidth;
  if (left < row.scrollLeft || right > row.scrollLeft + row.clientWidth) row.scrollLeft = left - 16;
}
// chips for the groups the user actually has, plus "all" when there is more than one
function groupChips(counts, current) {
  const groups = GROUP_ORDER.filter((g) => counts[g] || (g === current && g in counts));
  if (groups.length < 2) return "";
  return `<div class="chips" role="tablist">${[...groups, "all"].map((g) =>
    `<button class="chip ${g === current ? "on" : ""}" role="tab" aria-selected="${g === current}" data-group="${g}">` +
    `<span aria-hidden="true">${GROUP_ICON[g]}</span> ${esc(t(`group.${g}`))}</button>`).join("")}</div>`;
}

// ---------- API ----------

async function api(method, url, body) {
  const res = await fetch(url, {
    method, headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw Object.assign(new Error(`HTTP ${res.status}`), { status: res.status });
  return res.json();
}

// ---------- boot and routing ----------

async function boot() {
  try {
    status = await api("GET", "/api/status");
  } catch {
    document.body.innerHTML = `<div class="setup"><p>${esc(t("error.offline"))}</p></div>`;
    return;
  }
  units = status.settings.units || "metric";
  await loadLanguage(status.settings.language || browserLanguage());
  const params = new URLSearchParams(location.search);
  const notice = params.get("error") ? { kind: "bad", text: t(`error.${params.get("error")}`) }
    : params.get("connected") ? { kind: "", text: t("sync.connected") } : null;
  if (params.size) history.replaceState(null, "", location.pathname + location.hash);

  if (status.mode === "setup") {
    $("#shell").hidden = true;
    renderSetup(notice);
  } else {
    $("#setup").hidden = true;
    $("#setup").innerHTML = ""; // the wizard has inputs with the same ids as Settings
    $("#shell").hidden = false;
    route(notice);
  }
}

function route(notice) {
  const [view, ...rest] = (location.hash || "#dashboard").slice(1).split("/");
  if (view === "period") readPeriodHash(rest);
  document.querySelectorAll(".nav a").forEach((a) => a.classList.toggle("on", a.dataset.view === (view === "period" ? "dashboard" : view)));
  renderBanner(notice);
  ({ dashboard: renderDashboard, activities: renderActivities, settings: renderSettings, period: renderPeriod, records: renderRecords }[view] || renderDashboard)();
}
window.addEventListener("hashchange", () => route());

// While a sync runs, refresh status and the banner every few seconds.
let pollTimer = null;
function renderBanner(notice) {
  const el = $("#banner");
  const s = status.sync;
  let kind = "", html = "";
  if (notice) { kind = notice.kind; html = `<span class="grow">${esc(notice.text)}</span>`; }
  else if (status.mode === "demo") {
    html = `<span class="grow">${esc(t("demo.banner"))}</span><button id="leaveDemo">${esc(t("demo.connect"))}</button>`;
  } else if (s.running && s.waiting_until) {
    kind = "warn";
    html = esc(t("sync.waiting", { time: new Date(s.waiting_until * 1000).toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" }), n: s.fetched }));
  } else if (s.running) {
    html = esc(t("sync.running", { n: s.fetched }));
  } else if (s.error && status.mode === "strava") { // sync errors only matter while connected to the API
    kind = "bad";
    const apiLink = `<a href="https://www.strava.com/settings/api" target="_blank" rel="noopener">strava.com/settings/api</a>`;
    html = s.error_code === "inactive" ? `<span class="grow">${th("sync.inactive", { link: apiLink })}</span>`
      : s.error_code === "unauthorized" ? `<span class="grow">${esc(t("sync.unauthorized"))}</span>`
      : esc(t("sync.error", { error: s.error }));
  }
  el.hidden = !html;
  el.className = `banner ${kind}`;
  el.innerHTML = html;
  $("#leaveDemo")?.addEventListener("click", resetAll);
  clearTimeout(pollTimer);
  if (s.running || notice?.text === t("sync.connected")) {
    pollTimer = setTimeout(async () => {
      const wasRunning = status.sync.running;
      status = await api("GET", "/api/status");
      if (wasRunning && !status.sync.running) route(); else renderBanner();
    }, 3000);
  }
}

// ---------- archive import (wizard and settings) ----------

function uploadWidget() {
  return `<div class="upload">
    <label class="button primary" for="archiveFile">${esc(t("import.choose"))}</label>
    <input id="archiveFile" type="file" accept=".zip,.csv,application/zip,text/csv" hidden>
    <div class="progress" id="importBar" hidden><div></div></div>
    <div class="msg" id="importMsg" role="status"></div>
  </div>`;
}
// Sends the file as the request body (no multipart), with a progress bar; big archives take a while.
function bindUpload(onDone) {
  $("#archiveFile").onchange = (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const bar = $("#importBar"), msg = $("#importMsg");
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `/api/import?name=${encodeURIComponent(file.name)}&tz=${encodeURIComponent(tz)}`);
    bar.hidden = false; msg.className = "msg";
    xhr.upload.onprogress = (ev) => {
      if (!ev.lengthComputable) return;
      const pct = Math.round((ev.loaded / ev.total) * 100);
      bar.firstElementChild.style.width = `${pct}%`;
      msg.textContent = pct < 100 ? t("import.uploading", { pct }) : t("import.reading");
    };
    xhr.onload = () => {
      bar.hidden = true;
      let body = {};
      try { body = JSON.parse(xhr.responseText); } catch { /* not JSON: generic message below */ }
      if (xhr.status === 200) {
        msg.className = "msg ok";
        msg.textContent = t("import.done", { n: body.imported });
        setTimeout(onDone, 900);
      } else {
        const detail = body.detail || {};
        msg.className = "msg bad";
        msg.textContent = strings[`import.error.${detail.code}`] ? t(`import.error.${detail.code}`, { detail: detail.detail || "" }) : t("import.error.generic");
      }
      e.target.value = "";
    };
    xhr.onerror = () => { bar.hidden = true; msg.className = "msg bad"; msg.textContent = t("error.offline"); };
    xhr.send(file);
  };
}

// ---------- setup wizard ----------

function renderSetup(notice) {
  const el = $("#setup");
  el.hidden = false;
  const s = status.setup;
  const link = `<a href="https://www.strava.com/settings/api" target="_blank" rel="noopener">strava.com/settings/api</a>`;
  el.innerHTML = `
    <h1><img src="/static/icon.svg" alt="" width="32" height="32" style="vertical-align:-6px"> ${esc(t("setup.title"))}</h1>
    <p>${esc(t("setup.intro"))}</p>
    ${notice ? `<div class="banner ${notice.kind}">${esc(notice.text)}</div>` : ""}
    <h2 class="option">${esc(t("setup.archive.title"))}</h2>
    <section class="card">
      <p>${esc(t("setup.archive.howto"))}</p>
      ${uploadWidget()}
      <p class="muted" style="font-size:14px;margin-bottom:0">${esc(t("setup.archive.note"))}</p>
    </section>
    <h2 class="option">${esc(t("setup.api.title"))}</h2>
    <p class="muted">${esc(t("setup.api.note"))}</p>
    <section class="card">
      <h3>${esc(t("setup.step1"))}</h3>
      <p>${th("setup.howto", { link })}</p>
      <ol>
        <li>${esc(t("setup.howto.name"))}</li>
        <li>${esc(t("setup.howto.category"))}</li>
        <li>${esc(t("setup.howto.website", { url: location.origin }))}</li>
        <li>${esc(t("setup.howto.domain"))}
          <div class="copy-row"><code id="domain">${esc(s.callback_domain)}</code><button id="copyDomain">${esc(t("setup.howto.copy"))}</button></div></li>
      </ol>
    </section>
    <section class="card">
      <h3>${esc(t("setup.step2"))}</h3>
      <label for="cid">${esc(t("setup.client_id"))}</label>
      <input id="cid" inputmode="numeric" autocomplete="off" value="${esc(s.client_id || "")}">
      <label for="csecret">${esc(t("setup.client_secret"))}</label>
      <input id="csecret" type="password" autocomplete="off" spellcheck="false">
      <div style="margin-top:12px"><button class="primary" id="saveApp">${esc(t("setup.save"))}</button></div>
      <div class="msg" id="appMsg">${s.has_app ? esc(t("setup.saved", { id: s.client_id })) : ""}</div>
    </section>
    <section class="card">
      <h3>${esc(t("setup.step3"))}</h3>
      <p class="muted">${esc(t("setup.connect_hint"))}</p>
      <a class="button strava" id="connect" href="/auth/strava/login" ${s.has_app ? "" : 'aria-disabled="true" style="opacity:.5;pointer-events:none"'}>${esc(t("setup.connect"))}</a>
    </section>
    <p class="muted" style="margin-top:20px">${th("setup.demo", { link: `<a href="#" id="demo">${esc(t("setup.demo_link"))}</a>` })}</p>`;
  $("#appMsg").className = "msg ok";
  bindUpload(() => { location.hash = "#dashboard"; boot(); });
  $("#copyDomain").onclick = async () => {
    try { await navigator.clipboard.writeText(s.callback_domain); $("#copyDomain").textContent = t("setup.howto.copied"); } catch { /* clipboard needs HTTPS; the value is visible anyway */ }
  };
  $("#saveApp").onclick = async () => {
    const body = { client_id: $("#cid").value.trim(), client_secret: $("#csecret").value.trim() };
    try {
      await api("POST", "/api/setup/app", body);
      status = await api("GET", "/api/status");
      renderSetup();
    } catch {
      $("#appMsg").className = "msg bad";
      $("#appMsg").textContent = t("setup.invalid");
    }
  };
  $("#demo").onclick = async (e) => {
    e.preventDefault();
    await api("POST", "/api/setup/demo");
    location.hash = "#dashboard";
    boot();
  };
}

// ---------- dashboard ----------

// What a percentage is compared with: "YTD vs 2025" for a running period, "vs 2024 (full year)" for a
// finished one. ``since`` is the first day of the period compared with.
const TO_DATE = { week: "WTD", month: "MTD", year: "YTD" };
function periodName(kind, iso) {
  const d = new Date(iso);
  if (kind === "year") return String(d.getFullYear());
  if (kind === "month") return d.toLocaleDateString(lang, { month: "short", year: "numeric" });
  const e = new Date(d); e.setDate(e.getDate() + 6);
  // with the year: a week a year earlier has the same days and would look identical
  return `${d.toLocaleDateString(lang, { day: "numeric", month: "numeric" })}–${e.toLocaleDateString(lang, { day: "numeric", month: "numeric", year: "numeric" })}`;
}
function cmpLabel(kind, since, running) {
  return running ? `${TO_DATE[kind]} ${t("cmp.vs")} ${periodName(kind, since)}`
    : `${t("cmp.vs")} ${periodName(kind, since)} (${t(`cmp.full_${kind}`)})`;
}
function pctSpan(current, previous) {
  const pct = Math.round(((current - previous) / previous) * 100);
  return `<span class="${pct >= 0 ? "up" : "down"}">${pct >= 0 ? "+" : "−"}${Math.abs(pct)}%</span>`;
}
// dashboard tiles: always "to date", compared with the same stretch one year earlier
function change(current, previous, kind, start) {
  if (!previous) return "";
  const lastYear = new Date(start); lastYear.setFullYear(lastYear.getFullYear() - 1);
  // the label names the year (WTD/MTD/YTD vs 2025); the tile title already says which week or month
  return `${pctSpan(current, previous)} ${esc(`${TO_DATE[kind]} ${t("cmp.vs")} ${lastYear.getFullYear()}`)}`;
}
// distance groups lead with distance, "other" and "all" with time
function kpi(label, period, d, kind) {
  const c = period.current, p = period.previous_year, byTime = d.measure === "time";
  const parts = [esc(t(`count.${d.group}`, { n: c.count }))];
  if (!byTime) parts.push(hours(c.moving_time));
  if (!byTime && d.group !== "swim") parts.push(`↑ ${elevation(c.elevation_gain)}`);
  return `<button class="card kpi" data-period="${kind}"><div class="lbl">${esc(label)} <span aria-hidden="true">›</span></div>
    <div class="val num">${byTime ? hours(c.moving_time) : distanceOf(c.distance, d.group, 0)}</div>
    <div class="sub num">${parts.join(" · ")}</div>
    <div class="sub">${byTime ? change(c.moving_time, p.moving_time, kind, period.start) : change(c.distance, p.distance, kind, period.start)}</div></button>`;
}
function weeklyChart(weeks, d) {
  const byTime = d.measure === "time";
  // value shown on the bar: km (mi), hours for time groups, km for swimming too (short labels)
  const value = (w) => (byTime ? w.moving_time / 3600 : (units === "imperial" ? w.distance / KM_PER_MI : w.distance) / 1000);
  const label = (w) => (byTime ? hours(w.moving_time) : distanceOf(w.distance, d.group));
  weeks = weeks.map((w) => ({ ...w, v: value(w) }));
  const W = 600, H = 170, B = 22, max = Math.max(0.001, ...weeks.map((w) => w.v));
  const bw = W / weeks.length;
  return `<svg class="bars" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(t("dash.weekly"))}">${weeks.map((w, i) => {
    const h = ((H - B - 14) * w.v) / max, x = i * bw + 4, y = H - B - h;
    return `<rect class="${i === weeks.length - 1 ? "now" : ""}" x="${x}" y="${y}" width="${bw - 8}" height="${Math.max(h, w.v ? 2 : 0)}" rx="3"><title>${esc(date(w.week_start, { day: "numeric", month: "short" }))}: ${label(w)}</title></rect>` +
      (w.v ? `<text x="${x + (bw - 8) / 2}" y="${y - 4}" text-anchor="middle">${nf(w.v, w.v < 10 && (byTime || d.group === "swim") ? 1 : 0)}</text>` : "") +
      (i % 2 === 0 ? `<text x="${x + (bw - 8) / 2}" y="${H - 6}" text-anchor="middle">${esc(date(w.week_start, { day: "numeric", month: "numeric" }))}</text>` : "");
  }).join("")}</svg>`;
}
function activityRow(a) {
  return `<li data-id="${a.id}"><span class="type" aria-hidden="true">${icon(a.sport_type)}</span>
    <span class="main"><div class="name">${esc(a.name)}</div><div class="meta">${[esc(date(a.start_date_local)), duration(a.moving_time), a.distance ? pace(a.distance, a.moving_time, a.sport_type, a.group) : ""].filter(Boolean).join(" · ")}</div></span>
    <span class="dist num">${a.distance ? distanceOf(a.distance, a.group) : duration(a.moving_time)}</span></li>`;
}

let dashGroup = null; // null: the server picks the default group

async function renderDashboard() {
  const view = $("#view");
  const d = await api("GET", `/api/dashboard${dashGroup ? `?group=${dashGroup}` : ""}`);
  dashGroup = d.group;
  if (!Object.keys(d.groups).length) { view.innerHTML = `<div class="card muted">${esc(t("dash.empty"))}</div>`; return; }
  const all = d.all_time, byTime = d.measure === "time";
  view.innerHTML = `
    <div class="grid">
      ${groupChips(d.groups, d.group)}
      <div class="kpis">
        ${kpi(t("dash.week"), d.week, d, "week")}${kpi(t("dash.month"), d.month, d, "month")}${kpi(t("dash.year"), d.year, d, "year")}
        <button class="card kpi" data-period="all"><div class="lbl">${esc(t("dash.all_time"))} <span aria-hidden="true">›</span></div>
          <div class="val num">${byTime ? hours(all.moving_time) : distanceOf(all.distance, d.group, 0)}</div>
          <div class="sub num">${esc(t(`count.${d.group}`, { n: all.count }))}${byTime || d.group === "swim" ? "" : ` · ↑ ${elevation(all.elevation_gain)}`}</div>
          <div class="sub">${all.since ? esc(t("dash.since", { date: date(all.since) })) : ""}</div></button>
      </div>
      <div class="grid dash">
        <section class="card"><h2>${esc(t(byTime ? "dash.weekly_time" : "dash.weekly"))}</h2>${weeklyChart(d.weekly, d)}
          <div class="muted" style="font-size:14px">${esc(t("dash.streak", { n: d.streak_weeks }))}</div></section>
        <section class="card"><h2>${esc(t("dash.recent"))}</h2><ul class="list">${d.recent.map(activityRow).join("")}</ul></section>
      </div>
    </div>`;
  view.querySelectorAll(".list li").forEach((li) => (li.onclick = () => { location.hash = "#activities"; pendingDetail = +li.dataset.id; }));
  view.querySelectorAll("[data-period]").forEach((b) => (b.onclick = () => {
    per = { kind: b.dataset.period, anchor: null, group: d.group };
    location.hash = periodHash();
  }));
  revealChip();
  view.querySelectorAll("[data-group]").forEach((b) => (b.onclick = async () => {
    const restore = keepChipScroll();
    dashGroup = b.dataset.group;
    await renderDashboard();
    restore();
  }));
}

// ---------- activities: list on phone, table + detail panel on desktop ----------

let acts = { items: [], total: 0, sort: "date", order: "desc", group: "all", groups: {} };
let pendingDetail = null;
let detailPool = []; // activities the detail panel can show: the activity list or the period summary

async function renderActivities() {
  const view = $("#view");
  if (!Object.keys(acts.groups).length) acts.groups = (await api("GET", "/api/activities?limit=1")).groups;
  const paceLabel = { run: "act.pace", walk: "act.pace", swim: "act.pace", ride: "act.speed" }[acts.group] || "act.pace_speed";
  view.innerHTML = `<h1>${esc(t("act.title"))}</h1>
    ${groupChips(acts.groups, acts.group)}
    <div class="acts-wrap with-table">
      <div class="card">
        <ul class="list" id="actList"></ul>
        <table class="acts"><thead><tr>
          ${[["date", "act.date", ""], [null, "act.name", ""], ["distance", "act.distance", "r"], ["time", "act.time", "r"], [null, paceLabel, "r"], ["elevation", "act.elevation", "r"]]
            .map(([s, k, c]) => `<th class="${c}" ${s ? `data-sort="${s}"` : ""}>${esc(t(k))}${s === acts.sort ? (acts.order === "desc" ? " ↓" : " ↑") : ""}</th>`).join("")}
        </tr></thead><tbody id="actRows"></tbody></table>
        <div style="margin-top:12px"><button id="more" hidden>${esc(t("act.more"))}</button></div>
      </div>
      <div class="side" id="side"></div>
    </div>`;
  view.querySelectorAll("th[data-sort]").forEach((th) => (th.onclick = () => {
    acts.order = acts.sort === th.dataset.sort && acts.order === "desc" ? "asc" : "desc";
    acts.sort = th.dataset.sort;
    renderActivities();
  }));
  view.querySelectorAll("[data-group]").forEach((b) => (b.onclick = async () => {
    const restore = keepChipScroll();
    acts.group = b.dataset.group;
    await renderActivities();
    restore();
  }));
  revealChip();
  acts.items = [];
  detailPool = acts.items;
  await loadMore();
  $("#more").onclick = loadMore;
  if (window.matchMedia("(min-width: 1280px)").matches && !pendingDetail) $("#side").innerHTML = `<div class="card muted">${esc(t("act.select"))}</div>`;
  if (pendingDetail) { showDetail(pendingDetail); pendingDetail = null; }
}

async function loadMore() {
  const page = await api("GET", `/api/activities?offset=${acts.items.length}&limit=50&sort=${acts.sort}&order=${acts.order}&group=${acts.group}`);
  acts.items.push(...page.items);
  acts.groups = page.groups;
  acts.total = page.total;
  $("#actList").insertAdjacentHTML("beforeend", page.items.map(activityRow).join(""));
  $("#actRows").insertAdjacentHTML("beforeend", page.items.map((a) => `<tr data-id="${a.id}">
    <td>${esc(date(a.start_date_local))}</td><td class="name">${icon(a.sport_type)} ${esc(a.name)}</td>
    <td class="r">${distanceOf(a.distance, a.group)}</td><td class="r">${duration(a.moving_time)}</td>
    <td class="r">${pace(a.distance, a.moving_time, a.sport_type, a.group)}</td><td class="r">${climb(a)}</td></tr>`).join(""));
  document.querySelectorAll("#actList li, #actRows tr").forEach((el) => (el.onclick = () => showDetail(+el.dataset.id)));
  $("#more").hidden = acts.items.length >= acts.total;
}

async function showDetail(id) {
  const a = detailPool.find((x) => x.id === id);
  if (!a) return;
  document.querySelectorAll("#actRows tr").forEach((tr) => tr.classList.toggle("on", +tr.dataset.id === id));
  const hr = a.average_heartrate ? t("act.avg_max", { avg: Math.round(a.average_heartrate), max: Math.round(a.max_heartrate || 0) }) : "";
  // only the tiles that mean something for this activity (a workout has no distance or pace)
  const tiles = [
    a.distance ? [distanceOf(a.distance, a.group, 2), "act.distance"] : null,
    [duration(a.moving_time), "act.time"],
    a.distance ? [pace(a.distance, a.moving_time, a.sport_type, a.group), a.group === "ride" || SPEED_SPORTS.has(a.sport_type) ? "act.speed" : "act.pace"] : null,
    a.distance && a.group !== "swim" ? [elevation(a.elevation_gain), "act.elevation"] : null,
    hr ? [hr, "act.heartrate"] : null,
  ].filter(Boolean);
  $("#side").innerHTML = `<div class="detail card" role="dialog" aria-label="${esc(a.name)}">
    <button class="close" id="closeDetail">${esc(t("act.close"))}</button>
    <div class="muted">${icon(a.sport_type)} ${esc(dateTime(a.start_date_local))}</div>
    <h2 style="color:var(--text);font-size:20px;margin-top:6px">${esc(a.name)}</h2>
    <div class="stats num">${tiles.map(([v, k], i) =>
      `<div${i === tiles.length - 1 && tiles.length % 2 ? ' style="grid-column:span 2"' : ""}><b>${esc(v)}</b><span>${esc(t(k))}</span></div>`).join("")}</div>
    ${a.source === "strava" || a.source === "archive" ? `<a class="strava-link" href="https://www.strava.com/activities/${a.id}" target="_blank" rel="noopener">${esc(t("act.view_on_strava"))}</a>` : ""}
  </div>`;
  $("#closeDetail").onclick = () => {
    $("#side").innerHTML = window.matchMedia("(min-width: 1280px)").matches ? `<div class="card muted">${esc(t("act.select"))}</div>` : "";
    document.querySelectorAll("#actRows tr.on").forEach((tr) => tr.classList.remove("on"));
  };
}

// ---------- period summary: opened from the dashboard tiles ----------

let per = { kind: "week", anchor: null, group: null };
let periodNav = null;

// The summary on screen is kept in the address (#period/year/run/2025-01-01), so a refresh or the
// back button shows the same period instead of falling back to "this week".
const periodHash = () => `#period/${per.kind}/${per.group || ""}${per.anchor ? `/${per.anchor}` : ""}`;
function readPeriodHash([kind, group, anchor]) {
  per = {
    kind: ["week", "month", "year", "all"].includes(kind) ? kind : "week",
    group: group || null,
    anchor: /^\d{4}-\d{2}-\d{2}$/.test(anchor || "") ? anchor : null,
  };
} // { prev, next, go } of the period on screen, used by the swipe gesture

// Horizontal swipe on the period summary works like the ‹ › arrows: right = earlier, left = later.
// Ignored on the scrolling chip row, in the open detail sheet and from the screen edge (system back).
let touch = null;
document.addEventListener("touchstart", (e) => {
  const t0 = e.touches[0];
  touch = null;
  if (!periodNav || !location.hash.startsWith("#period") || e.touches.length > 1) return;
  if (e.target.closest(".chips, .detail, .nav") || t0.clientX < 24 || t0.clientX > innerWidth - 24) return;
  touch = { x: t0.clientX, y: t0.clientY, at: Date.now() };
}, { passive: true });
document.addEventListener("touchend", (e) => {
  if (!touch || !periodNav) return;
  const t1 = e.changedTouches[0], dx = t1.clientX - touch.x, dy = t1.clientY - touch.y;
  const swipe = Math.abs(dx) > 60 && Math.abs(dx) > 2 * Math.abs(dy) && Date.now() - touch.at < 800;
  touch = null;
  if (!swipe) return;
  const target = dx > 0 ? periodNav.prev : periodNav.next;
  if (target) periodNav.go(target, dx > 0 ? -1 : 1);
}, { passive: true });

function periodTitle(p) {
  const s = new Date(p.start), e = new Date(p.end);
  if (p.kind === "week") {
    const same = s.getMonth() === e.getMonth();
    const from = s.toLocaleDateString(lang, same ? { day: "numeric" } : { day: "numeric", month: "short" });
    return `${t("period.week")} · ${from}–${e.toLocaleDateString(lang, { day: "numeric", month: "short", year: "numeric" })}`;
  }
  if (p.kind === "month") {
    const m = s.toLocaleDateString(lang, { month: "long", year: "numeric" });
    return m.charAt(0).toUpperCase() + m.slice(1);
  }
  if (p.kind === "year") return String(s.getFullYear());
  return `${t("period.all")} · ${t("period.since", { date: date(p.start) })}`;
}
function bucketLabel(kind, iso, i) {
  const d = new Date(iso);
  if (kind === "week") return d.toLocaleDateString(lang, { weekday: "short" });
  if (kind === "month") return i % 5 === 0 ? String(d.getDate()) : "";
  if (kind === "year") return d.toLocaleDateString(lang, { month: "short" });
  return String(d.getFullYear());
}
// drawn at the real width of the page, so text stays small on wide screens instead of being scaled up
function bucketChart(p, width) {
  const byTime = p.measure === "time";
  const value = (b) => (byTime ? b.moving_time / 3600 : (units === "imperial" ? b.distance / KM_PER_MI : b.distance) / 1000);
  const items = p.buckets.map((b) => ({ ...b, v: value(b) }));
  const W = Math.max(300, Math.round(width)), H = 190, B = 22, max = Math.max(0.001, ...items.map((b) => b.v));
  const bw = W / items.length, gap = Math.min(16, Math.max(2, bw * 0.25));
  const showValues = items.length <= 12;
  return `<svg class="bars" viewBox="0 0 ${W} ${H}" role="img">${items.map((b, i) => {
    const h = ((H - B - 14) * b.v) / max, x = i * bw + gap / 2, y = H - B - h, w = bw - gap;
    const title = `${date(b.start)}: ${byTime ? hours(b.moving_time) : distanceOf(b.distance, p.group)}`;
    return `<rect x="${x}" y="${y}" width="${w}" height="${Math.max(h, b.v ? 2 : 0)}" rx="2"><title>${esc(title)}</title></rect>` +
      (showValues && b.v ? `<text x="${x + w / 2}" y="${y - 4}" text-anchor="middle">${nf(b.v, b.v < 10 ? 1 : 0)}</text>` : "") +
      `<text x="${x + w / 2}" y="${H - 6}" text-anchor="middle">${esc(bucketLabel(p.kind, b.start, i))}</text>`;
  }).join("")}</svg>`;
}
function vsLine(label, current, previous) {
  if (!previous) return "";
  return `<div class="sub">${pctSpan(current, previous)} ${esc(label)}</div>`;
}

async function renderPeriod() {
  const view = $("#view");
  const q = new URLSearchParams({ kind: per.kind, ...(per.group ? { group: per.group } : {}), ...(per.anchor ? { anchor: per.anchor } : {}) });
  const p = await api("GET", `/api/period?${q}`);
  per.group = p.group;
  history.replaceState(null, "", periodHash()); // no hashchange event: just keep the address in step
  detailPool = p.items;
  const c = p.current, byTime = p.measure === "time";
  const main = (x) => (byTime ? x.moving_time : x.distance);
  const values = [
    [byTime ? hours(c.moving_time) : (c.distance ? distanceOf(c.distance, p.group, p.group === "swim" || c.distance >= 100000 ? 0 : 1) : "0"), byTime ? "act.time" : "act.distance"],
    byTime ? null : [hours(c.moving_time), "act.time"],
    byTime || p.group === "swim" ? null : [elevation(c.elevation_gain), "act.elevation"],
    [String(c.count), "period.count"],
  ].filter(Boolean);
  const hl = p.highlights, find = (id) => p.items.find((a) => a.id === id);
  const longest = find(hl.longest), highest = find(hl.highest), fastest = find(hl.fastest);
  const highlight = (key, a, value) => (a ? `<button class="card hl" data-id="${a.id}"><div class="lbl">${esc(t(`period.${key}`))}</div>
    <div class="val num">${value}</div><div class="sub">${icon(a.sport_type)} ${esc(a.name)} · ${esc(date(a.start_date_local))}</div></button>` : "");
  view.innerHTML = `
    <a href="#dashboard" class="back">‹ ${esc(t("period.back"))}</a>
    <div class="period-head">
      <button class="arrow" id="prevP" ${p.prev_anchor ? "" : "disabled"} aria-label="${esc(t("period.prev"))}">‹</button>
      <h1>${esc(periodTitle(p))}</h1>
      <button class="arrow" id="nextP" ${p.next_anchor ? "" : "disabled"} aria-label="${esc(t("period.next"))}">›</button>
    </div>
    ${groupChips(p.groups, p.group)}
    <div class="grid">
      <section class="card">
        <div class="pstats num">${values.map(([v, k]) => `<div><b>${v}</b><span>${esc(t(k))}</span></div>`).join("")}</div>
        ${p.previous ? vsLine(cmpLabel(p.kind, p.previous_start, p.running), main(c), main(p.previous)) : ""}
        ${p.previous_year && p.kind !== "year" ? vsLine(cmpLabel(p.kind, p.previous_year_start, p.running), main(c), main(p.previous_year)) : ""}
      </section>
      <section class="card" id="pchart"></section>
      ${p.items.length ? `<div class="hls">
        ${highlight("longest", longest, longest ? (byTime ? duration(longest.moving_time) : distanceOf(longest.distance, p.group)) : "")}
        ${highlight("highest", highest, highest ? elevation(highest.elevation_gain) : "")}
        ${highlight("fastest", fastest, fastest ? pace(fastest.distance, fastest.moving_time, fastest.sport_type, fastest.group) : "")}
      </div>` : ""}
      <div class="acts-wrap">
        <section class="card"><h2>${esc(t("period.activities"))}</h2>
          ${p.items.length ? `<ul class="list">${p.items.map(activityRow).join("")}</ul>` : `<p class="muted">${esc(t("period.empty"))}</p>`}</section>
        <div class="side" id="side"></div>
      </div>
    </div>`;
  // never wider than the screen, even if something else on the page overflowed
  $("#pchart").innerHTML = bucketChart(p, Math.min($("#pchart").clientWidth, document.documentElement.clientWidth - 32) - 30);
  if (p.items.length && window.matchMedia("(min-width: 1280px)").matches) $("#side").innerHTML = `<div class="card muted">${esc(t("act.select"))}</div>`;
  const go = async (anchor, dir = 0) => {
    const restore = keepChipScroll();
    per.anchor = anchor;
    await renderPeriod();
    restore();
    if (dir) $("#view .grid")?.classList.add(dir > 0 ? "in-right" : "in-left");
  };
  periodNav = { prev: p.prev_anchor, next: p.next_anchor, go };
  $("#prevP").onclick = () => p.prev_anchor && go(p.prev_anchor, -1);
  $("#nextP").onclick = () => p.next_anchor && go(p.next_anchor, 1);
  view.querySelectorAll("[data-group]").forEach((b) => (b.onclick = () => { per.group = b.dataset.group; go(per.anchor); }));
  view.querySelectorAll(".acts-wrap .list li, .hl").forEach((el) => (el.onclick = () => showDetail(+el.dataset.id)));
  revealChip();
}

// ---------- running records by distance ----------

async function renderRecords() {
  const view = $("#view");
  const { distances } = await api("GET", "/api/records");
  detailPool = distances.flatMap((d) => [...d.top, ...d.per_year, d.best_recent].filter(Boolean));
  const run = (a, big) => `<button class="rec-run${big ? " big" : ""}" data-id="${a.id}">
      <span class="t num">${duration(a.elapsed_time)}</span>
      <span class="m">${pace(a.distance, a.elapsed_time, a.sport_type, a.group)} · ${esc(date(a.start_date_local))}</span>
      ${big ? `<span class="m">${distanceOf(a.distance, a.group, 2)} · ${esc(t("rec.moving", { time: duration(a.moving_time) }))}</span>
        <span class="m">${icon(a.sport_type)} ${esc(a.name)}</span>` : ""}
    </button>`;
  view.innerHTML = `<h1>${esc(t("rec.title"))}</h1>
    <p class="muted" style="margin-top:-6px;font-size:14px">${esc(t("rec.note"))}</p>
    <div class="acts-wrap">
      <div class="records">${distances.length ? distances.map((d) => `
        <section class="card rec">
          <div class="rec-head"><h3>${esc(t(`rec.${d.key}`))}</h3><span class="muted">${esc(t("count.run", { n: d.count }))}</span></div>
          <div class="lbl">${esc(t("rec.best"))}</div>
          ${run(d.best, true)}
          ${d.best_recent && d.best_recent.id !== d.best.id ? `<div class="lbl">${esc(t("rec.recent"))}</div>${run(d.best_recent)}` : ""}
          ${d.per_year.length > 1 ? `<div class="lbl">${esc(t("rec.per_year"))}</div>
            <div class="years">${d.per_year.map((a) => `<button class="yr" data-id="${a.id}"><b>${a.start_date_local.slice(0, 4)}</b><span class="num">${duration(a.elapsed_time)}</span></button>`).join("")}</div>` : ""}
          ${d.top.length > 1 ? `<details><summary>${esc(t("rec.top", { n: d.top.length }))}</summary>
            <ol class="top">${d.top.map((a) => `<li><button data-id="${a.id}"><span class="num">${duration(a.elapsed_time)}</span><span class="muted">${esc(date(a.start_date_local))}</span></button></li>`).join("")}</ol></details>` : ""}
        </section>`).join("") : `<div class="card muted">${esc(t("rec.empty"))}</div>`}</div>
      <div class="side" id="side"></div>
    </div>`;
  view.querySelectorAll(".records [data-id]").forEach((el) => (el.onclick = () => showDetail(+el.dataset.id)));
  if (distances.length && window.matchMedia("(min-width: 1280px)").matches) $("#side").innerHTML = `<div class="card muted">${esc(t("act.select"))}</div>`;
}

// ---------- settings ----------

function renderSettings() {
  const s = status;
  const name = s.athlete ? [s.athlete.firstname, s.athlete.lastname].filter(Boolean).join(" ") : "";
  const last = s.sync.last_success ? new Date(s.sync.last_success * 1000).toLocaleString(lang) : t("set.never");
  $("#view").innerHTML = `<h1>${esc(t("set.title"))}</h1>
    <div class="grid" style="max-width:640px">
      <section class="card">
        <label for="lang">${esc(t("set.language"))}</label>
        <select id="lang"><option value="en">English</option><option value="pl">Polski</option></select>
        <label for="units">${esc(t("set.units"))}</label>
        <select id="units"><option value="metric">${esc(t("set.metric"))}</option><option value="imperial">${esc(t("set.imperial"))}</option></select>
        <label for="defGroup">${esc(t("set.default_group"))}</label>
        <select id="defGroup"><option value="auto">${esc(t("set.group_auto"))}</option>
          ${[...GROUP_ORDER, "all"].map((g) => `<option value="${g}">${esc(t(`group.${g}`))}</option>`).join("")}</select>
      </section>
      <section class="card">
        <h3>${esc(t("set.connection"))}</h3>
        ${s.mode === "strava" ? `<p>${esc(t("set.athlete", { name }))}<br><span class="muted">${esc(t("set.last_sync", { when: last }))}</span></p>
          <button id="syncNow">${esc(t("set.sync_now"))}</button>` : `<p>${esc(t(s.mode === "archive" ? "set.archive_mode" : "set.demo_active"))}</p>`}
        <div style="margin-top:14px"><button class="danger" id="reset">${esc(t(s.mode === "demo" ? "set.reset_demo" : "set.reset"))}</button></div>
      </section>
      <section class="card">
        <h3>${esc(t("set.import"))}</h3>
        <p class="muted" style="font-size:14px">${esc(t("set.import_hint"))}</p>
        ${s.last_import ? `<p class="muted" style="font-size:14px">${esc(t("set.last_import", { when: new Date(s.last_import.at * 1000).toLocaleString(lang), n: s.last_import.count }))}</p>` : ""}
        ${uploadWidget()}
      </section>
      <section class="card">
        <h3>${esc(t("set.about"))}</h3>
        <p class="muted">${esc(t("set.version", { version: s.version }))} · MIT · <span>${esc(t("powered"))}</span></p>
      </section>
    </div>`;
  $("#lang").value = lang;
  $("#units").value = units;
  $("#defGroup").value = s.settings.default_group || "auto";
  $("#defGroup").onchange = async (e) => {
    await api("PUT", "/api/settings", { default_group: e.target.value });
    status.settings.default_group = e.target.value;
    dashGroup = null;
  };
  $("#lang").onchange = async (e) => { await api("PUT", "/api/settings", { language: e.target.value }); await loadLanguage(e.target.value); renderSettings(); };
  $("#units").onchange = async (e) => { await api("PUT", "/api/settings", { units: e.target.value }); units = e.target.value; };
  $("#reset").onclick = () => resetAll(s.mode !== "demo");
  bindUpload(async () => { status = await api("GET", "/api/status"); dashGroup = null; acts = { ...acts, groups: {} }; route(); });
  if ($("#syncNow")) $("#syncNow").onclick = async () => { await api("POST", "/api/sync"); status = await api("GET", "/api/status"); status.sync.running = true; renderBanner(); };
}

async function resetAll(confirmFirst = false) {
  dashGroup = null;
  acts = { ...acts, group: "all", groups: {} };
  if (confirmFirst === true && !confirm(t("set.reset_confirm"))) return;
  await api("POST", "/api/reset");
  location.hash = "";
  boot();
}

boot();
