// Trailbook frontend: no framework, one module. Views: setup wizard, dashboard, activities, settings.
import { asDate, decodePolyline, duration, esc, hours, mmss, parseDuration, parseNumber } from "./format.js";

const $ = (sel, root = document) => root.querySelector(sel);

let status = null;
let strings = {};
let lang = "en";
let units = "metric";

// ---------- i18n ----------

const PROGRAM_KEYS = ["set.version", "garmin.unavailable", "setup.howto.name"];

async function loadLanguage(code) {
  lang = code;
  strings = await (await fetch(`/static/i18n/${code}.json?v=${document.documentElement.dataset.version}`)).json();
  // an instance with its own name (TRAILBOOK_NAME) uses it in the texts – except where the program is meant
  const name = document.documentElement.dataset.name;
  if (name && name !== "Trailbook") {
    for (const [key, text] of Object.entries(strings)) {
      if (!PROGRAM_KEYS.includes(key)) strings[key] = text.replaceAll("Trailbook", name);
    }
  }
  document.documentElement.lang = code;
  document.querySelectorAll("[data-i18n]").forEach((el) => (el.textContent = t(el.dataset.i18n)));
}
// a count of exactly one uses the "<key>.one" text when there is one ("1 run", "za 1 dzień")
function t(key, vars = {}) {
  const text = (vars.n === 1 && strings[`${key}.one`]) || strings[key] || key;
  return text.replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");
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
const SPEED_SPORTS = new Set(["Ride", "GravelRide", "MountainBikeRide", "EBikeRide", "VirtualRide", "Velomobile", "Handcycle", "InlineSkate", "NordicSki", "AlpineSki", "BackcountrySki", "Kayaking", "Rowing", "Canoeing"]);
// running and walking get a pace (min/km), swimming min/100 m, wheels and skis a speed (km/h)
function pace(metres, seconds, sport, group) {
  if (!metres || !seconds) return "–";
  if (group === "swim") return units === "imperial" ? `${mmss(seconds / (metres * 1.09361 / 100))} /100 yd` : `${mmss(seconds / (metres / 100))} /100 m`;
  if (group === "ride" || SPEED_SPORTS.has(sport)) {
    const kmh = metres / 1000 / (seconds / 3600);
    return units === "imperial" ? `${nf(kmh / KM_PER_MI)} mph` : `${nf(kmh)} km/h`;
  }
  const per = units === "imperial" ? seconds / (metres / 1000 / KM_PER_MI) : seconds / (metres / 1000);
  return `${mmss(per)} /${units === "imperial" ? "mi" : "km"}`;
}
const date = (iso, opts = { day: "numeric", month: "short", year: "numeric" }) => asDate(iso).toLocaleDateString(lang, opts);
const dateTime = (iso) => asDate(iso).toLocaleString(lang, { weekday: "short", day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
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
  if (!res.ok) throw Object.assign(new Error(`HTTP ${res.status}`), { status: res.status, body: await res.json().catch(() => null) });
  return res.json();
}

// Data for the view on screen. When the user moves on (or changes a filter) before it arrives, it is
// dropped instead of drawn over the newer view: the request rejects with { stale: true }, which nobody
// reports.
let navSeq = 0;
async function viewApi(url, seq = navSeq) {
  const data = await api("GET", url);
  if (seq !== navSeq) throw Object.assign(new Error("stale"), { stale: true });
  return data;
}
window.addEventListener("unhandledrejection", (e) => { if (e.reason?.stale) e.preventDefault(); });

// ---------- release notes, opened from the version (sidebar, Settings) ----------

// CHANGELOG.md (Keep a Changelog): "## [version] - date", "### Added", "- " items with indented continuation
// lines. The link references at the end and versions with nothing under them (Unreleased) are left out.
function changelogHtml(md) {
  const inline = (s) => esc(s).replace(/`(.+?)`/g, "<code>$1</code>").replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
  const out = [];
  let item = null, list = false, started = false;
  const flush = () => { if (item !== null) { out.push(`<li>${inline(item)}</li>`); item = null; } };
  const close = () => { flush(); if (list) { out.push("</ul>"); list = false; } };
  for (const line of md.split("\n")) {
    if (line.startsWith("## ")) { close(); started = true; out.push(`<h3>${inline(line.slice(3).replace(/^\[(.+?)\]/, "$1"))}</h3>`); }
    else if (!started || /^\[.+\]:/.test(line)) continue;
    else if (line.startsWith("### ")) { close(); out.push(`<h4>${inline(line.slice(4))}</h4>`); }
    else if (line.startsWith("- ")) { flush(); if (!list) { out.push("<ul>"); list = true; } item = line.slice(2); }
    else if (/^\s+\S/.test(line) && item !== null) item += ` ${line.trim()}`;
    else if (line.trim()) { close(); out.push(`<p>${inline(line.trim())}</p>`); }
  }
  close();
  return out.join("").replace(/<h3>[^<]*<\/h3>(?=<h3>|$)/g, "");
}

async function openChangelog() {
  const dlg = document.createElement("dialog");
  dlg.className = "manual-dialog changelog-dialog";
  dlg.innerHTML = `<div class="clog-head"><h2>${esc(t("changelog.title"))}</h2><button id="clogClose">${esc(t("act.close"))}</button></div>
    <div class="changelog" id="clog"><p class="muted">${esc(t("changelog.loading"))}</p></div>`;
  document.body.append(dlg);
  dlg.addEventListener("close", () => dlg.remove());
  dlg.onclick = (e) => { if (e.target === dlg) dlg.close(); }; // a click on the backdrop
  $("#clogClose", dlg).onclick = () => dlg.close();
  dlg.showModal();
  try {
    const { text } = await api("GET", "/api/changelog");
    $("#clog", dlg).innerHTML = changelogHtml(text);
  } catch {
    $("#clog", dlg).innerHTML = `<p class="muted">${esc(t("changelog.missing"))}</p>`;
  }
}
document.addEventListener("click", (e) => { if (e.target.closest("[data-changelog]")) openChangelog(); });

// ---------- boot and routing ----------

async function boot() {
  try {
    status = await api("GET", "/api/status");
  } catch {
    document.body.innerHTML = `<div class="setup"><p>${esc(t("error.offline"))}</p></div>`;
    return;
  }
  units = status.settings.units || "metric";
  applyTheme(status.settings.theme);
  applyNavOrder(status.settings.nav_order); // before loadLanguage: it translates the copies in "more" too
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
  if (history.state?.detail) history.back(); // the view is drawn again without the details: drop their step
  const [view, ...rest] = (location.hash || "#dashboard").slice(1).split("/");
  if (view === "period") readPeriodHash(rest);
  if (view === "year") {
    reviewYear = rest[0] === "all" ? "all" : /^\d{4}$/.test(rest[0] || "") ? +rest[0] : new Date().getFullYear();
    reviewGroup = [...GROUP_ORDER, "all"].includes(rest[1]) ? rest[1] : "all";
  }
  if (view === "recap") {
    // the previous year until the current one is nearly over: a recap is made at the turn of the year
    const now = new Date();
    recapYear = /^\d{4}$/.test(rest[0] || "") ? +rest[0] : now.getMonth() === 11 ? now.getFullYear() : now.getFullYear() - 1;
    const picked = (rest[1] || "").split(",").filter((g) => [...GROUP_ORDER, "all"].includes(g));
    recapGroup = picked.length ? (picked.includes("all") ? "all" : GROUP_ORDER.filter((g) => picked.includes(g)).join(",")) : null;
  }
  document.querySelectorAll(".nav a").forEach((a) => a.classList.toggle("on", a.dataset.view === (["period", "year", "recap"].includes(view) ? "dashboard" : ["races", "form", "goals", "weight"].includes(view) ? "records" : view)));
  toggleNavMore(false);
  $("#navMoreBtn").classList.toggle("on", !!$("#navMore a.on"));
  // Strava's API terms ask for the attribution where its API data is shown; an archive or Garmin needs none
  $("#poweredBy").hidden = status.mode !== "strava";
  renderBanner(notice);
  const seq = ++navSeq;
  const render = { dashboard: renderDashboard, activities: renderActivities, settings: renderSettings, period: renderPeriod, records: renderRecords, map: renderMap, courses: renderCourses, year: renderYear, recap: renderRecap,
    races: () => renderRaces(/^\d+$/.test(rest[0] || "") ? +rest[0] : null), form: renderForm, goals: renderGoals, weight: renderWeight, plan: renderPlan }[view] || renderDashboard;
  let rendering;
  try { rendering = render(); } catch (err) { rendering = Promise.reject(err); } // drawn at once, as before
  Promise.resolve(rendering).catch((err) => {
    if (err?.stale || seq !== navSeq) return;
    console.error(err);
    $("#view").innerHTML = `<div class="card load-error"><p>${esc(t(err?.status ? "error.load" : "error.offline"))}</p>
      <button class="primary" id="retryView">${esc(t("error.retry"))}</button></div>`;
    $("#retryView").onclick = () => route();
  });
}
window.addEventListener("hashchange", () => route());

// a saved order of keys: the saved known ones first, then the rest in their default order (new tabs or
// blocks added in a later version show up instead of disappearing)
const ordered = (defaults, saved) => [...(saved || []).filter((k) => defaults.includes(k)), ...defaults.filter((k) => !(saved || []).includes(k))];

// Phones: the bottom bar holds the first NAV_BAR tabs and a "more" button that opens the rest above it.
// The extra tabs are copies of the sidebar links (hidden in the bar by CSS), so route() marks them too.
const NAV_BAR = 5;
const NAV_VIEWS = [...document.querySelectorAll(".nav > a[data-view]")].map((a) => a.dataset.view); // as in index.html
function toggleNavMore(open) {
  const menu = $("#navMore"), btn = $("#navMoreBtn");
  if (!menu) return;
  menu.hidden = !open;
  btn.setAttribute("aria-expanded", String(open));
}
// put the menu links in the user's order and refill the "more" menu with the ones past the bar
function applyNavOrder(saved) {
  const nav = $(".nav"), btn = $("#navMoreBtn");
  for (const view of ordered(NAV_VIEWS, saved)) nav.insertBefore(nav.querySelector(`:scope > a[data-view="${view}"]`), btn);
  const extra = [...nav.querySelectorAll(":scope > a")].slice(NAV_BAR);
  $("#navMore").replaceChildren(...extra.map((a) => a.cloneNode(true)));
  btn.hidden = !extra.length;
}
(function setupNavMore() {
  $("#navMoreBtn").onclick = (e) => { e.stopPropagation(); toggleNavMore($("#navMore").hidden); };
  $("#navMore").addEventListener("click", () => toggleNavMore(false)); // the same tab: hashchange does not fire
  document.addEventListener("click", (e) => { if (!e.target.closest("#navMore")) toggleNavMore(false); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") toggleNavMore(false); });
})();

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
  } else if (status.garmin?.running) {
    html = esc(t("garmin.running"));
  } else if (status.tracks?.running) {
    html = esc(t("tracks.running", { done: status.tracks.done, total: status.tracks.total }));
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
  const busy = () => status.sync.running || status.tracks?.running || status.garmin?.running;
  if (busy() || notice?.text === t("sync.connected")) {
    pollTimer = setTimeout(async () => {
      const wasRunning = busy();
      status = await api("GET", "/api/status");
      if (wasRunning && !busy()) route(); else renderBanner();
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
        msg.textContent = [t("import.done", { n: body.imported }),
          body.manual_removed ? t("import.manual_removed", { n: body.manual_removed }) : "",
          body.races_moved ? t("import.races_moved", { n: body.races_moved }) : ""].filter(Boolean).join(" ");
        setTimeout(onDone, body.manual_removed ? 3500 : 900);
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
  const s = { ...status.setup, garmin_available: status.garmin?.available };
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
    ${s.garmin_available ? `<h2 class="option">⌚ ${esc(t("setup.garmin.title"))}</h2>
    <section class="card">${garminLoginForm(status.garmin)}</section>` : ""}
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
  bindGarminLogin(() => { location.hash = "#dashboard"; boot(); });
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
  const d = asDate(iso);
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
  // the percentages use "compared": the same days as last year's numbers (before 6:00 up to yesterday)
  const c = period.current, cmp = period.compared ?? c, p = period.previous_year, byTime = d.measure === "time";
  const parts = [esc(t(`count.${d.group}`, { n: c.count }))];
  if (!byTime) parts.push(hours(c.moving_time));
  if (!byTime && d.group !== "swim") parts.push(`↑ ${elevation(c.elevation_gain)}`);
  return `<button class="card kpi" data-period="${kind}"><div class="lbl">${esc(label)} <span aria-hidden="true">›</span></div>
    <div class="val num">${byTime ? hours(c.moving_time) : distanceOf(c.distance, d.group, 0)}</div>
    <div class="sub num">${parts.join(" · ")}</div>
    <div class="sub">${byTime ? change(cmp.moving_time, p.moving_time, kind, period.start) : change(cmp.distance, p.distance, kind, period.start)}</div>
    ${period.previous_month ? `<div class="sub">${vsLastMonth(period, byTime ? "moving_time" : "distance")}</div>` : ""}</button>`;
}
// the month tile also compares with the previous month up to the same day: "MTD vs Sep"
function vsLastMonth(period, key) {
  const prev = period.previous_month[key];
  if (!prev) return "";
  const name = new Date(period.previous_month_start).toLocaleDateString(lang, { month: "short" }).replace(".", "");
  return `${pctSpan((period.compared ?? period.current)[key], prev)} ${esc(`${TO_DATE.month} ${t("cmp.vs")} ${name}`)}`;
}
// climbing per distance: m/km, or ft/mi in imperial units
const climbRate = (elev, dist) => (units === "imperial" ? `${nf((elev * 3.28084) / (dist / 1000 / KM_PER_MI), 0)} ft/mi` : `${nf(elev / (dist / 1000), 0)} m/km`);
// the weekly chart can show elevation gain instead of distance where climbing means something
const hasClimb = (d) => d.measure === "distance" && d.group !== "swim";
let weeklyMetric = (() => { try { return localStorage.getItem("trailbook.weeklyMetric") || "distance"; } catch { return "distance"; } })();

// drawn in the real width of its place, so the labels keep their size on a phone
function weeklyChart(weeks, d, W) {
  const byTime = d.measure === "time", byClimb = hasClimb(d) && weeklyMetric === "elevation";
  // value shown on the bar: km (mi), hours for time groups, km for swimming too (short labels), m (ft) of climbing
  const value = (w) => (byClimb ? w.elevation_gain * (units === "imperial" ? 3.28084 : 1)
    : byTime ? w.moving_time / 3600 : (units === "imperial" ? w.distance / KM_PER_MI : w.distance) / 1000);
  const label = (w) => (byClimb ? `${elevation(w.elevation_gain)}${w.distance ? ` · ${climbRate(w.elevation_gain, w.distance)}` : ""}`
    : byTime ? hours(w.moving_time) : distanceOf(w.distance, d.group));
  weeks = weeks.map((w) => ({ ...w, v: value(w) }));
  const H = 190, B = 22, max = Math.max(0.001, ...weeks.map((w) => w.v));
  const bw = W / weeks.length, gap = Math.min(8, bw / 5);
  const every = Math.ceil(40 / bw); // dates that fit, always the current week
  return `<svg class="bars" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${esc(t("dash.weekly"))}">${weeks.map((w, i) => {
    const h = ((H - B - 14) * w.v) / max, x = i * bw + gap / 2, y = H - B - h;
    return `<rect class="${i === weeks.length - 1 ? "now" : ""}" x="${x}" y="${y}" width="${bw - gap}" height="${Math.max(h, w.v ? 2 : 0)}" rx="3"><title>${esc(date(w.week_start, { day: "numeric", month: "short" }))}: ${label(w)}</title></rect>` +
      (w.v ? `<text x="${x + (bw - gap) / 2}" y="${y - 4}" text-anchor="middle">${nf(w.v, w.v < 10 && (byTime || d.group === "swim") ? 1 : 0)}</text>` : "") +
      ((weeks.length - 1 - i) % every === 0 ? `<text x="${x + (bw - gap) / 2}" y="${H - 6}" text-anchor="middle">${esc(date(w.week_start, { day: "numeric", month: "numeric" }))}</text>` : "");
  }).join("")}</svg>`;
}
// last 7 days against the average week of the 4 weeks before (computed on the server)
function loadTile(d) {
  const L = d.load;
  if (!L) return "";
  const main = d.measure === "time" ? "moving_time" : "distance";
  const fmt = { distance: (m) => distanceOf(m, d.group, 0), moving_time: hours, elevation_gain: (m) => `↑ ${elevation(m)}` };
  const row = (k) => {
    const ratio = L.ratios[k];
    if (ratio === undefined) return "";
    const pct = ratio === null ? "" : Math.round((ratio - 1) * 100);
    return `<div class="load-row${k === L.lead ? " lead" : ""}"><span class="k">${esc(t(k === "moving_time" ? "act.time" : k === "distance" ? "act.distance" : "act.elevation"))}</span>
      <span class="num"><b>${fmt[k](L.recent[k])}</b> <span class="muted">vs ${fmt[k](L.base[k])}</span></span>
      <span class="num pct">${pct === "" ? "" : `${pct >= 0 ? "+" : "−"}${Math.abs(pct)}%`}</span></div>`;
  };
  return `<div class="card load-tile load-${L.state}" title="${esc(t("load.note"))}">
    <div class="load-head"><span>📈 ${esc(t("load.title"))}</span><b class="load-state">${esc(t(`load.state.${L.state}`))}</b></div>
    ${row(main)}${row("elevation_gain")}
    <div class="sub">${esc(t("load.base", { n: L.base_weeks }))}</div></div>`;
}

function activityRow(a) {
  return `<li data-id="${a.id}"><span class="type" aria-hidden="true">${icon(a.sport_type)}</span>
    <span class="main"><div class="name">${esc(a.name)}${manualMark(a)}</div><div class="meta">${[esc(date(a.start_date_local)), duration(a.moving_time), a.distance ? pace(a.distance, a.moving_time, a.sport_type, a.group) : ""].filter(Boolean).join(" · ")}</div></span>
    <span class="dist num">${a.distance ? distanceOf(a.distance, a.group) : duration(a.moving_time)}</span></li>`;
}

// under the elevation chart: the average week and climbing per km of the 11 finished weeks
function climbLine(weeks) {
  const full = weeks.slice(0, -1), elev = full.reduce((a, w) => a + w.elevation_gain, 0), dist = full.reduce((a, w) => a + w.distance, 0);
  return dist ? `<div class="muted" style="font-size:14px">${esc(t("dash.climb_avg", { value: elevation(elev / full.length), rate: climbRate(elev, dist) }))}</div>` : "";
}

let dashGroup = null; // null: the server picks the default group
const DASHBOARD_BLOCKS = ["summary", "plan", "load", "goals", "weight", "weekly", "calendar"]; // default order
const DASHBOARD_CARDS = ["load", "goals", "weight"]; // the small cards, beside the plan on wide screens
const dashWide = window.matchMedia("(min-width: 900px)");
dashWide.addEventListener("change", () => { if (["", "#", "#dashboard"].includes(location.hash)) route(); });

// Wide screens: the plan with the small cards beside it, and the charts with the recent activities beside
// them. The chosen order holds within each of these parts, and a part stands where its first block does.
function dashboardWide(keys, blocks) {
  const part = (k) => (k === "plan" || DASHBOARD_CARDS.includes(k) ? "cards" : k === "summary" ? "summary" : "charts");
  const html = (list) => keys.filter((k) => list.includes(k)).map((k) => blocks[k]).join("");
  const parts = {
    summary: blocks.summary,
    cards: `<div class="dash-cards">${blocks.plan}<div class="dash-small">${html(DASHBOARD_CARDS)}</div></div>`,
    charts: `<div class="grid dash"><div class="grid">${html(["weekly", "calendar"])}</div>${blocks.recent}</div>`,
  };
  return [...new Set(keys.map(part))].map((k) => parts[k]).join("");
}

async function renderDashboard() {
  const view = $("#view");
  const d = await viewApi(`/api/dashboard${dashGroup ? `?group=${dashGroup}` : ""}`);
  dashGroup = d.group;
  if (!Object.keys(d.groups).length) { view.innerHTML = `<div class="card muted">${esc(t("dash.empty"))}</div>`; return; }
  const all = d.all_time, byTime = d.measure === "time";
  // the blocks below the sport chips, in the order chosen in Settings
  const blocks = {
    summary: `<div class="kpis">
        ${kpi(t("dash.week"), d.week, d, "week")}${kpi(t("dash.month"), d.month, d, "month")}${kpi(t("dash.year"), d.year, d, "year")}
        <button class="card kpi" data-period="all"><div class="lbl">${esc(t("dash.all_time"))} <span aria-hidden="true">›</span></div>
          <div class="val num">${byTime ? hours(all.moving_time) : distanceOf(all.distance, d.group, 0)}</div>
          <div class="sub num">${esc(t(`count.${d.group}`, { n: all.count }))}${byTime || d.group === "swim" ? "" : ` · ↑ ${elevation(all.elevation_gain)}`}</div>
          <div class="sub">${all.since ? esc(t("dash.since", { date: date(all.since) })) : ""}</div></button>
      </div>`,
    plan: planTile(d.plan),
    load: loadTile(d),
    goals: '<div id="goalTiles" class="goal-tiles" hidden></div>',
    weight: '<a id="weightTile" class="card goal-tile" href="#weight" hidden></a>',
    weekly: `<section class="card"><div class="weekly-head"><h2>${esc(t(byTime ? "dash.weekly_time" : hasClimb(d) && weeklyMetric === "elevation" ? "dash.weekly_elevation" : "dash.weekly"))}</h2>
          ${hasClimb(d) ? `<div class="seg">${["distance", "elevation"].map((m) => `<button class="${m === weeklyMetric ? "on" : ""}" data-wm="${m}">${m === "distance" ? (units === "imperial" ? "mi" : "km") : `↑ ${units === "imperial" ? "ft" : "m"}`}</button>`).join("")}</div>` : ""}</div>
          <div id="weeklyChart" class="weekly-chart"></div>
          ${hasClimb(d) && weeklyMetric === "elevation" ? climbLine(d.weekly) : ""}
          <div class="muted" style="font-size:14px">${esc(t("dash.streak", { n: d.streak_weeks }))}</div></section>`,
    recent: `<section class="card"><h2>${esc(t("dash.recent"))}</h2><ul class="list">${d.recent.map(activityRow).join("")}</ul></section>`,
    calendar: `<section class="card">
        <div class="cal-head"><h2>${esc(t("cal.title"))}</h2><a href="#year/${new Date().getFullYear()}">${esc(t("year.link"))} →</a></div>
        <div class="cal-scroll" id="cal"></div>${calendarLegend()}
      </section>`,
  };
  const keys = ordered(DASHBOARD_BLOCKS, status.settings.dashboard_order);
  view.innerHTML = `
    <div class="grid">
      ${groupChips(d.groups, d.group)}
      ${sourcesLine()}${garminLine()}
      ${dashWide.matches ? dashboardWide(keys, blocks) : keys.map((k) => blocks[k] + (k === "weekly" ? blocks.recent : "")).join("")}
    </div>`;
  view.querySelectorAll(".list li").forEach((li) => (li.onclick = () => openActivity(+li.dataset.id)));
  $("#weeklyChart").innerHTML = weeklyChart(d.weekly, d, Math.max(260, $("#weeklyChart").clientWidth));
  renderCalendarCard(d.group);
  renderGoalTiles();
  renderWeightTile();
  bindGarminLine(view);
  view.querySelectorAll("[data-wm]").forEach((b) => (b.onclick = () => {
    weeklyMetric = b.dataset.wm;
    try { localStorage.setItem("trailbook.weeklyMetric", weeklyMetric); } catch { /* storage blocked */ }
    renderDashboard();
  }));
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

// ---------- activities: list on phone; on wide screens weeks with days in columns, or a sortable table ----------

let actsLayout = (() => { try { return localStorage.getItem("trailbook.actsLayout") === "list" ? "list" : "weeks"; } catch { return "weeks"; } })();

// group null: the default group from the settings ("auto" shows all of them here)
let acts = { gen: 0, items: [], total: 0, sort: "date", order: "desc", group: null, groups: {}, manual: false, filter: { dist: null, place: null },
  jump: null, months: [] }; // jump: the month (YYYY-MM) the list starts at; months: those with activities
let pendingDetail = null;
let detailPool = []; // activities the detail panel can show: the activity list or the period summary

async function renderActivities() {
  const view = $("#view");
  if (!Object.keys(acts.groups).length) acts.groups = (await viewApi("/api/activities?limit=1")).groups;
  if (acts.group === null) {
    const g = status.settings.default_group;
    acts.group = g && g !== "auto" ? g : "all";
  }
  const paceLabel = { run: "act.pace", walk: "act.pace", swim: "act.pace", ride: "act.speed" }[acts.group] || "act.pace_speed";
  acts.manual = location.hash === "#activities/manual";
  const canWeeks = planWide.matches && !acts.manual;
  acts.weeks = canWeeks && actsLayout === "weeks";
  acts.sums = !acts.weeks && !acts.manual && acts.sort === "date" && acts.order === "desc" && window.matchMedia("(max-width: 899px)").matches; // the phone list by weeks
  view.innerHTML = `<div class="acts-head"><h1>${esc(t(acts.manual ? "manual.list_title" : "act.title"))}</h1>
      ${canWeeks ? `<div class="seg acts-layout">${["weeks", "list"].map((k) => `<button type="button" class="${k === actsLayout ? "on" : ""}" aria-pressed="${k === actsLayout}" data-layout="${k}">${esc(t(`act.layout.${k}`))}</button>`).join("")}</div>` : ""}
      ${canAddManual() ? `<button class="primary add-manual" id="addManual" aria-label="${esc(t("manual.add"))}"><span aria-hidden="true">+</span><span class="lbl"> ${esc(t("manual.add"))}</span></button>` : ""}</div>
    ${acts.manual ? `<p><a href="#activities">← ${esc(t("manual.show_all"))}</a></p>` : groupChips(acts.groups, acts.group) + filterBar()}
    ${acts.weeks ? `<div class="card plan-table"><table>${weekdayHead(mondayOf(new Date()))}<tbody id="actWeeks"></tbody></table></div>
    <div style="margin-top:12px"><button id="more" hidden>${esc(t("act.more"))}</button></div>` : `<div class="acts-wrap with-table">
      <div class="card">
        <ul class="list" id="actList"></ul>
        <table class="acts"><thead><tr>
          ${[["date", "act.date", ""], [null, "act.name", ""], ["distance", "act.distance", "r"], ["time", "act.time", "r"], [null, paceLabel, "r"], ["elevation", "act.elevation", "r"]]
            .map(([s, k, c]) => `<th class="${c}" ${s ? `data-sort="${s}"` : ""}>${esc(t(k))}${s === acts.sort ? (acts.order === "desc" ? " ↓" : " ↑") : ""}</th>`).join("")}
        </tr></thead><tbody id="actRows"></tbody></table>
        <div style="margin-top:12px"><button id="more" hidden>${esc(t("act.more"))}</button></div>
      </div>
      <div class="side" id="side"></div>
    </div>`}`;
  view.querySelectorAll("[data-layout]").forEach((b) => (b.onclick = () => {
    actsLayout = b.dataset.layout;
    try { localStorage.setItem("trailbook.actsLayout", actsLayout); } catch { /* storage blocked */ }
    renderActivities();
  }));
  view.querySelectorAll("th[data-sort]").forEach((th) => (th.onclick = () => {
    acts.order = acts.sort === th.dataset.sort && acts.order === "desc" ? "asc" : "desc";
    acts.sort = th.dataset.sort;
    acts.jump = null; // starting at a month only makes sense by date
    renderActivities();
  }));
  view.querySelectorAll("[data-group]").forEach((b) => (b.onclick = async () => {
    const restore = keepChipScroll();
    acts.group = b.dataset.group;
    await renderActivities();
    restore();
  }));
  revealChip();
  $("#addManual")?.addEventListener("click", () => manualForm());
  if (!acts.manual) bindFilterBar();
  acts.gen++;
  acts.items = [];
  detailPool = acts.items;
  await loadMore();
  $("#more").onclick = loadMore;
  // its week may still wait for the rest of its activities on the next page
  while (acts.weeks && acts.items.length < acts.total && acts.items.some((a) => a.id === pendingDetail) && !$(`#actWeeks [data-id="${pendingDetail}"]`)) await loadMore();
  if (!acts.weeks && window.matchMedia("(min-width: 1280px)").matches && !pendingDetail) $("#side").innerHTML = `<div class="card muted">${esc(t("act.select"))}</div>`;
  if (pendingDetail) { showDetail(pendingDetail); pendingDetail = null; }
}

async function loadMore() {
  const filter = acts.manual ? "group=all&source=manual" : `group=${acts.group}${filterQuery()}`;
  const gen = acts.gen;
  const page = await viewApi(`/api/activities?offset=${acts.items.length}&${acts.weeks ? "limit=100&sort=date&order=desc" : `limit=50&sort=${acts.sort}&order=${acts.order}`}&${filter}${acts.jump && !acts.manual ? `&until=${jumpDay()}` : ""}`);
  if (gen !== acts.gen) return; // the filter changed meanwhile: the newer list is being loaded
  acts.items.push(...page.items);
  acts.groups = page.groups;
  acts.total = page.total;
  $("#more").hidden = acts.items.length >= acts.total;
  if (page.months && !acts.manual) { acts.months = page.months; drawJump(); }
  if ($("#fCount")) $("#fCount").textContent = t("filter.count", { n: page.matching });
  if (acts.weeks) {
    // a page with no finished week (very many activities): the next one too
    if (!drawWeeks() && page.items.length && acts.items.length < acts.total) await loadMore();
    return;
  }
  if (acts.sums) drawListWeeks();
  else $("#actList").insertAdjacentHTML("beforeend", page.items.map(activityRow).join(""));
  $("#actRows").insertAdjacentHTML("beforeend", page.items.map((a) => `<tr data-id="${a.id}">
    <td>${esc(date(a.start_date_local))}</td><td class="name">${icon(a.sport_type)} ${esc(a.name)}${manualMark(a)}</td>
    <td class="r">${distanceOf(a.distance, a.group)}</td><td class="r">${duration(a.moving_time)}</td>
    <td class="r">${pace(a.distance, a.moving_time, a.sport_type, a.group)}</td><td class="r">${climb(a)}</td></tr>`).join(""));
  document.querySelectorAll("#actList li[data-id], #actRows tr").forEach((el) => (el.onclick = () => showDetail(+el.dataset.id)));
}

const isoDay = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
function mondayOf(d) {
  const m = new Date(d.getFullYear(), d.getMonth(), d.getDate(), 12);
  m.setDate(m.getDate() - ((m.getDay() + 6) % 7));
  return isoDay(m);
}

function activityCell(a) {
  const main = a.distance ? distanceOf(a.distance, a.group) : duration(a.moving_time);
  const more = a.distance ? [duration(a.moving_time), pace(a.distance, a.moving_time, a.sport_type, a.group)].filter(Boolean).join(" · ") : "";
  return `<button type="button" class="pg-item" data-id="${a.id}" aria-expanded="false" title="${esc(a.name)}">
    <span class="pg-name">${icon(a.sport_type)} ${esc(a.name)}${manualMark(a)}</span>
    <span class="pg-res num">${main}</span>${more ? `<span class="pg-meta num">${more}</span>` : ""}</button>`;
}

// The sums of a week. Kilometres of different sports do not add up: with all of them shown, those run.
function weekSums(items) {
  const sum = (list, k) => list.reduce((n, a) => n + (a[k] || 0), 0);
  const all = acts.group === "all", km = sum(all ? items.filter((a) => a.group === "run") : items, "distance");
  return { km: km ? `${all ? `${GROUP_ICON.run} ` : ""}${distanceOf(km, all ? "run" : acts.group)}` : "",
    time: hours(sum(items, "moving_time")), count: t(`count.${acts.group}`, { n: items.length }) };
}
function weekRange(start) {
  const end = weekDays(start)[6], short = { day: "numeric", month: "short" };
  return `${planDay(start, short)} – ${planDay(end, end.slice(0, 4) === isoDay(new Date()).slice(0, 4) ? short : { ...short, year: "numeric" })}`;
}

function activityWeek(start, items) {
  const days = weekDays(start), today = isoDay(new Date()), sums = weekSums(items);
  return `<tr class="pg-week${days.includes(today) ? " current" : ""}">
    <th scope="row">${esc(weekRange(start))}
      ${sums.km ? `<span class="num pg-total">${esc(sums.km)}</span>` : ""}
      <span class="num">${esc(sums.time)}</span><span class="num">${esc(sums.count)}</span></th>
    ${days.map((day) => `<td class="${day === today ? "today" : ""}"><span class="pg-day num">${esc(planDay(day, { day: "numeric", month: "short" }))}${day === today ? ` · ${esc(t("plan.state.today"))}` : ""}</span>
      ${items.filter((a) => a.start_date_local.slice(0, 10) === day).reverse().map(activityCell).join("")}</td>`).join("")}</tr>`;
}

// The loaded activities by week, newest first: [[monday, activities], …]. The oldest week waits while there
// are more pages: the rest of its activities may be on the next.
function loadedWeeks() {
  const weeks = new Map();
  for (const a of acts.items) {
    const start = mondayOf(new Date(`${a.start_date_local.slice(0, 10)}T12:00`));
    if (!weeks.has(start)) weeks.set(start, []);
    weeks.get(start).push(a);
  }
  const all = [...weeks];
  return acts.items.length < acts.total && all.length > 1 ? all.slice(0, -1) : acts.items.length < acts.total ? [] : all;
}

// both add the weeks not on the screen yet; drawWeeks says whether there were any
function drawListWeeks() {
  const list = $("#actList");
  for (const [start, items] of loadedWeeks().slice(list.querySelectorAll(".week-head").length)) {
    const sums = weekSums(items);
    list.insertAdjacentHTML("beforeend", `<li class="week-head"><b>${esc(weekRange(start))}</b>
      <span class="num">${esc([sums.km, sums.time, sums.count].filter(Boolean).join(" · "))}</span></li>${items.map(activityRow).join("")}`);
  }
}
function drawWeeks() {
  const body = $("#actWeeks"), weeks = loadedWeeks(), drawn = body.querySelectorAll(".pg-week").length;
  for (let i = drawn; i < weeks.length; i++) {
    const gap = i ? Math.round((new Date(`${weeks[i - 1][0]}T12:00`) - new Date(`${weeks[i][0]}T12:00`)) / 6048e5) - 1 : 0;
    body.insertAdjacentHTML("beforeend", (gap > 0 && !filterActive() ? `<tr class="pg-gap"><td colspan="8">${esc(t("act.weeks_empty", { n: gap }))}</td></tr>` : "") + activityWeek(...weeks[i]));
  }
  body.querySelectorAll(".pg-item").forEach((b) => (b.onclick = () => (b.getAttribute("aria-expanded") === "true" ? closeWeekDetail() : showDetail(+b.dataset.id))));
  return weeks.length > drawn;
}

// ---------- activities: jump to a month; the list starts there and goes on to the older ones ----------

// the last day of the month, or of its last week where the list is by weeks, so their sums are whole
function jumpDay() {
  const [y, m] = acts.jump.split("-").map(Number), last = new Date(y, m, 0, 12);
  return acts.weeks || acts.sums ? weekDays(mondayOf(last))[6] : isoDay(last);
}
function drawJump() {
  const box = $("#fJump");
  if (!box) return;
  const months = [...new Set([...acts.months, ...(acts.jump ? [acts.jump] : [])])].sort().reverse();
  const year = acts.jump?.slice(0, 4), focused = box.contains(document.activeElement) ? document.activeElement.id : null;
  const option = (value, text, on) => `<option value="${value}" ${on ? "selected" : ""}>${esc(text)}</option>`;
  box.innerHTML = months.length < 2 ? "" : `<label for="jYear">${esc(t("act.jump"))}</label>
    <select id="jYear">${option("", t("act.jump_latest"), !year)}${[...new Set(months.map((m) => m.slice(0, 4)))].map((y) => option(y, y, y === year)).join("")}</select>
    ${year ? `<select id="jMonth" aria-label="${esc(t("act.jump_month"))}">${months.filter((m) => m.startsWith(year)).map((m) =>
      option(m, new Date(`${m}-15T12:00`).toLocaleDateString(lang, { month: "long" }), m === acts.jump)).join("")}</select>` : ""}`;
  if (focused) $(`#${focused}`)?.focus();
  const go = async (month, id) => {
    acts.jump = month;
    acts.sort = "date";
    acts.order = "desc";
    await renderActivities();
    $(`#${id}`)?.focus({ preventScroll: true });
  };
  if ($("#jYear")) $("#jYear").onchange = (e) => go(months.find((m) => e.target.value && m.startsWith(e.target.value)) || null, "jYear");
  if ($("#jMonth")) $("#jMonth").onchange = (e) => go(e.target.value, "jMonth");
}

function closeWeekDetail() {
  $("#actWeeks .pg-detail")?.remove();
  document.querySelectorAll('#actWeeks [aria-expanded="true"]').forEach((b) => b.setAttribute("aria-expanded", "false"));
}
// the place for the details: a row of its own under the week of the activity
function openWeekDetail(id) {
  closeWeekDetail();
  const cell = $(`#actWeeks [data-id="${id}"]`);
  if (!cell) return false;
  cell.setAttribute("aria-expanded", "true");
  const row = cell.closest("tr");
  row.insertAdjacentHTML("afterend", '<tr class="pg-detail"><td colspan="8"><div id="side"></div></td></tr>');
  // the map and the extras come later: make room for them now
  if (row.getBoundingClientRect().bottom + 560 > window.innerHeight) row.scrollIntoView({ block: "start" });
  return true;
}

// ---------- activities filter: about this distance, starting at home or at a pin put on the map ----------

const PLACE_RADIUS = 300; // metres around the pin where a route has to start
// "about 7 km" = 6.65–7.35 km by default; the tolerance can be changed and is kept in the browser
const DIST_TOLERANCES = [5, 10, 15, 20, 30];
let distTolerance = (() => {
  try { const v = +localStorage.getItem("trailbook.distTolerance"); return DIST_TOLERANCES.includes(v) ? v : 5; } catch { return 5; }
})();
const samePlace = (a, b) => !!a && !!b && a.lat === b.lat && a.lon === b.lon;
const filterActive = () => acts.filter.dist !== null || acts.filter.place !== null;

function filterBar() {
  const f = acts.filter, home = status.settings.home, atHome = samePlace(f.place, home), pinned = !!f.place && !atHome;
  return `<div class="acts-filter">
    <label class="dist">${esc(t("filter.distance"))}
      <input id="fDist" inputmode="decimal" autocomplete="off" value="${f.dist === null ? "" : esc(String(f.dist).replace(".", lang === "pl" ? "," : "."))}">
      ${units === "imperial" ? "mi" : "km"}</label>
    <select id="fTol" class="tol" aria-label="${esc(t("filter.tolerance"))}" title="${esc(t("filter.tolerance"))}">${DIST_TOLERANCES.map((v) =>
      `<option value="${v}" ${v === distTolerance ? "selected" : ""}>${esc(t("filter.distance_hint", { pct: v }))}</option>`).join("")}</select>
    ${home ? `<button class="chip ${atHome ? "on" : ""}" id="fHome" aria-pressed="${atHome}"><span aria-hidden="true">🏠</span> ${esc(t("filter.home"))}</button>` : ""}
    <button class="chip ${pinned ? "on" : ""}" id="fPlace" aria-pressed="${pinned}"><span aria-hidden="true">📍</span> ${esc(t(home ? "filter.place" : "filter.place_or_home"))}</button>
    <span class="jump" id="fJump"></span>
    <span class="muted num" id="fCount" ${filterActive() ? "" : "hidden"}></span>
    <button class="link" id="fClear" ${filterActive() ? "" : "hidden"}>${esc(t("filter.clear"))}</button>
  </div>`;
}

function filterQuery() {
  const f = acts.filter, parts = [];
  if (f.dist !== null) {
    const m = f.dist * 1000 * (units === "imperial" ? KM_PER_MI : 1);
    parts.push(`min_distance=${Math.round(m * (1 - distTolerance / 100))}&max_distance=${Math.round(m * (1 + distTolerance / 100))}`);
  }
  if (f.place) parts.push(`near=${f.place.lat},${f.place.lon}&radius=${PLACE_RADIUS}`);
  return parts.map((q) => `&${q}`).join("");
}

// only the list again, so the distance field keeps its focus
async function reloadList() {
  acts.gen++;
  $("#fCount").hidden = $("#fClear").hidden = !filterActive();
  for (const el of document.querySelectorAll("#actList, #actRows, #actWeeks")) el.innerHTML = "";
  acts.items = [];
  detailPool = acts.items;
  await loadMore();
}

function bindFilterBar() {
  drawJump();
  let timer = null;
  $("#fDist").oninput = (e) => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      const v = parseNumber(e.target.value);
      acts.filter.dist = v > 0 ? v : null;
      reloadList();
    }, 400);
  };
  $("#fTol").onchange = (e) => {
    distTolerance = +e.target.value;
    try { localStorage.setItem("trailbook.distTolerance", String(distTolerance)); } catch { /* storage blocked */ }
    if (acts.filter.dist !== null) reloadList();
  };
  $("#fHome")?.addEventListener("click", () => {
    acts.filter.place = samePlace(acts.filter.place, status.settings.home) ? null : status.settings.home;
    renderActivities();
  });
  $("#fPlace").onclick = pickPlace;
  $("#fClear").onclick = () => { acts.filter = { dist: null, place: null }; renderActivities(); };
}

// a map to put the pin on; it can be kept as home, which then has its own button
async function pickPlace() {
  const L = await loadLeaflet();
  const home = status.settings.home;
  let pin = acts.filter.place || home;
  const dlg = document.createElement("dialog");
  dlg.className = "manual-dialog place-dialog";
  dlg.innerHTML = `<form method="dialog">
    <h2>${esc(t("filter.pick_title"))}</h2>
    <p class="muted hint">${esc(t("filter.pick_hint", { m: PLACE_RADIUS }))}</p>
    <div id="pickMap" class="pick-map"></div>
    <label class="goal-dash" style="margin-top:10px"><input type="checkbox" id="pickHome" ${home ? "" : "checked"}> ${esc(t(home ? "filter.replace_home" : "filter.save_home"))}</label>
    <div class="dialog-buttons"><button type="button" id="pickCancel">${esc(t("manual.cancel"))}</button>
      <button class="primary" id="pickOk" ${pin ? "" : "disabled"}>${esc(t("filter.apply"))}</button></div>
  </form>`;
  document.body.append(dlg);
  dlg.addEventListener("close", () => { map.remove(); dlg.remove(); });
  $("#pickCancel", dlg).onclick = () => dlg.close();
  dlg.showModal();
  const map = baseMap(L, $("#pickMap", dlg));
  let marker = null, circle = null;
  const put = (lat, lon) => {
    pin = { lat: +lat.toFixed(6), lon: +lon.toFixed(6) };
    if (marker) { marker.setLatLng([pin.lat, pin.lon]); circle.setLatLng([pin.lat, pin.lon]); }
    else {
      circle = L.circle([pin.lat, pin.lon], { radius: PLACE_RADIUS, color: ROUTE_COLOR, weight: 1, fillOpacity: 0.12 }).addTo(map);
      marker = L.circleMarker([pin.lat, pin.lon], { radius: 7, color: "#fff", weight: 2, fillColor: ROUTE_COLOR, fillOpacity: 1 }).addTo(map);
    }
    $("#pickOk", dlg).disabled = false;
  };
  map.on("click", (e) => put(e.latlng.lat, e.latlng.lng));
  $("form", dlg).onsubmit = async (e) => {
    e.preventDefault();
    if (!pin) return;
    if ($("#pickHome", dlg).checked) {
      await api("PUT", "/api/settings", { home: pin });
      status.settings.home = pin;
    }
    acts.filter.place = pin;
    dlg.close();
    renderActivities();
  };
  setTimeout(() => dlg.open && map.invalidateSize(), 0);
  if (pin) {
    map.setView([pin.lat, pin.lon], 15);
    put(pin.lat, pin.lon);
  } else {
    // nothing picked yet: where most activities start
    map.setView([50, 15], 4);
    const data = await api("GET", "/api/heatmap?group=all");
    const bounds = homeBounds(data.routes.map((r) => decodePolyline(r.p)));
    if (bounds && dlg.open) map.fitBounds(bounds);
  }
}

// Details that cover the view (phones, narrow windows) are a step in the history, so "back" closes them
// and the view below stays as it was. The address does not change; the step is marked in history.state.
const detailCovers = () => { const el = $("#side .detail"); return !!el && getComputedStyle(el).position === "fixed"; };
window.addEventListener("popstate", (e) => {
  if (e.state?.detail) showDetail(e.state.detail); // "forward"
  else if (detailCovers()) hideDetail();
});

// an activity picked outside the lists: over the current view on a phone, in Activities on a wide screen
async function openActivity(id) {
  if (planWide.matches) { location.hash = "#activities"; pendingDetail = id; return; }
  const seq = navSeq;
  let a = null;
  try { a = await fullActivity({ id }); } catch { /* Activities says what is wrong */ }
  if (seq !== navSeq) return; // the user moved on meanwhile
  if (!a) { location.hash = "#activities"; return; }
  if (!$("#side")) $("#view").insertAdjacentHTML("beforeend", '<div class="acts-wrap"><div class="side" id="side"></div></div>');
  detailPool = [a];
  showDetail(id);
}

async function showDetail(id, { noMap = false } = {}) {
  const a = detailPool.find((x) => x.id === id);
  if (!a || ($("#actWeeks") && !openWeekDetail(id)) || !$("#side")) return;
  document.querySelectorAll("#actRows tr").forEach((tr) => tr.classList.toggle("on", +tr.dataset.id === id));
  const hr = !a.average_heartrate ? "" : a.max_heartrate ? t("act.avg_max", { avg: Math.round(a.average_heartrate), max: Math.round(a.max_heartrate) })
    : t("act.avg", { avg: Math.round(a.average_heartrate) });
  // only the tiles that mean something for this activity (a workout has no distance or pace)
  const tiles = [
    a.distance ? [distanceOf(a.distance, a.group, 2), "act.distance"] : null,
    [duration(a.moving_time), "act.time"],
    a.distance ? [pace(a.distance, a.moving_time, a.sport_type, a.group), a.group === "ride" || SPEED_SPORTS.has(a.sport_type) ? "act.speed" : "act.pace"] : null,
    a.distance && a.group !== "swim" && (a.elevation_gain || a.source !== "manual") ? [elevation(a.elevation_gain), "act.elevation"] : null,
    hr ? [hr, "act.heartrate"] : null,
  ].filter(Boolean);
  $("#side").innerHTML = `<div class="detail card" role="dialog" aria-label="${esc(a.name)}">
    <button class="close" id="closeDetail">${esc(t("act.close"))}</button>
    <div class="muted">${icon(a.sport_type)} ${esc(dateTime(a.start_date_local))}</div>
    <h2 style="color:var(--text);font-size:20px;margin-top:6px">${esc(a.name)}</h2>
    <div class="stats num">${tiles.map(([v, k], i) =>
      `<div${i === tiles.length - 1 && tiles.length % 2 ? ' style="grid-column:span 2"' : ""}><b>${esc(v)}</b><span>${esc(t(k))}</span></div>`).join("")}</div>
    ${noMap || !a.distance || a.source === "manual" ? "" : '<div id="detailMap" class="detail-map" hidden></div>'}
    <div id="detailExtras" data-id="${a.id}"></div>
    ${a.distance && a.group !== "swim" ? '<div id="raceToggle" class="race-toggle"></div>' : ""}
    ${a.source === "manual" ? `<div class="manual-box"><p class="muted">✍ ${esc(t("manual.badge"))}</p>
      <button id="editManual">${esc(t("manual.edit"))}</button> <button class="danger" id="deleteManual">${esc(t("manual.delete"))}</button></div>` : ""}
    ${a.source === "strava" || a.source === "archive" ? `<a class="strava-link" href="https://www.strava.com/activities/${a.id}" target="_blank" rel="noopener">${esc(t("act.view_on_strava"))}</a>` : ""}
  </div>`;
  if (detailCovers()) history[history.state?.detail ? "replaceState" : "pushState"]({ detail: id }, "");
  if (!noMap && a.distance && a.source !== "manual") detailMap(a);
  if (a.source !== "manual") detailExtras(a);
  raceButton(a);
  $("#editManual")?.addEventListener("click", () => manualForm(a));
  $("#deleteManual")?.addEventListener("click", async () => {
    if (!confirm(t("manual.delete_confirm"))) return;
    await api("DELETE", `/api/activities/manual/${a.id}`);
    await afterManualChange();
  });
  setTimeout(() => heatMap?.invalidateSize(), 0); // on the map view the details column narrows the map
  $("#closeDetail").onclick = (e) => {
    if (history.state?.detail) {
      e.currentTarget.disabled = true; // a second tap would leave the view
      history.back(); // popstate closes it
      return;
    }
    if ($("#actWeeks")) {
      const cell = $(`#actWeeks [data-id="${id}"]`);
      closeWeekDetail();
      cell?.focus();
      return;
    }
    hideDetail();
  };
}

function hideDetail() {
  if (picked) { picked.setStyle(routeStyle); picked = null; }
  setTimeout(() => heatMap?.invalidateSize(), 0);
  // on the map the column disappears so the map takes the width back; elsewhere a hint takes its place
  const hint = window.matchMedia("(min-width: 1280px)").matches && !location.hash.startsWith("#map");
  $("#side").innerHTML = hint ? `<div class="card muted">${esc(t("act.select"))}</div>` : "";
  document.querySelectorAll("#actRows tr.on").forEach((tr) => tr.classList.remove("on"));
}

// ---------- activities added by hand (archive mode: between two imports of the Strava archive) ----------

const MANUAL_TYPES = ["Run", "TrailRun", "Walk", "Hike", "Ride", "Swim", "Workout"];
const canAddManual = () => ["archive", "garmin"].includes(status.mode);
const manualMark = (a) => (a.source === "manual" ? ` <span class="manual-mark" title="${esc(t("manual.marker"))}">✍</span>` : "");
const sportLabel = (type) => { const s = t(`sport.${type}`); return s[0].toUpperCase() + s.slice(1); };
// a name like Strava gives: "Morning Run", "Poranny bieg" (Polish adjectives follow the noun's gender)
function defaultName(type, time, day = null, metres = 0) {
  if (isParkrun(type, time, day, metres)) return "parkrun";
  const h = +time.slice(0, 2);
  const part = h >= 5 && h < 12 ? "morning" : h >= 12 && h < 17 ? "afternoon" : h >= 17 && h < 22 ? "evening" : "night";
  const gender = strings[`sport.${type}.g`] || "m";
  const name = t(`daypart.${part}.${gender}`, { sport: t(`sport.${type}`) });
  return name[0].toUpperCase() + name.slice(1);
}
// a run of about 5 km on a Saturday around 9:00 is most likely a parkrun
function isParkrun(type, time, day, metres) {
  if (!["Run", "TrailRun"].includes(type) || !day || Math.abs(metres - 5000) > 250) return false;
  const minutes = +time.slice(0, 2) * 60 + +time.slice(3, 5);
  return new Date(`${day}T12:00`).getDay() === 6 && Math.abs(minutes - 9 * 60) <= 30;
}
const pad = (n) => String(n).padStart(2, "0");
const inUnits = (m, digits) => +(units === "imperial" ? m / 1000 / KM_PER_MI : m / 1000).toFixed(digits);

function manualForm(a = null) {
  const now = new Date();
  const local = a ? a.start_date_local : `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}T${pad(now.getHours())}:${pad(now.getMinutes())}`;
  const swimUnit = () => ($("#mSport").value === "Swim" ? (units === "imperial" ? "yd" : "m") : units === "imperial" ? "mi" : "km");
  const distValue = !a || !a.distance ? "" : (a.group === "swim" ? Math.round(units === "imperial" ? a.distance * 1.09361 : a.distance) : inUnits(a.distance, 2))
    .toLocaleString(lang, { maximumFractionDigits: 2, useGrouping: false });
  const dlg = document.createElement("dialog");
  dlg.className = "manual-dialog";
  dlg.innerHTML = `<form method="dialog" novalidate>
    <h2>${esc(t(a ? "manual.edit_title" : "manual.new"))}</h2>
    <label for="mSport">${esc(t("manual.sport"))}</label>
    <select id="mSport">${MANUAL_TYPES.map((s) => `<option value="${s}">${icon(s)} ${esc(sportLabel(s))}</option>`).join("")}</select>
    <label for="mWhen">${esc(t("manual.when"))}</label>
    <input id="mWhen" type="datetime-local" required value="${local.slice(0, 16)}">
    <div class="row2">
      <div><label for="mDist" id="mDistLbl"></label><input id="mDist" inputmode="decimal" autocomplete="off" value="${distValue}"></div>
      <div><label for="mDur">${esc(t("manual.duration"))}</label><input id="mDur" inputmode="numeric" autocomplete="off" placeholder="${esc(t("manual.duration_hint"))}" value="${a ? duration(a.moving_time) : ""}"></div>
    </div>
    <details ${a && (a.elevation_gain || a.average_heartrate) ? "open" : ""}><summary>${esc(t("manual.more"))}</summary>
      <label for="mName">${esc(t("manual.name"))}</label><input id="mName" maxlength="120" autocomplete="off">
      <label for="mElev">${esc(t("manual.elevation", { unit: units === "imperial" ? "ft" : "m" }))}</label>
      <input id="mElev" inputmode="numeric" autocomplete="off" value="${a?.elevation_gain ? Math.round(units === "imperial" ? a.elevation_gain * 3.28084 : a.elevation_gain) : ""}">
      <div class="row2">
        <div><label for="mHr">${esc(t("manual.hr_avg"))}</label><input id="mHr" inputmode="numeric" autocomplete="off" value="${a?.average_heartrate ? Math.round(a.average_heartrate) : ""}"></div>
        <div><label for="mHrMax">${esc(t("manual.hr_max"))}</label><input id="mHrMax" inputmode="numeric" autocomplete="off" value="${a?.max_heartrate ? Math.round(a.max_heartrate) : ""}"></div>
      </div>
    </details>
    <div class="msg bad" id="mMsg" role="alert"></div>
    <div class="dialog-buttons"><button type="button" id="mCancel">${esc(t("manual.cancel"))}</button><button class="primary" id="mSave">${esc(t("manual.save"))}</button></div>
  </form>`;
  document.body.append(dlg);
  const sport = $("#mSport", dlg), name = $("#mName", dlg), when = $("#mWhen", dlg), dur = $("#mDur", dlg);
  const toMetres = (dist) => (!dist ? 0 : sport.value === "Swim" ? (units === "imperial" ? dist / 1.09361 : dist) : dist * 1000 * (units === "imperial" ? KM_PER_MI : 1));
  sport.value = a ? a.sport_type : "Run";
  if (a) name.value = a.name;
  const refresh = () => {
    $("#mDistLbl", dlg).textContent = t("manual.distance", { unit: swimUnit() });
    const value = when.value;
    name.placeholder = defaultName(sport.value, value.slice(11, 16) || "12:00", value.slice(0, 10) || null, toMetres(parseNumber($("#mDist", dlg).value)));
  };
  sport.onchange = refresh; when.oninput = refresh; when.onchange = refresh; $("#mDist", dlg).oninput = refresh;
  // a tap anywhere in the field opens the date and time picker (some browsers react only to the icon)
  when.onclick = () => { try { when.showPicker(); } catch { /* not supported: typing still works */ } };
  // phone number pads often have ";" or "," instead of ":"
  dur.oninput = () => { const v = dur.value.replace(/[;,]/g, ":"); if (v !== dur.value) dur.value = v; };
  refresh();
  dlg.addEventListener("close", () => dlg.remove());
  $("#mCancel", dlg).onclick = () => dlg.close();
  dlg.showModal();
  if (!a) $("#mDist", dlg).focus();

  $("form", dlg).onsubmit = async (e) => {
    e.preventDefault();
    const msg = $("#mMsg", dlg);
    if (!when.value) { msg.textContent = t("manual.error.date"); return; }
    const seconds = parseDuration(dur.value);
    const dist = parseNumber($("#mDist", dlg).value);
    if (dist === null ? sport.value !== "Workout" : !(dist >= 0)) { msg.textContent = t("manual.error.distance"); return; }
    if (!seconds) { msg.textContent = t("manual.error.duration"); return; }
    const metres = toMetres(dist);
    const elev = parseNumber($("#mElev", dlg).value), hr = parseNumber($("#mHr", dlg).value), hrMax = parseNumber($("#mHrMax", dlg).value);
    const body = {
      sport_type: sport.value, start: when.value.slice(0, 16),
      tz: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC", distance: metres, moving_time: seconds,
      name: name.value.trim() || name.placeholder,
      elevation_gain: elev === null ? null : units === "imperial" ? elev / 3.28084 : elev,
      average_heartrate: hr, max_heartrate: hrMax,
    };
    $("#mSave", dlg).disabled = true;
    try {
      const saved = await api(a ? "PUT" : "POST", a ? `/api/activities/manual/${a.id}` : "/api/activities/manual", body);
      dlg.close();
      await afterManualChange(saved.id);
    } catch (err) {
      $("#mSave", dlg).disabled = false;
      const code = err.body?.detail?.code;
      msg.textContent = t(code === "future" ? "manual.error.future" : "manual.error.generic");
    }
  };
}

// after adding, editing or deleting: fresh counts everywhere, the list again, the saved activity opened
async function afterManualChange(openId = null) {
  status = await api("GET", "/api/status");
  acts = { ...acts, groups: {} };
  racesCache = null;
  if (openId !== null) pendingDetail = openId;
  if (location.hash.startsWith("#activities")) {
    if (openId === null && history.state?.detail) history.back(); // the deleted activity was open
    renderActivities();
  } else location.hash = "#activities";
}

// "Archive up to 9 Oct · +3 added by hand" on the dashboard, only while there are any
function sourcesLine() {
  const src = status.sources;
  if (!src || !src.manual_count) return "";
  const until = src.archive_until ? date(src.archive_until, { day: "numeric", month: "short" }) : "–";
  return `<a class="sources-line" href="#activities/manual">✍ ${esc(t("src.line", { date: until, n: src.manual_count }))} →</a>`;
}
function sourcesCard() {
  const src = status.sources;
  if (!src || status.mode !== "archive") return "";
  const lines = [];
  if (src.archive_until) lines.push(esc(t("src.archive_until", { date: date(src.archive_until), n: src.archive_count })));
  lines.push(src.manual_count
    ? `<a href="#activities/manual">${esc(t("src.manual", { n: src.manual_count, from: date(src.manual_from, { day: "numeric", month: "short" }), to: date(src.manual_to) }))}</a>`
    : esc(t("src.manual_none")));
  return `<p style="font-size:14px">${lines.join("<br>")}</p><p class="muted" style="font-size:13px">${esc(t("src.manual_hint"))}</p>`;
}

// ---------- map: heatmap of all routes, and a small route map in activity details ----------

let leafletReady = null;
// Leaflet is only loaded when a map is shown, so the other views stay light
function loadLeaflet() {
  if (!leafletReady) {
    leafletReady = new Promise((resolve, reject) => {
      const v = document.documentElement.dataset.version;
      const css = document.createElement("link");
      css.rel = "stylesheet"; css.href = `/static/vendor/leaflet/leaflet.css?v=${v}`;
      document.head.append(css);
      const js = document.createElement("script");
      js.src = `/static/vendor/leaflet/leaflet.js?v=${v}`;
      js.onload = () => resolve(window.L); js.onerror = reject;
      document.head.append(js);
    });
  }
  return leafletReady;
}
// Map styles: the configured tiles (OpenStreetMap by default) shown grey, as they are or dark, plus a
// terrain map. Grey is the default: coloured routes stand out best on it, in light and dark theme alike.
const MAP_STYLES = {
  grey: { filter: "grayscale(1) brightness(1.04) contrast(.88)", color: "#d6336c" },
  light: { filter: "none", color: "#d6336c" },
  dark: { filter: "invert(1) hue-rotate(180deg) brightness(.85) contrast(.95)", color: "#ff5c93" },
  // no tiles at all: land, coasts and country borders drawn from Natural Earth, so routes stand out most
  // fixed colours, independent of the light/dark theme of the page (like the tile styles)
  borders: { filter: "none", color: "#d6336c", vector: { land: "#ffffff", sea: "#e8edf0", line: "#8f9aa1" } },
  borders_dark: { filter: "none", color: "#ff5c93", vector: { land: "#1e2421", sea: "#121614", line: "#5f6b65" } },
  topo: {
    filter: "none", color: "#c2255c", maxZoom: 17,
    tiles: "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
    attribution: 'Map data: &copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors, SRTM | Map style: &copy; <a href="https://opentopomap.org">OpenTopoMap</a> (CC-BY-SA)',
  },
};
function mapStyleName() {
  try { const v = localStorage.getItem("trailbook.mapStyle"); if (MAP_STYLES[v]) return v; } catch { /* storage blocked */ }
  return "grey";
}
let ROUTE_COLOR = MAP_STYLES[mapStyleName()].color;
let bordersData = null; // loaded once, only when the borders style is used
function setTiles(L, map, name) {
  const style = MAP_STYLES[name];
  if (map._trailbookTiles) map._trailbookTiles.remove();
  map._trailbookTiles = null;
  map.getPane("tilePane").style.filter = style.filter;
  map.getContainer().style.background = style.vector ? style.vector.sea : "";
  if (map._trailbookBorders) {
    map._trailbookBorders.remove();
    map._trailbookBordersRenderer.remove(); // the canvas would otherwise stay in the pane
    map._trailbookBorders = map._trailbookBordersRenderer = null;
  }
  if (style.vector) { showBorders(L, map, style.vector); return; }
  map._trailbookTiles = L.tileLayer(style.tiles || status.map.tiles, {
    attribution: style.attribution || status.map.attribution, maxZoom: style.maxZoom || 19,
    // OpenStreetMap blocks requests without a Referer, which the page's own policy (same-origin) leaves
    // out; the tile server gets the address of this instance only, never the path
    referrerPolicy: "strict-origin",
  }).addTo(map);
}
async function showBorders(L, map, colors) {
  if (!map.getPane("borders")) map.createPane("borders").style.zIndex = 250; // under the routes
  if (!bordersData) {
    bordersData = fetch(`/static/vendor/naturalearth/countries-50m.geojson?v=${document.documentElement.dataset.version}`)
      .then((r) => r.json());
  }
  const data = await bordersData;
  if (MAP_STYLES[mapStyleName()].vector !== colors || map._trailbookBorders) return; // switched away meanwhile
  map._trailbookBordersRenderer = L.canvas({ pane: "borders" });
  map._trailbookBorders = L.geoJSON(data, {
    pane: "borders", interactive: false, renderer: map._trailbookBordersRenderer,
    style: { color: colors.line, weight: 0.8, opacity: 0.8, fillColor: colors.land, fillOpacity: 1 },
    attribution: 'Borders: <a href="https://www.naturalearthdata.com">Natural Earth</a>',
  }).addTo(map);
}
function baseMap(L, el, options = {}) {
  // maxZoom on the map itself: the borders style has no tile layer that would set it
  const map = L.map(el, { preferCanvas: true, attributionControl: true, maxZoom: 19, ...options });
  setTiles(L, map, mapStyleName());
  return map;
}
// Start where most activities start ("home"): trips to the mountains or abroad would otherwise zoom the
// map out to half a continent. Starts are binned on a ~10 km grid; the densest cell and its neighbours win.
function homeBounds(lines) {
  const cells = new Map(), key = (p) => `${Math.round(p[0] * 10)},${Math.round(p[1] * 10)}`;
  for (const pts of lines) if (pts.length) cells.set(key(pts[0]), (cells.get(key(pts[0])) || 0) + 1);
  if (!cells.size) return null;
  const [best] = [...cells.entries()].reduce((m, e) => (e[1] > m[1] ? e : m));
  const [bl, bo] = best.split(",").map(Number);
  const near = lines.filter((pts) => pts.length && Math.abs(Math.round(pts[0][0] * 10) - bl) <= 1
    && Math.abs(Math.round(pts[0][1] * 10) - bo) <= 1);
  return robustBounds(near);
}
// bounds of the bulk of the points, ignoring the outermost 2 % on every side
function robustBounds(lines) {
  const lats = [], lons = [];
  for (const pts of lines) for (let i = 0; i < pts.length; i += 5) { lats.push(pts[i][0]); lons.push(pts[i][1]); }
  if (!lats.length) return null;
  lats.sort((a, b) => a - b); lons.sort((a, b) => a - b);
  const q = (arr, f) => arr[Math.min(arr.length - 1, Math.floor(arr.length * f))];
  return [[q(lats, 0.02), q(lons, 0.02)], [q(lats, 0.98), q(lons, 0.98)]];
}

let mapState = { group: "all", year: "" };

// Full screen for the map with its filters; where the browser has no element full screen (iPhone),
// the section fills the browser window instead.
function toggleMapFull() {
  const section = $("#mapSection");
  const on = !(document.fullscreenElement === section || section.classList.contains("map-window"));
  if (on && section.requestFullscreen) section.requestFullscreen().catch(() => section.classList.add("map-window"));
  else if (on) section.classList.add("map-window");
  else if (document.fullscreenElement) document.exitFullscreen();
  else section.classList.remove("map-window");
  setTimeout(fitMapHeight, 50);
}
document.addEventListener("fullscreenchange", () => setTimeout(fitMapHeight, 50));
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && $("#mapSection")?.classList.contains("map-window")) {
    $("#mapSection").classList.remove("map-window");
    setTimeout(fitMapHeight, 50);
  }
});

// the map fills the rest of the screen, above the bottom tab bar on phones
function fitMapHeight() {
  const el = $("#heatmap");
  if (!el) return;
  const section = $("#mapSection"), full = document.fullscreenElement === section || section?.classList.contains("map-window");
  const btn = $("#mapFull");
  if (btn) { btn.setAttribute("aria-pressed", String(full)); btn.querySelector("span").textContent = t(full ? "map.exit_fullscreen" : "map.fullscreen"); }
  if (full) { el.style.height = `${Math.max(300, innerHeight - el.getBoundingClientRect().top - 12)}px`; heatMap?.invalidateSize(); return; }
  const nav = document.querySelector(".nav");
  const below = getComputedStyle(nav).position === "fixed" && nav.offsetWidth === innerWidth ? nav.offsetHeight : 0;
  el.style.height = `${Math.max(300, innerHeight - el.getBoundingClientRect().top - below - 16)}px`;
  heatMap?.invalidateSize();
}
window.addEventListener("resize", fitMapHeight);
let heatMap = null, heatLayer = null, picked = null, routeStyle = null;

async function renderMap() {
  const view = $("#view");
  view.innerHTML = `<div id="mapSection" class="map-section">
    <div class="map-bar"><h1>${esc(t("map.title"))}</h1><select id="mapYear" aria-label="${esc(t("map.all_years"))}"></select>
      <select id="mapStyle" aria-label="${esc(t("map.style"))}">${Object.keys(MAP_STYLES).map((k) => `<option value="${k}">${esc(t(`map.style.${k}`))}</option>`).join("")}</select>
      <span class="muted" id="mapCount">${esc(t("map.loading"))}</span>
      <button id="mapFull" class="map-full-btn" aria-pressed="false" title="${esc(t("map.fullscreen"))}"><svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg><span>${esc(t("map.fullscreen"))}</span></button></div>
    <div id="mapChips"></div>
    <div class="card map-card"><div id="heatmap"></div><div class="side map-side" id="side"></div></div></div>`;
  const [L, data] = await Promise.all([loadLeaflet(), viewApi(`/api/heatmap?group=${mapState.group}${mapState.year ? `&year=${mapState.year}` : ""}`)]);
  if (!data.years.length) {
    $(".map-card").outerHTML = `<div class="card muted">${esc(t("map.empty"))}</div>`;
    $("#mapCount").textContent = ""; $("#mapYear").hidden = true;
    return;
  }
  heatMap = baseMap(L, $("#heatmap"));
  heatMap.on("click", () => $("#closeDetail")?.click());
  $("#mapStyle").value = mapStyleName();
  $("#mapStyle").onchange = (e) => {
    try { localStorage.setItem("trailbook.mapStyle", e.target.value); } catch { /* storage blocked */ }
    setTiles(L, heatMap, e.target.value);
    ROUTE_COLOR = MAP_STYLES[e.target.value].color;
    routeStyle = { ...routeStyle, color: ROUTE_COLOR };
    heatLayer?.eachLayer((line) => line !== picked && line.setStyle(routeStyle));
  };
  $("#mapFull").onclick = toggleMapFull;
  $("#mapYear").innerHTML = `<option value="">${esc(t("map.all_years"))}</option>` + data.years.map((y) => `<option>${y}</option>`).join("");
  $("#mapYear").value = mapState.year;
  $("#mapYear").onchange = (e) => { mapState.year = e.target.value; drawRoutes(L, true); };
  drawRoutes(L, false, data);
}

async function drawRoutes(L, keepView, data) {
  data = data || await viewApi(`/api/heatmap?group=${mapState.group}${mapState.year ? `&year=${mapState.year}` : ""}`);
  $("#mapChips").innerHTML = groupChips(data.groups, mapState.group);
  $("#mapChips").querySelectorAll("[data-group]").forEach((b) => (b.onclick = () => {
    const restore = keepChipScroll(); mapState.group = b.dataset.group; drawRoutes(L, true).then(restore);
  }));
  $("#mapCount").textContent = t("map.count", { n: data.routes.length });
  fitMapHeight(); // after the chip row is in place, it pushes the map down
  if (heatLayer) heatLayer.remove();
  picked = null;
  // one canvas for everything; overlapping translucent lines make often-used paths bright
  const renderer = L.canvas({ padding: 0.5, tolerance: 6 });
  const lines = data.routes.map((r) => decodePolyline(r.p));
  // the more routes, the fainter each line, so that a path used 500 times still looks brighter than one
  // used 5 times instead of everything merging into one solid colour
  const opacity = Math.max(0.08, Math.min(0.5, 6 / Math.sqrt(lines.length || 1)));
  const weight = lines.length > 1000 ? 2 : 2.5;
  routeStyle = { color: ROUTE_COLOR, weight, opacity };
  heatLayer = L.layerGroup(data.routes.map((r, i) => {
    const line = L.polyline(lines[i], { renderer, ...routeStyle, interactive: true });
    line.on("click", async (e) => {
      L.DomEvent.stopPropagation(e); // a click on empty map closes the details (below)
      if (picked) picked.setStyle(routeStyle);
      picked = line;
      line.setStyle({ color: ["dark", "borders_dark"].includes(mapStyleName()) ? "#7aa2ff" : "#1d4ed8", weight: 5, opacity: 1 }).bringToFront();
      const a = await api("GET", `/api/activity/${r.id}`);
      detailPool = [a];
      showDetail(a.id, { noMap: true });
      revealRoute(line);
    });
    return line;
  })).addTo(heatMap);
  if (!keepView) {
    const bounds = homeBounds(lines);
    if (bounds) heatMap.fitBounds(bounds, { padding: [20, 20] });
  }
  setTimeout(() => heatMap.invalidateSize(), 0);
  revealChip();
}

// Make a picked route visible next to the details card: move the map only when part of the route is
// off screen or under the card, so exploring the map does not make it jump around.
function revealRoute(line) {
  const card = $(".map-side"), mapEl = $("#heatmap");
  if (!card || !heatMap) return;
  const phone = getComputedStyle(card).bottom === "0px";
  const c = card.getBoundingClientRect(), m = mapEl.getBoundingClientRect();
  const pad = phone ? { tl: [16, 16], br: [16, m.bottom - c.top + 16] } : { tl: [16, 16], br: [m.right - c.left + 16, 16] };
  const nw = heatMap.containerPointToLatLng(pad.tl);
  const se = heatMap.containerPointToLatLng([m.width - pad.br[0], m.height - pad.br[1]]);
  if (!window.L.latLngBounds(nw, se).contains(line.getBounds())) {
    // pan, or zoom out if the route does not fit – never zoom in past what the user has chosen
    heatMap.flyToBounds(line.getBounds(), {
      paddingTopLeft: pad.tl, paddingBottomRight: pad.br, duration: 0.5, maxZoom: heatMap.getZoom(),
    });
  }
}

// ---------- courses: routes done again and again, and the completion index ----------

// the server groups activities into courses (same start, finish, length and way); the index is the
// largest n such that n courses were each completed n times, counted in the chosen year or in all
const courseState = { group: null, year: "", repeated: true, open: null, shown: 50 };
let courseData = null;
const COURSE_PAGE = 50;

// a tiny drawing of the route (north up), for the course list
function routeThumb(encoded, size = 46) {
  const pts = decodePolyline(encoded);
  if (pts.length < 2) return `<span class="course-thumb" aria-hidden="true"></span>`;
  const k = Math.cos((pts[0][0] * Math.PI) / 180);
  const xy = pts.map(([la, lo]) => [lo * k, -la]);
  const xs = xy.map((p) => p[0]), ys = xy.map((p) => p[1]);
  const [x0, y0] = [Math.min(...xs), Math.min(...ys)];
  const span = Math.max(Math.max(...xs) - x0, Math.max(...ys) - y0) || 1;
  const pad = 4, scale = (size - 2 * pad) / span;
  const ox = pad + (size - 2 * pad - (Math.max(...xs) - x0) * scale) / 2, oy = pad + (size - 2 * pad - (Math.max(...ys) - y0) * scale) / 2;
  const p = xy.map(([x, y]) => [ox + (x - x0) * scale, oy + (y - y0) * scale].map((v) => v.toFixed(1)));
  return `<svg class="course-thumb" viewBox="0 0 ${size} ${size}" width="${size}" height="${size}" aria-hidden="true">
    <polyline points="${p.map((q) => q.join(",")).join(" ")}" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
    <circle cx="${p[0][0]}" cy="${p[0][1]}" r="2.6" class="start"/></svg>`;
}

async function renderCourses() {
  if (courseState.group === null) {
    const g = status.settings.default_group;
    courseState.group = g && g !== "auto" ? g : "all";
  }
  $("#view").innerHTML = `<div class="map-bar"><h1>${esc(t("courses.title"))}</h1>
      <select id="courseYear" aria-label="${esc(t("map.all_years"))}"></select>
      <span class="muted" id="courseCount">${esc(t("map.loading"))}</span></div>
    <div id="courseChips"></div><div id="courseBody"></div>`;
  await loadCourses();
}

async function loadCourses() {
  const s = courseState;
  const d = await viewApi(`/api/courses?group=${s.group}${s.year ? `&year=${s.year}` : ""}`);
  if (!location.hash.startsWith("#courses")) return; // the user moved on meanwhile
  courseData = d;
  $("#courseYear").innerHTML = `<option value="">${esc(t("map.all_years"))}</option>` + d.years.map((y) => `<option>${y}</option>`).join("");
  $("#courseYear").value = s.year;
  $("#courseYear").onchange = (e) => { s.year = e.target.value; s.shown = COURSE_PAGE; loadCourses(); };
  $("#courseChips").innerHTML = groupChips(d.groups, s.group);
  $("#courseChips").querySelectorAll("[data-group]").forEach((b) => (b.onclick = () => {
    const restore = keepChipScroll(); s.group = b.dataset.group; s.shown = COURSE_PAGE; s.open = null; loadCourses().then(restore);
  }));
  revealChip();
  if (!d.years.length) {
    $("#courseCount").textContent = "";
    $("#courseYear").hidden = true;
    $("#courseBody").innerHTML = `<div class="card muted">${esc(t("map.empty"))}</div>`;
    return;
  }
  detailPool = d.courses.flatMap((c) => c.activities);
  $("#courseBody").innerHTML = `${indexCard(d)}
    <div class="acts-wrap"><div class="card">
      <label class="goal-dash course-filter"><input type="checkbox" id="onlyRepeated" ${s.repeated ? "checked" : ""}> ${esc(t("courses.only_repeated", { n: d.repeated }))}</label>
      <ul class="list courses" id="courseList"></ul>
      <div style="margin-top:12px"><button id="courseMore" hidden>${esc(t("act.more"))}</button></div>
    </div><div class="side" id="side"></div></div>`;
  $("#onlyRepeated").onchange = (e) => { s.repeated = e.target.checked; s.shown = COURSE_PAGE; drawCourseList(); };
  $("#courseMore").onclick = () => { s.shown += COURSE_PAGE; drawCourseList(); };
  drawCourseList();
}

function indexCard(d) {
  const counts = d.courses.map((c) => c.count);
  // the staircase: the most completed courses as bars, a line at the index, the next step dashed
  const bars = counts.slice(0, Math.max(d.index + 4, 8));
  const top = Math.max(d.index + 1, ...bars.slice(0, d.index + 1), 1);
  const cap = Math.min(top, (d.index + 1) * 2.5);
  const h = (v) => `${Math.max(3, (Math.min(v, cap) / cap) * 100)}%`;
  const next = d.next.missing === 0 ? "" : t("courses.next", { target: d.next.target, n: d.next.missing });
  return `<section class="card course-index">
    <div class="ci-head">
      <div class="ci-value" aria-label="${esc(t("courses.index"))} ${d.index}"><span>i</span><b class="num">${d.index}</b></div>
      <div class="ci-text"><b>${esc(d.index ? t("courses.index_line", { n: d.index }) : t("courses.index_zero"))}</b>
        <div class="muted">${esc(next)}</div>
        <div class="muted ci-help">${esc(t("courses.help"))}</div></div>
    </div>
    ${bars.length ? `<div class="ci-stairs" aria-hidden="true">
      <div class="ci-line" style="bottom:${h(d.index)}"></div>
      ${bars.map((v, i) => `<div class="ci-bar ${i < d.index ? "in" : ""}" style="height:${h(v)}" title="${v}×"></div>`).join("")}</div>` : ""}
  </section>`;
}

function drawCourseList() {
  const s = courseState, d = courseData;
  const list = d.courses.filter((c) => !s.repeated || c.count > 1);
  $("#courseCount").textContent = t("courses.count", { n: list.length });
  $("#courseList").innerHTML = list.length ? list.slice(0, s.shown).map((c) => {
    const rank = d.courses.indexOf(c);
    return `<li class="course${rank < d.index ? " in-index" : ""}${s.open === c.id ? " open" : ""}" data-course="${c.id}" aria-expanded="${s.open === c.id}">
      ${routeThumb(c.polyline)}
      <span class="main"><div class="name">${icon(c.sport_type)} ${esc(c.name)}</div>
        <div class="meta">${[distanceOf(c.distance, c.group), t("courses.last", { date: date(c.last) }), t("courses.best", { time: duration(c.best.moving_time) })].map(esc).join(" · ")}</div></span>
      <span class="times num" title="${esc(t("courses.times_title", { n: c.count }))}">${c.count}×</span></li>
      ${s.open === c.id ? courseDetail(c) : ""}`;
  }).join("") : `<li class="muted" style="cursor:default">${esc(t("courses.none_repeated"))}</li>`;
  $("#courseMore").hidden = list.length <= s.shown;
  $("#courseList").querySelectorAll("[data-course]").forEach((li) => (li.onclick = () => {
    s.open = s.open === +li.dataset.course ? null : +li.dataset.course;
    drawCourseList();
  }));
  $("#courseList").querySelectorAll(".course-detail [data-id]").forEach((li) => (li.onclick = () => showDetail(+li.dataset.id)));
  const open = d.courses.find((c) => c.id === s.open);
  if (open && $("#courseMap")) courseMap(open);
}

function courseDetail(c) {
  const more = c.count_all > c.count ? `<p class="muted">${esc(t("courses.all_years", { n: c.count_all }))}</p>` : "";
  return `<li class="course-detail"><div>
    <div id="courseMap" class="detail-map"></div>${more}
    <ul class="list">${c.activities.map((a) => activityRow(a).replace("<li ", `<li class="${a.id === c.best.id ? "best" : ""}" `)).join("")}</ul>
  </div></li>`;
}

async function courseMap(c) {
  const L = await loadLeaflet();
  const el = $("#courseMap");
  if (!el) return;
  const full = await api("GET", `/api/activity/${c.id}`).catch(() => null);
  if (!document.body.contains(el)) return;
  const pts = decodePolyline(full?.summary_polyline || c.polyline);
  const map = baseMap(L, el, { zoomControl: false, scrollWheelZoom: false });
  const color = ["dark", "borders_dark"].includes(mapStyleName()) ? "#7aa2ff" : "#1d4ed8";
  const line = L.polyline(pts, { color, weight: 4 }).addTo(map);
  L.circleMarker(pts[pts.length - 1], { radius: 6, color: "#fff", weight: 2, fillColor: "#dc2626", fillOpacity: 1 }).addTo(map);
  L.circleMarker(pts[0], { radius: 6, color: "#fff", weight: 2, fillColor: "#16a34a", fillOpacity: 1 }).addTo(map);
  map.fitBounds(line.getBounds(), { padding: [16, 16] });
}

// the activity with its route and extras, asked for once however many parts of the details need it
function fullActivity(a) {
  a._full ||= api("GET", `/api/activity/${a.id}`).catch((err) => { delete a._full; throw err; });
  return a._full;
}

const temperature = (c) => (units === "imperial" ? `${nf(c * 9 / 5 + 32, 0)} °F` : `${nf(c, 0)} °C`);
const windSpeed = (ms) => (units === "imperial" ? `${nf(ms * 3.6 / KM_PER_MI, 0)} mph` : `${nf(ms * 3.6, 0)} km/h`);
const strideLength = (m) => (units === "imperial" ? `${nf(m * 3.28084, 1)} ft` : `${nf(m, 2)} m`);

// what the source told besides the basics: more tiles, training effect, heart-rate zones, weather, gear
async function detailExtras(a) {
  let x;
  try { x = (await fullActivity(a)).extras || {}; } catch { return; }
  const el = $("#detailExtras");
  if (!el || +el.dataset.id !== a.id) return; // the panel was closed or shows another activity
  const speedy = a.group === "ride" || SPEED_SPORTS.has(a.sport_type);
  const tiles = [
    x.training_effect ? [`${nf(x.training_effect)}${x.anaerobic_effect ? ` / ${nf(x.anaerobic_effect)}` : ""}`,
      x.training_effect_label ? `act.x.te.${x.training_effect_label}` : "act.x.training_effect"] : null,
    x.training_load ? [nf(x.training_load, 0), "act.x.training_load"] : null,
    x.relative_effort ? [nf(x.relative_effort, 0), "act.x.relative_effort"] : null,
    x.vo2max ? [nf(x.vo2max, 0), "act.x.vo2max"] : null,
    x.calories ? [`${nf(x.calories, 0)} kcal`, "act.x.calories"] : null,
    x.gap_speed && a.distance ? [pace(x.gap_speed, 1, a.sport_type, a.group), "act.x.gap"] : null,
    x.max_speed && a.distance ? [pace(x.max_speed, 1, a.sport_type, a.group), speedy ? "act.x.max_speed" : "act.x.best_pace"] : null,
    x.cadence ? [`${nf(x.cadence, 0)} ${a.group === "ride" ? "rpm" : "spm"}`, "act.x.cadence"] : null,
    x.steps ? [nf(x.steps, 0), "act.x.steps"] : null,
    x.stride_length ? [strideLength(x.stride_length), "act.x.stride"] : null,
    x.ground_contact ? [`${nf(x.ground_contact, 0)} ms`, "act.x.ground_contact"] : null,
    x.vertical_oscillation ? [`${nf(x.vertical_oscillation)} cm`, "act.x.vertical"] : null,
    x.power ? [`${nf(x.power, 0)} W${x.power_weighted ? ` / ${nf(x.power_weighted, 0)} W` : ""}`, x.power_weighted ? "act.x.power_both" : "act.x.power"] : null,
    x.elevation_low != null && x.elevation_high ? [`${elevation(x.elevation_low).split(" ")[0]}–${elevation(x.elevation_high)}`, "act.x.altitude"] : null,
    x.elevation_loss && a.group !== "swim" ? [elevation(x.elevation_loss), "act.x.descent"] : null,
    x.dirt_distance && a.distance ? [`${nf(Math.min(100, x.dirt_distance / a.distance * 100), 0)} %`, "act.x.dirt"] : null,
    x.temperature ? [temperature(x.temperature), "act.x.temperature"] : null,
    x.body_battery ? [`${x.body_battery > 0 ? "+" : ""}${nf(x.body_battery, 0)}`, "act.x.body_battery"] : null,
    x.water ? [`${nf(x.water, 0)} ml`, "act.x.water"] : null,
  ].filter(Boolean);
  const zones = x.hr_zones && x.hr_zones.reduce((s, v) => s + v, 0);
  const w = x.weather || {};
  const weather = [
    w.temperature != null ? temperature(w.temperature) : "",
    w.feels_like != null && Math.round(w.feels_like) !== Math.round(w.temperature) ? t("act.x.feels_like", { t: temperature(w.feels_like) }) : "",
    w.humidity ? t("act.x.humidity", { n: nf(w.humidity, 0) }) : "",
    w.wind ? t("act.x.wind", { v: windSpeed(w.wind) }) + (w.gust > w.wind ? ` ${t("act.x.gusts", { v: windSpeed(w.gust) })}` : "") : "",
  ].filter(Boolean);
  el.innerHTML = `
    ${x.location ? `<p class="muted extra-line">📍 ${esc(x.location)}</p>` : ""}
    ${x.description ? `<p class="extra-desc">${esc(x.description.trim())}</p>` : ""}
    ${tiles.length ? `<div class="stats num">${tiles.map(([v, k], i) =>
      `<div${i === tiles.length - 1 && tiles.length % 2 ? ' style="grid-column:span 2"' : ""}><b>${esc(v)}</b><span>${esc(t(k))}</span></div>`).join("")}</div>` : ""}
    ${zones ? `<div class="hr-zones"><h3>${esc(t("act.x.hr_zones"))}</h3>
      <div class="zone-bar" role="img" aria-label="${esc(x.hr_zones.map((s, i) => `Z${i + 1} ${duration(Math.round(s))}`).join(", "))}">${x.hr_zones.map((s, i) =>
        s ? `<span class="z${i + 1}" style="flex-grow:${s}"></span>` : "").join("")}</div>
      <ul class="zone-legend num">${x.hr_zones.map((s, i) => `<li><i class="z${i + 1}"></i>Z${i + 1} <b>${esc(duration(Math.round(s)))}</b> <span class="muted">${nf(s / zones * 100, 0)} %</span></li>`).join("")}</ul></div>` : ""}
    ${weather.length ? `<p class="extra-line"><span class="muted">${esc(t("act.x.weather"))}:</span> ${esc(weather.join(", "))}</p>` : ""}
    ${x.gear ? `<p class="extra-line"><span class="muted">${esc(t("act.x.gear"))}:</span> ${esc(x.gear)}</p>` : ""}`;
}

// small map of one route in the activity details
async function detailMap(a) {
  if (a.summary_polyline === undefined) a.summary_polyline = (await fullActivity(a)).summary_polyline;
  const el = $("#detailMap");
  if (!a.summary_polyline || !el) { el?.remove(); return; }
  const L = await loadLeaflet();
  if (!document.body.contains(el)) return; // the panel was closed meanwhile
  el.hidden = false;
  const pts = decodePolyline(a.summary_polyline);
  const map = baseMap(L, el, { zoomControl: false, scrollWheelZoom: false });
  const line = L.polyline(pts, { color: ["dark", "borders_dark"].includes(mapStyleName()) ? "#7aa2ff" : "#1d4ed8", weight: 4 }).addTo(map);
  map.fitBounds(line.getBounds(), { padding: [12, 12] });
}

// ---------- activity calendar (GitHub style), used on the dashboard and in the year review ----------

// SVG grid: a column per week (Monday on top), a cell per day in [from, to]; colour levels by quartiles of
// the active days, so one ultra does not wash out every other day
function calendarSvg(cal, from, to, width = 0) {
  const byTime = cal.measure === "time";
  const value = (d) => (d ? (byTime ? d.t : d.d) : 0);
  const active = Object.values(cal.days).map(value).filter((v) => v > 0).sort((a, b) => a - b);
  const q = (f) => active[Math.min(active.length - 1, Math.floor(active.length * f))] || 0;
  const cuts = [q(0.25), q(0.5), q(0.75)];
  const level = (v) => (!v ? 0 : v <= cuts[0] ? 1 : v <= cuts[1] ? 2 : v <= cuts[2] ? 3 : 4);
  const L = 28, T = 18, R = 24, G = 3;
  // "YYYY-MM-DD" as a local date (new Date("2026-10-10") would be UTC midnight, a day off in some zones)
  const local = (iso) => { const [y, m, d] = iso.split("-").map(Number); return new Date(y, m - 1, d); };
  const start = local(from), last = local(to);
  const first = new Date(start); first.setDate(first.getDate() - ((first.getDay() + 6) % 7)); // Monday
  const weeks = Math.ceil(((last - first) / 86400000 + 1) / 7);
  // cells grow to fill a wide card (up to 18 px); on a phone they stay small and the grid scrolls
  const C = Math.max(11, Math.min(18, Math.floor((width - L - R) / weeks) - G));
  const cells = [], months = [];
  let col = 0, prevMonth = -1;
  for (const d = new Date(first); d <= last; d.setDate(d.getDate() + 1)) {
    const row = (d.getDay() + 6) % 7;
    if (row === 0 && d > first) col++;
    if (d < start) continue;
    const iso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    if (d.getDate() <= 7 && d.getMonth() !== prevMonth && row === 0 || (prevMonth === -1 && row === 0)) {
      months.push(`<text x="${L + col * (C + G)}" y="12">${esc(d.toLocaleDateString(lang, { month: "short" }))}</text>`);
      prevMonth = d.getMonth();
    }
    const day = cal.days[iso];
    const tip = `${d.toLocaleDateString(lang, { weekday: "short", day: "numeric", month: "short", year: "numeric" })}: ` +
      (day ? `${byTime ? hours(day.t) : distanceOf(day.d, cal.group)} · ${t(`count.${cal.group}`, { n: day.n })}` : "–");
    cells.push(`<rect class="l${level(value(day))}" x="${L + col * (C + G)}" y="${T + row * (C + G)}" width="${C}" height="${C}" rx="2" data-d="${iso}"><title>${esc(tip)}</title></rect>`);
  }
  const svgWidth = L + (col + 1) * (C + G) + R, height = T + 7 * (C + G);
  const dayNames = [0, 2, 4].map((r) => {
    const d = new Date(2024, 0, 1 + r); // 1.01.2024 was a Monday
    return `<text x="0" y="${T + r * (C + G) + C - 2}">${esc(d.toLocaleDateString(lang, { weekday: "short" }))}</text>`;
  });
  return `<svg class="cal" viewBox="0 0 ${svgWidth} ${height}" width="${svgWidth}" height="${height}" role="img">${months.join("")}${dayNames.join("")}${cells.join("")}</svg>`;
}
function calendarLegend() {
  return `<div class="cal-legend"><span>${esc(t("cal.less"))}</span>${[0, 1, 2, 3, 4].map((l) => `<i class="l${l}"></i>`).join("")}<span>${esc(t("cal.more"))}</span></div>`;
}
// a click on a day opens the summary of its week
function bindCalendar(root, group) {
  root.querySelectorAll("rect[data-d]").forEach((r) => (r.onclick = () => {
    per = { kind: "week", anchor: r.dataset.d, group };
    location.hash = periodHash();
  }));
}

async function renderCalendarCard(group) {
  const box = $("#cal");
  if (!box) return;
  const cal = await viewApi(`/api/calendar?group=${group}`);
  if (!$("#cal")) return;
  box.innerHTML = calendarSvg(cal, cal.start, cal.end, box.clientWidth);
  box.scrollLeft = box.scrollWidth; // phones: start at the latest weeks
  bindCalendar(box, group);
}

// ---------- year in review ----------

let reviewYear = new Date().getFullYear();
let reviewGroup = "all"; // all sports, or one group
const yearHash = (yr, group = reviewGroup) => `#year/${yr}${group === "all" ? "" : `/${group}`}`;
// a sport type's name, also for types without a translation ("VirtualRun" → "Virtual Run")
const typeName = (type) => (strings[`sport.${type}`] ? sportLabel(type) : type.replace(/([a-z])([A-Z])/g, "$1 $2"));

// A transparent target over a whole chart column, so that even an empty or tiny bar can be clicked.
const hitArea = (href, x, w, h, title) => (href
  ? `<rect class="hit" x="${x}" y="0" width="${w}" height="${h}" data-href="${href}"><title>${esc(title)}</title></rect>` : "");
function bindChartLinks(root) {
  root.querySelectorAll("rect.hit[data-href]").forEach((r) => (r.onclick = () => { location.hash = r.dataset.href; }));
}

// drawn at the real width of its card, so the labels keep their size on phones and wide screens;
// ``links`` (optional) gives a target per bar; ``short`` writes the value above each bar (without a unit,
// which the chart's title gives, so it fits over a narrow bar on a phone)
const shortHours = (v) => nf(v, v < 1 ? 1 : 0);
function bars(values, labels, highlight, fmt, width, links = [], short = null) {
  const W = Math.max(values.length * 24, Math.round(width)), H = 150, B = 20, max = Math.max(1, ...values), bw = W / values.length;
  return `<svg class="bars" viewBox="0 0 ${W} ${H}" role="img">${values.map((v, i) => {
    const h = ((H - B - 14) * v) / max, x = i * bw + 5, y = H - B - h, w = bw - 10;
    return `<rect class="${i === highlight ? "" : "now"}" x="${x}" y="${y}" width="${w}" height="${Math.max(h, v ? 2 : 0)}" rx="3"><title>${esc(labels[i])}: ${esc(fmt(v))}</title></rect>` +
      `<text x="${x + w / 2}" y="${H - 5}" text-anchor="middle">${esc(labels[i])}</text>` +
      (short && v ? `<text class="val${i === highlight ? " top" : ""}" x="${x + w / 2}" y="${y - 4}" text-anchor="middle">${esc(short(v))}</text>` : "") +
      hitArea(links[i], i * bw, bw, H, `${labels[i]}: ${fmt(v)}`);
  }).join("")}</svg>`;
}

async function renderYear() {
  const view = $("#view");
  const y = await viewApi(`/api/year/${reviewYear}?group=${reviewGroup}`);
  detailPool = [y.longest, y.longest_time, y.highest, ...y.records.map((r) => r.run)].filter(Boolean);
  const T = y.total, P = y.previous, all = y.year === null;
  const prevLabel = `${y.running ? "YTD " : ""}${t("cmp.vs")} ${y.year - 1}`;
  const vs = (cur, prev) => (P && prev ? `<div class="sub">${pctSpan(cur, prev)} ${esc(prevLabel)}</div>` : "");
  const tile = (label, value, sub = "", extra = "") => `<div class="card kpi"><div class="lbl">${esc(label)}</div>
    <div class="val num">${value}</div>${sub ? `<div class="sub">${sub}</div>` : ""}${extra}</div>`;
  const idx = y.years.indexOf(y.year);
  const older = all ? null : y.years[idx + 1], newer = all ? null : y.years[idx - 1];
  const bestYear = all ? y.per_year.reduce((m, x) => (x.moving_time > m.moving_time ? x : m), y.per_year[0]) : null;
  // switch between the whole history and single years, like the sport group chips
  const periodChips = `<div class="chips" role="tablist">${["all", ...y.years].map((k) =>
    `<button class="chip ${(all ? "all" : y.year) === k ? "on" : ""}" data-year="${k}">${esc(k === "all" ? t("year.all_chip") : String(k))}</button>`).join("")}</div>`;
  const monthNames = [...Array(12)].map((_, m) => new Date(2024, m, 1).toLocaleDateString(lang, { month: "short" }));
  const dayNames = [...Array(7)].map((_, d) => new Date(2024, 0, 1 + d).toLocaleDateString(lang, { weekday: "short" }));
  const bestMonth = y.months.reduce((m, x, i, all) => (x.moving_time > all[m].moving_time ? i : m), 0);
  const favDay = y.weekdays.indexOf(Math.max(...y.weekdays));
  const partsTotal = Object.values(y.parts_of_day).reduce((a, b) => a + b, 0) || 1;
  const one = y.group !== "all";
  // all sports: one row per group; one group: one row per sport type in it
  const sportRows = one ? Object.entries(y.by_sport).sort((a, b) => b[1].moving_time - a[1].moving_time).map(([type, v]) => ({ v, ico: icon(type), name: typeName(type), group: y.group }))
    : GROUP_ORDER.filter((g) => y.by_group[g]).map((g) => ({ v: y.by_group[g], ico: GROUP_ICON[g], name: t(`group.${g}`), group: g }));
  const groupMax = Math.max(1, ...sportRows.map((r) => r.v.moving_time));
  const hl = (key, a, value) => (a ? `<button class="card hl" data-id="${a.id}"><div class="lbl">${esc(t(`year.${key}`))}</div>
    <div class="val num">${value}</div><div class="sub">${icon(a.sport_type)} ${esc(a.name)} · ${esc(date(a.start_date_local))}</div></button>` : "");
  const title = all ? `${t("year.all_title")} · ${t("period.since", { date: date(y.start) })}`
    : `${t("year.title", { year: y.year })}${y.running ? ` · ${t("year.upto", { date: date(y.upto, { day: "numeric", month: "short" }) })}` : ""}`;
  view.innerHTML = `
    <a href="#dashboard" class="back">‹ ${esc(t("period.back"))}</a>
    <div class="period-head">
      <button class="arrow" id="olderY" ${older ? "" : "disabled"} aria-label="${older || ""}">‹</button>
      <h1>${esc(title)}</h1>
      <button class="arrow" id="newerY" ${newer ? "" : "disabled"} aria-label="${newer || ""}">›</button>
    </div>
    ${periodChips}
    ${groupChips(y.groups, y.group)}
    ${!all && T.count ? `<a class="recap-link" href="#recap/${y.year}${y.group !== "all" ? `/${y.group}` : ""}">📸 ${esc(t("recap.link"))}</a>` : ""}
    ${!T.count ? `<div class="card muted">${esc(t("year.empty", { year: y.year }))}</div>` : `
    <div class="grid">
      <div class="kpis six">
        ${tile(t("year.activities"), String(T.count), "", vs(T.count, P?.count))}
        ${tile(t("year.time"), hours(T.moving_time), "", vs(T.moving_time, P?.moving_time))}
        ${tile(t("year.distance"), distance(T.distance, 0), esc(t("year.earth", { pct: nf(y.earth * 100, 1) })), vs(T.distance, P?.distance))}
        ${tile(t("year.elevation"), elevation(T.elevation_gain), esc(t("year.everest", { n: nf(y.everest, 1) })), vs(T.elevation_gain, P?.elevation_gain))}
        ${tile(t("year.active_days"), String(y.active_days), esc(t("year.of_days", { n: y.days_in_period, pct: Math.round((100 * y.active_days) / y.days_in_period) })))}
        ${tile(t("year.streak"), esc(t("year.streak_days", { n: y.best_streak })))}
      </div>
      <section class="card"><h2>${esc(t("year.sports"))}</h2>
        <div class="sports">${sportRows.map(({ v, ico, name, group: g }) => {
          const main = ["other"].includes(g) || !v.distance ? hours(v.moving_time) : `${distanceOf(v.distance, g, 0)} · ${hours(v.moving_time)}`;
          return `<div class="sport"><span class="ico" aria-hidden="true">${ico}</span><span class="nm">${esc(name)}<small>${esc(t(`count.${g}`, { n: v.count }))}</small></span>
            <span class="v num">${main}</span><span class="bar"><i style="width:${(100 * v.moving_time) / groupMax}%"></i></span></div>`;
        }).join("")}</div></section>
      <div class="grid dash">
        <section class="card"><h2>${esc(t(all ? "year.per_year" : "year.months"))}</h2><div id="ymonths"></div>
          <div class="muted" style="font-size:14px">${esc(all ? t("year.best_year", { y: bestYear.year })
            : t("year.best_month", { m: new Date(2024, bestMonth, 1).toLocaleDateString(lang, { month: "long" }) }))}</div></section>
        <section class="card"><h2>${esc(t("year.weekdays"))}</h2><div id="ydays"></div>
          <div class="muted" style="font-size:14px">${esc(t("year.fav_day", { d: new Date(2024, 0, 1 + favDay).toLocaleDateString(lang, { weekday: "long" }) }))}</div>
          <div class="parts">${Object.entries(y.parts_of_day).map(([k, n]) => `<span><b>${Math.round((100 * n) / partsTotal)}%</b> ${esc(t(`part.${k}`))}</span>`).join("")}</div></section>
      </div>
      <div class="hls">
        ${hl("longest", y.longest, y.longest ? distanceOf(y.longest.distance, y.longest.group) : "")}
        ${hl("longest_time", y.longest_time, y.longest_time ? duration(y.longest_time.moving_time) : "")}
        ${hl("highest", y.highest, y.highest ? elevation(y.highest.elevation_gain) : "")}
      </div>
      ${y.records.length ? `<section class="card"><h2>${esc(t(all ? "year.records_all" : "year.records"))}</h2><div class="yrecs">${y.records.map((r) =>
        `<button class="yrec" data-id="${r.run.id}"><span class="k">${esc(t(`rec.${r.key}`))}</span><span class="num t">${duration(r.run.elapsed_time)}</span>
          <span class="muted">${esc(date(r.run.start_date_local, all ? undefined : { day: "numeric", month: "short" }))}</span>${all
          ? `<span class="muted">${esc(t("count.run", { n: r.count }))}</span>` : r.personal_best ? `<span class="pb">🏆 ${esc(t("year.pb"))}</span>` : ""}</button>`).join("")}</div></section>` : ""}
      ${all ? "" : `<section class="card"><h2>${esc(t("year.calendar"))}</h2><div class="cal-scroll" id="ycal"></div>${calendarLegend()}</section>`}
    </div>`}
    <div class="side" id="side"></div>`;
  if (T.count) {
    $("#ymonths").innerHTML = all
      ? bars(y.per_year.map((x) => x.moving_time / 3600), y.per_year.map((x) => (y.per_year.length > 8 ? `’${String(x.year).slice(2)}` : String(x.year))),
        y.per_year.indexOf(bestYear), (v) => `${nf(v, 0)} h`, $("#ymonths").clientWidth, y.per_year.map((x) => yearHash(x.year)), shortHours)
      : bars(y.months.map((m) => m.moving_time / 3600), monthNames, bestMonth, (v) => `${nf(v, 1)} h`, $("#ymonths").clientWidth,
        y.months.map((_, m) => (`${y.year}-${String(m + 1).padStart(2, "0")}-01` <= y.upto ? `#period/month/${y.group}/${y.year}-${String(m + 1).padStart(2, "0")}-01` : null)), shortHours);
    bindChartLinks($("#ymonths"));
    $("#ydays").innerHTML = bars(y.weekdays, dayNames, favDay, (v) => String(v), $("#ydays").clientWidth, [], String);
  }
  const go = async (yr, dir = 0) => {
    reviewYear = yr; history.replaceState(null, "", yearHash(yr));
    await renderYear();
    if (dir) $("#view .grid")?.classList.add(dir > 0 ? "in-right" : "in-left");
  };
  periodNav = { prev: older, next: newer, go };
  $("#olderY").onclick = () => older && go(older, -1);
  $("#newerY").onclick = () => newer && go(newer, 1);
  view.querySelectorAll(".hl, .yrec").forEach((el) => (el.onclick = () => showDetail(+el.dataset.id)));
  view.querySelectorAll("[data-year]").forEach((b) => (b.onclick = () => {
    const restore = keepChipScroll();
    go(b.dataset.year === "all" ? "all" : +b.dataset.year).then(restore);
  }));
  view.querySelectorAll("[data-group]").forEach((b) => (b.onclick = () => { reviewGroup = b.dataset.group; go(reviewYear); }));
  revealChip();
  if (T.count && !all) {
    const cal = await viewApi(`/api/calendar?group=${y.group}&start=${y.year}-01-01&end=${y.upto}`);
    const box = $("#ycal");
    if (box) { box.innerHTML = calendarSvg(cal, `${y.year}-01-01`, `${y.year}-12-31`, box.clientWidth); bindCalendar(box, y.group); }
  }
}

// ---------- year recap: a story and a reel (a series of images) of 1080×1920 to share ----------

const RW = 1080, RH = 1920, RX = 80; // image size, side margin
const RF = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif';
const RECAP_SLIDES = ["intro", "distance", "time", "elevation", "sports", "rhythm", "consistency", "highlights", "goals", "routes", "outro"];
const RECAP_HIGHLIGHTS = ["auto", "goal", "pb", "race", "longest", "streak"];
let recapYear = null, recapGroup = null, recapHighlight = "auto", recapMap = true; // group: "run", "run,ride", "all"; null: the main one
const recapMembers = (group) => (group === "all" ? [] : group.split(","));
const recapOff = new Set(); // slides left out of the reel

// colours: the theme's accent hue on a dark background, so the images look the same in light and dark mode
function hexToHsl(hex) {
  const m = hex.replace("#", "").match(/^([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i);
  if (!m) return [155, 60, 30];
  const [r, g, b] = m.slice(1).map((x) => parseInt(x, 16) / 255);
  const max = Math.max(r, g, b), min = Math.min(r, g, b), l = (max + min) / 2, d = max - min;
  if (!d) return [0, 0, Math.round(l * 100)];
  const s = d / (1 - Math.abs(2 * l - 1));
  const h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [Math.round((h * 60 + 360) % 360), Math.round(s * 100), Math.round(l * 100)];
}
function recapPalette() {
  const [h, s] = hexToHsl(getComputedStyle(document.documentElement).getPropertyValue("--accent").trim());
  const hs = (sat, l, a = 1) => `hsla(${h}, ${sat}%, ${l}%, ${a})`;
  return {
    bg1: hs(Math.min(s, 40), 7), bg2: hs(Math.min(s, 45), 16), glow: hs(Math.max(s, 50), 55, 0.22), glow0: hs(Math.max(s, 50), 55, 0),
    accent: hs(Math.max(s, 55), 64), route: hs(Math.max(s, 55), 66, 0.32),
    text: "#ffffff", muted: "rgba(255,255,255,.64)", dim: "rgba(255,255,255,.3)", faint: "rgba(255,255,255,.1)",
  };
}

// drawing helpers: text shrunk to fit its width, text over several lines, rounded boxes
function rText(ctx, s, x, y, size, { weight = 400, color = "#fff", align = "left", max = RW - 2 * RX } = {}) {
  let px = size;
  ctx.textAlign = align;
  ctx.textBaseline = "alphabetic";
  ctx.font = `${weight} ${px}px ${RF}`;
  while (ctx.measureText(s).width > max && px > 14) ctx.font = `${weight} ${(px -= 2)}px ${RF}`;
  ctx.fillStyle = color;
  ctx.fillText(s, x, y);
  return ctx.measureText(s).width;
}
function rWrap(ctx, s, x, y, size, lineHeight, opts = {}) {
  const max = opts.max || RW - 2 * RX;
  ctx.font = `${opts.weight || 400} ${size}px ${RF}`;
  const lines = [];
  let line = "";
  for (const word of String(s).split(" ")) {
    const next = line ? `${line} ${word}` : word;
    if (ctx.measureText(next).width > max && line) { lines.push(line); line = word; } else line = next;
  }
  if (line) lines.push(line);
  lines.forEach((l, i) => rText(ctx, l, x, y + i * lineHeight, size, opts));
  return y + lines.length * lineHeight;
}
function rBox(ctx, x, y, w, h, r, fill) {
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, r);
  ctx.fillStyle = fill;
  ctx.fill();
}

// values in the image: whole kilometres (metres for swimming), hours, metres of elevation
const rDist = (m, r) => distanceOf(m, r.group === "swim" ? "swim" : "run", m >= 100000 ? 0 : 1);
const rHours = (s) => `${nf(s / 3600, s >= 36000 ? 0 : 1)} h`;
const rPct = (cur, prev) => {
  const pct = Math.round(((cur - prev) / prev) * 100);
  return `${pct >= 0 ? "+" : "−"}${Math.abs(pct)}%`;
};
const rVs = (r) => `${r.running ? "YTD " : ""}${t("cmp.vs")} ${r.year - 1}`;
const instanceName = () => document.documentElement.dataset.name || "Trailbook";

// the frame of every image: background, who and which year at the top, the program at the bottom
function recapFrame(ctx, P, r, page) {
  const bg = ctx.createLinearGradient(0, 0, RW * 0.5, RH);
  bg.addColorStop(0, P.bg2);
  bg.addColorStop(1, P.bg1);
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, RW, RH);
  const glow = ctx.createRadialGradient(RW * 0.9, 240, 0, RW * 0.9, 240, 760);
  glow.addColorStop(0, P.glow);
  glow.addColorStop(1, P.glow0);
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, RW, RH);
  const chosen = recapMembers(r.group);
  const sports = chosen.length === 1 ? `${GROUP_ICON[chosen[0]]} ${t(`group.${chosen[0]}`)}` : chosen.map((g) => GROUP_ICON[g]).join(" ");
  const who = [instanceName() !== "Trailbook" ? instanceName() : "", sports].filter(Boolean).join(" · ");
  rText(ctx, who || t("recap.my_year"), RX, 200, 36, { weight: 600, color: P.muted, max: RW - 2 * RX - 160 });
  if (page) rText(ctx, page, RW - RX, 200, 32, { weight: 600, color: P.dim, align: "right" });
  const foot = `Trailbook${status?.mode === "strava" ? ` · ${t("powered")}` : ""}`;
  rText(ctx, foot, RW / 2, RH - 120, 28, { weight: 600, color: P.dim, align: "center" });
}
// a slide's title: the year small, the subject big
function recapTitle(ctx, P, r, title, y = 320) {
  rText(ctx, `${r.year}${r.running ? ` · ${t("year.upto", { date: date(r.upto, { day: "numeric", month: "short" }) })}` : ""}`, RX, y, 40, { weight: 700, color: P.accent });
  rText(ctx, title, RX, y + 100, 84, { weight: 800 });
}

// routes for the map: the first and last 300 m of every route are left out, as Strava's privacy zones
// do, so the image does not point at home; far trips are left out so the usual area fills the picture
const R_TRIM = 300;
function recapLines(encoded) {
  const metres = (a, b) => Math.hypot((b[1] - a[1]) * 111320 * Math.cos((a[0] * Math.PI) / 180), (b[0] - a[0]) * 111320);
  const segments = [];
  for (const text of encoded) {
    const pts = decodePolyline(text);
    if (pts.length < 2) continue;
    const s = pts[0], e = pts[pts.length - 1];
    let part = [];
    for (const p of pts) {
      if (metres(p, s) > R_TRIM && metres(p, e) > R_TRIM) part.push(p);
      else { if (part.length > 1) segments.push(part); part = []; }
    }
    if (part.length > 1) segments.push(part);
  }
  if (!segments.length) return [];
  const mid = (xs) => xs.sort((a, b) => a - b)[Math.floor(xs.length / 2)];
  const centre = [mid(segments.map((l) => l[0][0])), mid(segments.map((l) => l[0][1]))];
  return segments.filter((l) => metres(l[0], centre) < 40000);
}
function recapMapDraw(ctx, P, lines, x, y, w, h, color = P.route, width = 3) {
  if (!lines.length) return false;
  let minLat = Infinity, maxLat = -Infinity, minLon = Infinity, maxLon = -Infinity;
  for (const l of lines) for (const [la, lo] of l) {
    minLat = Math.min(minLat, la); maxLat = Math.max(maxLat, la); minLon = Math.min(minLon, lo); maxLon = Math.max(maxLon, lo);
  }
  const k = Math.cos((((minLat + maxLat) / 2) * Math.PI) / 180);
  const spanX = Math.max((maxLon - minLon) * k, 1e-6), spanY = Math.max(maxLat - minLat, 1e-6);
  const scale = Math.min(w / spanX, h / spanY) * 0.92;
  const ox = x + (w - spanX * scale) / 2, oy = y + (h - spanY * scale) / 2;
  ctx.save();
  ctx.beginPath();
  ctx.rect(x, y, w, h);
  ctx.clip();
  ctx.globalCompositeOperation = "lighter";
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.lineJoin = ctx.lineCap = "round";
  for (const l of lines) {
    ctx.beginPath();
    l.forEach(([la, lo], i) => ctx[i ? "lineTo" : "moveTo"](ox + (lo - minLon) * k * scale, oy + (maxLat - la) * scale));
    ctx.stroke();
  }
  ctx.restore();
  return true;
}
// bars of the 12 months (moving time), the most active one in the accent colour
function recapMonths(ctx, P, r, x, y, w, h, labelSize = 28) {
  const max = Math.max(1, ...r.months.map((m) => m.moving_time));
  const best = r.months.reduce((b, m, i, all) => (m.moving_time > all[b].moving_time ? i : b), 0);
  const slot = w / 12, bw = slot * 0.64;
  r.months.forEach((m, i) => {
    const bh = Math.max(m.moving_time ? 8 : 4, (m.moving_time / max) * h);
    rBox(ctx, x + i * slot + (slot - bw) / 2, y + h - bh, bw, bh, Math.min(10, bw / 3), i === best && m.moving_time ? P.accent : m.moving_time ? P.dim : P.faint);
    const lbl = new Date(2024, i, 1).toLocaleDateString(lang, { month: "narrow" });
    rText(ctx, lbl, x + i * slot + slot / 2, y + h + labelSize + 14, labelSize, { color: P.muted, align: "center" });
  });
  return best;
}
function recapTile(ctx, P, x, y, w, value, label) {
  rBox(ctx, x, y, w, 190, 28, P.faint);
  rText(ctx, value, x + 30, y + 92, 60, { weight: 800, max: w - 60 });
  rText(ctx, label, x + 30, y + 146, 30, { color: P.muted, max: w - 60 });
}
function recapBar(ctx, P, x, y, w, share, h = 22) {
  rBox(ctx, x, y, w, h, h / 2, P.faint);
  if (share > 0) rBox(ctx, x, y, Math.max(h, w * Math.min(1, share)), h, h / 2, P.accent);
}

// the one thing of the year the story shows besides the numbers
function recapHighlights(r) {
  const out = {};
  const goal = r.goals.find((g) => g.state === "done");
  if (goal) out.goal = { label: t("recap.hl_goal"), value: `🏁 ${goalValue(goal.done, goal)}`, sub: `${GROUP_ICON[goal.sport_group]} ${goal.beat_year ? t("goals.beat", { year: goal.beat_year }) : t("goals.fixed", { value: goalValue(goal.target, goal) })}` };
  const pb = r.records.find((x) => x.personal_best);
  if (pb) out.pb = { label: t("recap.hl_pb"), value: `${t(`rec.${pb.key}`)} · ${duration(pb.run.elapsed_time)}`, sub: `${pb.run.name} · ${date(pb.run.start_date_local, { day: "numeric", month: "long" })}` };
  const race = r.races[r.races.length - 1];
  if (race) out.race = { label: t("recap.hl_race"), value: race.name, sub: `${distanceOf(race.distance, "run")} · ${duration(race.elapsed_time)} · ${date(race.date, { day: "numeric", month: "long" })}` };
  if (r.longest) out.longest = { label: t("year.longest"), value: distanceOf(r.longest.distance, r.longest.group), sub: `${icon(r.longest.sport_type)} ${r.longest.name} · ${date(r.longest.start_date_local, { day: "numeric", month: "long" })}` };
  if (r.best_streak > 1) out.streak = { label: t("year.streak"), value: t("year.streak_days", { n: r.best_streak }), sub: t("recap.active_days", { n: r.active_days, of: r.days_in_period }) };
  return out;
}
function recapPickHighlight(r) {
  const all = recapHighlights(r);
  if (recapHighlight !== "auto" && all[recapHighlight]) return all[recapHighlight];
  return all.goal || all.pb || all.race || all.longest || all.streak || null;
}

// ---- the story: one image with the year at a glance ----
function drawStory(ctx, P, r, outro = false) {
  recapFrame(ctx, P, r);
  rText(ctx, String(r.year), RX, 380, 180, { weight: 900, color: P.accent });
  const groups = GROUP_ORDER.filter((g) => r.by_group[g]);
  rText(ctx, groups.map((g) => GROUP_ICON[g]).join(" "), RW - RX, 360, 64, { align: "right", max: 420 });
  if (r.running) rText(ctx, t("year.upto", { date: date(r.upto, { day: "numeric", month: "long" }) }), RX, 440, 34, { color: P.muted });
  const lines = recapMap ? recapLines(r.routes) : [];
  const mapped = recapMapDraw(ctx, P, lines, RX, 460, RW - 2 * RX, 360);
  let y = mapped ? 960 : 700;
  rText(ctx, rDist(r.total.distance, r), RX, y, 170, { weight: 900 });
  const sub = [r.previous?.distance ? `${rPct(r.total.distance, r.previous.distance)} ${rVs(r)}` : "", r.group !== "swim" && r.earth >= 0.01 ? t("year.earth", { pct: nf(r.earth * 100, 0) }) : ""].filter(Boolean).join(" · ");
  if (sub) rText(ctx, sub, RX, y + 70, 38, { color: P.muted });
  y += 110;
  const tw = (RW - 2 * RX - 2 * 30) / 3;
  recapTile(ctx, P, RX, y, tw, rHours(r.total.moving_time), t("year.time"));
  recapTile(ctx, P, RX + tw + 30, y, tw, String(r.total.count), t("year.activities"));
  if (r.group !== "swim" && r.total.elevation_gain > 0) recapTile(ctx, P, RX + 2 * (tw + 30), y, tw, elevation(r.total.elevation_gain), t("year.elevation"));
  else recapTile(ctx, P, RX + 2 * (tw + 30), y, tw, String(r.active_days), t("year.active_days"));
  y += 240;
  recapMonths(ctx, P, r, RX, y, RW - 2 * RX, mapped ? 120 : 240);
  y += (mapped ? 120 : 240) + 80;
  const hl = recapPickHighlight(r);
  if (outro) {
    rText(ctx, t("recap.see_you", { year: r.year + 1 }), RW / 2, y + 100, 64, { weight: 800, align: "center" });
  } else if (hl) {
    rBox(ctx, RX, y, RW - 2 * RX, 200, 28, P.faint);
    rText(ctx, hl.label, RX + 36, y + 56, 30, { color: P.accent, weight: 700, max: RW - 2 * RX - 72 });
    rText(ctx, hl.value, RX + 36, y + 120, 54, { weight: 800, max: RW - 2 * RX - 72 });
    rText(ctx, hl.sub, RX + 36, y + 170, 30, { color: P.muted, max: RW - 2 * RX - 72 });
  }
}

// ---- the reel: one subject per image ----
const RECAP_DRAW = {
  intro(ctx, P, r) {
    rText(ctx, t("recap.my"), RX, 560, 90, { weight: 700, color: P.muted });
    rText(ctx, String(r.year), RX, 800, 260, { weight: 900, color: P.accent });
    rText(ctx, GROUP_ORDER.filter((g) => r.by_group[g]).map((g) => GROUP_ICON[g]).join("  "), RX, 980, 96);
    rText(ctx, String(r.total.count), RX, 1250, 200, { weight: 900 });
    rText(ctx, t("recap.activities", { n: r.total.count }), RX, 1330, 50, { color: P.muted });
    rText(ctx, t("recap.active_days", { n: r.active_days, of: r.days_in_period }), RX, 1400, 40, { color: P.muted });
    return true;
  },
  distance(ctx, P, r) {
    recapTitle(ctx, P, r, t("year.distance"));
    rText(ctx, rDist(r.total.distance, r), RX, 820, 190, { weight: 900 });
    let y = 920;
    if (r.previous?.distance) { rText(ctx, `${rPct(r.total.distance, r.previous.distance)} ${rVs(r)} (${rDist(r.previous.distance, r)})`, RX, y, 44, { color: P.accent, weight: 700 }); y += 70; }
    const weeks = Math.max(1, r.days_in_period / 7);
    rText(ctx, t("recap.per_week", { value: rDist(r.total.distance / weeks, r) }), RX, y, 44, { color: P.muted });
    if (r.group !== "swim") {
      rText(ctx, t("recap.earth"), RX, 1250, 40, { weight: 700 });
      recapBar(ctx, P, RX, 1290, RW - 2 * RX, r.earth, 36);
      rText(ctx, t("year.earth", { pct: nf(r.earth * 100, r.earth < 0.1 ? 1 : 0) }), RX, 1400, 40, { color: P.muted });
    }
    return r.total.distance > 0;
  },
  time(ctx, P, r) {
    recapTitle(ctx, P, r, t("year.time"));
    rText(ctx, rHours(r.total.moving_time), RX, 820, 190, { weight: 900 });
    rText(ctx, t("recap.full_days", { n: nf(r.total.moving_time / 86400, 1) }), RX, 920, 44, { color: P.accent, weight: 700 });
    const weeks = Math.max(1, r.days_in_period / 7);
    rText(ctx, t("recap.per_week", { value: rHours(r.total.moving_time / weeks) }), RX, 990, 44, { color: P.muted });
    if (r.longest_time) {
      rText(ctx, t("year.longest_time"), RX, 1250, 40, { weight: 700 });
      rText(ctx, duration(r.longest_time.moving_time), RX, 1350, 90, { weight: 800 });
      rText(ctx, `${icon(r.longest_time.sport_type)} ${r.longest_time.name} · ${date(r.longest_time.start_date_local, { day: "numeric", month: "long" })}`, RX, 1420, 38, { color: P.muted });
    }
    return r.total.moving_time > 0;
  },
  elevation(ctx, P, r) {
    if (r.group === "swim" || !r.total.elevation_gain) return false;
    recapTitle(ctx, P, r, t("year.elevation"));
    rText(ctx, elevation(r.total.elevation_gain), RX, 820, 190, { weight: 900 });
    rText(ctx, t("year.everest", { n: nf(r.everest, r.everest < 10 ? 1 : 0) }), RX, 920, 48, { color: P.accent, weight: 700 });
    // Everests side by side, the last one filled as far as it was climbed
    const n = Math.min(10, Math.ceil(r.everest)), per = Math.min(5, n), rows = Math.ceil(n / per);
    const w = (RW - 2 * RX) / per, h = Math.min(w * 0.8, 520 / rows);
    for (let i = 0; i < n; i++) {
      const x = RX + (i % per) * w, y = 1100 + Math.floor(i / per) * (h + 30), fill = Math.min(1, r.everest - i);
      const tri = () => { ctx.beginPath(); ctx.moveTo(x + 8, y + h); ctx.lineTo(x + w / 2, y); ctx.lineTo(x + w - 8, y + h); ctx.closePath(); };
      tri(); ctx.fillStyle = P.faint; ctx.fill();
      ctx.save(); tri(); ctx.clip(); ctx.fillStyle = P.accent; ctx.fillRect(x, y + h * (1 - fill), w, h * fill); ctx.restore();
    }
    if (r.everest > 10) rText(ctx, `× ${nf(r.everest / 10, 1)}`, RW - RX, 1100 + rows * (h + 30) + 40, 40, { color: P.muted, align: "right" });
    if (r.highest?.elevation_gain > 0) {
      const y = 1100 + rows * (h + 30) + 160;
      rText(ctx, t("year.highest"), RX, y, 40, { weight: 700 });
      rText(ctx, elevation(r.highest.elevation_gain), RX, y + 100, 90, { weight: 800 });
      rText(ctx, `${icon(r.highest.sport_type)} ${r.highest.name} · ${date(r.highest.start_date_local, { day: "numeric", month: "long" })}`, RX, y + 170, 38, { color: P.muted });
    }
    return true;
  },
  sports(ctx, P, r) {
    const one = recapMembers(r.group).length === 1;
    const rows = one ? Object.entries(r.by_sport).map(([type, v]) => ({ v, ico: icon(type), name: typeName(type) }))
      : GROUP_ORDER.filter((g) => r.by_group[g]).map((g) => ({ v: r.by_group[g], ico: GROUP_ICON[g], name: t(`group.${g}`), g }));
    rows.sort((a, b) => b.v.moving_time - a.v.moving_time);
    if (rows.length < 2) return false;
    recapTitle(ctx, P, r, t("year.sports"));
    const total = rows.reduce((s, x) => s + x.v.moving_time, 0) || 1;
    rows.slice(0, 6).forEach((x, i) => {
      const y = 620 + i * 190;
      rText(ctx, x.ico, RX, y + 10, 72);
      rText(ctx, x.name, RX + 110, y - 10, 46, { weight: 700, max: 560 });
      rText(ctx, `${Math.round((x.v.moving_time / total) * 100)}%`, RW - RX, y - 10, 46, { weight: 800, color: P.accent, align: "right" });
      recapBar(ctx, P, RX + 110, y + 14, RW - 2 * RX - 110, x.v.moving_time / total, 18);
      rText(ctx, [rHours(x.v.moving_time), x.v.distance ? distanceOf(x.v.distance, x.g || r.group) : "", t("recap.times", { n: x.v.count })].filter(Boolean).join(" · "), RX + 110, y + 80, 34, { color: P.muted, max: RW - 2 * RX - 110 });
    });
    return true;
  },
  rhythm(ctx, P, r) {
    recapTitle(ctx, P, r, t("recap.rhythm"));
    const best = recapMonths(ctx, P, r, RX, 560, RW - 2 * RX, 480, 34);
    rText(ctx, t("year.best_month", { m: new Date(2024, best, 1).toLocaleDateString(lang, { month: "long" }) }), RX, 1170, 44, { weight: 700 });
    rText(ctx, rHours(r.months[best].moving_time), RX, 1230, 38, { color: P.muted });
    const max = Math.max(1, ...r.weekdays), fav = r.weekdays.indexOf(max), slot = (RW - 2 * RX) / 7;
    r.weekdays.forEach((n, d) => {
      const bh = Math.max(4, (n / max) * 200);
      rBox(ctx, RX + d * slot + slot * 0.2, 1560 - bh, slot * 0.6, bh, 10, d === fav ? P.accent : P.dim);
      rText(ctx, new Date(2024, 0, 1 + d).toLocaleDateString(lang, { weekday: "short" }), RX + d * slot + slot / 2, 1610, 30, { color: P.muted, align: "center" });
    });
    rText(ctx, t("year.fav_day", { d: new Date(2024, 0, 1 + fav).toLocaleDateString(lang, { weekday: "long" }) }), RX, 1320, 44, { weight: 700 });
    return r.total.count > 0;
  },
  consistency(ctx, P, r) {
    recapTitle(ctx, P, r, t("recap.consistency"));
    rText(ctx, String(r.active_days), RX, 700, 170, { weight: 900 });
    rText(ctx, t("recap.days_of", { of: r.days_in_period, pct: Math.round((r.active_days / r.days_in_period) * 100) }), RX, 770, 42, { color: P.muted });
    // one row per month, one square per day
    const active = new Set(r.active_dates), cell = (RW - 2 * RX - 60) / 31, size = cell * 0.78;
    for (let m = 0; m < 12; m++) {
      const y = 850 + m * (cell + 6), days = new Date(r.year, m + 1, 0).getDate();
      rText(ctx, new Date(2024, m, 1).toLocaleDateString(lang, { month: "narrow" }), RX, y + size - 4, 26, { color: P.muted });
      for (let d = 1; d <= days; d++) {
        const iso = `${r.year}-${String(m + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
        rBox(ctx, RX + 60 + (d - 1) * cell, y, size, size, 5, active.has(iso) ? P.accent : iso > r.upto ? "rgba(255,255,255,.04)" : P.faint);
      }
    }
    const y = 850 + 12 * (cell + 6) + 110;
    rText(ctx, t("year.streak"), RX, y, 40, { weight: 700 });
    rText(ctx, t("year.streak_days", { n: r.best_streak }), RX, y + 80, 70, { weight: 800, color: P.accent });
    return r.active_days > 0;
  },
  highlights(ctx, P, r) {
    const items = [];
    const when = (a) => date(a.start_date_local, { day: "numeric", month: "long" });
    if (r.longest) items.push([t("year.longest"), distanceOf(r.longest.distance, r.longest.group), `${icon(r.longest.sport_type)} ${r.longest.name} · ${when(r.longest)}`]);
    if (r.highest && r.highest.elevation_gain > 0 && r.group !== "swim") items.push([t("year.highest"), elevation(r.highest.elevation_gain), `${icon(r.highest.sport_type)} ${r.highest.name} · ${when(r.highest)}`]);
    for (const x of r.records.filter((x) => x.personal_best)) items.push([`${t("recap.pb")} · ${t(`rec.${x.key}`)}`, duration(x.run.elapsed_time), `${x.run.name} · ${when(x.run)}`]);
    for (const race of r.races) items.push([`${t("recap.race")} · ${date(race.date, { day: "numeric", month: "long" })}`, duration(race.elapsed_time), `${race.name} · ${distanceOf(race.distance, "run")}`]);
    if (!items.length) return false;
    recapTitle(ctx, P, r, t("recap.highlights"));
    items.slice(0, 6).forEach(([label, value, sub], i) => {
      const y = 560 + i * 200;
      rBox(ctx, RX, y, RW - 2 * RX, 176, 26, P.faint);
      rText(ctx, label, RX + 32, y + 50, 30, { color: P.accent, weight: 700, max: RW - 2 * RX - 64 });
      rText(ctx, value, RX + 32, y + 112, 54, { weight: 800, max: RW - 2 * RX - 64 });
      rText(ctx, sub, RX + 32, y + 156, 30, { color: P.muted, max: RW - 2 * RX - 64 });
    });
    return true;
  },
  goals(ctx, P, r) {
    if (!r.goals.length && !r.period_goals.length) return false;
    recapTitle(ctx, P, r, t("goals.title"));
    let y = 600;
    for (const g of r.goals.slice(0, 4)) {
      const done = g.state === "done";
      rText(ctx, `${GROUP_ICON[g.sport_group]} ${g.beat_year ? t("goals.beat", { year: g.beat_year }) : t("goals.fixed", { value: goalValue(g.target, g) })}`, RX, y, 42, { weight: 700, max: 700 });
      rText(ctx, done ? "🏁" : `${Math.floor((g.done / g.target) * 100)}%`, RW - RX, y, 46, { weight: 800, color: P.accent, align: "right" });
      recapBar(ctx, P, RX, y + 30, RW - 2 * RX, g.done / g.target, 26);
      rText(ctx, `${goalValue(g.done, g)} / ${goalValue(g.target, g)}`, RX, y + 110, 34, { color: P.muted });
      y += 220;
    }
    for (const g of r.period_goals.slice(0, 3)) {
      rText(ctx, `${GROUP_ICON[g.sport_group]} ${t(`recap.goal_${g.period}`)}`, RX, y, 42, { weight: 700 });
      rText(ctx, `${g.hits} / ${g.count}`, RW - RX, y, 46, { weight: 800, color: P.accent, align: "right" });
      recapBar(ctx, P, RX, y + 30, RW - 2 * RX, g.hits / g.count, 26);
      rText(ctx, t(`recap.goal_hits_${g.period}`, { hits: g.hits, n: g.count }), RX, y + 110, 34, { color: P.muted });
      y += 220;
    }
    return true;
  },
  routes(ctx, P, r) {
    const lines = recapMap ? recapLines(r.routes) : [];
    const fav = r.courses.favourite;
    if (!lines.length && !fav && !r.courses.index) return false;
    recapTitle(ctx, P, r, t("recap.routes"));
    const mapped = recapMapDraw(ctx, P, lines, RX, 470, RW - 2 * RX, 700, P.route, 3.5);
    let y = mapped ? 1270 : 620;
    if (fav) {
      rText(ctx, t("recap.favourite"), RX, y, 36, { color: P.accent, weight: 700 });
      rText(ctx, fav.name, RX, y + 70, 56, { weight: 800, max: RW - 2 * RX - 200 });
      rText(ctx, `${GROUP_ICON[fav.group]} ${distanceOf(fav.distance, fav.group)} · ${t("recap.times", { n: fav.count })}`, RX, y + 125, 36, { color: P.muted });
      const thumb = recapLines([fav.polyline]);
      recapMapDraw(ctx, P, thumb.length ? thumb : [decodePolyline(fav.polyline)], RW - RX - 170, y - 30, 170, 170, P.accent, 5);
      y += 230;
    }
    if (r.courses.index) {
      rText(ctx, `i${r.courses.index}`, RX, y + 40, 90, { weight: 900, color: P.accent });
      rWrap(ctx, t("recap.index", { n: r.courses.index }), RX + 200, y, 34, 44, { color: P.muted, max: RW - 2 * RX - 200 });
    }
    return true;
  },
  outro(ctx, P, r) {
    drawStory(ctx, P, r, true);
    return true;
  },
};

// every image as a canvas: the story first, then the slides that have something to show
function recapCanvases(r) {
  const P = recapPalette(), make = () => {
    const c = document.createElement("canvas");
    c.width = RW; c.height = RH;
    return c;
  };
  const story = make();
  drawStory(story.getContext("2d"), P, r);
  const slides = [];
  for (const key of RECAP_SLIDES) {
    const c = make(), ctx = c.getContext("2d");
    recapFrame(ctx, P, r);
    if (RECAP_DRAW[key](ctx, P, r)) slides.push({ key, canvas: c });
  }
  // page numbers once it is known which slides there are
  const on = slides.filter((s) => !recapOff.has(s.key));
  on.forEach((s, i) => {
    if (s.key === "outro") return;
    const ctx = s.canvas.getContext("2d");
    rText(ctx, `${i + 1}/${on.length}`, RW - RX, 200, 32, { weight: 600, color: recapPalette().dim, align: "right" });
  });
  return { story, slides };
}

// ---- saving: one PNG, or several in a ZIP (stored, no compression: PNGs are compressed already) ----
const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    table[n] = c >>> 0;
  }
  return table;
})();
function crc32(bytes) {
  let c = 0xffffffff;
  for (let i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}
async function zipFiles(files) {
  const enc = new TextEncoder(), parts = [], central = [], now = new Date();
  const time = (now.getHours() << 11) | (now.getMinutes() << 5) | (now.getSeconds() >> 1);
  const day = ((now.getFullYear() - 1980) << 9) | ((now.getMonth() + 1) << 5) | now.getDate();
  let offset = 0;
  for (const f of files) {
    const data = new Uint8Array(await f.blob.arrayBuffer()), name = enc.encode(f.name), crc = crc32(data);
    const head = new DataView(new ArrayBuffer(30));
    [[0, 0x04034b50, 4], [4, 20], [10, time], [12, day], [14, crc, 4], [18, data.length, 4], [22, data.length, 4], [26, name.length]]
      .forEach(([at, v, n]) => (n === 4 ? head.setUint32(at, v, true) : head.setUint16(at, v, true)));
    parts.push(head, name, data);
    const entry = new DataView(new ArrayBuffer(46));
    [[0, 0x02014b50, 4], [4, 20], [6, 20], [12, time], [14, day], [16, crc, 4], [20, data.length, 4], [24, data.length, 4], [28, name.length], [42, offset, 4]]
      .forEach(([at, v, n]) => (n === 4 ? entry.setUint32(at, v, true) : entry.setUint16(at, v, true)));
    central.push(entry, name);
    offset += 30 + name.length + data.length;
  }
  const size = central.reduce((s, p) => s + p.byteLength, 0), end = new DataView(new ArrayBuffer(22));
  [[0, 0x06054b50, 4], [8, files.length], [10, files.length], [12, size, 4], [16, offset, 4]]
    .forEach(([at, v, n]) => (n === 4 ? end.setUint32(at, v, true) : end.setUint16(at, v, true)));
  return new Blob([...parts, ...central, end], { type: "application/zip" });
}
const canvasBlob = (c) => new Promise((resolve) => c.toBlob(resolve, "image/png"));
function saveBlob(blob, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
}
// on a phone: the system's share sheet (Instagram among the apps); anywhere else: download
async function shareImages(files) {
  const list = files.map((f) => new File([f.blob], f.name, { type: "image/png" }));
  try {
    await navigator.share({ files: list });
  } catch (e) {
    if (e.name !== "AbortError") alert(t("recap.share_failed"));
  }
}
const canShareFiles = () => !!navigator.canShare && navigator.canShare({ files: [new File([""], "x.png", { type: "image/png" })] });

async function renderRecap() {
  const view = $("#view");
  const r = await viewApi(`/api/recap/${recapYear}?group=${recapGroup || "all"}`);
  const groups = GROUP_ORDER.filter((g) => r.groups[g]);
  if (!recapGroup) {
    // to start with only the sport of the year (the most time), the one to show off; more can be added
    const main = groups.slice().sort((a, b) => (r.by_group[b]?.moving_time || 0) - (r.by_group[a]?.moving_time || 0))[0];
    recapGroup = main || "all";
    if (main) { history.replaceState(null, "", `#recap/${r.year}/${main}`); return renderRecap(); }
  }
  if (!r.total.count && r.group !== "all" && groups.length) { recapGroup = null; return renderRecap(); } // none of them that year
  const chosen = r.group === "all" ? groups : recapMembers(r.group);
  const highlights = recapHighlights(r);
  if (recapHighlight !== "auto" && !highlights[recapHighlight]) recapHighlight = "auto";
  const prefix = `trailbook-${r.year}${r.group !== "all" ? `-${r.group.replaceAll(",", "-")}` : ""}`;
  view.innerHTML = `
    <a href="#year/${r.year}/${chosen.length === 1 ? chosen[0] : "all"}" class="back">‹ ${esc(t("year.title", { year: r.year }))}</a>
    <h1>${esc(t("recap.title", { year: r.year }))}</h1>
    <div class="recap-controls">
      <div><label for="rcYear">${esc(t("goals.year"))}</label><select id="rcYear">${r.years.map((y) => `<option ${y === r.year ? "selected" : ""}>${y}</option>`).join("")}</select></div>
    </div>
    ${groups.length > 1 ? `<label>${esc(t("recap.sports"))}</label>
    <div class="chips recap-groups">${groups.map((g) => `<button class="chip ${chosen.includes(g) ? "on" : ""}" aria-pressed="${chosen.includes(g)}" data-rg="${g}"><span aria-hidden="true">${GROUP_ICON[g]}</span> ${esc(t(`group.${g}`))}</button>`).join("")}</div>
    <p class="muted goal-hint recap-hint">${esc(t("recap.sports_hint"))}</p>` : ""}
    ${r.running ? `<p class="muted">${esc(t("recap.running", { date: date(r.upto, { day: "numeric", month: "long" }) }))}</p>` : ""}
    ${!r.total.count ? `<div class="card muted">${esc(t("year.empty", { year: r.year }))}</div>` : `<div class="grid">
    <section class="card">
      <h2>${esc(t("recap.story"))}</h2>
      <p class="muted">${esc(t("recap.story_hint"))}</p>
      <div class="recap-story">
        <div class="recap-preview" id="rcStory"></div>
        <div class="recap-options">
          <label for="rcHighlight">${esc(t("recap.highlight"))}</label>
          <select id="rcHighlight">${RECAP_HIGHLIGHTS.filter((k) => k === "auto" || highlights[k]).map((k) => `<option value="${k}" ${k === recapHighlight ? "selected" : ""}>${esc(t(`recap.hl.${k}`))}</option>`).join("")}</select>
          <label class="goal-dash" style="margin-top:12px"><input type="checkbox" id="rcMap" ${recapMap ? "checked" : ""}> ${esc(t("recap.map"))}</label>
          <p class="muted goal-hint">${esc(t("recap.map_hint"))}</p>
          <div class="recap-buttons"><button class="primary" id="rcStorySave">${esc(t("recap.download"))}</button>
            ${canShareFiles() ? `<button id="rcStoryShare">${esc(t("recap.share"))}</button>` : ""}</div>
        </div>
      </div>
    </section>
    <section class="card">
      <h2>${esc(t("recap.reel"))}</h2>
      <p class="muted">${esc(t("recap.reel_hint"))}</p>
      <div class="recap-slides" id="rcSlides"></div>
      <div class="recap-buttons"><button class="primary" id="rcReelSave"></button>
        ${canShareFiles() ? `<button id="rcReelShare">${esc(t("recap.share"))}</button>` : ""}</div>
    </section></div>`}`;
  $("#rcYear").onchange = (e) => { location.hash = `#recap/${e.target.value}/${recapGroup}`; };
  view.querySelectorAll("[data-rg]").forEach((b) => (b.onclick = () => {
    const next = chosen.includes(b.dataset.rg) ? chosen.filter((g) => g !== b.dataset.rg) : [...chosen, b.dataset.rg];
    if (!next.length) return; // at least one
    location.hash = `#recap/${recapYear}/${GROUP_ORDER.filter((g) => next.includes(g)).join(",")}`;
  }));
  if (!r.total.count) return;

  let images;
  const reelFiles = async () => {
    const on = images.slides.filter((s) => !recapOff.has(s.key));
    return Promise.all(on.map(async (s, i) => ({ name: `${prefix}-${String(i + 1).padStart(2, "0")}-${s.key}.png`, blob: await canvasBlob(s.canvas) })));
  };
  const storyFile = async () => [{ name: `${prefix}-story.png`, blob: await canvasBlob(images.story) }];
  const draw = () => {
    images = recapCanvases(r);
    $("#rcStory").replaceChildren(images.story);
    $("#rcSlides").innerHTML = images.slides.map((s) => `<label class="recap-slide ${recapOff.has(s.key) ? "off" : ""}" data-slide="${s.key}">
      <span class="recap-img"></span><span class="recap-check"><input type="checkbox" ${recapOff.has(s.key) ? "" : "checked"}> ${esc(t(`recap.slide.${s.key}`))}</span></label>`).join("");
    images.slides.forEach((s) => $(`[data-slide="${s.key}"] .recap-img`).append(s.canvas));
    view.querySelectorAll("[data-slide] input").forEach((c) => (c.onchange = () => {
      const key = c.closest("[data-slide]").dataset.slide;
      if (c.checked) recapOff.delete(key); else recapOff.add(key);
      draw();
    }));
    const n = images.slides.filter((s) => !recapOff.has(s.key)).length;
    $("#rcReelSave").textContent = t("recap.download_reel", { n });
    $("#rcReelSave").disabled = !n;
    if ($("#rcReelShare")) $("#rcReelShare").disabled = !n;
  };
  draw();
  $("#rcHighlight").onchange = (e) => { recapHighlight = e.target.value; draw(); };
  $("#rcMap").onchange = (e) => { recapMap = e.target.checked; draw(); };
  $("#rcStorySave").onclick = async () => { const [f] = await storyFile(); saveBlob(f.blob, f.name); };
  $("#rcReelSave").onclick = async () => saveBlob(await zipFiles(await reelFiles()), `${prefix}-reel.zip`);
  if ($("#rcStoryShare")) $("#rcStoryShare").onclick = async () => shareImages(await storyFile());
  if ($("#rcReelShare")) $("#rcReelShare").onclick = async () => shareImages(await reelFiles());
}

// ---------- results: records · races · fitness ----------

// the four sections of the Results tab, switched with chips like the sport groups
function resultsTabs(current) {
  return `<div class="chips" role="tablist">${[["records", "nav.records_list"], ["races", "races.title"], ["form", "form.title"], ["goals", "goals.title"], ["weight", "weight.title"]].map(([v, k]) =>
    `<a class="chip ${v === current ? "on" : ""}" role="tab" href="#${v}">${esc(t(k))}</a>`).join("")}</div>`;
}

let racesCache = null;
async function loadRaces(force = false) {
  if (force || !racesCache) racesCache = (await api("GET", "/api/races")).races;
  return racesCache;
}
const RACE_DISTANCES = [["5k", 5000], ["10k", 10000], ["half", 21097.5], ["marathon", 42195], ["50k", 50000], ["100k", 100000]];

// filter of the race list: classic distances as ranges (a 30 km trail counts as a half, 55 km as 50 km)
const RACE_BUCKETS = [["5k", 0, 7500], ["10k", 7500, 16000], ["half", 16000, 32000], ["marathon", 32000, 46000], ["50k", 46000, 75000], ["100k", 75000, Infinity]];
const raceBucket = (m) => RACE_BUCKETS.find(([, lo, hi]) => m >= lo && m < hi)[0];
let racesFilter = null;

async function renderRaces(raceId) {
  if (raceId) return renderRacePrep(raceId);
  const view = $("#view");
  const all = await loadRaces(true);
  const counts = {};
  all.forEach((r) => (counts[raceBucket(r.distance)] = (counts[raceBucket(r.distance)] || 0) + 1));
  if (!counts[racesFilter]) racesFilter = null;
  const list = racesFilter ? all.filter((r) => raceBucket(r.distance) === racesFilter) : all;
  const kmRange = (lo, hi) => (hi === Infinity ? `≥ ${lo / 1000} km` : `${lo / 1000}–${hi / 1000} km`);
  const filter = Object.keys(counts).length > 1
    ? `<div class="chips" style="margin-bottom:12px"><button class="chip${racesFilter ? "" : " on"}" data-b="">${esc(t("races.all"))} · ${all.length}</button>${RACE_BUCKETS.filter(([k]) => counts[k])
        .map(([k, lo, hi]) => `<button class="chip${racesFilter === k ? " on" : ""}" data-b="${k}" title="${kmRange(lo, hi)}">${esc(t(`rec.${k}`))}${hi === Infinity ? "+" : ""} · ${counts[k]}</button>`).join("")}</div>`
    : "";
  detailPool = list.map((r) => r.activity).filter(Boolean);
  const item = (r) => `<a class="race card" href="#races/${r.id}">
      <span class="when">${r.days_to_go !== null ? `<b>${esc(t("races.in_days", { n: r.days_to_go }))}</b>` : esc(date(r.date))}</span>
      <span class="nm">${esc(r.name)}<small>${distance(r.distance, 1)}${r.days_to_go !== null ? ` · ${esc(date(r.date))}` : ""}</small></span>
      <span class="res num">${r.activity ? duration(r.activity.elapsed_time) : ""}</span></a>`;
  const upcoming = list.filter((r) => r.days_to_go !== null), past = list.filter((r) => r.days_to_go === null);
  view.innerHTML = `<h1>${esc(t("results.title"))}</h1>${resultsTabs("races")}
    <div class="grid" style="max-width:860px">
      ${filter ? `<div>${filter}</div>` : ""}
      ${upcoming.length ? `<section><h2>${esc(t("races.upcoming"))}</h2><div class="races">${upcoming.map(item).join("")}</div></section>` : ""}
      <section><h2>${esc(t("races.past"))}</h2>${past.length ? `<div class="races">${past.map(item).join("")}</div>`
        : `<p class="muted">${esc(t("races.none"))}</p>`}</section>
      <section class="card"><h3>${esc(t("races.add"))}</h3>
        <label for="rName">${esc(t("races.name"))}</label><input id="rName" maxlength="120" autocomplete="off">
        <div class="two"><div><label for="rDate">${esc(t("races.date"))}</label><input id="rDate" type="date"></div>
          <div><label for="rDist">${esc(t("races.distance_km"))}</label><input id="rDist" inputmode="decimal" autocomplete="off"></div></div>
        <div class="chips" style="margin-top:8px">${RACE_DISTANCES.map(([k, m]) => `<button class="chip" data-m="${m}">${esc(t(`rec.${k}`))}</button>`).join("")}</div>
        <div style="margin-top:12px"><button class="primary" id="rAdd">${esc(t("races.add_button"))}</button></div>
        <div class="msg bad" id="rMsg"></div>
        <p class="muted" style="font-size:14px;margin-bottom:0">${esc(t("races.mark_hint"))}</p>
      </section>
    </div>`;
  view.querySelectorAll("[data-b]").forEach((b) => (b.onclick = () => { racesFilter = b.dataset.b || null; renderRaces(); }));
  view.querySelectorAll("[data-m]").forEach((b) => (b.onclick = () => { $("#rDist").value = nf(b.dataset.m / 1000, b.dataset.m % 1000 ? 1 : 0); }));
  $("#rDate").onclick = (e) => { try { e.target.showPicker(); } catch { /* not supported */ } };
  $("#rAdd").onclick = async () => {
    const km = parseFloat($("#rDist").value.replace(",", "."));
    const body = { name: $("#rName").value.trim(), date: $("#rDate").value, distance: km * 1000 };
    if (!body.name || !body.date || !(km > 0)) { $("#rMsg").textContent = t("races.invalid"); return; }
    await api("POST", "/api/races", body);
    renderRaces();
  };
}

const PREP_WEEKS = [8, 12, 16, 20, 24, 30];
// default build-up by race distance: short races need weeks, ultras need months
const prepWeeks = (meters) => (meters <= 10500 ? 8 : meters <= 22000 ? 12 : meters <= 43000 ? 16 : meters <= 60000 ? 20 : 24);

async function renderRacePrep(raceId, weeks = null, compareId = null) {
  const view = $("#view");
  const list = await loadRaces();
  weeks ??= prepWeeks(list.find((x) => x.id === raceId)?.distance || 0);
  const p = await viewApi(`/api/races/${raceId}/prep?weeks=${weeks}`);
  const other = compareId ? await viewApi(`/api/races/${compareId}/prep?weeks=${weeks}`) : null;
  const r = p.race, s = p.summary, raceIds = new Set(list.map((x) => x.activity?.id).filter(Boolean));
  detailPool = [r.activity, s.longest, s.peak_week?.longest, ...p.weeks.map((w) => w.longest), p.recovery?.first_run].filter(Boolean);
  const km = (m) => (units === "imperial" ? m / KM_PER_MI : m) / 1000;
  const W = 600, H = 190, B = 22, max = Math.max(1, ...p.weeks.map((w) => km(w.distance)), ...(other ? other.weeks.map((w) => km(w.distance)) : []));
  const bw = W / p.weeks.length, gap = Math.min(12, bw * 0.3), labelEvery = p.weeks.length > 16 ? 2 : 1;
  const chart = `<svg class="bars" viewBox="0 0 ${W} ${H}" role="img">${p.weeks.map((w, i) => {
    const h = ((H - B - 14) * km(w.distance)) / max, x = i * bw + gap / 2, y = H - B - h;
    const o = other?.weeks[i], oh = o ? ((H - B - 14) * km(o.distance)) / max : 0;
    return `<rect class="${w.future ? "future" : ""}" x="${x}" y="${y}" width="${bw - gap}" height="${Math.max(h, w.distance ? 2 : 0)}" rx="3"><title>${esc(t("races.week_n", { n: -w.week }))}: ${distance(w.distance)}</title></rect>` +
      (o ? `<rect class="cmp" x="${x + (bw - gap) / 2 - 3}" y="${H - B - oh - 2}" width="6" height="4" rx="2"><title>${esc(other.race.name)}: ${distance(o.distance)}</title></rect>` : "") +
      (w.distance && p.weeks.length <= 16 ? `<text x="${x + (bw - gap) / 2}" y="${y - 4}" text-anchor="middle">${nf(km(w.distance), 0)}</text>` : "") +
      ((p.weeks.length - i) % labelEvery === 0 ? `<text x="${x + (bw - gap) / 2}" y="${H - 6}" text-anchor="middle">${w.week}</text>` : "");
  }).join("")}</svg>`;
  const tiles = [
    [distance(s.distance, 0), "races.total"], [distance(s.per_week, 1), "races.per_week"],
    [s.peak_week ? distance(s.peak_week.distance, 1) : "–", "races.peak"], [s.longest ? distance(s.longest.distance, 1) : "–", "races.longest"],
    [String(s.runs), "races.runs"], [elevation(s.elevation_gain), "act.elevation"],
  ];
  view.innerHTML = `<a href="#races" class="back">‹ ${esc(t("races.title"))}</a>
    <h1 style="margin-bottom:4px">🏁 ${esc(r.name)}</h1>
    <p class="muted" style="margin-top:0">${esc(date(r.date))} · ${distance(r.distance, 1)}${r.days_to_go !== null ? ` · <b>${esc(t("races.in_days", { n: r.days_to_go }))}</b>` : ""}
      ${r.activity ? ` · ${esc(t("races.result"))} <b class="num">${duration(r.activity.elapsed_time)}</b> <button class="link" data-id="${r.activity.id}">${esc(t("races.show"))}</button>` : ""}</p>
    <div class="prep-bar">
      <select id="pWeeks" aria-label="${esc(t("races.weeks"))}">${PREP_WEEKS.map((n) => `<option value="${n}">${esc(t("races.weeks_n", { n }))}</option>`).join("")}</select>
      <select id="pCompare" aria-label="${esc(t("races.compare"))}"><option value="">${esc(t("races.compare_none"))}</option>
        ${list.filter((x) => x.id !== r.id).map((x) => `<option value="${x.id}">${esc(t("races.compare_with", { name: x.name }))}</option>`).join("")}</select>
      <button class="danger" id="pDelete">${esc(t("races.delete"))}</button>
    </div>
    <div class="grid">
      <div class="kpis six">${tiles.map(([v, k]) => `<div class="card kpi"><div class="lbl">${esc(t(k))}</div><div class="val num">${v}</div></div>`).join("")}</div>
      ${s.taper !== null ? `<div class="card muted" style="font-size:14px">${esc(t("races.taper", { pct: Math.round(s.taper * 100) }))}</div>` : ""}
      ${recoveryCard(p, other)}
      <section class="card"><h2>${esc(t("races.weekly"))}${other ? ` <span class="legend-cmp">▬ ${esc(other.race.name)}</span>` : ""}</h2>${chart}</section>
      <section class="card"><table class="weeks num"><thead><tr><th>${esc(t("races.week"))}</th><th class="r">${esc(t("act.distance"))}</th>
        <th class="r">${esc(t("act.time"))}</th><th class="r">${esc(t("races.runs"))}</th><th>${esc(t("races.longest"))}</th></tr></thead><tbody>
        ${[...p.weeks].reverse().map((w) => `<tr class="${w.future ? "future" : ""}"><td>${w.week}<small>${esc(date(w.start, { day: "numeric", month: "short" }))}</small></td>
          <td class="r">${w.distance ? distance(w.distance, 1) : "–"}</td><td class="r">${w.moving_time ? hours(w.moving_time) : "–"}</td><td class="r">${w.runs || "–"}</td>
          <td>${w.longest ? `<button class="link" data-id="${w.longest.id}">${raceIds.has(w.longest.id) ? "🏁 " : ""}${distance(w.longest.distance, 1)}</button>` : "–"}</td></tr>`).join("")}</tbody></table></section>
    </div>
    <div class="side" id="side"></div>`;
  $("#pWeeks").value = String(weeks);
  $("#pCompare").value = compareId ? String(compareId) : "";
  $("#pWeeks").onchange = (e) => renderRacePrep(raceId, +e.target.value, compareId);
  $("#pCompare").onchange = (e) => renderRacePrep(raceId, weeks, e.target.value ? +e.target.value : null);
  $("#pDelete").onclick = async () => {
    if (!confirm(t("races.delete_confirm"))) return;
    await api("DELETE", `/api/races/${raceId}`); racesCache = null; location.hash = "#races";
  };
  view.querySelectorAll("[data-id]").forEach((el) => (el.onclick = () => showDetail(+el.dataset.id)));
}

// after a past race: the first run and the 4 weeks after, against the average week of the build-up
function recoveryCard(p, other) {
  const rc = p.recovery;
  if (!rc) return "";
  const base = p.summary.per_week, orc = other?.recovery;
  const first = rc.first_run
    ? `${esc(t("recovery.first", { n: rc.days_to_first_run }))}<br>${esc(date(rc.first_run.start_date_local, { day: "numeric", month: "short" }))}, ${distance(rc.first_run.distance, 1)} <button class="link" data-id="${rc.first_run.id}">${esc(t("races.show"))}</button>`
    : esc(t("recovery.none", { n: rc.days_since }));
  const cmp = orc ? `<br><span class="cmp-txt">▬ ${esc(orc.first_run ? t("recovery.compare", { name: other.race.name, n: orc.days_to_first_run }) : t("recovery.compare_none", { name: other.race.name }))}</span>` : "";
  return `<section class="card recovery"><h2>${esc(t("recovery.title"))}</h2><p style="margin-top:0">${first}${cmp}</p>
    ${rc.weeks.length ? `<table class="weeks num"><thead><tr><th>${esc(t("races.week"))}</th><th class="r">${esc(t("act.distance"))}</th><th class="r runs">${esc(t("races.runs"))}</th>
      ${base ? `<th class="r">${esc(t("recovery.of_prep"))}</th>` : ""}${orc ? `<th class="r cmp-txt" title="${esc(other.race.name)}">▬</th>` : ""}</tr></thead><tbody>
      ${rc.weeks.map((w, i) => `<tr class="${w.partial ? "future" : ""}"><td>+${w.week}<small>${esc(date(w.start, { day: "numeric", month: "short" }))}${w.partial ? ` · ${esc(t("recovery.partial"))}` : ""}</small></td>
        <td class="r">${w.distance ? distance(w.distance, 1) : "–"}</td><td class="r runs">${w.runs || "–"}</td>
        ${base ? `<td class="r">${Math.round((w.distance / base) * 100)}%</td>` : ""}
        ${orc ? `<td class="r cmp-txt">${orc.weeks[i] ? (orc.weeks[i].distance ? distance(orc.weeks[i].distance, 1) : "–") : ""}</td>` : ""}</tr>`).join("")}</tbody></table>` : ""}
  </section>`;
}

// mark / unmark an activity as a race, from the activity details
async function raceButton(a) {
  const box = $("#raceToggle");
  if (!box) return;
  const list = await loadRaces();
  const race = list.find((r) => r.activity_id === a.id);
  box.innerHTML = race
    ? `<a href="#races/${race.id}" class="race-on">🏁 ${esc(t("races.is_race"))}</a> <button class="link" id="raceOff">${esc(t("races.unmark"))}</button>`
    : `<button id="raceOn">🏁 ${esc(t("races.mark"))}</button>`;
  $("#raceOn")?.addEventListener("click", async () => { await api("POST", "/api/races", { activity_id: a.id }); racesCache = null; raceButton(a); });
  $("#raceOff")?.addEventListener("click", async () => { await api("DELETE", `/api/races/${race.id}`); racesCache = null; raceButton(a); });
}

async function renderForm() {
  const view = $("#view");
  const f = await viewApi("/api/form");
  detailPool = f.recent.map((x) => ({ ...x, group: "run", sport_type: "Run", start_date_local: x.date, moving_time: Math.round(x.pace * x.distance / 1000) }));
  const pc = (s) => (s ? pace(1000, s, "Run", "run") : "–");
  const mmssOnly = (s) => pc(s).replace(/ \/.*/, ""); // axis labels: "5:03"; the unit is in the title
  const cmp = (key, label) => {
    const x = f[key];
    const diff = f.now.pace_at_hr && x.pace_at_hr ? f.now.pace_at_hr - x.pace_at_hr : null; // negative: faster now
    return `<div class="card kpi"><div class="lbl">${esc(t(label))}</div><div class="val num">${pc(x.pace_at_hr)}</div>
      <div class="sub">${esc(t("form.runs", { n: x.runs }))}${key !== "now" && diff !== null ? ` · <span class="${diff <= 0 ? "up" : "down"}">${diff <= 0 ? "−" : "+"}${Math.abs(Math.round(diff))} s/km</span>` : ""}</div></div>`;
  };
  view.innerHTML = `<h1>${esc(t("results.title"))}</h1>${resultsTabs("form")}
    <p class="muted" style="font-size:14px;margin-top:0">${esc(t("form.note", { hr: f.reference_hr }))}</p>
    ${!f.runs ? `<div class="card muted">${esc(t("form.empty"))}</div>` : `
    <div class="grid">
      <div class="kpis">${cmp("now", "form.now")}${cmp("three_months_ago", "form.3m")}${cmp("year_ago", "form.1y")}
        <div class="card kpi"><div class="lbl">${esc(t("form.all_runs"))}</div><div class="val num">${f.runs}</div></div></div>
      <section class="card"><div class="cal-head"><h2>${esc(t("form.trend", { hr: f.reference_hr }))}</h2>
        <select id="fRange" style="width:auto"><option value="12">${esc(t("form.12m"))}</option><option value="36">${esc(t("form.3y"))}</option><option value="0">${esc(t("form.all"))}</option></select></div>
        <div id="fTrend"></div><p class="muted" style="font-size:13px;margin-bottom:0">${esc(t("form.trend_note"))}</p></section>
      <section class="card"><h2>${esc(t("form.scatter"))}</h2><div id="fScatter"></div></section>
    </div>`}
    <div class="side" id="side"></div>`;
  if (!f.runs) return;
  const drawTrend = (months) => {
    const items = months ? f.monthly.slice(-months) : f.monthly;
    const el = $("#fTrend"), W = Math.max(320, el.clientWidth), H = 200, L = 44, B = 22, T = 10;
    // the scale comes from months with at least 3 runs; a month with one odd run is pinned to the edge
    const solid = items.filter((m) => m.runs >= 3).map((m) => m.pace_at_hr);
    const vals = solid.length ? solid : items.map((m) => m.pace_at_hr);
    const lo = Math.min(...vals), hi = Math.max(...vals), span = hi - lo || 1;
    const clamp = (v) => Math.min(hi, Math.max(lo, v));
    const X = (i) => L + (i + 0.5) * ((W - L - 8) / items.length);
    const Y = (v) => T + ((clamp(v) - lo) / span) * (H - T - B); // faster (smaller) pace is higher on the chart
    // the line joins the solid months only; months with one or two runs stay as grey dots
    const pts = items.map((m, i) => (m.runs >= 3 || !solid.length ? `${X(i).toFixed(1)},${Y(m.pace_at_hr).toFixed(1)}` : null)).filter(Boolean).join(" ");
    const step = Math.ceil(items.length / Math.max(2, Math.floor((W - L) / 46))); // a label every ~46 px
    el.innerHTML = `<svg class="trend" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}">
      ${[lo, (lo + hi) / 2, hi].map((v) => `<text x="${L - 6}" y="${Y(v) + 4}" text-anchor="end">${mmssOnly(v)}</text><line x1="${L}" x2="${W - 8}" y1="${Y(v)}" y2="${Y(v)}"/>`).join("")}
      <polyline points="${pts}"/>
      ${items.map((m, i) => `<circle cx="${X(i)}" cy="${Y(m.pace_at_hr)}" r="${m.runs >= 3 ? 4 : 2.5}" class="${m.runs >= 3 ? "" : "weak"}"><title>${esc(m.month)}: ${pc(m.pace_at_hr)} · ${esc(t("form.runs", { n: m.runs }))}</title></circle>` +
        (i % step === 0 ? `<text x="${X(i)}" y="${H - 6}" text-anchor="middle">${esc(m.month.slice(2).replace("-", "."))}</text>` : "")).join("")}
    </svg>`;
  };
  const drawScatter = () => {
    const el = $("#fScatter"), W = Math.max(320, el.clientWidth), H = 220, L = 44, B = 30, T = 10;
    if (!f.recent.length) { el.innerHTML = `<p class="muted">${esc(t("form.no_recent"))}</p>`; return; }
    const hrs = f.recent.map((x) => x.hr), paces = f.recent.map((x) => x.pace);
    const h0 = Math.min(...hrs) - 3, h1 = Math.max(...hrs) + 3, p0 = Math.min(...paces) - 10, p1 = Math.max(...paces) + 10;
    const X = (hr) => L + ((hr - h0) / (h1 - h0)) * (W - L - 10), Y = (p) => T + ((p - p0) / (p1 - p0)) * (H - T - B);
    el.innerHTML = `<svg class="trend" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}">
      ${[p0 + 10, (p0 + p1) / 2, p1 - 10].map((v) => `<text x="${L - 6}" y="${Y(v) + 4}" text-anchor="end">${mmssOnly(v)}</text><line x1="${L}" x2="${W - 10}" y1="${Y(v)}" y2="${Y(v)}"/>`).join("")}
      ${[Math.ceil(h0 / 10) * 10, Math.round((h0 + h1) / 20) * 10, Math.floor(h1 / 10) * 10].map((h) => `<text x="${X(h)}" y="${H - 10}" text-anchor="middle">${h}</text>`).join("")}
      ${f.recent.map((x) => `<circle class="dot" data-id="${x.id}" cx="${X(x.hr)}" cy="${Y(x.pace)}" r="5"><title>${esc(x.name)} · ${esc(date(x.date))}: ${pc(x.pace)}, ${Math.round(x.hr)} ${esc(t("form.bpm"))}</title></circle>`).join("")}
    </svg>`;
    el.querySelectorAll("circle[data-id]").forEach((c) => (c.onclick = () => showDetail(+c.dataset.id)));
  };
  $("#fRange").onchange = (e) => drawTrend(+e.target.value);
  drawTrend(12);
  drawScatter();
}

// ---------- goals: yearly targets, "beat year X" or an own number ----------

const GOAL_UNITS = { distance: () => (units === "imperial" ? "mi" : "km"), time: () => "h", elevation: () => (units === "imperial" ? "ft" : "m") };
// a goal value in the measure's unit: km (m for swimming), hours, metres of elevation
function goalValue(v, g, digits = 0) {
  if (g.metric === "time") return `${nf(v / 3600, digits)} h`;
  if (g.metric === "elevation") return elevation(v);
  return v > 0 ? distanceOf(v, g.sport_group, digits) : `0 ${g.sport_group === "swim" ? (units === "imperial" ? "yd" : "m") : GOAL_UNITS.distance()}`;
}
// what a weekly / monthly rule asks for, in a few words: "20 km" or "auto +10%"
const ruleText = (r, g) => (r.mode === "auto" ? t("goals.auto_short", { pct: nf(r.increase, 0) }) : goalValue(r.target, g, 1));
const goalTitle = (g) => g.period && g.period !== "year"
  ? `${GROUP_ICON[g.sport_group]} ${t(`group.${g.sport_group}`)} · ${g.rule?.mode === "auto" ? t(`goals.auto_${g.period}`, { pct: nf(g.rule.increase, 0) }) : t(`goals.every_${g.period}`, { value: goalValue(g.rule ? g.rule.target : g.target, g, 1) })}`
  : `${GROUP_ICON[g.sport_group]} ${t(`group.${g.sport_group}`)} ${g.year} · ${g.beat_year ? t("goals.beat", { year: g.beat_year }) : t("goals.fixed", { value: goalValue(g.target, g) })}`;
const goalPct = (g) => (g.target ? Math.floor((g.done / g.target) * 100) : 0);
function goalBar(g, small = false) {
  const pct = Math.min(100, (g.done / g.target) * 100), plan = Math.min(100, (g.plan_today / g.target) * 100);
  return `<div class="goal-bar${small ? " small" : ""}" role="progressbar" aria-valuenow="${Math.round(pct)}" aria-valuemin="0" aria-valuemax="100">
    <div style="width:${pct}%"></div>${g.day >= 0 && g.remaining_days ? `<span class="mark" style="left:${plan}%" title="${esc(t("goals.plan_today", { value: goalValue(g.plan_today, g) }))}"></span>` : ""}</div>`;
}

// a goal value typed in the measure's unit (km or mi, m or yd for swimming, hours, m or ft) and back
const goalUnit = (metric, group) => (metric === "distance" && group === "swim" ? (units === "imperial" ? "yd" : "m") : GOAL_UNITS[metric]());
const goalFromInput = (n, metric, group) => metric === "time" ? n * 3600
  : metric === "elevation" ? (units === "imperial" ? n / 3.28084 : n)
  : group === "swim" ? (units === "imperial" ? n / 1.09361 : n)
  : n * 1000 * (units === "imperial" ? KM_PER_MI : 1);
const goalToInput = (v, metric, group) => {
  if (v == null) return "";
  const n = metric === "time" ? v / 3600
    : metric === "elevation" ? (units === "imperial" ? v * 3.28084 : v)
    : group === "swim" ? (units === "imperial" ? v * 1.09361 : v)
    : v / 1000 / (units === "imperial" ? KM_PER_MI : 1);
  return String(Math.round(n * 10) / 10);
};

// the rule of a weekly / monthly goal: a fixed target, or auto (the mean of the periods before + a few %)
function ruleFields(p, period, metric, group, rule = { mode: "fixed" }, adding = false) {
  const unit = goalUnit(metric, group), auto = rule.mode === "auto";
  return `<div class="goal-kind" data-modes="${p}">
      <label><input type="radio" name="${p}Mode" value="fixed" ${auto ? "" : "checked"}> ${esc(t("goals.mode_fixed"))}</label>
      <label><input type="radio" name="${p}Mode" value="auto" ${auto ? "checked" : ""}> ${esc(t("goals.mode_auto"))}</label></div>
    <div id="${p}FixedBox" ${auto ? "hidden" : ""}><label for="${p}Value" data-unit-label="goals.value">${esc(t("goals.value", { unit }))}</label>
      <input id="${p}Value" inputmode="decimal" autocomplete="off" value="${esc(goalToInput(rule.mode === "fixed" ? rule.target : null, metric, group))}">
      ${adding ? `<p class="muted goal-hint">${esc(t("goals.fixed_hint"))}</p>` : ""}</div>
    <div id="${p}AutoBox" ${auto ? "" : "hidden"}>
      <div class="two"><div><label for="${p}Min" data-unit-label="goals.min">${esc(t("goals.min", { unit }))}</label><input id="${p}Min" inputmode="decimal" autocomplete="off" value="${esc(goalToInput(rule.min_target, metric, group))}"></div>
        <div><label for="${p}Max" data-unit-label="goals.max">${esc(t("goals.max", { unit }))}</label><input id="${p}Max" inputmode="decimal" autocomplete="off" value="${esc(goalToInput(rule.max_target, metric, group))}"></div></div>
      <label for="${p}Pct">${esc(t("goals.increase"))}</label><input id="${p}Pct" inputmode="decimal" autocomplete="off" value="${esc(String(rule.increase ?? 10))}">
      <p class="muted goal-hint" data-auto-hint>${esc(t(`goals.auto_hint_${period}`))}</p></div>`;
}
const ruleMode = (p) => document.querySelector(`[name=${p}Mode]:checked`).value;
function bindRuleFields(p, onChange = () => {}) {
  document.querySelectorAll(`[name=${p}Mode]`).forEach((r) => (r.onchange = () => {
    $(`#${p}FixedBox`).hidden = ruleMode(p) !== "fixed";
    $(`#${p}AutoBox`).hidden = ruleMode(p) !== "auto";
    onChange();
  }));
}
// the fields as the API takes them, or a message key when something is missing or wrong
function readRule(p, metric, group) {
  const num = (id) => parseNumber($(`#${p}${id}`).value);
  if (ruleMode(p) === "fixed") {
    const n = num("Value");
    return n > 0 ? { mode: "fixed", target: goalFromInput(n, metric, group) } : "goals.invalid";
  }
  const min = num("Min"), max = num("Max"), pct = num("Pct");
  if (!(min > 0) || (max !== null && !(max >= min)) || (pct !== null && !(pct >= 0 && pct <= 100))) return "goals.auto_invalid";
  return { mode: "auto", min_target: goalFromInput(min, metric, group), max_target: max === null ? null : goalFromInput(max, metric, group), increase: pct ?? 10 };
}

// weekly / monthly goals: the current period against an even plan, then the finished periods as bars
const periodLabel = (g, start) => {
  const d = new Date(`${start}T12:00:00`);
  return g.period === "week" ? d.toLocaleDateString(lang, { day: "numeric", month: "numeric" })
    : d.toLocaleDateString(lang, { month: "short" }).replace(".", "");
};
function periodGoalCard(g) {
  const v = (x, digits = 0) => goalValue(Math.abs(x), g, digits);
  const lines = [];
  if (g.state === "done") lines.push(esc(t("goals.over_by", { value: v(g.done - g.target, 1) })));
  else {
    const plan = g.training_plan, vsPlan = g.done - (plan ? plan.due : g.plan_today);
    lines.push(esc(t(vsPlan < 0 ? "goals.behind_plan" : "goals.ahead_plan", { value: v(vsPlan, 1) })) + (plan && plan.due < g.plan_today ? ` (${esc(t("goals.training_today_left"))})` : ""));
    lines.push(`<b>${esc(t(`goals.left_${g.period}`, { value: v(g.target - g.done, 1), days: g.remaining_days + 1, n: g.remaining_days + 1 }))}</b>`);
    if (plan) lines.push(esc(t(`goals.training_left_${g.period}`, { value: v(plan.left, 1) })) + (plan.short > g.target / 100 ? ` – ${esc(t("goals.training_short", { value: v(plan.short, 1) }))}` : ""));
    else if (g.remaining_days > 0) lines.push(esc(t("goals.per_day", { value: v(g.need_per_day, 1) })));
  }
  const counted = g.history.filter((h) => !h.before_goal).length; // periods since the goal was set
  if (counted) lines.push(esc(t(`goals.hits_${g.period}`, { hits: g.hits, n: counted })) + (g.streak > 1 ? ` · ${esc(t(`goals.streak_${g.period}`, { n: g.streak }))}` : ""));
  const rules = [];
  if (g.only) rules.push(`${esc(t(`goals.only_${g.period}`, { value: goalValue(g.target, g, 1), usual: goalValue(g.usual, g, 1) }))} <button class="link" data-undo="${g.id}/${g.only.id}">${esc(t("goals.undo_only"))}</button>`);
  else if (g.rule?.mode === "auto") {
    const r = g.rule, limits = r.max_target ? t("goals.auto_range", { min: goalValue(r.min_target, g, 1), max: goalValue(r.max_target, g, 1) }) : t("goals.auto_min", { min: goalValue(r.min_target, g, 1) });
    rules.push(esc(t(`goals.auto_line_${g.period}`, { n: g.auto_periods, base: goalValue(g.auto_base, g, 1), pct: nf(r.increase, 0), value: goalValue(g.target, g, 1) })) + ` (${esc(limits)})`);
  }
  if (g.upcoming) rules.push(`${esc(t("goals.upcoming", { date: date(g.upcoming.start, { day: "numeric", month: "long" }), value: ruleText(g.upcoming, g) }))} <button class="link" data-undo="${g.id}/${g.upcoming.id}">${esc(t("goals.undo_upcoming"))}</button>`);
  const when = ["now", "next", "only"].map((w) => `<label><input type="radio" name="e${g.id}When" value="${w}" ${w === "now" ? "checked" : ""}> ${esc(t(`goals.when_${w}_${g.period}`))}</label>`).join("");
  return `<section class="card goal" data-goal="${g.id}">
    <div class="goal-head"><h2>${esc(goalTitle(g))}</h2><span class="goal-state ${g.state}">${esc(t(`goals.state.${g.state}`))}</span></div>
    <div class="goal-num num"><b>${esc(goalValue(g.done, g, 1))}</b> / ${esc(goalValue(g.target, g, 1))} <span class="muted">${goalPct(g)}%</span></div>
    ${goalBar(g)}
    ${g.remaining_days ? `<div class="muted goal-plan">▲ ${esc(t("goals.plan_today", { value: goalValue(g.plan_today, g, 1) }))}${g.training_plan ? ` (${esc(t("goals.by_training"))})` : ""}</div>` : ""}
    <p class="goal-lines">${lines.join("<br>")}</p>
    ${rules.length ? `<p class="goal-lines goal-rules">${rules.join("<br>")}</p>` : ""}
    <div class="goal-chart" data-chart="${g.id}"></div>
    <div class="goal-edit" id="e${g.id}Box" hidden>
      <h3>${esc(t("goals.edit"))}</h3>
      ${ruleFields(`e${g.id}`, g.period, g.metric, g.sport_group, g.only || g.rule)}
      <div class="goal-when">${when}</div>
      <p class="muted goal-hint">${esc(t(`goals.when_hint_${g.period}`))}</p>
      <div style="margin-top:10px; display:flex; gap:10px"><button class="primary" data-save="${g.id}">${esc(t("goals.edit_save"))}</button><button data-cancel="${g.id}">${esc(t("goals.edit_cancel"))}</button></div>
      <div class="msg bad" id="e${g.id}Msg"></div>
    </div>
    <div class="goal-foot"><label class="goal-dash"><input type="checkbox" data-dash="${g.id}" ${g.dashboard ? "checked" : ""}> ${esc(t("goals.on_dashboard"))}</label>
      <span class="goal-actions"><button class="link" data-edit="${g.id}">${esc(t("goals.edit"))}</button>
      <button class="link danger-link" data-del="${g.id}">${esc(t("goals.delete"))}</button></span></div>
  </section>`;
}

// the change form of a weekly / monthly goal: "this period only" takes a fixed target
function bindGoalEdit(g) {
  const p = `e${g.id}`, box = $(`#${p}Box`);
  const only = document.querySelector(`[name=${p}When][value=only]`);
  const sync = () => {
    only.disabled = ruleMode(p) === "auto";
    if (only.disabled && only.checked) document.querySelector(`[name=${p}When][value=now]`).checked = true;
  };
  bindRuleFields(p, sync);
  sync();
  document.querySelector(`[data-edit="${g.id}"]`).onclick = () => { box.hidden = !box.hidden; };
  document.querySelector(`[data-cancel="${g.id}"]`).onclick = () => { box.hidden = true; };
  document.querySelector(`[data-save="${g.id}"]`).onclick = async () => {
    const rule = readRule(p, g.metric, g.sport_group);
    if (typeof rule === "string") { $(`#${p}Msg`).textContent = t(rule); return; }
    const when = document.querySelector(`[name=${p}When]:checked`).value;
    try { await api("POST", `/api/goals/${g.id}/changes`, { ...rule, when }); renderGoals(); } catch { $(`#${p}Msg`).textContent = t("goals.invalid"); }
  };
}

function drawPeriodChart(el, g) {
  const bars = [...g.history.map((h) => ({ target: g.target, ...h, now: false })), { start: g.start, done: g.done, target: g.target, hit: g.done >= g.target, now: true }];
  const W = Math.max(300, el.clientWidth), H = 150, L = 8, R = 8, T = 16, B = 22;
  const top = Math.max(...bars.map((b) => Math.max(b.done, b.target))) * 1.1 || 1;
  const slot = (W - L - R) / bars.length, bw = Math.min(34, slot * 0.7);
  const Y = (v) => H - B - (v / top) * (H - T - B);
  const every = slot < 44 ? 2 : 1; // labels of every other bar on a phone, always the current one
  el.innerHTML = `<svg class="goal-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${esc(goalTitle(g))}">
    ${bars.map((b, i) => {
      const x = L + slot * i + (slot - bw) / 2;
      return `<rect class="bar${b.hit ? " hit" : ""}${b.now ? " now" : ""}" x="${x.toFixed(1)}" y="${Y(b.done).toFixed(1)}" width="${bw.toFixed(1)}" height="${(H - B - Y(b.done)).toFixed(1)}" rx="3"><title>${esc(periodLabel(g, b.start))}: ${esc(goalValue(b.done, g, 1))} / ${esc(goalValue(b.target, g, 1))}</title></rect>
        ${(bars.length - 1 - i) % every === 0 ? `<text x="${(x + bw / 2).toFixed(1)}" y="${H - 6}" text-anchor="middle">${esc(periodLabel(g, b.start))}</text>` : ""}`;
    }).join("")}
    <polyline class="target" points="${bars.map((b, i) => `${(L + slot * i).toFixed(1)},${Y(b.target).toFixed(1)} ${(L + slot * (i + 1)).toFixed(1)},${Y(b.target).toFixed(1)}`).join(" ")}"/>
    <text class="target-lbl" x="${W - R}" y="${Y(g.target) - 4}" text-anchor="end">${esc(goalValue(g.target, g, 1))}</text>
  </svg>`;
}

function goalCard(g) {
  if (g.period && g.period !== "year") return periodGoalCard(g);
  const v = (x, digits = 0) => goalValue(Math.abs(x), g, digits);
  const running = g.day >= 0 && (g.open ?? g.remaining_days > 0);
  const lines = [];
  if (g.day < 0) lines.push(esc(t("goals.not_started")));
  if (running && g.state !== "done") {
    const vsPlan = g.done - g.plan_today;
    let line = esc(t(vsPlan < 0 ? "goals.behind_plan" : "goals.ahead_plan", { value: v(vsPlan) }));
    if (g.beat_today !== null) line += ` · ${esc(t(g.done < g.beat_today ? "goals.behind_year" : "goals.ahead_year", { value: v(g.done - g.beat_today), year: g.beat_year }))}`;
    lines.push(line);
    lines.push(`<b>${esc(t("goals.need", { value: v(g.need_per_week, 1), days: g.remaining_days + 1 }))}</b>`);
    const gap = g.projection - g.target;
    lines.push(`${esc(t("goals.projection", { pace: v(g.week_pace, 1), value: v(g.projection) }))} → ${esc(t(gap < 0 ? "goals.short" : "goals.spare", { value: v(gap) }))}`);
  }
  if (!running && g.day >= 0) lines.push(esc(t(g.done >= g.target ? "goals.over_by" : "goals.missed_by", { value: v(g.done - g.target) })));
  if (g.state === "done" && running) lines.push(esc(t("goals.over_by", { value: v(g.done - g.target) })));
  const week = running && g.state !== "done" && g.week_need > 0
    ? `<div class="goal-week"><span>${esc(t("goals.week", { done: v(g.week_done, 1), need: v(g.week_need, 1) }))}</span>
        <div class="goal-bar small"><div style="width:${Math.min(100, (g.week_done / g.week_need) * 100)}%"></div></div></div>` : "";
  return `<section class="card goal" data-goal="${g.id}">
    <div class="goal-head"><h2>${esc(goalTitle(g))}</h2>${g.state === "upcoming" ? "" : `<span class="goal-state ${g.state}">${esc(t(`goals.state.${g.state}`))}</span>`}</div>
    <div class="goal-num num"><b>${esc(goalValue(g.done, g))}</b> / ${esc(goalValue(g.target, g))} <span class="muted">${goalPct(g)}%</span></div>
    ${goalBar(g)}
    ${g.day >= 0 && g.remaining_days ? `<div class="muted goal-plan">▲ ${esc(t("goals.plan_today", { value: goalValue(g.plan_today, g) }))}</div>` : ""}
    <p class="goal-lines">${lines.join("<br>")}</p>
    ${week}
    <div class="goal-chart" data-chart="${g.id}"></div>
    <div class="goal-foot"><label class="goal-dash"><input type="checkbox" data-dash="${g.id}" ${g.dashboard ? "checked" : ""}> ${esc(t("goals.on_dashboard"))}</label>
      <button class="link danger-link" data-del="${g.id}">${esc(t("goals.delete"))}</button></div>
  </section>`;
}

// cumulative chart: this year, the linear plan, the year to beat and a dashed projection to 31 December
function drawGoalChart(el, g) {
  const W = Math.max(300, el.clientWidth), H = 190, L = 8, R = 8, T = 16, B = 22;
  const last = g.days - 1;
  const top = Math.max(g.target, g.done, g.remaining_days ? g.projection : 0, ...(g.beat || [0])) * 1.05 || 1;
  const X = (i) => L + (i / last) * (W - L - R), Y = (v) => H - B - (v / top) * (H - T - B);
  const line = (arr) => arr.map((v, i) => `${X(i).toFixed(1)},${Y(v).toFixed(1)}`).join(" ");
  const months = Array.from({ length: 12 }, (_, m) => Math.round((new Date(g.year, m, 1) - new Date(g.year, 0, 1)) / 864e5));
  const every = W < 420 ? 2 : 1;
  const lbl = (m) => new Date(g.year, m, 1).toLocaleDateString(lang, { month: "short" }).replace(".", "");
  el.innerHTML = `<svg class="goal-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${esc(goalTitle(g))}">
    ${months.map((d, m) => `<line class="grid" x1="${X(d)}" x2="${X(d)}" y1="${T}" y2="${H - B}"/>${m % every === 0 ? `<text x="${X(d) + 2}" y="${H - 6}">${esc(lbl(m))}</text>` : ""}`).join("")}
    <line class="target" x1="${L}" x2="${W - R}" y1="${Y(g.target)}" y2="${Y(g.target)}"/>
    <text class="target-lbl" x="${W - R}" y="${Y(g.target) - 4}" text-anchor="end">${esc(goalValue(g.target, g))}</text>
    <line class="plan" x1="${X(0)}" y1="${Y(0)}" x2="${X(last)}" y2="${Y(g.target)}"/>
    ${g.beat ? `<polyline class="beat" points="${line(g.beat)}"/>` : ""}
    ${g.cumulative.length ? `<polyline class="now" points="${line(g.cumulative)}"/>` : ""}
    ${g.day >= 0 && g.remaining_days ? `<line class="proj" x1="${X(g.day)}" y1="${Y(g.done)}" x2="${X(last)}" y2="${Y(g.projection)}"/><circle class="now" cx="${X(g.day)}" cy="${Y(g.done)}" r="4"/>` : ""}
  </svg>
  <div class="goal-legend"><span class="now"><i></i>${esc(t("goals.legend_now", { year: g.year }))}</span><span class="plan"><i></i>${esc(t("goals.legend_plan"))}</span>
    ${g.beat ? `<span class="beat"><i></i>${g.beat_year}</span>` : ""}${g.day >= 0 && g.remaining_days ? `<span class="proj"><i></i>${esc(t("goals.legend_projection"))}</span>` : ""}</div>`;
}

async function renderGoals() {
  const view = $("#view");
  const data = await viewApi("/api/goals");
  const thisYear = new Date().getFullYear();
  const totals = data.year_totals;
  const groups = [...GROUP_ORDER, "all"].filter((g) => totals[g]);
  view.innerHTML = `<h1>${esc(t("results.title"))}</h1>${resultsTabs("goals")}
    <div class="grid" style="max-width:860px">
      ${data.goals.length ? data.goals.map(goalCard).join("") : `<div class="card muted">${esc(t("goals.none"))}</div>`}
      <section class="card"><h3>${esc(t("goals.add"))}</h3>
        <label for="gPeriod">${esc(t("goals.period"))}</label>
        <select id="gPeriod">${["year", "month", "week"].map((p) => `<option value="${p}">${esc(t(`goals.period.${p}`))}</option>`).join("")}</select>
        <div class="two"><div><label for="gGroup">${esc(t("goals.sport"))}</label><select id="gGroup">${(groups.length ? groups : ["run"]).map((g) => `<option value="${g}">${GROUP_ICON[g]} ${esc(t(`group.${g}`))}</option>`).join("")}</select></div>
          <div id="gYearBox"><label for="gYear">${esc(t("goals.year"))}</label><select id="gYear"><option>${thisYear}</option><option>${thisYear + 1}</option></select></div></div>
        <label for="gMetric">${esc(t("goals.metric"))}</label>
        <select id="gMetric">${["distance", "time", "elevation"].map((m) => `<option value="${m}">${esc(t(`goals.metric.${m}`))}</option>`).join("")}</select>
        <div class="goal-kind" id="gKindBox">
          <label><input type="radio" name="gKind" value="beat" checked> ${esc(t("goals.kind_beat"))}</label>
          <label><input type="radio" name="gKind" value="fixed"> ${esc(t("goals.kind_fixed"))}</label>
        </div>
        <div id="gBeatBox"><select id="gBeat"></select></div>
        <div id="gRuleBox" hidden>${ruleFields("gr", "week", "distance", "run", undefined, true)}</div>
        <div id="gFixedBox" hidden><label for="gValue" id="gValueLbl"></label><input id="gValue" inputmode="decimal" autocomplete="off"></div>
        <div style="margin-top:12px"><button class="primary" id="gAdd">${esc(t("goals.add_button"))}</button></div>
        <div class="msg bad" id="gMsg"></div>
      </section>
    </div>`;
  data.goals.forEach((g) => (g.period && g.period !== "year" ? drawPeriodChart : drawGoalChart)(view.querySelector(`[data-chart="${g.id}"]`), g));
  data.goals.filter((g) => g.period !== "year").forEach(bindGoalEdit);
  view.querySelectorAll("[data-undo]").forEach((b) => (b.onclick = async () => {
    const [goal, change] = b.dataset.undo.split("/");
    await api("DELETE", `/api/goals/${goal}/changes/${change}`);
    renderGoals();
  }));
  view.querySelectorAll("[data-dash]").forEach((c) => (c.onchange = () => api("PATCH", `/api/goals/${c.dataset.dash}`, { dashboard: c.checked })));
  view.querySelectorAll("[data-del]").forEach((b) => (b.onclick = async () => {
    if (!confirm(t("goals.delete_confirm"))) return;
    await api("DELETE", `/api/goals/${b.dataset.del}`);
    renderGoals();
  }));
  const group = $("#gGroup"), year = $("#gYear"), metric = $("#gMetric"), beat = $("#gBeat"), period = $("#gPeriod");
  const yearly = () => period.value === "year";
  const kind = () => (yearly() ? view.querySelector("[name=gKind]:checked").value : "fixed");
  const fill = () => {
    const sample = { sport_group: group.value, metric: metric.value };
    // newest first (object keys that look like numbers come out in ascending order)
    const years = Object.entries(totals[group.value] || {}).filter(([y, v]) => +y !== +year.value && v[metric.value] > 0).reverse();
    beat.innerHTML = years.length ? years.map(([y, v]) => `<option value="${y}">${y} – ${esc(goalValue(v[metric.value], sample))}</option>`).join("")
      : `<option value="">${esc(t("goals.no_years"))}</option>`;
    beat.disabled = !years.length;
    const previous = years.find(([y]) => +y < +year.value); // by default the year before
    if (previous) beat.value = previous[0];
    const unit = goalUnit(metric.value, group.value);
    $("#gValueLbl").textContent = t("goals.value", { unit });
    $("#gRuleBox").querySelectorAll("[data-unit-label]").forEach((l) => (l.textContent = t(l.dataset.unitLabel, { unit })));
    if (!yearly()) $("#gRuleBox [data-auto-hint]").textContent = t(`goals.auto_hint_${period.value}`);
    $("#gYearBox").hidden = $("#gKindBox").hidden = !yearly();
    $("#gRuleBox").hidden = yearly();
    $("#gBeatBox").hidden = kind() !== "beat";
    $("#gFixedBox").hidden = !yearly() || kind() !== "fixed";
  };
  bindRuleFields("gr");
  [group, year, metric, period].forEach((el) => (el.onchange = fill));
  view.querySelectorAll("[name=gKind]").forEach((r) => (r.onchange = fill));
  if (groups.includes("run")) group.value = "run";
  else if (groups.includes("walk")) group.value = "walk";
  fill();
  $("#gAdd").onclick = async () => {
    const body = { sport_group: group.value, year: +year.value, metric: metric.value, period: period.value };
    if (!yearly()) {
      const rule = readRule("gr", metric.value, group.value);
      if (typeof rule === "string") { $("#gMsg").textContent = t(rule); return; }
      Object.assign(body, rule);
    } else if (kind() === "beat") {
      if (!beat.value) { $("#gMsg").textContent = t("goals.invalid"); return; }
      body.beat_year = +beat.value;
    } else {
      const n = parseNumber($("#gValue").value);
      if (!(n > 0)) { $("#gMsg").textContent = t("goals.invalid"); return; }
      body.target = goalFromInput(n, metric.value, group.value);
    }
    try { await api("POST", "/api/goals", body); renderGoals(); } catch { $("#gMsg").textContent = t("goals.invalid"); }
  };
}

// dashboard: a compact tile for each goal of this year that is meant to be shown there
async function renderGoalTiles() {
  const box = $("#goalTiles");
  if (!box) return;
  const thisYear = new Date().getFullYear();
  const list = (await viewApi("/api/goals")).goals.filter((g) => g.dashboard && (g.period !== "year" || g.year === thisYear));
  if (!list.length || !$("#goalTiles")) return;
  box.innerHTML = list.map((g) => g.period !== "year" ? `<a class="card goal-tile" href="#goals">
      <div class="goal-tile-head"><span>🎯 ${GROUP_ICON[g.sport_group]} ${esc(t(`goals.dash_${g.period}`))} · ${esc(goalValue(g.target, g, 1))}</span>
        <b class="num">${esc(goalValue(g.done, g, 1))}</b></div>
      ${goalBar(g, true)}
      <div class="sub">${esc(t(`goals.state.${g.state}`))}${g.state !== "done" ? ` · ${esc(t(`goals.left_${g.period}`, { value: goalValue(g.target - g.done, g, 1), days: g.remaining_days + 1, n: g.remaining_days + 1 }))}` : ""}</div></a>` : `<a class="card goal-tile" href="#goals">
      <div class="goal-tile-head"><span>🎯 ${esc(t("goals.dash", { year: g.year }))} · ${GROUP_ICON[g.sport_group]} ${esc(g.beat_year ? t("goals.beat", { year: g.beat_year }) : goalValue(g.target, g))}</span>
        <b class="num">${goalPct(g)}%</b></div>
      ${goalBar(g, true)}
      <div class="sub">${esc(t(`goals.state.${g.state}`))}${g.state !== "done" && g.need_per_week ? ` · ${esc(t("goals.need_short", { value: goalValue(g.need_per_week, g, 1) }))}` : ""}</div></a>`).join("");
  box.hidden = false;
}

// ---------- weight: weigh-ins from Garmin Connect, a 7-day trend ----------

const kg = (v, digits = 1) => (units === "imperial" ? `${nf(v * 2.20462, digits)} lb` : `${nf(v, digits)} kg`);
const signedKg = (v) => (Math.abs(v) < 0.05 ? `±${kg(0)}` : `${v > 0 ? "+" : "−"}${kg(Math.abs(v))}`);
const WEIGHT_RANGES = [90, 365, 0];
const WEIGHT_METRICS = ["weight", "body_fat", "muscle_mass"];
let weightRange = (() => { try { return +(localStorage.getItem("trailbook.weightRange") ?? 90); } catch { return 90; } })();
let weightMetric = "weight";
const weightOf = (m, v) => (m === "body_fat" ? `${nf(v, 1)} %` : kg(v));

async function renderWeightTile() {
  const box = $("#weightTile");
  if (!box) return;
  const w = await viewApi("/api/weight?days=30");
  if (!w.latest || !$("#weightTile")) return;
  const change = (key, label) => (w[key] === null ? "" : `<span>${esc(label)}: <b class="num">${esc(signedKg(w[key]))}</b></span>`);
  box.innerHTML = `<div class="goal-tile-head"><span>⚖️ ${esc(t("weight.title"))} · ${esc(date(w.latest.date, { day: "numeric", month: "short" }))}</span><b class="num">${esc(kg(w.latest.weight))}</b></div>
    <div class="sub weight-changes">${change("change_7", t("weight.days7"))}${change("change_30", t("weight.days30"))}</div>
    ${w.goal && w.goal.current !== null ? `<div class="goal-bar small" style="margin-top:8px"><div style="width:${w.goal.done_pct}%"></div></div>
      <div class="sub">🎯 ${esc(kg(w.goal.target))} · ${esc(w.goal.state === "done" ? t("weight.goal.state.done") : t("weight.goal.left", { value: kg(w.goal.left) }))}</div>` : ""}`;
  box.hidden = false;
}

// the weight goal: progress from the 7-day average when it was set, or a form to set one
function weightGoalCard(g) {
  if (!g || weightGoalEditing) {
    const lb = units === "imperial";
    return `<section class="card" id="wgCard"><h2>🎯 ${esc(t(g ? "weight.goal.edit" : "weight.goal.set"))}</h2>
      <div class="two"><div><label for="wgTarget">${esc(t("weight.goal.target", { unit: lb ? "lb" : "kg" }))}</label>
        <input id="wgTarget" inputmode="decimal" autocomplete="off" value="${g ? esc(nf(lb ? g.target * 2.20462 : g.target, 1)) : ""}"></div>
        <div><label for="wgBy">${esc(t("weight.goal.by"))}</label><input id="wgBy" type="date" value="${g?.by || ""}"></div></div>
      <p class="muted weight-note">${esc(t("weight.goal.hint"))}</p>
      <div style="margin-top:12px; display:flex; gap:10px"><button class="primary" id="wgSave">${esc(t("weight.goal.save"))}</button>${g ? `<button id="wgCancel">${esc(t("weight.goal.cancel"))}</button>` : ""}</div>
      <div class="msg bad" id="wgMsg"></div></section>`;
  }
  const lines = [];
  if (g.current === null) lines.push(esc(t("weight.goal.no_data")));
  else {
    if (g.state !== "done") {
      if (g.need_per_week) lines.push(`<b>${esc(t("weight.goal.need", { value: kg(g.need_per_week, 2), date: date(g.by) }))}</b>`);
      if (g.planned_today !== null && g.state !== "missed") lines.push(esc(t("weight.goal.planned", { value: kg(g.planned_today) })));
      lines.push(g.pace === null ? esc(t("weight.goal.no_pace")) : esc(t("weight.goal.pace", { value: `${g.pace > 0 ? "+" : g.pace < 0 ? "−" : "±"}${kg(Math.abs(g.pace), 2)}` })));
      if (g.eta) lines.push(esc(t("weight.goal.eta", { date: date(g.eta) })));
    }
    lines.push(`<span class="muted">${esc(t("weight.goal.since", { value: kg(g.start), date: date(g.since) }))}</span>`);
  }
  return `<section class="card goal">
    <div class="goal-head"><h2>🎯 ${esc(t("weight.goal.title", { value: kg(g.target) }))}${g.by ? ` · ${esc(t("weight.goal.until", { date: date(g.by) }))}` : ""}</h2>
      <span class="goal-state ${g.state}">${esc(t(`weight.goal.state.${g.state}`))}</span></div>
    ${g.current !== null ? `<div class="goal-num num"><b>${esc(kg(g.current))}</b> → ${esc(kg(g.target))}</div>
    ${g.state === "done" ? "" : `<div class="muted goal-plan" style="margin:-4px 0 8px">${esc(t("weight.goal.left", { value: kg(g.left) }))}</div>`}
    <div class="goal-bar" role="progressbar" aria-valuenow="${Math.round(g.done_pct)}" aria-valuemin="0" aria-valuemax="100"><div style="width:${g.done_pct}%"></div>${g.planned_today !== null && g.state !== "done" ? `<span class="mark" style="left:${Math.min(100, Math.max(0, ((g.planned_today - g.start) / (g.target - g.start)) * 100))}%"></span>` : ""}</div>` : ""}
    <p class="goal-lines">${lines.join("<br>")}</p>
    <div class="goal-foot"><button class="link" id="wgEdit">${esc(t("weight.goal.change"))}</button><button class="link danger-link" id="wgDel">${esc(t("weight.goal.delete"))}</button></div>
  </section>`;
}

let weightGoalEditing = false;
function bindWeightGoal(g) {
  if ($("#wgEdit")) $("#wgEdit").onclick = () => { weightGoalEditing = true; renderWeight(); };
  if ($("#wgDel")) $("#wgDel").onclick = async () => {
    if (!confirm(t("weight.goal.delete_confirm"))) return;
    await api("DELETE", "/api/weight/goal");
    renderWeight();
  };
  if ($("#wgCancel")) $("#wgCancel").onclick = () => { weightGoalEditing = false; renderWeight(); };
  if ($("#wgSave")) $("#wgSave").onclick = async () => {
    const n = parseNumber($("#wgTarget").value);
    const by = $("#wgBy").value || null;
    if (!(n > 0)) { $("#wgMsg").textContent = t("weight.goal.invalid"); return; }
    try {
      await api("PUT", "/api/weight/goal", { target: units === "imperial" ? n / 2.20462 : n, by });
      weightGoalEditing = false;
      renderWeight();
    } catch { $("#wgMsg").textContent = t(by ? "weight.goal.invalid_by" : "weight.goal.invalid"); }
  };
}

async function renderWeight() {
  const view = $("#view");
  const w = await viewApi(`/api/weight?days=${weightRange}`);
  if (!w.latest) {
    view.innerHTML = `<h1>${esc(t("results.title"))}</h1>${resultsTabs("weight")}<div class="card muted" style="max-width:860px">${esc(t("weight.none"))}</div>`;
    return;
  }
  const l = w.latest;
  const parts = [["body_fat", (v) => `${nf(v, 1)} %`], ["body_water", (v) => `${nf(v, 1)} %`], ["muscle_mass", kg], ["bone_mass", kg], ["bmi", (v) => nf(v, 1)]]
    .filter(([k]) => l[k] !== null && l[k] !== undefined);
  const metrics = WEIGHT_METRICS.filter((m) => m === "weight" || w.days.some((d) => d[m]));
  if (!metrics.includes(weightMetric)) weightMetric = "weight";
  const change = (key, label) => (w[key] === null ? "" : `<div><div class="lbl">${esc(label)}</div><div class="num weight-change">${esc(signedKg(w[key]))}</div></div>`);
  view.innerHTML = `<h1>${esc(t("results.title"))}</h1>${resultsTabs("weight")}
    <div class="grid" style="max-width:860px">
      <section class="card">
        <div class="goal-head"><h2>${esc(t("weight.latest"))}</h2><span class="muted">${esc(date(l.date, { weekday: "short", day: "numeric", month: "short", year: "numeric" }))}</span></div>
        <div class="goal-num num"><b>${esc(kg(l.weight))}</b></div>
        ${parts.length ? `<div class="weight-parts">${parts.map(([k, f]) => `<div><div class="lbl">${esc(t(`weight.${k}`))}</div><div class="num">${esc(f(l[k]))}</div></div>`).join("")}</div>` : ""}
        <div class="weight-parts">${change("change_7", t("weight.change7"))}${change("change_30", t("weight.change30"))}</div>
        <p class="muted weight-note">${esc(t("weight.trend_note"))}</p>
      </section>
      ${weightGoalCard(w.goal)}
      <section class="card">
        <div class="weekly-head"><h2>${esc(t(`weight.chart.${weightMetric}`))}</h2>
          <div class="seg">${WEIGHT_RANGES.map((r) => `<button class="${r === weightRange ? "on" : ""}" data-wr="${r}">${esc(t(`weight.range.${r}`))}</button>`).join("")}</div></div>
        ${metrics.length > 1 ? `<div class="seg weight-metrics">${metrics.map((m) => `<button class="${m === weightMetric ? "on" : ""}" data-wmx="${m}">${esc(t(`weight.metric.${m}`))}</button>`).join("")}</div>` : ""}
        <div id="weightChart"></div>
      </section>
      <section class="card"><h2>${esc(t("weight.list"))}</h2>
        <ul class="list">${w.days.slice(-30).reverse().map((d, i, arr) => {
          const prev = arr[i + 1];
          return `<li class="weight-row"><span>${esc(date(d.date, { weekday: "short", day: "numeric", month: "short" }))}</span>
            <span class="num">${esc(kg(d.weight))}${d.body_fat ? ` <span class="muted">· ${esc(nf(d.body_fat, 1))} %</span>` : ""}</span>
            <span class="num muted">${prev ? esc(signedKg(d.weight - prev.weight)) : ""}</span></li>`;
        }).join("")}</ul>
        <p class="muted weight-note">${esc(t("weight.count", { n: w.count, date: date(w.first) }))}</p></section>
    </div>`;
  drawWeightChart($("#weightChart"), w.days, weightMetric, w.goal);
  bindWeightGoal(w.goal);
  view.querySelector(".chips .chip.on")?.scrollIntoView({ block: "nearest", inline: "nearest" });
  view.querySelectorAll("[data-wr]").forEach((b) => (b.onclick = () => {
    weightRange = +b.dataset.wr;
    try { localStorage.setItem("trailbook.weightRange", String(weightRange)); } catch {}
    renderWeight();
  }));
  view.querySelectorAll("[data-wmx]").forEach((b) => (b.onclick = () => { weightMetric = b.dataset.wmx; renderWeight(); }));
}

// the day's weigh-ins as dots, their 7-day average as a line
function drawWeightChart(el, days, metric, goal) {
  const pts = days.filter((d) => d[metric]).map((d, i, all) => {
    const from = asDate(d.date).getTime() - 6 * 864e5; // the same 7-day average as the weight's trend
    const win = all.slice(0, i + 1).filter((x) => asDate(x.date).getTime() >= from);
    return { ...d, avg: win.reduce((s, x) => s + x[metric], 0) / win.length };
  });
  if (pts.length < 2) { el.innerHTML = `<p class="muted">${esc(t("weight.few"))}</p>`; return; }
  const conv = (v) => (metric !== "body_fat" && units === "imperial" ? v * 2.20462 : v);
  const W = Math.max(300, el.clientWidth), H = 220, L = 40, R = 8, T = 12, B = 22;
  const withGoal = metric === "weight" && goal && goal.current !== null;
  const t0 = asDate(pts[0].date).getTime();
  const t1 = Math.max(asDate(pts.at(-1).date).getTime(), withGoal && goal.by ? asDate(goal.by).getTime() : 0) || t0 + 1;
  const vals = [...pts.flatMap((d) => [conv(d[metric]), conv(d.avg)]), ...(withGoal ? [conv(goal.target)] : [])];
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = Math.max(0.5, (hi - lo) * 0.1); lo -= pad; hi += pad;
  const X = (iso) => L + ((asDate(iso).getTime() - t0) / (t1 - t0 || 1)) * (W - L - R);
  const Y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const step = [0.5, 1, 2, 5, 10, 20].find((s) => (hi - lo) / s <= 5) || 50;
  const ticks = []; for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(v);
  const spanDays = (t1 - t0) / 864e5;
  const months = [];
  for (let d = new Date(new Date(t0).getFullYear(), new Date(t0).getMonth() + 1, 1); d.getTime() <= t1; d.setMonth(d.getMonth() + (spanDays > 800 ? 6 : spanDays > 200 ? 2 : 1))) months.push(new Date(d));
  const line = (key) => pts.map((d) => `${X(d.date).toFixed(1)},${Y(conv(d[key])).toFixed(1)}`).join(" ");
  el.innerHTML = `<svg class="goal-svg weight-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${esc(t(`weight.chart.${metric}`))}">
    ${ticks.map((v) => `<line class="grid" x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}"/><text x="${L - 4}" y="${Y(v) + 4}" text-anchor="end">${esc(nf(v, step < 1 ? 1 : 0))}</text>`).join("")}
    ${months.map((d) => `<text x="${X(d.toISOString().slice(0, 10)) + 2}" y="${H - 6}">${esc(d.toLocaleDateString(lang, spanDays > 800 ? { month: "short", year: "2-digit" } : { month: "short" }).replace(".", ""))}</text>`).join("")}
    ${pts.map((d) => `<circle class="dot" cx="${X(d.date).toFixed(1)}" cy="${Y(conv(d[metric])).toFixed(1)}" r="${pts.length > 150 ? 1.6 : 2.5}"><title>${esc(date(d.date))}: ${esc(weightOf(metric, d[metric]))}</title></circle>`).join("")}
    ${withGoal ? `<line class="target" x1="${L}" x2="${W - R}" y1="${Y(conv(goal.target))}" y2="${Y(conv(goal.target))}"/>
      <text class="target-lbl" x="${W - R}" y="${Y(conv(goal.target)) - 4}" text-anchor="end">🎯 ${esc(kg(goal.target))}</text>` : ""}
    ${withGoal && goal.by && goal.since >= pts[0].date ? `<line class="plan" x1="${X(goal.since)}" y1="${Y(conv(goal.start))}" x2="${X(goal.by)}" y2="${Y(conv(goal.target))}"/>` : ""}
    <polyline class="now" points="${line("avg")}"/>
  </svg>
  <div class="goal-legend"><span class="now"><i></i>${esc(t("weight.legend_trend"))}</span><span class="plan">● ${esc(t("weight.legend_day"))}</span>${withGoal && goal.by && goal.since >= pts[0].date ? `<span class="plan"><i></i>${esc(t("weight.goal.legend_plan"))}</span>` : ""}</div>`;
}

// ---------- Garmin Connect (experimental): connect, daily fetch, the "fetch now" button ----------

const timeOf = (unix) => new Date(unix * 1000).toLocaleString(lang, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const sinceLabel = (unix) => {
  const d = new Date(unix * 1000), today = new Date();
  const hm = d.toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" });
  return d.toDateString() === today.toDateString() ? t("garmin.today_at", { time: hm }) : timeOf(unix);
};
const garminError = (g) => (g.error_code ? t(`garmin.error.${g.error_code}`) : g.error ? t("garmin.error.generic", { error: g.error }) : "");

// the fetch button: the server allows one run every few minutes and answers 429 with the seconds to wait
async function garminFetch(msgEl) {
  try {
    await api("POST", "/api/garmin/sync");
  } catch (err) {
    const d = err.body?.detail;
    if (msgEl) msgEl.textContent = d?.code === "cooldown" ? t("garmin.cooldown", { n: Math.ceil(d.retry_after / 60) }) : t(`garmin.error.${d?.code || "generic"}`, { error: d?.detail || "" });
    return;
  }
  status = await api("GET", "/api/status");
  status.garmin.running = true; // the run starts in the background a moment later
  renderBanner();
}

function garminLoginForm(g) {
  if (!g.available) return `<p class="muted" style="font-size:14px">${esc(t("garmin.unavailable"))}</p>`;
  return `<p class="muted" style="font-size:14px">${esc(t("garmin.note"))}</p>
    <div id="gLogin" ${g.waiting_for_code ? "hidden" : ""}>
      <label for="gEmail">${esc(t("garmin.email"))}</label><input id="gEmail" type="email" autocomplete="username">
      <label for="gPass">${esc(t("garmin.password"))}</label><input id="gPass" type="password" autocomplete="current-password">
      <div style="margin-top:12px"><button class="primary" id="gConnect">${esc(t("garmin.connect"))}</button></div>
    </div>
    <div id="gCodeBox" ${g.waiting_for_code ? "" : "hidden"}>
      <label for="gCode">${esc(t("garmin.code"))}</label><input id="gCode" inputmode="numeric" autocomplete="one-time-code" maxlength="8">
      <div style="margin-top:12px"><button class="primary" id="gSendCode">${esc(t("garmin.code_send"))}</button></div>
    </div>
    <div class="msg bad" id="gMsg" role="alert"></div>`;
}

function bindGarminLogin(onDone) {
  const msg = $("#gMsg");
  if (!$("#gConnect")) return;
  const failed = (err) => {
    const d = err.body?.detail;
    msg.textContent = t(`garmin.error.${d?.code || "generic"}`, { error: d?.detail || err.message });
  };
  $("#gConnect").onclick = async () => {
    msg.textContent = "";
    $("#gConnect").disabled = true;
    $("#gConnect").textContent = t("garmin.connecting");
    try {
      const r = await api("POST", "/api/garmin/connect", { email: $("#gEmail").value.trim(), password: $("#gPass").value, tz: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC" });
      $("#gPass").value = "";
      if (r.code_needed) { $("#gLogin").hidden = true; $("#gCodeBox").hidden = false; $("#gCode").focus(); return; }
      onDone();
    } catch (err) {
      failed(err);
    } finally {
      $("#gConnect").disabled = false;
      $("#gConnect").textContent = t("garmin.connect");
    }
  };
  $("#gSendCode").onclick = async () => {
    msg.textContent = "";
    try { await api("POST", "/api/garmin/code", { code: $("#gCode").value.trim() }); onDone(); } catch (err) {
      if (err.status === 410) { $("#gLogin").hidden = false; $("#gCodeBox").hidden = true; }
      failed(err);
    }
  };
}

function garminCard() {
  const g = status.garmin;
  if (!g || ["demo", "strava"].includes(status.mode)) return "";
  if (!g.connected) return `<section class="card">${garminLoginForm(g)}</section>`;
  const hours = Array.from({ length: 24 }, (_, h) => `<option value="${h}">${pad(h)}:00</option>`).join("");
  const lines = [
    g.last_run ? `${esc(t("garmin.last", { when: sinceLabel(g.last_run) }))}${g.error ? "" : ` · ${esc(t("garmin.added", { n: g.added }))}${g.replaced ? ` · ${esc(t("garmin.replaced", { n: g.replaced }))}` : ""}${g.weights ? ` · ${esc(t("garmin.weights", { n: g.weights }))}` : ""}`}` : esc(t("garmin.never")),
    g.next_run ? esc(t("garmin.next", { when: timeOf(g.next_run) })) : "",
    g.since ? esc(t("garmin.since", { date: date(g.since) })) : "",
    g.routes_left ? esc(t("garmin.routes_left", { n: g.routes_left })) : "",
  ].filter(Boolean);
  return `<section class="card">
    <p style="font-size:14px;margin-top:0">${lines.join("<br>")}</p>
    ${g.error ? `<p class="msg bad">${esc(garminError(g))}</p>` : ""}
    <label for="gHour">${esc(t("garmin.daily"))}</label>
    <select id="gHour"><option value="">${esc(t("garmin.daily_off"))}</option>${hours}</select>
    <div class="pw-buttons" style="margin-top:12px"><button class="primary" id="gFetch" ${g.running ? "disabled" : ""}>↻ ${esc(t("garmin.fetch"))}</button>
      <button class="link danger-link" id="gDisconnect">${esc(t("garmin.disconnect"))}</button></div>
    <div class="msg bad" id="gMsg" role="alert"></div>
  </section>`;
}

function bindGarminCard() {
  const g = status.garmin;
  if (!g?.connected) { bindGarminLogin(async () => { status = await api("GET", "/api/status"); renderSettings(); renderBanner(); }); return; }
  $("#gHour").value = g.hour ?? "";
  $("#gHour").onchange = async (e) => { await api("PUT", "/api/garmin", { hour: e.target.value === "" ? null : +e.target.value }); status = await api("GET", "/api/status"); renderSettings(); };
  $("#gFetch").onclick = () => garminFetch($("#gMsg"));
  $("#gDisconnect").onclick = async () => {
    if (!confirm(t("garmin.disconnect_confirm"))) return;
    await api("DELETE", "/api/garmin");
    status = await api("GET", "/api/status");
    renderSettings();
  };
}

// dashboard and plan: "⌚ Garmin: today 05:02 · ↻"
function garminLine() {
  const g = status.garmin;
  if (!g?.connected) return "";
  const when = g.last_success ? sinceLabel(g.last_success) : t("garmin.never_short");
  return `<div class="sources-line garmin-line">⌚ ${esc(t("garmin.line", { when }))}${g.error ? ` · <span class="bad-text">${esc(t("garmin.line_error"))}</span>` : ""}
    <button class="link" data-garmin-fetch ${g.running ? "disabled" : ""}>↻ ${esc(t("garmin.fetch_short"))}</button> <span class="muted" data-garmin-msg></span></div>`;
}
function bindGarminLine(root) {
  root.querySelectorAll("[data-garmin-fetch]").forEach((b) => (b.onclick = () => garminFetch(b.parentElement.querySelector("[data-garmin-msg]"))));
}

// ---------- training plan: planned workouts week by week, compared with what was done ----------

const PLAN_KINDS = ["easy", "long", "quality", "race", "strength", "cross", "rest"];
const RUN_KINDS = new Set(["easy", "long", "quality", "race"]);
const KIND_ICON = { easy: "🏃", long: "⛰️", quality: "⚡", race: "🏁", strength: "💪", cross: "🚴", rest: "😴" };
const STATE_MARK = { done: "✓", skipped: "–", missed: "✗", today: "●" };
const planDay = (iso, opts = { weekday: "short", day: "numeric", month: "short" }) => date(`${iso}T12:00`, opts);
const planWhat = (w) => [w.distance ? distance(w.distance, w.distance % 1000 ? 1 : 0) : "", w.duration ? hours(w.duration).replace(/^0 h /, "") + (w.duration < 3600 ? " min" : "") : ""].filter(Boolean).join(" · ");
const doneDistance = (w) => w.activities.reduce((s, a) => s + a.distance, 0);
let planOpen = null; // the workout whose details are shown
let planWorkouts = []; // all workouts shown, to ask about Garmin before deleting them
let planBlock = null; // the block shown: null for the one the server picks (current, next, last), "all" or an id

// workout steps (trailbook/garmin_plan.py) as readable lines
const stepTime = (s) => (s < 60 ? `${s} s` : s >= 3600 ? hours(s) : s % 60 ? `${mmss(s)} min` : `${s / 60} min`);
function paceRange([fast, slow]) {
  const k = units === "imperial" ? KM_PER_MI : 1;
  return `${mmss(fast * k)}–${mmss(slow * k)} /${units === "imperial" ? "mi" : "km"}`;
}
const exerciseName = (id) => { const n = id.split("/")[1].toLowerCase().replace(/_/g, " "); return n[0].toUpperCase() + n.slice(1); };
function stepText(s) {
  if (s.exercise) {
    const each = s.reps ? `${s.reps}×` : stepTime(s.time);
    return [`${s.sets > 1 ? `${s.sets} × ${s.reps || each}` : each} ${exerciseName(s.exercise)}`,
      s.weight ? (units === "imperial" ? `${nf(s.weight * 2.20462, 0)} lb` : `${nf(s.weight, 0)} kg`) : "",
      s.rest ? t("plan.step.rest_after", { time: stepTime(s.rest) }) : "", s.note].filter(Boolean).join(" · ");
  }
  return [t(`plan.step.${s.type}`), s.distance ? distance(s.distance, s.distance % 1000 ? 1 : 0) : s.time ? stepTime(s.time) : t("plan.step.lap"),
    s.hr ? t("plan.step.hr", { from: s.hr[0], to: s.hr[1] }) : "", s.pace ? t("plan.step.pace", { pace: paceRange(s.pace) }) : "", s.note].filter(Boolean).join(" · ");
}
const stepsList = (steps) => `<ol class="pw-steps">${steps.map((s) => (s.repeat
  ? `<li>${esc(t("plan.step.repeat", { n: s.repeat }))}<ol>${s.steps.map((c) => `<li>${esc(stepText(c))}</li>`).join("")}</ol></li>`
  : `<li>${esc(stepText(s))}</li>`)).join("")}</ol>`;
// one line per step, so a plan stays readable in the form
const stepsJson = (steps) => (steps?.length ? `[\n${steps.map((s) => `  ${JSON.stringify(s)}`).join(",\n")}\n]` : "");

const GARMIN_MARK = { sent: "⌚", changed: "⌚!", error: "⌚✗" };
const onGarmin = () => !!status.garmin?.connected;
const garminMark = (w) => (onGarmin() && w.garmin ? ` <span class="pw-garmin g-${w.garmin}" title="${esc(t(`plan.garmin.${w.garmin}`))}">${GARMIN_MARK[w.garmin]}</span>` : "");

function workoutRow(w) {
  const done = w.state === "done" && w.activities?.length ? doneDistance(w) : 0;
  const result = w.state === "done" ? (done ? distance(done, 1) : esc(t("plan.state.done")))
    : ["skipped", "missed", "today"].includes(w.state) ? esc(t(`plan.state.${w.state}`)) : "";
  return `<li class="pw state-${w.state} kind-${w.kind}${w.id === planOpen ? " open" : ""}" data-w="${w.id}">
    <span class="pw-day">${esc(planDay(w.date, { weekday: "short" }))}<small>${esc(planDay(w.date, { day: "numeric", month: "short" }))}</small></span>
    <span class="main"><div class="name">${KIND_ICON[w.kind]} ${esc(w.title || t(`plan.kind.${w.kind}`))}${garminMark(w)}</div>
      <div class="meta">${[w.time, t(`plan.kind.${w.kind}`), planWhat(w)].filter(Boolean).map(esc).join(" · ")}</div></span>
    <span class="pw-res num">${STATE_MARK[w.state] ? `<i>${STATE_MARK[w.state]}</i> ` : ""}${result}</span></li>
    ${w.id === planOpen ? workoutDetail(w) : ""}`;
}

function workoutDetail(w) {
  const marked = w.status !== null;
  const garmin = onGarmin() && w.kind !== "rest";
  return `<li class="pw-detail">
    ${w.notes ? `<p class="pw-notes">${esc(w.notes)}</p>` : ""}
    ${w.steps?.length ? stepsList(w.steps) : ""}
    ${garmin && w.garmin ? `<p class="muted pw-garmin-state">${GARMIN_MARK[w.garmin]} ${esc(t(`plan.garmin.${w.garmin}`))}${w.garmin === "error" && w.garmin_error ? `: ${esc(w.garmin_error)}` : ""}</p>` : ""}
    ${w.activities?.length ? `<ul class="list">${w.activities.map(activityRow).join("")}</ul>` : ""}
    <div class="pw-buttons">
      ${RUN_KINDS.has(w.kind) && w.distance ? `<button class="pw-routes" data-routes>🗺 ${esc(t(status.settings.home ? "plan.routes_home" : "plan.routes", { d: distance(w.distance, w.distance % 1000 ? 1 : 0) }))}</button>` : ""}
      ${w.kind !== "rest" && w.state !== "done" ? `<button data-status="done">✓ ${esc(t("plan.mark_done"))}</button>` : ""}
      ${w.kind !== "rest" && !["done", "skipped"].includes(w.state) ? `<button data-status="skipped">${esc(t("plan.mark_skipped"))}</button>` : ""}
      ${marked ? `<button data-status="">${esc(t("plan.mark_clear"))}</button>` : ""}
      <button data-edit>${esc(t("plan.edit"))}</button>
      ${garmin ? `<button data-garmin-send>⌚ ${esc(t(w.garmin ? "plan.garmin.send_again" : "plan.garmin.send"))}</button>` : ""}
      ${garmin && w.garmin ? `<button class="link" data-garmin-remove>${esc(t("plan.garmin.remove"))}</button>` : ""}
      <button class="link danger-link" data-delete>${esc(t("plan.delete"))}</button>
    </div></li>`;
}

function weekCard(wk, today) {
  const past = wk.end < today;
  const pct = wk.planned_distance ? Math.min(100, (wk.done_distance / wk.planned_distance) * 100) : 0;
  const range = `${planDay(wk.start, { day: "numeric", month: "short" })} – ${planDay(wk.end, { day: "numeric", month: "short" })}`;
  const extra = wk.extra.map((a) => `<li class="pw extra" data-id="${a.id}"><span class="pw-day">${esc(planDay(a.start_date_local.slice(0, 10), { weekday: "short" }))}<small>${esc(planDay(a.start_date_local.slice(0, 10), { day: "numeric", month: "short" }))}</small></span>
      <span class="main"><div class="name">${icon(a.sport_type)} ${esc(a.name)}</div><div class="meta">${esc(t("plan.extra"))}</div></span>
      <span class="pw-res num">${distance(a.distance, 1)}</span></li>`);
  const rows = [...wk.workouts.map((w) => ({ day: w.date, html: workoutRow(w) })), ...wk.extra.map((a, i) => ({ day: a.start_date_local.slice(0, 10), html: extra[i] }))]
    .sort((a, b) => a.day.localeCompare(b.day)).map((r) => r.html).join("");
  return `<details class="card plan-week${wk.current ? " current" : ""}${past ? " past" : ""}" id="wk-${wk.start}" ${past ? "" : "open"}>
    <summary><span class="plan-week-name">${esc(range)}${wk.current ? ` <b>· ${esc(t("plan.this_week"))}</b>` : ""}</span>
      <span class="num plan-week-km">${wk.planned_distance ? `${distance(wk.done_distance)} / ${distance(wk.planned_distance)}` : wk.done_distance ? distance(wk.done_distance) : ""}</span></summary>
    ${wk.planned_distance ? `<div class="goal-bar small"><div style="width:${pct}%"></div></div>` : ""}
    ${rows ? `<ul class="list plan-list">${rows}</ul>` : `<p class="muted">${esc(t("plan.week_empty"))}</p>`}
  </details>`;
}

// Wide screens: a table with a week in each row and its days in columns. The details of the picked workout
// open in a row of their own under its week. Phones and narrow windows keep the list (weekCard).
const planWide = window.matchMedia("(min-width: 1100px)");
planWide.addEventListener("change", () => { if (["#plan", "#activities"].includes(location.hash)) route(); });

function planCell(w) {
  const done = w.state === "done" && w.activities?.length ? doneDistance(w) : 0;
  const name = w.title || t(`plan.kind.${w.kind}`);
  const result = w.state === "done" ? (done ? distance(done, 1) : t("plan.state.done"))
    : ["skipped", "missed"].includes(w.state) ? t(`plan.state.${w.state}`) : "";
  return `<button type="button" class="pg-item state-${w.state} kind-${w.kind}" data-w="${w.id}" aria-expanded="${w.id === planOpen}" title="${esc(name)}">
    <span class="pg-name">${KIND_ICON[w.kind]} ${esc(name)}${garminMark(w)}</span>
    ${w.time || planWhat(w) ? `<span class="pg-meta num">${esc([w.time, planWhat(w)].filter(Boolean).join(" · "))}</span>` : ""}
    ${result ? `<span class="pg-res num">${STATE_MARK[w.state]} ${esc(result)}</span>` : ""}</button>`;
}

const planExtraCell = (a) => `<button type="button" class="pg-item extra" data-id="${a.id}" title="${esc(a.name)}">
    <span class="pg-name">${icon(a.sport_type)} ${esc(a.name)}</span>
    <span class="pg-meta num">${esc([a.distance ? distance(a.distance, 1) : "", t("plan.extra")].filter(Boolean).join(" · "))}</span></button>`;

function weekDays(start) {
  return Array.from({ length: 7 }, (_, i) => {
    const d = new Date(`${start}T12:00`);
    d.setDate(d.getDate() + i);
    return isoDay(d);
  });
}

function weekRow(wk, today) {
  const pct = wk.planned_distance ? Math.min(100, (wk.done_distance / wk.planned_distance) * 100) : 0;
  const short = { day: "numeric", month: "short" };
  const open = wk.workouts.find((w) => w.id === planOpen);
  return `<tr class="pg-week${wk.current ? " current" : ""}">
      <th scope="row">${esc(planDay(wk.start, short))} – ${esc(planDay(wk.end, short))}
        ${wk.current ? `<b>${esc(t("plan.this_week"))}</b>` : ""}
        ${wk.planned_distance ? `<span class="num">${distance(wk.done_distance)} / ${distance(wk.planned_distance)}</span><div class="goal-bar small"><div style="width:${pct}%"></div></div>`
          : wk.done_distance ? `<span class="num">${distance(wk.done_distance)}</span>` : ""}</th>
      ${weekDays(wk.start).map((day) => `<td class="${day === today ? "today" : day < today ? "past" : ""}"><span class="pg-day num">${esc(planDay(day, short))}${day === today ? ` · ${esc(t("plan.state.today"))}` : ""}</span>
        ${wk.workouts.filter((w) => w.date === day).map(planCell).join("")}${wk.extra.filter((a) => a.start_date_local.slice(0, 10) === day).map(planExtraCell).join("")}</td>`).join("")}
    </tr>
    ${open ? `<tr class="pg-detail"><td colspan="8"><h3>${KIND_ICON[open.kind]} ${esc(open.title || t(`plan.kind.${open.kind}`))}</h3>
      <p class="muted">${esc([planDay(open.date, { weekday: "long", day: "numeric", month: "long" }), open.time, planWhat(open)].filter(Boolean).join(" · "))}</p>
      <ul class="list">${workoutDetail(open)}</ul></td></tr>` : ""}`;
}

const weekdayHead = (start) => `<thead><tr><th scope="col">${esc(t("plan.week"))}</th>${weekDays(start).map((day) => `<th scope="col">${esc(planDay(day, { weekday: "long" }))}</th>`).join("")}</tr></thead>`;

function planTable(p) {
  return `<div class="card plan-table" data-shown="${p.block}"><table>
    ${weekdayHead(p.weeks[0].start)}
    <tbody>${p.weeks.map((wk) => weekRow(wk, p.today)).join("")}</tbody></table></div>`;
}

// a block's days, e.g. "18 Oct – 27 Dec 2026"
const blockDays = (b) => `${planDay(b.start, { day: "numeric", month: "short" })} – ${planDay(b.end, { day: "numeric", month: "short", year: "numeric" })}`;

// one line per block: its days and how it went (or how much it plans, before it starts)
function blockList(p) {
  if (!p.blocks.length) return "";
  const line = (b) => {
    const tt = b.totals, started = b.when !== "next";
    const km = started ? `${distance(tt.done_distance)} / ${distance(tt.planned_to_date)}` : distance(tt.planned_distance);
    return `<li class="plan-block-line${b.id === p.block ? " on" : ""}" data-block="${b.id}">
      <span class="main"><div class="name">${esc(b.name)}${b.when === "current" ? ` <b>· ${esc(t("plan.block_current"))}</b>` : ""}</div>
        <div class="meta">${esc(blockDays(b))}</div></span>
      <span class="num">${km}${started && tt.past_count ? `<small>${tt.past_done} / ${tt.past_count}</small>` : ""}</span></li>`;
  };
  return `<section class="card"><h2>${esc(t("plan.blocks"))}</h2><ul class="list plan-blocks">${p.blocks.map(line).join("")}</ul></section>`;
}

async function renderPlan() {
  const view = $("#view");
  let p;
  try {
    p = await viewApi(planBlock === null ? "/api/plan" : `/api/plan?block=${planBlock}`);
  } catch (err) {
    if (err.status !== 404) throw err;
    planBlock = null; // the block is gone: back to the one the server picks
    return renderPlan();
  }
  const all = p.weeks.flatMap((wk) => wk.workouts);
  planWorkouts = all;
  const tot = p.totals;
  const block = p.blocks.find((b) => b.id === p.block);
  detailPool = p.weeks.flatMap((wk) => [...wk.workouts.flatMap((w) => w.activities), ...wk.extra]);
  const sameTable = $(".plan-table", view)?.dataset.shown === String(p.block); // drawn again after a click
  view.innerHTML = `<div class="acts-head"><h1>${esc(t("plan.title"))}</h1>
      <div class="plan-actions"><button class="primary" id="pAdd">+ ${esc(t("plan.add"))}</button><button id="pImport">${esc(t("plan.import"))}</button>${onGarmin() && p.range ? `<button id="pGarmin">⌚ ${esc(t("plan.garmin.send_plan"))}</button>` : ""}</div></div>
    <div class="grid plan-view">
      ${garminLine()}
      <div id="gPlanLine">${garminPlanLine()}</div>
      ${p.blocks.length ? `<div class="plan-block-pick"><label for="pBlock">${esc(t("plan.block"))}</label><select id="pBlock">
        ${p.blocks.map((b) => `<option value="${b.id}"${b.id === p.block ? " selected" : ""}>${esc(b.name)} · ${esc(blockDays(b))}</option>`).join("")}
        <option value="all"${block ? "" : " selected"}>${esc(t("plan.block_all"))}</option></select></div>` : ""}
      ${p.range ? `<section class="card plan-sum">
        ${block ? `<div class="plan-block-head"><h2>${esc(block.name)}</h2><span class="plan-block-tools"><button class="link" id="pRename">${esc(t("plan.block_rename"))}</button><button class="link danger-link" id="pUnblock">${esc(t("plan.block_delete"))}</button></span></div>
        <div class="muted">${esc(blockDays(block))}</div>`
        : `<div class="muted">${esc(planDay(p.range.first, { day: "numeric", month: "short" }))} – ${esc(planDay(p.range.last, { day: "numeric", month: "short", year: "numeric" }))}</div>`}
        <div class="plan-sum-row"><span>${esc(t("plan.planned_km"))}</span><b class="num">${distance(tot.planned_distance)}</b></div>
        <div class="plan-sum-row"><span>${esc(t("plan.to_date"))}</span><b class="num">${distance(tot.done_distance)} / ${distance(tot.planned_to_date)}</b></div>
        ${tot.planned_to_date ? `<div class="goal-bar small"><div style="width:${Math.min(100, (tot.done_distance / tot.planned_to_date) * 100)}%"></div></div>` : ""}
        <div class="plan-sum-row"><span>${esc(t("plan.workouts_done"))}</span><b class="num">${tot.past_done} / ${tot.past_count}</b></div>
      </section>` : `<div class="card muted">${esc(t("plan.empty"))}</div>`}
      ${all.length ? (planWide.matches ? planTable(p) : p.weeks.map((wk) => weekCard(wk, p.today)).join("")) : block ? `<div class="card muted">${esc(t("plan.block_empty"))}</div>` : ""}
      ${blockList(p)}
    </div>`;
  const pick = (value) => { planBlock = value; planOpen = null; renderPlan(); };
  if ($("#pBlock")) $("#pBlock").onchange = (e) => pick(e.target.value === "all" ? "all" : +e.target.value);
  view.querySelectorAll("[data-block]").forEach((li) => (li.onclick = () => pick(+li.dataset.block)));
  if (block) {
    $("#pRename").onclick = async () => {
      const name = prompt(t("plan.block_rename_prompt"), block.name);
      if (!name?.trim() || name.trim() === block.name) return;
      await api("PATCH", `/api/plan/blocks/${block.id}`, { name: name.trim().slice(0, 80) });
      renderPlan();
    };
    $("#pUnblock").onclick = async () => {
      if (!confirm(t("plan.block_delete_confirm", { name: block.name }))) return;
      await api("DELETE", `/api/plan/blocks/${block.id}`);
      planBlock = null;
      renderPlan();
    };
  }
  $("#pAdd").onclick = () => workoutForm();
  bindGarminLine(view);
  $("#pImport").onclick = () => importPlanForm();
  if ($("#pGarmin")) $("#pGarmin").onclick = () => garminSendForm(p);
  const byId = Object.fromEntries(all.map((w) => [w.id, w]));
  view.querySelectorAll("[data-w]").forEach((li) => (li.onclick = () => {
    planOpen = planOpen === +li.dataset.w ? null : +li.dataset.w;
    const picked = li.dataset.w;
    renderPlan().then(() => $(`.pg-item[data-w="${picked}"]`)?.focus({ preventScroll: true }))
      .then(() => $(".pg-detail", view)?.scrollIntoView({ block: "nearest" }));
  }));
  view.querySelectorAll(".extra[data-id], .pw-detail .list li").forEach((li) => (li.onclick = () => openActivity(+li.dataset.id)));
  const open = byId[planOpen];
  if (open) {
    view.querySelectorAll("[data-status]").forEach((b) => (b.onclick = async () => {
      await api("PATCH", `/api/plan/${open.id}`, { status: b.dataset.status || null });
      renderPlan();
    }));
    $("[data-edit]", view).onclick = () => workoutForm(open);
    // the runs of about this distance, from home when it is set: a route to run again
    $("[data-routes]", view)?.addEventListener("click", () => {
      acts.group = "run";
      acts.filter = { dist: inUnits(open.distance, 2), place: status.settings.home || null };
      location.hash = "#activities";
    });
    $("[data-delete]", view).onclick = async () => {
      if (!confirm(t("plan.delete_confirm"))) return;
      const fromGarmin = askGarminToo([open]);
      await api("DELETE", `/api/plan/${open.id}${fromGarmin ? "?garmin=true" : ""}`);
      if (fromGarmin) watchGarminPlan();
      planOpen = null;
      renderPlan();
    };
    const send = $("[data-garmin-send]", view), remove = $("[data-garmin-remove]", view);
    if (send) send.onclick = () => garminPlanCall(send, "POST", "/api/plan/garmin", { ids: [open.id], again: true });
    if (remove) remove.onclick = () => garminPlanCall(remove, "DELETE", `/api/plan/${open.id}/garmin`);
  } else {
    // the current week at the top of the screen, past weeks above it a scroll away
    const current = $(".plan-week.current", view);
    if (current && p.weeks[0] && !p.weeks[0].current) current.scrollIntoView({ block: "start" });
    // the table is short: moved only when it opens with the current week below the screen
    const row = sameTable ? null : $(".pg-week.current", view);
    if (row && row.getBoundingClientRect().bottom > window.innerHeight) row.scrollIntoView({ block: "center" });
  }
}

// ---------- training plan → Garmin calendar ----------

// deleting workouts already sent: take them off the Garmin calendar too? (OK = yes)
const askGarminToo = (workouts) => onGarmin() && workouts.some((w) => w.garmin) && confirm(t("plan.garmin.delete_too"));

function garminPlanLine() {
  const g = status.garmin?.plan;
  if (!onGarmin() || !g || (!g.running && (!g.finished || Date.now() / 1000 - g.finished > 600))) return "";
  if (g.running) return `<div class="sources-line">⌚ ${esc(t("plan.garmin.progress", { done: g.done, total: g.total }))}</div>`;
  const parts = [g.sent && t("plan.garmin.result_sent", { n: g.sent }), g.removed && t("plan.garmin.result_removed", { n: g.removed }),
    g.failed && t("plan.garmin.result_failed", { n: g.failed })].filter(Boolean);
  const error = g.error ? t(`garmin.error.${g.error_code || "error"}`, { error: g.error }) : "";
  return `<div class="sources-line${g.error || g.failed ? " bad-text" : ""}">⌚ ${esc([parts.join(", ") || t("plan.garmin.result_none"), error].filter(Boolean).join(" · "))}</div>`;
}

let garminWatch = null;
// follows a run in the background: progress in the plan, the plan again when it is done
function watchGarminPlan() {
  if (garminWatch) return;
  garminWatch = setInterval(async () => {
    try { status = await api("GET", "/api/status"); } catch { return; }
    const line = $("#gPlanLine");
    if (line) line.innerHTML = garminPlanLine();
    if (!status.garmin?.plan?.running) {
      clearInterval(garminWatch);
      garminWatch = null;
      if (location.hash === "#plan") renderPlan();
    }
  }, 1500);
}

async function garminPlanCall(button, method, url, body) {
  button.disabled = true;
  try {
    await api(method, url, body);
    status.garmin.plan = { ...status.garmin.plan, running: true, done: 0, total: 1 };
    $("#gPlanLine").innerHTML = garminPlanLine();
    watchGarminPlan();
  } catch (err) {
    button.disabled = false;
    const d = err.body?.detail;
    alert(t(`garmin.error.${d?.code || "error"}`, { error: d?.detail || err.message }));
  }
}

function garminSendForm(p) {
  const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const today = new Date(`${p.today}T12:00`);
  const sunday = new Date(today); sunday.setDate(today.getDate() + ((7 - today.getDay()) % 7));
  const fourWeeks = new Date(sunday); fourWeeks.setDate(sunday.getDate() + 21);
  const last = p.range.last < p.today ? p.today : p.range.last;
  const dlg = document.createElement("dialog");
  dlg.className = "manual-dialog";
  dlg.innerHTML = `<form method="dialog" novalidate>
    <h2>${esc(t("plan.garmin.send_title"))}</h2>
    <p class="muted" style="font-size:14px;margin-top:0">${esc(t("plan.garmin.send_hint"))}</p>
    <div class="row2">
      <div><label for="gFrom">${esc(t("plan.garmin.from"))}</label><input id="gFrom" type="date" min="${p.today}" value="${p.today}"></div>
      <div><label for="gTo">${esc(t("plan.garmin.to"))}</label><input id="gTo" type="date" min="${p.today}" value="${last}"></div>
    </div>
    <div class="pw-buttons" style="margin-top:8px">
      <button type="button" class="link" data-to="${iso(sunday)}">${esc(t("plan.garmin.this_week"))}</button>
      <button type="button" class="link" data-to="${iso(fourWeeks)}">${esc(t("plan.garmin.four_weeks"))}</button>
      <button type="button" class="link" data-to="${last}">${esc(t("plan.garmin.to_end"))}</button>
    </div>
    <label class="goal-dash" style="margin-top:10px"><input type="checkbox" id="gAgain"> ${esc(t("plan.garmin.again"))}</label>
    <div class="msg" id="gMsg" role="alert"></div>
    <div class="dialog-buttons"><button type="button" id="gCancel">${esc(t("manual.cancel"))}</button><button class="primary" id="gSend">⌚ ${esc(t("plan.garmin.send_button"))}</button></div>
  </form>`;
  document.body.append(dlg);
  dlg.querySelectorAll("[data-to]").forEach((b) => (b.onclick = () => { $("#gFrom", dlg).value = p.today; $("#gTo", dlg).value = b.dataset.to; }));
  ["#gFrom", "#gTo"].forEach((sel) => ($(sel, dlg).onclick = (e) => { try { e.target.showPicker(); } catch { /* not supported */ } }));
  dlg.addEventListener("close", () => dlg.remove());
  $("#gCancel", dlg).onclick = () => dlg.close();
  dlg.showModal();
  $("form", dlg).onsubmit = async (e) => {
    e.preventDefault();
    const msg = $("#gMsg", dlg);
    $("#gSend", dlg).disabled = true;
    try {
      const r = await api("POST", "/api/plan/garmin", { start: $("#gFrom", dlg).value || null, end: $("#gTo", dlg).value || null, again: $("#gAgain", dlg).checked });
      if (!r.queued) { msg.textContent = t("plan.garmin.nothing"); $("#gSend", dlg).disabled = false; return; }
      dlg.close();
      status.garmin.plan = { ...status.garmin.plan, running: true, done: 0, total: r.queued };
      $("#gPlanLine").innerHTML = garminPlanLine();
      watchGarminPlan();
    } catch (err) {
      $("#gSend", dlg).disabled = false;
      const d = err.body?.detail;
      msg.classList.add("bad");
      msg.textContent = t(`garmin.error.${d?.code || "error"}`, { error: d?.detail || err.message });
    }
  };
}

function workoutForm(w = null) {
  const today = new Date();
  const unit = units === "imperial" ? "mi" : "km";
  const dlg = document.createElement("dialog");
  dlg.className = "manual-dialog";
  dlg.innerHTML = `<form method="dialog" novalidate>
    <h2>${esc(t(w ? "plan.edit_title" : "plan.new"))}</h2>
    <div class="row2">
      <div><label for="wDate">${esc(t("plan.date"))}</label><input id="wDate" type="date" required value="${w ? w.date : `${today.getFullYear()}-${pad(today.getMonth() + 1)}-${pad(today.getDate())}`}"></div>
      <div><label for="wTime">${esc(t("plan.time"))}</label><input id="wTime" type="time" value="${w?.time || ""}"></div>
    </div>
    <label for="wKind">${esc(t("plan.kind"))}</label>
    <select id="wKind">${PLAN_KINDS.map((k) => `<option value="${k}">${KIND_ICON[k]} ${esc(t(`plan.kind.${k}`))}</option>`).join("")}</select>
    <label for="wTitle">${esc(t("plan.name"))}</label><input id="wTitle" maxlength="120" autocomplete="off" value="${esc(w?.title || "")}">
    <div class="row2">
      <div><label for="wDist">${esc(t("plan.distance", { unit }))}</label><input id="wDist" inputmode="decimal" autocomplete="off" value="${w?.distance ? inUnits(w.distance, 2).toLocaleString(lang, { maximumFractionDigits: 2, useGrouping: false }) : ""}"></div>
      <div><label for="wDur">${esc(t("plan.duration"))}</label><input id="wDur" inputmode="numeric" autocomplete="off" placeholder="${esc(t("manual.duration_hint"))}" value="${w?.duration ? duration(w.duration) : ""}"></div>
    </div>
    <label for="wNotes">${esc(t("plan.notes"))}</label><textarea id="wNotes" rows="3" maxlength="2000">${esc(w?.notes || "")}</textarea>
    <details class="pw-advanced"${w?.steps?.length ? " open" : ""}><summary>${esc(t("plan.advanced"))}</summary>
      <label for="wSteps">${esc(t("plan.steps"))}</label><textarea id="wSteps" rows="6" spellcheck="false" placeholder='[{"type": "warmup", "time": 900}, {"type": "interval", "distance": 5000, "hr": [90, 140]}]'>${esc(stepsJson(w?.steps))}</textarea>
      <p class="muted pw-hint">${esc(t("plan.steps_hint"))}</p>
    </details>
    <div class="msg bad" id="wMsg" role="alert"></div>
    <div class="dialog-buttons"><button type="button" id="wCancel">${esc(t("manual.cancel"))}</button><button class="primary" id="wSave">${esc(t("manual.save"))}</button></div>
  </form>`;
  document.body.append(dlg);
  const kind = $("#wKind", dlg), title = $("#wTitle", dlg), dur = $("#wDur", dlg);
  kind.value = w ? w.kind : "easy";
  const refresh = () => { title.placeholder = t(`plan.kind.${kind.value}`); };
  kind.onchange = refresh;
  refresh();
  ["#wDate", "#wTime"].forEach((sel) => ($(sel, dlg).onclick = (e) => { try { e.target.showPicker(); } catch { /* not supported */ } }));
  dur.oninput = () => { const v = dur.value.replace(/[;,]/g, ":"); if (v !== dur.value) dur.value = v; };
  const stepsBox = $("#wSteps", dlg);
  const readSteps = () => { const text = stepsBox.value.trim(); return text ? JSON.parse(text) : null; };
  stepsBox.oninput = () => { try { readSteps(); $("#wMsg", dlg).textContent = ""; } catch { $("#wMsg", dlg).textContent = t("plan.error.steps_json"); } };
  dlg.addEventListener("close", () => dlg.remove());
  $("#wCancel", dlg).onclick = () => dlg.close();
  dlg.showModal();
  $("form", dlg).onsubmit = async (e) => {
    e.preventDefault();
    const msg = $("#wMsg", dlg);
    const dist = parseNumber($("#wDist", dlg).value), seconds = dur.value.trim() ? parseDuration(dur.value) : null;
    if (!$("#wDate", dlg).value) { msg.textContent = t("plan.error.date"); return; }
    if (dist !== null && !(dist > 0)) { msg.textContent = t("manual.error.distance"); return; }
    if (dur.value.trim() && !seconds) { msg.textContent = t("manual.error.duration"); return; }
    let steps;
    try { steps = readSteps(); } catch { msg.textContent = t("plan.error.steps_json"); return; }
    const body = {
      date: $("#wDate", dlg).value, time: $("#wTime", dlg).value || null, kind: kind.value,
      title: title.value.trim() || title.placeholder, distance: dist ? dist * 1000 * (units === "imperial" ? KM_PER_MI : 1) : null,
      duration: seconds, notes: $("#wNotes", dlg).value, steps,
    };
    $("#wSave", dlg).disabled = true;
    try {
      if (w) await api("PUT", `/api/plan/${w.id}`, body); else await api("POST", "/api/plan", { workouts: [body] });
      dlg.close();
      if (location.hash === "#plan") renderPlan(); else location.hash = "#plan";
    } catch (err) {
      $("#wSave", dlg).disabled = false;
      const d = err.body?.detail;
      msg.textContent = d?.code === "steps" ? t("plan.error.steps", { step: d.step, error: d.error }) : t("plan.error.generic");
    }
  };
}

// a plan as JSON: a list of workouts (or {"workouts": [...]}), with "km" and "minutes" accepted for convenience
function readPlanJson(text) {
  const data = JSON.parse(text);
  const list = Array.isArray(data) ? data : data?.workouts;
  if (!Array.isArray(list) || !list.length) throw new Error("[]");
  return list.map((w, i) => {
    if (!w || typeof w !== "object" || !/^\d{4}-\d{2}-\d{2}$/.test(w.date || "")) throw new Error(`#${i + 1}: date`);
    const kind = w.kind || "easy";
    if (!PLAN_KINDS.includes(kind)) throw new Error(`#${i + 1}: kind "${kind}"`);
    return {
      date: w.date, time: w.time || null, kind, title: String(w.title || t(`plan.kind.${kind}`)).slice(0, 120),
      distance: w.distance ?? (w.km ? w.km * 1000 : null), duration: w.duration ?? (w.minutes ? Math.round(w.minutes * 60) : null),
      notes: String(w.notes || "").slice(0, 2000), steps: w.steps ?? null,
    };
  });
}

function importPlanForm() {
  const dlg = document.createElement("dialog");
  dlg.className = "manual-dialog";
  dlg.innerHTML = `<form method="dialog" novalidate>
    <h2>${esc(t("plan.import_title"))}</h2>
    <p class="muted" style="font-size:14px;margin-top:0">${esc(t("plan.import_hint"))}</p>
    <pre class="plan-example">[{"date": "2026-10-20", "time": "21:00", "kind": "easy",
  "title": "…", "km": 6, "notes": "…"},
 {"date": "2026-10-19", "kind": "strength", "minutes": 20}]</pre>
    <label for="iFile" class="button">${esc(t("plan.import_file"))}</label><input id="iFile" type="file" accept=".json,application/json" hidden>
    <label for="iText">JSON</label><textarea id="iText" rows="8" spellcheck="false"></textarea>
    <label for="iName">${esc(t("plan.import_name"))}</label><input id="iName" maxlength="80" autocomplete="off" placeholder="${esc(t("plan.import_name_hint"))}">
    <label class="goal-dash" style="margin-top:10px"><input type="checkbox" id="iReplace" checked> ${esc(t("plan.import_replace"))}</label>
    <div class="msg bad" id="iMsg" role="alert"></div>
    <div class="dialog-buttons"><button type="button" id="iCancel">${esc(t("manual.cancel"))}</button><button class="primary" id="iSave">${esc(t("plan.import_button"))}</button></div>
  </form>`;
  document.body.append(dlg);
  // a plan file may carry its block's name: {"name": "January", "workouts": [...]}
  const nameFromJson = () => {
    try { const n = JSON.parse($("#iText", dlg).value)?.name; if (typeof n === "string" && !$("#iName", dlg).value) $("#iName", dlg).value = n.slice(0, 80); } catch { /* not JSON yet */ }
  };
  $("#iText", dlg).oninput = nameFromJson;
  $("#iFile", dlg).onchange = async (e) => { const f = e.target.files[0]; if (f) { $("#iText", dlg).value = await f.text(); nameFromJson(); } };
  dlg.addEventListener("close", () => dlg.remove());
  $("#iCancel", dlg).onclick = () => dlg.close();
  dlg.showModal();
  $("form", dlg).onsubmit = async (e) => {
    e.preventDefault();
    let workouts;
    try { workouts = readPlanJson($("#iText", dlg).value); } catch (err) { $("#iMsg", dlg).textContent = t("plan.import_error", { detail: err.message }); return; }
    const replace = $("#iReplace", dlg).checked, days = workouts.map((w) => w.date).sort();
    const name = $("#iName", dlg).value.trim() || null;
    try {
      // the workouts the import replaces, whichever block is on screen: are they on Garmin?
      const covered = replace ? (await api("GET", `/api/plan?start=${days[0]}&end=${days[days.length - 1]}`)).weeks.flatMap((wk) => wk.workouts) : [];
      const fromGarmin = replace && askGarminToo(covered.filter((w) => w.date >= days[0] && w.date <= days[days.length - 1]));
      const r = await api("POST", "/api/plan", { workouts, replace, garmin: fromGarmin, name });
      dlg.close();
      if (fromGarmin) watchGarminPlan();
      planBlock = r.block ?? planBlock;
      renderPlan();
    } catch (err) {
      $("#iMsg", dlg).textContent = t("plan.import_error", { detail: JSON.stringify(err.body?.detail ?? err.message).slice(0, 200) });
    }
  };
}

// dashboard: this week of the plan, today's workouts and the next one
function planTile(p) {
  if (!p) return "";
  const wk = p.week;
  const line = (w, day = "") => `<div class="plan-tile-row state-${w.state}"><span>${day && `<b class="day">${esc(day)}</b> `}${KIND_ICON[w.kind]} ${esc(w.title || t(`plan.kind.${w.kind}`))}${w.time ? ` <span class="muted">${esc(w.time)}</span>` : ""}</span>
    <span class="num">${STATE_MARK[w.state] && w.state !== "today" ? `${STATE_MARK[w.state]} ` : ""}${esc(w.state === "done" && w.activities?.length ? distance(doneDistance(w), 1) : planWhat(w))}</span></div>`;
  const next = p.next ? `${planDay(p.next.date)}${p.next.time ? ` ${p.next.time}` : ""} · ${KIND_ICON[p.next.kind]} ${p.next.title || t(`plan.kind.${p.next.kind}`)}${planWhat(p.next) ? ` · ${planWhat(p.next)}` : ""}` : "";
  // beside the small cards there is room for the whole week; the next workout then only when it is after it
  const week = () => p.days.map((w, i) => line(w, p.days[i - 1]?.date === w.date ? "\u00a0" : planDay(w.date, { weekday: "short" }))).join("");
  const after = p.next && p.next.date > wk.end;
  return `<a class="card plan-tile" href="#plan">
    <div class="goal-tile-head"><span>🗓️ ${esc(t("plan.dash"))}</span>${wk.planned_distance ? `<b class="num">${distance(wk.done_distance)} / ${distance(wk.planned_distance)}</b>` : ""}</div>
    ${wk.planned_distance ? `<div class="goal-bar small"><div style="width:${Math.min(100, (wk.done_distance / wk.planned_distance) * 100)}%"></div></div>` : ""}
    ${dashWide.matches ? `<div class="plan-tile-week">${week()}</div>` : `<div class="lbl">${esc(t("plan.dash_today"))}</div>
    ${p.today.length ? p.today.map((w) => line(w)).join("") : `<div class="sub">${esc(t("plan.dash_free"))}</div>`}`}
    ${next && (!dashWide.matches || after) ? `<div class="sub">${esc(t("plan.dash_next", { what: next }))}</div>` : ""}
  </a>`;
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
  // the period summary and the year in review both set periodNav for the view on screen
  if (!periodNav || !/^#(period|year)/.test(location.hash) || e.touches.length > 1) return;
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
      `<text x="${x + w / 2}" y="${H - 6}" text-anchor="middle">${esc(bucketLabel(p.kind, b.start, i))}</text>` +
      hitArea(bucketLink(p, b.start), i * bw, bw, H, title);
  }).join("")}</svg>`;
}
// one level down: a year's months open the month, a month's days open their week, all-time years the year
function bucketLink(p, start) {
  const group = p.group || "all";
  if (p.kind === "year") return `#period/month/${group}/${start}`;
  if (p.kind === "month") return `#period/week/${group}/${start}`;
  if (p.kind === "all") return `#period/year/${group}/${start}`;
  return null;
}
function vsLine(label, current, previous) {
  if (!previous) return "";
  return `<div class="sub">${pctSpan(current, previous)} ${esc(label)}</div>`;
}

async function renderPeriod() {
  const view = $("#view");
  const q = new URLSearchParams({ kind: per.kind, ...(per.group ? { group: per.group } : {}), ...(per.anchor ? { anchor: per.anchor } : {}) });
  const p = await viewApi(`/api/period?${q}`);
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
    ${p.kind === "year" ? `<a class="year-link" href="${yearHash(p.start.slice(0, 4), p.group)}">✨ ${esc(t("year.link"))} ${p.start.slice(0, 4)} →</a>` : ""}
    ${p.kind === "all" ? `<a class="year-link" href="${yearHash("all", p.group)}">✨ ${esc(t("year.all_title"))} →</a>` : ""}
    ${groupChips(p.groups, p.group)}
    <div class="grid">
      <section class="card">
        <div class="pstats num">${values.map(([v, k]) => `<div><b>${v}</b><span>${esc(t(k))}</span></div>`).join("")}</div>
        ${p.previous ? vsLine(cmpLabel(p.kind, p.previous_start, p.running), main(p.compared ?? c), main(p.previous)) : ""}
        ${p.previous_year && p.kind !== "year" ? vsLine(cmpLabel(p.kind, p.previous_year_start, p.running), main(p.compared ?? c), main(p.previous_year)) : ""}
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
  bindChartLinks($("#pchart"));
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
  const { distances } = await viewApi("/api/records");
  detailPool = distances.flatMap((d) => [...d.top, ...d.per_year, d.best_recent].filter(Boolean));
  const run = (a, big) => `<button class="rec-run${big ? " big" : ""}" data-id="${a.id}">
      <span class="t num">${duration(a.elapsed_time)}</span>
      <span class="m">${pace(a.distance, a.elapsed_time, a.sport_type, a.group)} · ${esc(date(a.start_date_local))}</span>
      ${big ? `<span class="m">${distanceOf(a.distance, a.group, 2)} · ${esc(t("rec.moving", { time: duration(a.moving_time) }))}</span>
        <span class="m">${icon(a.sport_type)} ${esc(a.name)}</span>` : ""}
    </button>`;
  view.innerHTML = `<h1>${esc(t("results.title"))}</h1>${resultsTabs("records")}
    <p class="muted" style="margin-top:0;font-size:14px">${esc(t("rec.note"))}</p>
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

// colour themes, the first is the default; the dot shows the light accent (style.css has the palettes)
const THEMES = { forest: "#1f7a5a", ocean: "#1d5fa8", violet: "#6741b0", berry: "#b0275f", sunset: "#b0501a", graphite: "#3d4a5c",
  mint: "#7fcfae", sky: "#8cc4ef", lavender: "#b9a5ec", peach: "#f6b48c", rose: "#f2a7c0" };
const applyTheme = (name) => { document.documentElement.dataset.theme = THEMES[name] ? name : "forest"; };

// ---------- settings: order of the menu tabs and of the dashboard blocks ----------

const DASHBOARD_LABELS = { summary: "dash.block.summary", plan: "plan.title", load: "load.title", goals: "goals.title", weight: "weight.title", weekly: "dash.block.weekly", calendar: "cal.title" };
const ORDERS = {
  nav: { setting: "nav_order", keys: () => NAV_VIEWS, label: (k) => t(`nav.${k}`) },
  dashboard: { setting: "dashboard_order", keys: () => DASHBOARD_BLOCKS, label: (k) => t(DASHBOARD_LABELS[k]) },
};

function orderList(kind) {
  const o = ORDERS[kind], keys = ordered(o.keys(), status.settings[o.setting]);
  return `<ol class="order-list" data-order="${kind}">${keys.map((k, i) => `
    ${kind === "nav" && i === NAV_BAR ? `<li class="order-sep" aria-hidden="true">${esc(t("set.order_more"))}</li>` : ""}
    <li><span class="order-pos num">${i + 1}</span><span class="order-name">${esc(o.label(k))}</span>
      <button type="button" data-key="${k}" data-move="-1" aria-label="${esc(t("set.order_up", { name: o.label(k) }))}" ${i === 0 ? "disabled" : ""}>↑</button>
      <button type="button" data-key="${k}" data-move="1" aria-label="${esc(t("set.order_down", { name: o.label(k) }))}" ${i === keys.length - 1 ? "disabled" : ""}>↓</button></li>`).join("")}</ol>
    ${status.settings[o.setting] ? `<button type="button" class="link" data-order-reset="${kind}">${esc(t("set.order_reset"))}</button>` : ""}`;
}

async function saveOrder(kind, order, focus) {
  const o = ORDERS[kind];
  status.settings[o.setting] = order;
  if (kind === "nav") applyNavOrder(order);
  renderSettings(); // at once, the save follows
  if (focus) document.querySelector(`[data-order="${kind}"] [data-key="${focus.key}"][data-move="${focus.move}"]:not(:disabled)`)?.focus();
  await api("PUT", "/api/settings", { [o.setting]: order });
}

function bindOrderLists() {
  document.querySelectorAll(".order-list [data-move]").forEach((b) => (b.onclick = () => {
    const kind = b.closest("[data-order]").dataset.order, o = ORDERS[kind];
    const keys = ordered(o.keys(), status.settings[o.setting]);
    const i = keys.indexOf(b.dataset.key), j = i + +b.dataset.move;
    [keys[i], keys[j]] = [keys[j], keys[i]];
    saveOrder(kind, keys, { key: b.dataset.key, move: b.dataset.move });
  }));
  document.querySelectorAll("[data-order-reset]").forEach((b) => (b.onclick = () => saveOrder(b.dataset.orderReset, null)));
}

// ---------- settings: a list of sections, each on its own screen (#settings/<section>) ----------

// Phones show the list or one section; wide screens show both, with the first section open by default.
// `sub` is the line under the name in the list (the current value), `html` the content of the screen.
// A section with nothing to set has `attrs` instead of `html`: its row is a button that acts at once, without a screen between.
const setIcon = (paths) => `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${paths}</svg>`;
const setHint = (key, vars) => `<p class="set-hint">${esc(t(key, vars))}</p>`;
const stamp = (seconds) => new Date(seconds * 1000).toLocaleString(lang, { dateStyle: "medium", timeStyle: "short" });
const SETTINGS = {
  theme: {
    group: "look", color: "#8a5cd1", icon: '<path d="M12 3a9 9 0 1 0 0 18c1.4 0 2-1 2-2 0-1.5-1-1.7-1-2.8 0-.9.7-1.7 1.7-1.7H17a4 4 0 0 0 4-4C21 6.3 17 3 12 3z"/><circle cx="7.5" cy="11" r=".6"/><circle cx="11" cy="7.5" r=".6"/><circle cx="15.5" cy="8.5" r=".6"/>',
    title: () => t("set.theme"), sub: () => t(`theme.${status.settings.theme || "forest"}`),
    html: () => `<section class="card"><div class="themes" role="radiogroup" aria-label="${esc(t("set.theme"))}">${Object.entries(THEMES).map(([k, c]) => {
      const on = k === (status.settings.theme || "forest");
      return `<button type="button" role="radio" data-theme-pick="${k}" aria-checked="${on}" class="${on ? "on" : ""}"><span class="dot" style="background:${c}"></span>${esc(t(`theme.${k}`))}</button>`;
    }).join("")}</div></section>`,
  },
  language: {
    group: "look", color: "#2f7fd6", icon: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>',
    title: () => t("set.language_units"), sub: () => `${lang === "pl" ? "Polski" : "English"} · ${t(`set.${units}`)}`,
    html: () => `<section class="card">
      <label for="lang">${esc(t("set.language"))}</label>
      <select id="lang"><option value="en">English</option><option value="pl">Polski</option></select>
      <label for="units">${esc(t("set.units"))}</label>
      <select id="units"><option value="metric">${esc(t("set.metric"))}</option><option value="imperial">${esc(t("set.imperial"))}</option></select>
    </section>`,
  },
  home: {
    group: "look", color: "#d9822b", icon: '<path d="M3 11.5 12 4l9 7.5"/><path d="M5.5 10v10h13V10"/><path d="M10 20v-6h4v6"/>',
    title: () => t("set.home"), sub: () => homeText() || t("set.home_unset"),
    html: () => `<section class="card">${setHint("set.home_hint")}
      <p style="margin:0">${status.settings.home
        ? `${esc(homeText())} · <button class="link danger-link" id="forgetHome">${esc(t("set.home_forget"))}</button>`
        : esc(t("set.home_none"))}</p></section>`,
  },
  nav: {
    group: "order", color: "#2a9d74", icon: '<path d="M4 6h10M4 12h10M4 18h10"/><path d="m17 9 2.5-3L22 9M17 15l2.5 3 2.5-3"/>',
    title: () => t("set.order_nav"), sub: () => ordered(NAV_VIEWS, status.settings.nav_order).slice(0, 3).map(ORDERS.nav.label).join(", ") + "…",
    html: () => `<section class="card">${setHint("set.order_nav_hint", { n: NAV_BAR })}${orderList("nav")}</section>`,
  },
  dashboard: {
    group: "order", color: "#1f8fa3", icon: '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
    title: () => t("nav.dashboard"), sub: () => t("set.dashboard_sub"),
    html: () => `<section class="card">
        <label for="defGroup">${esc(t("set.default_group"))}</label>
        <select id="defGroup"><option value="auto">${esc(t("set.group_auto"))}</option>
          ${[...GROUP_ORDER, "all"].map((g) => `<option value="${g}">${esc(t(`group.${g}`))}</option>`).join("")}</select>
      </section>
      <section class="card"><h3>${esc(t("set.order_dashboard"))}</h3>${setHint("set.order_dashboard_hint")}${orderList("dashboard")}</section>`,
  },
  strava: {
    group: "data", color: "#e2570f", icon: '<path d="M20 11a8 8 0 0 0-14.5-4L3 9.5M3 4v5.5h5.5M4 13a8 8 0 0 0 14.5 4l2.5-2.5M21 20v-5.5h-5.5"/>',
    shown: () => status.mode === "strava",
    title: () => t("set.connection"), sub: () => t("set.last_sync", { when: lastSync() }),
    html: () => {
      const name = status.athlete ? [status.athlete.firstname, status.athlete.lastname].filter(Boolean).join(" ") : "";
      return `<section class="card"><p style="margin-top:0">${esc(t("set.athlete", { name }))}<br><span class="muted">${esc(t("set.last_sync", { when: lastSync() }))}</span></p>
        <button class="primary" id="syncNow">${esc(t("set.sync_now"))}</button></section>`;
    },
  },
  garmin: {
    group: "data", color: "#3b6fb5", icon: '<circle cx="12" cy="12" r="6"/><path d="M12 9.5V12l1.5 1.5M9 6.5 9.7 2.5h4.6L15 6.5M9 17.5l.7 4h4.6l.7-4"/>',
    shown: () => !!garminCard(),
    title: () => t("garmin.title"), sub: () => {
      const g = status.garmin;
      return !g.connected ? t("set.garmin_off") : g.error ? t("garmin.line_error") : g.last_run ? t("garmin.last", { when: sinceLabel(g.last_run) }) : t("garmin.never");
    },
    html: garminCard,
  },
  import: {
    group: "data", color: "#6a7f2b", icon: '<path d="M12 15V4M7.5 8.5 12 4l4.5 4.5"/><path d="M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4"/>',
    title: () => t("set.import"), sub: () => (status.last_import ? t("set.import_sub", { when: stamp(status.last_import.at) }) : t("set.import_none")),
    html: () => `<section class="card">${setHint("set.import_hint")}
      ${sourcesCard()}
      ${status.last_import ? setHint("set.last_import", { when: stamp(status.last_import.at), n: status.last_import.count }) : ""}
      ${uploadWidget()}</section>`,
  },
  plan: {
    group: "data", color: "#7a6a2f", icon: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/><path d="m9.5 13.5 5 5M14.5 13.5l-5 5"/>',
    title: () => t("plan.title"), sub: () => t("set.plan_sub"),
    html: () => `<section class="card"><p id="planInfo" style="margin-top:0">…</p>${setHint("set.plan_hint")}
      <button class="danger" id="planDelete" disabled>${esc(t("plan.delete_all"))}</button></section>`,
  },
  data: {
    group: "data", color: "#c2453c", icon: '<ellipse cx="12" cy="5.5" rx="8" ry="2.5"/><path d="M4 5.5v13c0 1.4 3.6 2.5 8 2.5s8-1.1 8-2.5v-13M4 12c0 1.4 3.6 2.5 8 2.5s8-1.1 8-2.5"/>',
    title: () => t("set.data"), sub: () => t("set.data_sub", { n: status.activities }),
    html: () => {
      const source = { archive: status.garmin?.connected ? "set.archive_garmin_mode" : "set.archive_mode", garmin: "set.garmin_mode", demo: "set.demo_active" }[status.mode];
      return `<section class="card">${source ? `<p style="margin-top:0">${esc(t(source))}</p>` : ""}
        <button class="danger" id="reset">${esc(t(status.mode === "demo" ? "set.reset_demo" : "set.reset"))}</button>
        <div class="msg bad" id="resetMsg" role="alert"></div></section>`;
    },
  },
  about: {
    group: "about", color: "#6b7280", icon: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.5v.1"/>',
    title: () => t("set.about"),
    sub: () => [t("set.version", { version: status.version }), "MIT", ...(status.mode === "strava" ? [t("powered")] : [])].join(" · "),
    attrs: "data-changelog",
  },
};
const homeText = () => { const h = status.settings.home; return h ? t("set.home_set", { lat: nf(h.lat, 4), lon: nf(h.lon, 4) }) : ""; };
const lastSync = () => (status.sync.last_success ? stamp(status.sync.last_success) : t("set.never"));

function settingsList(open, picked) {
  const groups = {}; // one card for each
  for (const [key, s] of Object.entries(SETTINGS)) {
    if (s.shown && !s.shown()) continue;
    const inner = `<span class="set-ico" style="background:${s.color}">${setIcon(s.icon)}</span>
      <span class="set-text"><b>${esc(s.title())}</b><small>${esc(s.sub())}</small></span>`;
    (groups[s.group] ||= []).push(s.html
      ? `<a class="set-row${key === open ? " on" : ""}" href="#settings/${key}" ${key === picked ? 'aria-current="page"' : ""}>${inner}</a>`
      : `<button type="button" class="set-row" ${s.attrs}>${inner}</button>`);
  }
  return Object.values(groups).map((rows) => `<div class="card set-group">${rows.join("")}</div>`).join("");
}

let settingsShown = null; // the section on the screen, to start a newly opened one from its top
function renderSettings() {
  const [view, key] = location.hash.slice(1).split("/");
  if (view !== "settings") return; // the user moved on while a change was being saved
  const picked = Object.hasOwn(SETTINGS, key || "") && SETTINGS[key].html && (SETTINGS[key].shown?.() ?? true) ? key : null;
  const open = picked || Object.keys(SETTINGS)[0];
  $("#view").innerHTML = `<div class="settings${picked ? " picked" : ""}">
      <div class="set-list"><h1>${esc(t("set.title"))}</h1><nav id="setList" aria-label="${esc(t("set.title"))}">${settingsList(open, picked)}</nav></div>
      <div class="set-pane"><a href="#settings" class="back">‹ ${esc(t("set.title"))}</a>
        <h1>${esc(SETTINGS[open].title())}</h1><div class="grid">${SETTINGS[open].html()}</div></div>
    </div>`;
  if (picked !== settingsShown && window.matchMedia("(max-width: 899px)").matches) window.scrollTo(0, 0);
  settingsShown = picked;
  bindSettings(open);
}

async function bindPlanSettings() {
  const info = $("#planInfo"), button = $("#planDelete");
  let p;
  try { p = await viewApi("/api/plan?block=all"); } catch (err) {
    if (!err.stale) info.textContent = t("error.load");
    return;
  }
  const workouts = p.weeks.flatMap((wk) => wk.workouts);
  if (!p.range) { info.textContent = t("set.plan_none"); return; }
  const what = { n: workouts.length, from: planDay(p.range.first, { day: "numeric", month: "short", year: "numeric" }), to: planDay(p.range.last, { day: "numeric", month: "short", year: "numeric" }) };
  info.textContent = t("set.plan_info", what);
  button.disabled = false;
  button.onclick = () => planDeleteForm(what, onGarmin() && workouts.some((w) => w.garmin));
}

// for what cannot be undone: a second, deliberate click, the dialog opens with "Cancel" focused
function confirmDialog({ title, body, ok, error, run }) {
  const dlg = document.createElement("dialog");
  dlg.className = "manual-dialog";
  dlg.innerHTML = `<h2>${esc(title)}</h2>${body}
    <div class="msg bad" id="cdMsg" role="alert"></div>
    <div class="dialog-buttons"><button type="button" id="cdCancel" autofocus>${esc(t("manual.cancel"))}</button><button type="button" class="danger" id="cdOk">${esc(ok)}</button></div>`;
  document.body.append(dlg);
  dlg.addEventListener("close", () => dlg.remove());
  $("#cdCancel", dlg).onclick = () => dlg.close();
  $("#cdOk", dlg).onclick = async () => {
    $("#cdOk", dlg).disabled = true;
    try { await run(dlg); } catch {
      $("#cdOk", dlg).disabled = false;
      $("#cdMsg", dlg).textContent = error;
      return;
    }
    dlg.close();
  };
  dlg.showModal();
}

function planDeleteForm(what, sent) {
  confirmDialog({
    title: t("plan.delete_all_confirm"),
    body: `<p>${esc(t("plan.delete_all_what", what))}</p>
      ${sent ? `<label class="goal-dash"><input type="checkbox" id="pdGarmin"> ${esc(t("plan.delete_all_garmin"))}</label>` : ""}`,
    ok: t("plan.delete_all_ok"), error: t("plan.delete_all_error"),
    run: async (dlg) => {
      const fromGarmin = !!$("#pdGarmin", dlg)?.checked;
      await api("DELETE", `/api/plan${fromGarmin ? "?garmin=true" : ""}`);
      if (fromGarmin) watchGarminPlan();
      planBlock = planOpen = null;
      renderSettings();
    },
  });
}

// says all that goes, not only the activities
async function resetForm() {
  const button = $("#reset"), msg = $("#resetMsg");
  button.disabled = true; // no second dialog while the numbers load
  msg.textContent = "";
  let counts;
  try { counts = await api("GET", "/api/reset"); } catch { msg.textContent = t("error.load"); return; } finally { button.disabled = false; }
  const rows = Object.entries(counts).filter(([, n]) => n).map(([k, n]) => `<li>${esc(t(`set.reset_n.${k}`))}: <b class="num">${nf(n, 0)}</b></li>`);
  confirmDialog({
    title: t("set.reset_confirm"),
    body: `${rows.length ? `<p>${esc(t("set.reset_what"))}</p><ul>${rows.join("")}</ul>` : ""}
      ${status.mode === "strava" ? `<p>${esc(t("set.reset_strava"))}</p>` : ""}${onGarmin() ? `<p>${esc(t("set.reset_garmin"))}</p>` : ""}
      <p>${esc(t("set.reset_undo"))}</p>`,
    ok: t("set.reset_ok"), error: t("set.reset_error"), run: resetAll,
  });
}

function bindSettings(section) {
  const on = (id, event, fn) => $(id)?.addEventListener(event, fn);
  if (section === "language") { $("#lang").value = lang; $("#units").value = units; }
  if (section === "dashboard") $("#defGroup").value = status.settings.default_group || "auto";
  on("#lang", "change", async (e) => {
    const language = e.target.value;
    await api("PUT", "/api/settings", { language });
    await loadLanguage(language);
    renderSettings();
  });
  on("#units", "change", async (e) => {
    const picked = e.target.value;
    await api("PUT", "/api/settings", { units: picked });
    units = picked;
    renderSettings();
  });
  on("#defGroup", "change", async (e) => {
    const group = e.target.value;
    await api("PUT", "/api/settings", { default_group: group });
    status.settings.default_group = group;
    dashGroup = null;
    acts.group = null;
  });
  document.querySelectorAll("[data-theme-pick]").forEach((b) => { b.onclick = async () => {
    const theme = b.dataset.themePick;
    applyTheme(theme); // at once, the save follows
    await api("PUT", "/api/settings", { theme });
    status.settings.theme = theme;
    renderSettings();
  }; });
  bindOrderLists();
  on("#reset", "click", () => (status.mode === "demo" ? resetAll() : resetForm()));
  on("#forgetHome", "click", async () => {
    await api("PUT", "/api/settings", { home: null });
    if (samePlace(acts.filter.place, status.settings.home)) acts.filter.place = null;
    status.settings.home = null;
    renderSettings();
  });
  if (section === "import") bindUpload(async () => { status = await api("GET", "/api/status"); dashGroup = null; acts = { ...acts, groups: {} }; route(); });
  if (section === "garmin") bindGarminCard();
  if (section === "plan") bindPlanSettings();
  on("#syncNow", "click", async () => { await api("POST", "/api/sync"); status = await api("GET", "/api/status"); status.sync.running = true; renderBanner(); });
}

async function resetAll() {
  await api("POST", "/api/reset");
  dashGroup = null;
  acts = { ...acts, group: null, groups: {} };
  location.hash = "";
  boot();
}

boot();
