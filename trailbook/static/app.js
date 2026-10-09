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
  strings = await (await fetch(`/static/i18n/${code}.json`)).json();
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
// running-like sports get a pace (min/km), wheels and skis a speed (km/h)
function pace(metres, seconds, sport) {
  if (!metres || !seconds) return "–";
  if (SPEED_SPORTS.has(sport)) {
    const kmh = metres / 1000 / (seconds / 3600);
    return units === "imperial" ? `${nf(kmh / KM_PER_MI)} mph` : `${nf(kmh)} km/h`;
  }
  const per = units === "imperial" ? seconds / (metres / 1000 / KM_PER_MI) : seconds / (metres / 1000);
  const m = Math.floor(per / 60), s = Math.round(per % 60);
  return `${m}:${String(s === 60 ? 0 : s).padStart(2, "0")} /${units === "imperial" ? "mi" : "km"}`;
}
const date = (iso, opts = { day: "numeric", month: "short", year: "numeric" }) => new Date(iso).toLocaleDateString(lang, opts);
const dateTime = (iso) => new Date(iso).toLocaleString(lang, { weekday: "short", day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
const SPORT_ICON = { Run: "🏃", TrailRun: "⛰️", VirtualRun: "🏃", Ride: "🚴", Walk: "🚶", Hike: "🥾", Swim: "🏊" };
const icon = (sport) => SPORT_ICON[sport] || "•";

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
    $("#shell").hidden = false;
    route(notice);
  }
}

function route(notice) {
  const view = (location.hash || "#dashboard").slice(1);
  document.querySelectorAll(".nav a").forEach((a) => a.classList.toggle("on", a.dataset.view === view));
  renderBanner(notice);
  ({ dashboard: renderDashboard, activities: renderActivities, settings: renderSettings }[view] || renderDashboard)();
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
  } else if (s.error) {
    kind = "bad"; html = esc(t("sync.error", { error: s.error }));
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

function change(current, previous) {
  if (!previous) return "";
  const pct = Math.round(((current - previous) / previous) * 100);
  return `<span class="${pct >= 0 ? "up" : "down"}">${esc(t("dash.vs_last_year", { sign: pct >= 0 ? "+" : "−", pct: Math.abs(pct) }))}</span>`;
}
function kpi(label, period) {
  const c = period.current, p = period.previous_year;
  return `<div class="card kpi"><div class="lbl">${esc(label)}</div>
    <div class="val num">${distance(c.distance, 0)}</div>
    <div class="sub num">${esc(t("dash.runs", { n: c.count }))} · ${hours(c.moving_time)} · ↑ ${elevation(c.elevation_gain)}</div>
    <div class="sub">${change(c.distance, p.distance)}</div></div>`;
}
function weeklyChart(weeks) {
  const W = 600, H = 170, B = 22, max = Math.max(1, ...weeks.map((w) => w.distance));
  const bw = W / weeks.length;
  return `<svg class="bars" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(t("dash.weekly"))}">${weeks.map((w, i) => {
    const h = ((H - B - 14) * w.distance) / max, x = i * bw + 4, y = H - B - h;
    return `<rect class="${i === weeks.length - 1 ? "now" : ""}" x="${x}" y="${y}" width="${bw - 8}" height="${Math.max(h, w.distance ? 2 : 0)}" rx="3"><title>${esc(date(w.week_start, { day: "numeric", month: "short" }))}: ${distance(w.distance)}</title></rect>` +
      (w.distance ? `<text x="${x + (bw - 8) / 2}" y="${y - 4}" text-anchor="middle">${nf((units === "imperial" ? w.distance / KM_PER_MI : w.distance) / 1000, 0)}</text>` : "") +
      (i % 2 === 0 ? `<text x="${x + (bw - 8) / 2}" y="${H - 6}" text-anchor="middle">${esc(date(w.week_start, { day: "numeric", month: "numeric" }))}</text>` : "");
  }).join("")}</svg>`;
}
function activityRow(a) {
  return `<li data-id="${a.id}"><span class="type" aria-hidden="true">${icon(a.sport_type)}</span>
    <span class="main"><div class="name">${esc(a.name)}</div><div class="meta">${esc(date(a.start_date_local))} · ${duration(a.moving_time)} · ${pace(a.distance, a.moving_time, a.sport_type)}</div></span>
    <span class="dist num">${distance(a.distance)}</span></li>`;
}

async function renderDashboard() {
  const view = $("#view");
  const d = await api("GET", "/api/dashboard");
  if (!d.recent.length) { view.innerHTML = `<div class="card muted">${esc(t("dash.empty"))}</div>`; return; }
  const all = d.all_time;
  view.innerHTML = `
    <div class="grid">
      <div class="kpis">
        ${kpi(t("dash.week"), d.week)}${kpi(t("dash.month"), d.month)}${kpi(t("dash.year"), d.year)}
        <div class="card kpi"><div class="lbl">${esc(t("dash.all_time"))}</div><div class="val num">${distance(all.distance, 0)}</div>
          <div class="sub num">${esc(t("dash.runs", { n: all.count }))} · ↑ ${elevation(all.elevation_gain)}</div>
          <div class="sub">${all.since ? esc(t("dash.since", { date: date(all.since) })) : ""}</div></div>
      </div>
      <div class="grid dash">
        <section class="card"><h2>${esc(t("dash.weekly"))}</h2>${weeklyChart(d.weekly)}
          <div class="muted" style="font-size:14px">${esc(t("dash.streak", { n: d.streak_weeks }))}</div></section>
        <section class="card"><h2>${esc(t("dash.recent"))}</h2><ul class="list">${d.recent.map(activityRow).join("")}</ul></section>
      </div>
    </div>`;
  view.querySelectorAll(".list li").forEach((li) => (li.onclick = () => { location.hash = "#activities"; pendingDetail = +li.dataset.id; }));
}

// ---------- activities: list on phone, table + detail panel on desktop ----------

let acts = { items: [], total: 0, sort: "date", order: "desc" };
let pendingDetail = null;

async function renderActivities() {
  const view = $("#view");
  view.innerHTML = `<h1>${esc(t("act.title"))}</h1>
    <div class="acts-wrap">
      <div class="card">
        <ul class="list" id="actList"></ul>
        <table class="acts"><thead><tr>
          ${[["date", "act.date", ""], [null, "act.name", ""], ["distance", "act.distance", "r"], ["time", "act.time", "r"], [null, "act.pace", "r"], ["elevation", "act.elevation", "r"]]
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
  acts.items = [];
  await loadMore();
  $("#more").onclick = loadMore;
  if (window.matchMedia("(min-width: 1280px)").matches && !pendingDetail) $("#side").innerHTML = `<div class="card muted">${esc(t("act.select"))}</div>`;
  if (pendingDetail) { showDetail(pendingDetail); pendingDetail = null; }
}

async function loadMore() {
  const page = await api("GET", `/api/activities?offset=${acts.items.length}&limit=50&sort=${acts.sort}&order=${acts.order}`);
  acts.items.push(...page.items);
  acts.total = page.total;
  $("#actList").insertAdjacentHTML("beforeend", page.items.map(activityRow).join(""));
  $("#actRows").insertAdjacentHTML("beforeend", page.items.map((a) => `<tr data-id="${a.id}">
    <td>${esc(date(a.start_date_local))}</td><td class="name">${icon(a.sport_type)} ${esc(a.name)}</td>
    <td class="r">${distance(a.distance)}</td><td class="r">${duration(a.moving_time)}</td>
    <td class="r">${pace(a.distance, a.moving_time, a.sport_type)}</td><td class="r">${elevation(a.elevation_gain)}</td></tr>`).join(""));
  document.querySelectorAll("#actList li, #actRows tr").forEach((el) => (el.onclick = () => showDetail(+el.dataset.id)));
  $("#more").hidden = acts.items.length >= acts.total;
}

async function showDetail(id) {
  let a = acts.items.find((x) => x.id === id);
  if (!a) return;
  document.querySelectorAll("#actRows tr").forEach((tr) => tr.classList.toggle("on", +tr.dataset.id === id));
  const hr = a.average_heartrate ? t("act.avg_max", { avg: Math.round(a.average_heartrate), max: Math.round(a.max_heartrate || 0) }) : "–";
  $("#side").innerHTML = `<div class="detail card" role="dialog" aria-label="${esc(a.name)}">
    <button class="close" id="closeDetail">${esc(t("act.close"))}</button>
    <div class="muted">${icon(a.sport_type)} ${esc(dateTime(a.start_date_local))}</div>
    <h2 style="color:var(--text);font-size:20px;margin-top:6px">${esc(a.name)}</h2>
    <div class="stats num">
      <div><b>${distance(a.distance, 2)}</b><span>${esc(t("act.distance"))}</span></div>
      <div><b>${duration(a.moving_time)}</b><span>${esc(t("act.time"))}</span></div>
      <div><b>${pace(a.distance, a.moving_time, a.sport_type)}</b><span>${esc(t("act.pace"))}</span></div>
      <div><b>${elevation(a.elevation_gain)}</b><span>${esc(t("act.elevation"))}</span></div>
      <div style="grid-column:span 2"><b>${esc(hr)}</b><span>${esc(t("act.heartrate"))}</span></div>
    </div>
    ${a.source === "strava" ? `<a class="strava-link" href="https://www.strava.com/activities/${a.id}" target="_blank" rel="noopener">${esc(t("act.view_on_strava"))}</a>` : ""}
  </div>`;
  $("#closeDetail").onclick = () => {
    $("#side").innerHTML = window.matchMedia("(min-width: 1280px)").matches ? `<div class="card muted">${esc(t("act.select"))}</div>` : "";
    document.querySelectorAll("#actRows tr.on").forEach((tr) => tr.classList.remove("on"));
  };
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
      </section>
      <section class="card">
        <h3>${esc(t("set.connection"))}</h3>
        ${s.mode === "strava" ? `<p>${esc(t("set.athlete", { name }))}<br><span class="muted">${esc(t("set.last_sync", { when: last }))}</span></p>
          <button id="syncNow">${esc(t("set.sync_now"))}</button>` : `<p>${esc(t("set.demo_active"))}</p>`}
        <div style="margin-top:14px"><button class="danger" id="reset">${esc(t(s.mode === "demo" ? "set.reset_demo" : "set.reset"))}</button></div>
      </section>
      <section class="card">
        <h3>${esc(t("set.about"))}</h3>
        <p class="muted">${esc(t("set.version", { version: s.version }))} · MIT · <span>${esc(t("powered"))}</span></p>
      </section>
    </div>`;
  $("#lang").value = lang;
  $("#units").value = units;
  $("#lang").onchange = async (e) => { await api("PUT", "/api/settings", { language: e.target.value }); await loadLanguage(e.target.value); renderSettings(); };
  $("#units").onchange = async (e) => { await api("PUT", "/api/settings", { units: e.target.value }); units = e.target.value; };
  $("#reset").onclick = () => resetAll(s.mode !== "demo");
  if ($("#syncNow")) $("#syncNow").onclick = async () => { await api("POST", "/api/sync"); status = await api("GET", "/api/status"); status.sync.running = true; renderBanner(); };
}

async function resetAll(confirmFirst = false) {
  if (confirmFirst === true && !confirm(t("set.reset_confirm"))) return;
  await api("POST", "/api/reset");
  location.hash = "";
  boot();
}

boot();
