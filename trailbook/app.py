"""HTTP API, Strava OAuth flow and the single-page frontend."""

import html
import logging
import secrets
import sqlite3
import tempfile
import time
import zipfile
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, archive, courses, demo, garmin, garmin_plan, sports, stats
from .config import Config
from .db import Database
from .strava import StravaClient, StravaError
from .sync import Syncer
from .trackimport import TrackImporter

STATIC = Path(__file__).parent / "static"
# the release notes: next to the package in a source checkout, in the working directory in the Docker image
CHANGELOG = (Path(__file__).parent.parent / "CHANGELOG.md", Path("CHANGELOG.md"))
LANGUAGES = ("en", "pl")
UNITS = ("metric", "imperial")
THEMES = (
    *("forest", "ocean", "violet", "berry", "sunset", "graphite"),
    *("mint", "sky", "lavender", "peach", "rose"),  # pastel
)  # the first is the default
# tabs of the menu and blocks of the dashboard, in their default order; the user may save another one
NAV_VIEWS = ("dashboard", "activities", "plan", "map", "courses", "records", "settings")
DASHBOARD_BLOCKS = ("summary", "plan", "load", "goals", "weight", "weekly", "calendar")
STATE_TTL = 600  # seconds an OAuth "state" stays valid
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# the app's page: only its own scripts; map tiles may come from any server (TRAILBOOK_MAP_TILES); the
# views build HTML with style attributes, hence 'unsafe-inline' for styles only
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob: https: http:; connect-src 'self'; object-src 'none'; base-uri 'self'; "
    "frame-ancestors 'self'"
)
MAX_UPLOAD = 4 * 1024**3  # the Strava export with all activity files can be large

API_TAGS = {
    "settings": "status",
    "setup": "setup",
    "auth": "setup",
    "import": "setup",
    "sync": "setup",
    "reset": "setup",
    "dashboard": "statistics",
    "period": "statistics",
    "calendar": "statistics",
    "year": "statistics",
    "form": "statistics",
    "records": "statistics",
    "heatmap": "statistics",
    "courses": "statistics",
    "activities": "activities",
    "activity": "activities",
    "races": "races",
    "goals": "goals",
    "plan": "plan",
    "garmin": "garmin",
    "weight": "statistics",
}

log = logging.getLogger("trailbook")


def create_app(
    config: Config | None = None, client_factory=StravaClient, garmin_factory=garmin.GarminClient
) -> FastAPI:
    config = config or Config.from_env()
    db = Database(config.db_path)
    syncer = Syncer(db, config.sync_interval, client_factory)
    importer = TrackImporter(db, config.data_dir)
    garmin_sync = garmin.GarminSync(db, config.data_dir, garmin_factory)
    plan_sender = garmin_plan.PlanSender(db, garmin_sync)

    if config.demo and db.get("mode") is None:
        _enter_demo(db)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        syncer.start()
        importer.resume()  # a route import interrupted by a restart continues
        garmin_sync.start()
        yield
        syncer.stop()
        importer.stop()
        garmin_sync.stop()
        plan_sender.stop()

    app = FastAPI(
        title="Trailbook",
        version=__version__,
        description=(
            "The API behind the Trailbook web app. There is no login: keep the instance in your home "
            "network or behind a VPN. `POST /api/reset` deletes all data."
        ),
        lifespan=lifespan,
        docs_url=None,  # served from vendor/ at /api/docs instead of a CDN
        redoc_url=None,
    )
    app.add_middleware(GZipMiddleware, minimum_size=2000)  # the heatmap sends thousands of routes
    if config.allowed_hosts:
        # the Docker health check calls 127.0.0.1
        hosts = sorted({*config.allowed_hosts, "localhost", "127.0.0.1"})
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.middleware("http")
    async def same_origin_writes(request: Request, call_next):
        # There is no login, so a page from another site open in a browser at home must not be able to
        # change data here (a hidden form posting to /api/reset). Clients that are not browsers (Home
        # Assistant, curl) send neither header and are let through.
        if request.method in WRITE_METHODS and _cross_site(request, config.public_url):
            return JSONResponse({"detail": {"code": "cross_site"}}, status_code=403)
        return await call_next(request)

    app.state.db, app.state.syncer, app.state.config, app.state.importer = db, syncer, config, importer
    app.state.garmin, app.state.plan_sender = garmin_sync, plan_sender

    def redirect_uri(request: Request) -> str:
        base = config.public_url or str(request.base_url).rstrip("/")
        return f"{base}/auth/strava/callback"

    # --- status and settings ------------------------------------------------------------------

    @app.get("/healthz")
    def healthz() -> JSONResponse:
        """Liveness check for Docker and reverse proxies: the database can be read."""
        try:
            with db.connect() as conn:
                conn.execute("SELECT count(*) FROM activities").fetchone()
                conn.execute("SELECT count(*) FROM settings").fetchone()
        except sqlite3.Error as exc:
            log.error("Health check: database not readable: %s", exc)
            return JSONResponse({"status": "error", "error": "database"}, status_code=503)
        return JSONResponse({"status": "ok"})

    @app.get("/api/status")
    def status(request: Request) -> dict[str, Any]:
        """Mode (setup, demo, archive or strava), settings, data sources, sync and route import progress."""
        app_cfg = db.get("strava_app")
        uri = redirect_uri(request)
        return {
            "version": __version__,
            "mode": db.get("mode", "setup"),  # setup | demo | strava
            "settings": {
                "language": db.get("language"),
                "units": db.get("units", "metric"),
                "default_group": db.get("default_group", "auto"),
                "home": db.get("home"),
                "theme": db.get("theme", THEMES[0]),
                "nav_order": db.get("nav_order"),  # null: the default order
                "dashboard_order": db.get("dashboard_order"),
            },
            "setup": {
                "has_app": app_cfg is not None,
                "client_id": app_cfg["client_id"] if app_cfg else None,
                "redirect_uri": uri,
                "callback_domain": urlparse(uri).hostname,
            },
            "athlete": db.get("athlete"),
            "last_import": db.get("last_import"),
            "sources": db.sources(),
            "activities": db.activity_count(),
            "map": {"tiles": config.map_tiles, "attribution": config.map_attribution},
            "sync": syncer.status(),
            "tracks": importer.status(),
            "garmin": garmin_sync.status() | {"plan": plan_sender.status()},
        }

    class PlaceIn(BaseModel):
        lat: float = Field(ge=-90, le=90)
        lon: float = Field(ge=-180, le=180)

    @app.get("/api/changelog")
    def changelog() -> dict[str, str]:
        """The release notes (CHANGELOG.md, Markdown), shown under the version in the app."""
        path = next((p for p in CHANGELOG if p.is_file()), None)
        if path is None:
            raise HTTPException(404, "no changelog")
        return {"text": path.read_text(encoding="utf-8")}

    class SettingsIn(BaseModel):
        language: str | None = None
        units: str | None = None
        default_group: str | None = None
        home: PlaceIn | None = None  # null forgets it
        theme: str | None = None
        nav_order: list[str] | None = None  # null goes back to the default order
        dashboard_order: list[str] | None = None

    @app.put("/api/settings")
    def put_settings(body: SettingsIn) -> dict[str, bool]:
        """Language (en, pl), units (metric, imperial), the default sport group of the dashboard and home
        (where the activities filter by start place begins) and the colour theme (forest, ocean, violet,
        berry, sunset, graphite or pastel mint, sky, lavender, peach, rose) – one per instance, so two
        instances are easy to tell apart. ``nav_order`` and ``dashboard_order`` order the menu tabs and the
        dashboard blocks (names left out keep their default place after the listed ones; null resets)."""
        if body.language is not None:
            if body.language not in LANGUAGES:
                raise HTTPException(400, "unsupported language")
            db.set("language", body.language)
        if body.units is not None:
            if body.units not in UNITS:
                raise HTTPException(400, "unsupported units")
            db.set("units", body.units)
        if body.default_group is not None:
            if body.default_group != "auto" and body.default_group not in sports.NAMES:
                raise HTTPException(400, "unknown sport group")
            db.set("default_group", body.default_group)
        if body.theme is not None:
            if body.theme not in THEMES:
                raise HTTPException(400, "unknown theme")
            db.set("theme", body.theme)
        for key, known in (("nav_order", NAV_VIEWS), ("dashboard_order", DASHBOARD_BLOCKS)):
            if key not in body.model_fields_set:
                continue
            order = getattr(body, key)
            if order is None:
                db.delete(key)
            elif len(set(order)) != len(order) or not set(order) <= set(known):
                raise HTTPException(400, f"{key}: unknown or repeated names")
            else:
                db.set(key, order)
        if "home" in body.model_fields_set:
            if body.home is None:
                db.delete("home")
            else:
                db.set("home", {"lat": round(body.home.lat, 6), "lon": round(body.home.lon, 6)})
        return {"ok": True}

    # --- setup: Strava application, OAuth, demo -----------------------------------------------

    class AppIn(BaseModel):
        client_id: str = Field(pattern=r"^\d{1,12}$")
        client_secret: str = Field(pattern=r"^[0-9a-fA-F]{40}$")

    @app.post("/api/setup/app")
    def setup_app(body: AppIn) -> dict[str, bool]:
        """Saves the Client ID and Client Secret of your own Strava API application."""
        db.set("strava_app", {"client_id": body.client_id, "client_secret": body.client_secret.lower()})
        return {"ok": True}

    @app.get("/auth/strava/login")
    def login(request: Request) -> RedirectResponse:
        """Starts the Strava OAuth flow (a redirect to strava.com)."""
        client = syncer.client()
        if client is None:
            return RedirectResponse("/?error=no_app", status_code=303)
        state = secrets.token_urlsafe(24)
        db.set("oauth_state", {"value": state, "expires": time.time() + STATE_TTL})
        return RedirectResponse(client.authorize_url(redirect_uri(request), state), status_code=303)

    @app.get("/auth/strava/callback")
    def callback(state: str = "", code: str = "", scope: str = "", error: str = "") -> RedirectResponse:
        """Strava OAuth redirect target: checks the state and scope, stores the token, starts the sync."""
        expected = db.get("oauth_state") or {}
        db.delete("oauth_state")
        if error:
            return RedirectResponse("/?error=denied", status_code=303)
        if (
            not secrets.compare_digest(state, expected.get("value", ""))
            or expected.get("expires", 0) < time.time()
        ):
            return RedirectResponse("/?error=state", status_code=303)
        if "activity:read" not in scope:
            return RedirectResponse("/?error=scope", status_code=303)
        client = syncer.client()
        try:
            token = client.exchange_code(code) if client else None
        except StravaError as exc:
            log.warning("Token exchange failed: %s", exc)
            token = None
        if not token:
            return RedirectResponse("/?error=token", status_code=303)
        athlete = token.get("athlete") or {}
        if db.get("mode") == "demo":
            db.clear_activities()
        db.set("strava_token", {k: token[k] for k in ("access_token", "refresh_token", "expires_at")})
        db.set(
            "athlete",
            {
                "id": athlete.get("id"),
                "firstname": athlete.get("firstname"),
                "lastname": athlete.get("lastname"),
            },
        )
        db.set("mode", "strava")
        syncer.trigger()
        return RedirectResponse("/?connected=1", status_code=303)

    @app.post("/api/setup/demo")
    def start_demo() -> dict[str, bool]:
        """Switches to demo mode with generated activities (not possible while connected to Strava)."""
        if db.get("mode") == "strava" or garmin_sync.settings():
            raise HTTPException(409, "disconnect Strava or Garmin first")
        _enter_demo(db)
        return {"ok": True}

    @app.post("/api/import")
    async def import_archive(request: Request, name: str = "", tz: str = "UTC") -> dict[str, Any]:
        """Body: the Strava export ZIP or activities.csv, sent as-is (no multipart form)."""
        try:
            zone = ZoneInfo(tz)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise HTTPException(400, {"code": "timezone"}) from exc
        size = 0
        fd, tmp_name = tempfile.mkstemp(dir=config.data_dir, prefix="upload-", suffix=".tmp")
        upload = Path(tmp_name)
        try:
            with open(fd, "wb") as tmp:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_UPLOAD:
                        raise HTTPException(413, {"code": "too_large"})
                    tmp.write(chunk)
            if not size:
                raise HTTPException(400, {"code": "empty"})
            try:
                rows = await run_in_threadpool(archive.read_file, upload, zone)
            except archive.ArchiveError as exc:
                raise HTTPException(422, {"code": exc.code, "detail": exc.detail}) from exc
            if db.get("mode") == "demo":
                db.clear_activities()
            # with Garmin connected, Garmin has the newer activities: the archive only adds older ones
            first_garmin = garmin_sync.first_activity()
            skipped = 0
            if first_garmin:
                kept = [r for r in rows if r["start_date"] < first_garmin]
                skipped, rows = len(rows) - len(kept), kept
            db.upsert_activities(rows)
            # activities added by hand are replaced by the real ones, up to the last day of the archive
            replaced = {"removed": 0, "races_moved": 0}
            if rows:
                last_day = max(r["start_date_local"] for r in rows)[:10]
                replaced = db.replace_manual(last_day, sports.group_of, (r["id"] for r in rows))
            # route files are read in the background; the ZIP is kept until that is done
            files = {r["id"]: r["_file"] for r in rows if r.get("_file")}
            if files and zipfile.is_zipfile(upload):
                importer.queue(upload, files)
        finally:
            upload.unlink(missing_ok=True)
        if db.get("mode") != "strava":
            db.set("mode", "archive")
        db.set("last_import", {"at": time.time(), "count": len(rows), "file": name[:200]})
        return {
            "imported": len(rows),
            "total": db.activity_count(),
            "manual_removed": replaced["removed"],
            "races_moved": replaced["races_moved"],
            "skipped_after_garmin": skipped,
        }

    @app.post("/api/sync")
    def sync_now() -> dict[str, bool]:
        """Starts a Strava sync now instead of waiting for the next interval."""
        if db.get("mode") != "strava":
            raise HTTPException(409, "not connected to Strava")
        syncer.trigger()
        return {"ok": True}

    @app.get("/api/reset")
    def reset_preview() -> dict[str, int]:
        """How much a reset would delete."""
        return db.stored_counts()

    @app.post("/api/reset")
    def reset() -> dict[str, bool]:
        """Disconnect Strava (revoking access), leave demo, delete all activities and credentials."""
        importer.discard()
        client, token = syncer.client(), db.get("strava_token")
        if client and token:
            try:
                client.deauthorize(token["access_token"])
            except Exception:  # best effort: the user can also revoke access on strava.com
                log.warning("Deauthorization failed", exc_info=True)
        garmin_sync.disconnect()
        db.clear_activities()
        db.delete(
            "strava_token",
            "strava_app",
            "athlete",
            "mode",
            "last_sync",
            "oauth_state",
            "last_import",
            "weight_goal",
        )
        syncer.forget()
        return {"ok": True}

    # --- data ---------------------------------------------------------------------------------

    @app.get("/api/dashboard")
    def get_dashboard(group: str | None = None) -> dict[str, Any]:
        """This week, month, year and all time for a sport group, the weekly chart, training load,
        this week of the plan and recent activities."""
        return stats.dashboard(db, group)

    @app.get("/api/period")
    def get_period(kind: str = "week", group: str | None = None, anchor: str | None = None) -> dict[str, Any]:
        """A week, month, year or all time (``kind``) around ``anchor``, with buckets, highlights and
        the comparison."""
        try:
            day = date.fromisoformat(anchor) if anchor else None
        except ValueError as exc:
            raise HTTPException(400, "anchor must be a date (YYYY-MM-DD)") from exc
        return stats.period(db, group, kind, day)

    @app.get("/api/calendar")
    def get_calendar(
        group: str = sports.ALL, start: str | None = None, end: str | None = None
    ) -> dict[str, Any]:
        """Days of a range (default: the last 53 weeks, starting on a Monday)."""
        try:
            last = date.fromisoformat(end) if end else date.today()
            first = date.fromisoformat(start) if start else last - timedelta(days=last.weekday() + 52 * 7)
        except ValueError as exc:
            raise HTTPException(400, "dates must be YYYY-MM-DD") from exc
        if not first <= last or (last - first).days > 800:
            raise HTTPException(400, "invalid range")
        return stats.calendar(db, group, first, last)

    @app.get("/api/year/{year}")
    def get_year(year: str, group: str = sports.ALL) -> dict[str, Any]:
        """A calendar year (e.g. 2025) or ``all`` for the whole history, for all sports or one group."""
        if group not in sports.NAMES:
            raise HTTPException(400, "unknown group")
        if year == "all":
            return stats.year_review(db, None, group=group)
        if not year.isdigit() or not 1970 <= int(year) <= date.today().year:
            raise HTTPException(404, "no such year")
        return stats.year_review(db, int(year), group=group)

    @app.get("/api/recap/{year}")
    def get_recap(year: int, group: str = sports.ALL) -> dict[str, Any]:
        """One year for the story and reel images: the year in numbers, its goals, races, repeated routes
        and the encoded routes for the map; for all sports, one group or several (``group=run,ride``)."""
        chosen = sports.selection(group)
        if not chosen:
            raise HTTPException(400, "unknown group")
        if not 1970 <= year <= date.today().year:
            raise HTTPException(404, "no such year")
        return stats.recap(db, year, chosen)

    class RaceIn(BaseModel):
        name: str = Field(default="", max_length=120)
        date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
        distance: float | None = Field(default=None, gt=0, lt=1_000_000)
        activity_id: int | None = None

    @app.get("/api/races")
    def get_races() -> dict[str, Any]:
        """Marked past races (with their activity) and planned ones (with days to go)."""
        return {"races": stats.races(db)}

    @app.post("/api/races")
    def add_race(body: RaceIn) -> dict[str, Any]:
        """A past race from its activity (name, date and distance taken from it) or a planned one."""
        if body.activity_id is not None:
            act = stats.activity(db, body.activity_id)
            if not act:
                raise HTTPException(404, "no such activity")
            name, day, meters = body.name or act["name"], act["start_date_local"][:10], act["distance"]
        else:
            if not (body.name.strip() and body.date and body.distance):
                raise HTTPException(422, "name, date and distance are required")
            name, day, meters = body.name.strip(), body.date, body.distance
        return {"id": db.add_race(name, day, meters, body.activity_id)}

    @app.delete("/api/races/{race_id}")
    def delete_race(race_id: int) -> dict[str, bool]:
        """Unmarks a race; its activity stays."""
        db.delete_race(race_id)
        return {"ok": True}

    @app.get("/api/races/{race_id}/prep")
    def get_race_prep(race_id: int, weeks: int = 12) -> dict[str, Any]:
        """The ``weeks`` before a race week by week and, for a past race, the four weeks after."""
        prep = stats.race_prep(db, race_id, weeks)
        if not prep:
            raise HTTPException(404, "no such race")
        return prep

    class GoalIn(BaseModel):
        sport_group: str = sports.ALL
        year: int
        metric: str = "distance"
        target: float | None = Field(default=None, gt=0, lt=1e9)  # metres or seconds
        beat_year: int | None = None
        period: str = "year"  # or every "month" / "week": then no beat_year, and a mode
        mode: str = "fixed"  # weekly / monthly: "fixed" (target) or "auto" (increase, min_target, max_target)
        increase: float | None = Field(default=None, ge=0, le=100)  # % over the mean of the periods before
        min_target: float | None = Field(default=None, gt=0, lt=1e9)
        max_target: float | None = Field(default=None, gt=0, lt=1e9)

    def goal_rule(body: Any) -> dict[str, Any]:
        """The rule of a weekly or monthly goal, checked: a fixed target, or auto within limits."""
        if body.mode == "fixed":
            if body.target is None:
                raise HTTPException(422, {"code": "target"})
            return {"mode": "fixed", "target": body.target}
        if body.mode != "auto" or body.min_target is None:
            raise HTTPException(422, {"code": "auto"})
        if body.max_target is not None and body.max_target < body.min_target:
            raise HTTPException(422, {"code": "auto"})
        return {
            "mode": "auto",
            "increase": 10.0 if body.increase is None else body.increase,
            "min_target": body.min_target,
            "max_target": body.max_target,
        }

    @app.get("/api/goals")
    def get_goals() -> dict[str, Any]:
        """Goals with progress: yearly ones with plan for today and projection, weekly and monthly ones with
        the current period and the finished ones before it; yearly totals to pick a year to beat."""
        return stats.goals(db)

    @app.post("/api/goals")
    def add_goal(body: GoalIn) -> dict[str, Any]:
        """A yearly goal: a fixed target, or "beat year X" (the target is that year's total); or a target
        for every week (Monday–Sunday) or calendar month: fixed (it can be changed later, from a period
        on or for one period only), or auto: the mean of the 4 weeks / 3 months before plus ``increase``
        per cent, rounded, within ``min_target`` and ``max_target``."""
        if (
            body.sport_group not in sports.NAMES
            or body.metric not in stats.GOAL_METRICS
            or body.period not in stats.GOAL_PERIODS
        ):
            raise HTTPException(422, {"code": "invalid"})
        if body.period != "year":
            if body.beat_year is not None:
                raise HTTPException(422, {"code": "target"})
            rule = goal_rule(body)
            goal_id = db.add_goal(
                body.sport_group, date.today().year, body.metric, rule.get("target"), None, body.period, rule
            )
            return {"id": goal_id}
        if not 2000 <= body.year <= date.today().year + 1:
            raise HTTPException(422, {"code": "year"})
        if (body.target is None) == (body.beat_year is None):
            raise HTTPException(422, {"code": "target"})  # exactly one of them
        if body.beat_year is not None:
            years = stats.year_totals(db).get(body.sport_group, {})
            if body.beat_year == body.year or not years.get(body.beat_year, {}).get(body.metric):
                raise HTTPException(422, {"code": "beat_year"})
        goal_id = db.add_goal(body.sport_group, body.year, body.metric, body.target, body.beat_year)
        return {"id": goal_id}

    class GoalChangeIn(BaseModel):
        when: str = "now"  # "now": from this period on, "next": from the next one, "only": this one only
        mode: str = "fixed"
        target: float | None = Field(default=None, gt=0, lt=1e9)
        increase: float | None = Field(default=None, ge=0, le=100)
        min_target: float | None = Field(default=None, gt=0, lt=1e9)
        max_target: float | None = Field(default=None, gt=0, lt=1e9)

    def period_of(goal_id: int) -> str:
        goal = next((g for g in db.goals() if g["id"] == goal_id and g["period"] != "year"), None)
        if not goal:
            raise HTTPException(404, "no such weekly or monthly goal")
        return goal["period"]

    @app.post("/api/goals/{goal_id}/changes")
    def change_goal(goal_id: int, body: GoalChangeIn) -> dict[str, Any]:
        """Changes what a weekly or monthly goal asks for: from this period on (``when`` "now"), from the
        next one ("next") or for this period only ("only", a fixed target). Finished periods keep the
        target they had."""
        period = period_of(goal_id)
        if body.when not in ("now", "next", "only") or (body.when == "only" and body.mode != "fixed"):
            raise HTTPException(422, {"code": "when"})
        rule = goal_rule(body)
        start = stats.period_start(period, date.today())
        if body.when == "next":
            start = stats.period_after(period, start)
        change_id = db.change_goal(goal_id, start.isoformat(), body.when == "only", rule)
        return {"id": change_id}

    @app.delete("/api/goals/{goal_id}/changes/{change_id}")
    def undo_goal_change(goal_id: int, change_id: int) -> dict[str, bool]:
        """Takes back a change for this period or a later one; finished periods stay as they were."""
        period = period_of(goal_id)
        since = stats.period_start(period, date.today()).isoformat()
        if not db.undo_goal_change(goal_id, change_id, since):
            raise HTTPException(404, "no such change")
        return {"ok": True}

    class GoalPatch(BaseModel):
        dashboard: bool

    @app.patch("/api/goals/{goal_id}")
    def patch_goal(goal_id: int, body: GoalPatch) -> dict[str, bool]:
        """Shows or hides a goal on the dashboard."""
        if not db.show_goal_on_dashboard(goal_id, body.dashboard):
            raise HTTPException(404, "no such goal")
        return {"ok": True}

    @app.delete("/api/goals/{goal_id}")
    def delete_goal(goal_id: int) -> dict[str, bool]:
        """Deletes a goal."""
        db.delete_goal(goal_id)
        return {"ok": True}

    @app.get("/api/weight")
    def get_weight(days: int = Query(90, ge=0, le=36500)) -> dict[str, Any]:
        """Weigh-ins from Garmin Connect for the last ``days`` (0: all), one per day with a 7-day trend."""
        return stats.weight(db, days or None)

    class WeightGoalIn(BaseModel):
        target: float = Field(gt=20, lt=400)  # kg
        by: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")

    @app.put("/api/weight/goal")
    def put_weight_goal(body: WeightGoalIn) -> dict[str, Any]:
        """The weight to reach (kg), optionally by a day; progress counts from today's 7-day average."""
        today = date.today().isoformat()
        if body.by is not None and body.by <= today:
            raise HTTPException(422, {"code": "by"})
        db.set("weight_goal", {"target": round(body.target, 2), "by": body.by, "since": today})
        return stats.weight(db)["goal"]

    @app.delete("/api/weight/goal")
    def delete_weight_goal() -> dict[str, bool]:
        """Removes the weight goal."""
        db.delete("weight_goal")
        return {"ok": True}

    # --- training plan ------------------------------------------------------------------------

    class WorkoutIn(BaseModel):
        date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
        time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
        kind: str = "easy"
        title: str = Field(default="", max_length=120)
        distance: float | None = Field(default=None, gt=0, lt=1_000_000)  # metres
        duration: int | None = Field(default=None, gt=0, le=7 * 86400)  # seconds
        notes: str = Field(default="", max_length=2000)
        steps: list[Any] | None = Field(default=None, max_length=100)  # see trailbook/garmin_plan.py

    class PlanIn(BaseModel):
        workouts: list[WorkoutIn] = Field(max_length=1000)
        replace: bool = False  # first delete the plan between the first and the last new workout
        garmin: bool = False  # with replace: also take the deleted workouts off the Garmin calendar
        name: str | None = Field(default=None, max_length=80)  # a block of the plan over the days covered

    class BlockIn(BaseModel):
        name: str = Field(max_length=80)
        start: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
        end: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")

    class BlockPatch(BaseModel):
        name: str | None = Field(default=None, max_length=80)
        start: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
        end: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")

    def block_values(name: str, start: str, end: str) -> tuple[str, str, str]:
        """A block's name and days, checked: a name, real days, the first not after the last."""
        try:
            first, last = date.fromisoformat(start), date.fromisoformat(end)
        except ValueError as exc:
            raise HTTPException(422, {"code": "date"}) from exc
        if last < first:
            raise HTTPException(422, {"code": "range"})
        if not name.strip():
            raise HTTPException(422, {"code": "name"})
        return name.strip(), start, end

    class WorkoutStatus(BaseModel):
        status: str | None  # done, skipped, or None to go by the activities again

    class GarminSend(BaseModel):
        ids: list[int] | None = Field(default=None, max_length=1000)  # these workouts, or the days below
        start: str | None = None  # first day, by default today
        end: str | None = None  # last day, by default the end of the plan
        again: bool = False  # also send workouts already in the calendar (a fresh entry)

    def workout_row(w: WorkoutIn) -> dict[str, Any]:
        if w.kind not in stats.PLAN_KINDS:
            raise HTTPException(422, {"code": "kind"})
        try:
            date.fromisoformat(w.date)
        except ValueError as exc:
            raise HTTPException(422, {"code": "date"}) from exc
        try:
            steps = garmin_plan.check_steps(w.steps, w.kind)
        except garmin_plan.StepsError as exc:
            raise HTTPException(422, {"code": "steps", "step": exc.path, "error": exc.code}) from exc
        return w.model_dump() | {"title": w.title.strip(), "notes": w.notes.strip(), "steps": steps}

    def day_param(value: str | None) -> date | None:
        try:
            return date.fromisoformat(value) if value else None
        except ValueError as exc:
            raise HTTPException(400, "dates must be YYYY-MM-DD") from exc

    def with_garmin(w: dict[str, Any]) -> dict[str, Any]:
        """A workout for the client: where it stands in the Garmin calendar instead of the ids behind it."""
        w["garmin"] = plan_sender.garmin_state(w)
        del w["garmin_schedule"], w["garmin_sent"]
        return w

    @app.get("/api/plan")
    def get_plan(
        start: str | None = None, end: str | None = None, block: str | None = None
    ) -> dict[str, Any]:
        """The training plan week by week, with what was done, and its blocks (``blocks``, each with its
        totals). Without a range it shows one block (``block``: an id, or ``all`` for the whole plan): by
        default the current one, else the next, else the last; with no blocks, last week, four weeks ahead
        and the whole plan around them. ``garmin`` of a workout: sent, changed (edited after sending),
        error or null (not sent)."""
        first, last = day_param(start), day_param(end)
        if first and last and (last < first or (last - first).days > 800):
            raise HTTPException(400, "invalid range")
        blocks = stats.plan_blocks(db)
        chosen = None
        if not (first or last) and block != "all":
            if block is None:
                chosen = stats.default_block(blocks)
            else:
                chosen = next((b for b in blocks if str(b["id"]) == block), None)
                if not chosen:
                    raise HTTPException(404, "no such block")
        if chosen:
            span = (chosen["start"], chosen["end"])
            result = stats.plan(db, date.fromisoformat(span[0]), date.fromisoformat(span[1]), clip=span)
        else:
            result = stats.plan(db, first, last)
        for wk in result["weeks"]:
            wk["workouts"] = [with_garmin(w) for w in wk["workouts"]]
        return result | {"blocks": blocks, "block": chosen["id"] if chosen else None}

    @app.get("/api/plan/blocks")
    def get_plan_blocks() -> list[dict[str, Any]]:
        """The blocks of the plan ("Q4", "January"…) in day order, each with its totals and ``when``:
        past, current or next."""
        return stats.plan_blocks(db)

    @app.post("/api/plan/blocks")
    def add_plan_block(body: BlockIn) -> dict[str, int]:
        """A named block over its days; blocks never overlap, so the ones it covers give way (shortened,
        split or deleted). Its workouts are the ones on its days, however they were added."""
        return {"id": db.add_plan_block(*block_values(body.name, body.start, body.end))}

    @app.patch("/api/plan/blocks/{block_id}")
    def edit_plan_block(block_id: int, body: BlockPatch) -> dict[str, bool]:
        """Renames a block or moves its days (the blocks it then overlaps give way)."""
        old = db.plan_block(block_id)
        if not old:
            raise HTTPException(404, "no such block")
        values = block_values(body.name or old["name"], body.start or old["start"], body.end or old["end"])
        db.update_plan_block(block_id, *values)
        return {"ok": True}

    @app.delete("/api/plan/blocks/{block_id}")
    def delete_plan_block(block_id: int) -> dict[str, bool]:
        """Deletes a block; its workouts stay in the plan."""
        if not db.delete_plan_block(block_id):
            raise HTTPException(404, "no such block")
        return {"ok": True}

    @app.post("/api/plan")
    def add_plan(body: PlanIn) -> dict[str, Any]:
        """Adds workouts, one or a whole plan; with ``replace`` the days they cover are planned anew (and with
        ``garmin`` the replaced workouts are also taken off the Garmin calendar)."""
        rows = [workout_row(w) for w in body.workouts]
        name = (body.name or "").strip()
        days = sorted(r["date"] for r in rows)
        gone = db.replaced_workouts(rows) if body.replace else []
        ids = db.add_workouts(rows, body.replace)
        plan_sender.forget(gone, body.garmin)
        block = db.add_plan_block(name, days[0], days[-1]) if name and days else None
        return {"ids": ids, "block": block}

    @app.delete("/api/plan")
    def delete_plan(
        start: str | None = None, end: str | None = None, from_garmin: bool = Query(False, alias="garmin")
    ) -> dict[str, int]:
        """Deletes the plan between two days, by default all of it (its blocks too); with ``garmin`` also
        from the Garmin calendar (otherwise the entries sent there stay)."""
        first, last = day_param(start), day_param(end)
        span = (first and first.isoformat(), last and last.isoformat())
        gone = db.workouts(*span)
        deleted = db.delete_workouts(*span)
        if not (first or last):
            db.delete_plan_blocks()
        plan_sender.forget(gone, from_garmin)
        return {"deleted": deleted}

    @app.put("/api/plan/{workout_id}")
    def edit_workout(workout_id: int, body: WorkoutIn) -> dict[str, bool]:
        """Changes a planned workout (one already sent to Garmin becomes "changed" until sent again)."""
        if not db.update_workout(workout_id, workout_row(body)):
            raise HTTPException(404, "no such workout")
        return {"ok": True}

    @app.patch("/api/plan/{workout_id}")
    def set_workout_status(workout_id: int, body: WorkoutStatus) -> dict[str, bool]:
        """Marks a workout done or skipped by hand; ``null`` goes by the activities again."""
        if body.status not in (None, "done", "skipped"):
            raise HTTPException(422, {"code": "status"})
        if not db.set_workout_status(workout_id, body.status):
            raise HTTPException(404, "no such workout")
        return {"ok": True}

    @app.delete("/api/plan/{workout_id}")
    def delete_workout(workout_id: int, from_garmin: bool = Query(False, alias="garmin")) -> dict[str, bool]:
        """Deletes one planned workout; with ``garmin`` also from the Garmin calendar."""
        w = db.workout(workout_id)
        db.delete_workout(workout_id)
        plan_sender.forget([w] if w else [], from_garmin)
        return {"ok": True}

    @app.post("/api/plan/garmin", status_code=202)
    def send_to_garmin(body: GarminSend) -> dict[str, int]:
        """Sends workouts to the Garmin calendar in the background (progress in ``/api/status``,
        ``garmin.plan``): the listed ones, or those from ``start`` (today) to ``end``; past days and rest
        days are left out of a range, and workouts already sent unchanged unless ``again``."""
        if body.ids is not None:
            ids = body.ids
        else:
            today = plan_sender.today()
            first, last = day_param(body.start), day_param(body.end)
            first_day = max(first.isoformat(), today) if first else today
            ids = [w["id"] for w in db.workouts(first_day, last and last.isoformat())]
        try:
            return {"queued": plan_sender.send(ids, body.again)}
        except garmin.GarminError as exc:
            raise garmin_error(exc) from exc

    @app.delete("/api/plan/{workout_id}/garmin", status_code=202)
    def remove_from_garmin(workout_id: int) -> dict[str, bool]:
        """Takes a workout off the Garmin calendar; it stays in the plan."""
        if not db.workout(workout_id):
            raise HTTPException(404, "no such workout")
        try:
            plan_sender.remove(workout_id)
        except garmin.GarminError as exc:
            raise garmin_error(exc) from exc
        return {"ok": True}

    @app.get("/api/form")
    def get_form() -> dict[str, Any]:
        """Running fitness: pace at 150 bpm per month, now, three months and a year ago."""
        return stats.form(db)

    @app.get("/api/heatmap")
    def get_heatmap(group: str = sports.ALL, year: int | None = None) -> dict[str, Any]:
        """Encoded routes of all activities with a route, for one sport group and optionally one year."""
        return stats.heatmap(db, group, year)

    @app.get("/api/courses")
    def get_courses(group: str = sports.ALL, year: int | None = None) -> dict[str, Any]:
        """Repeated routes: activities grouped by start, finish, length and way, with the completion index."""
        return courses.courses(db, group, year)

    @app.get("/api/activity/{activity_id}")
    def get_activity(activity_id: int) -> dict[str, Any]:
        """One activity with its route."""
        found = stats.activity(db, activity_id)
        if not found:
            raise HTTPException(404, "no such activity")
        return found

    @app.get("/api/records")
    def get_records() -> dict[str, Any]:
        """Running records per distance: best, best of the last 12 months, best per year, top five."""
        return {"distances": stats.records(db)}

    @app.get("/api/activities")
    def get_activities(
        offset: int = 0,
        limit: int = 50,
        sort: str = "date",
        order: str = "desc",
        group: str = sports.ALL,
        source: str | None = None,
        min_distance: float | None = None,
        max_distance: float | None = None,
        near: str | None = Query(default=None, pattern=r"^-?\d+(\.\d+)?,-?\d+(\.\d+)?$"),
        radius: float = Query(default=300, gt=0, le=50_000),
        until: date | None = None,
    ) -> dict[str, Any]:
        """Activities page by page, sorted by date, distance, time, pace or elevation, for a sport group
        or source. Distances in metres; ``near=lat,lon`` keeps the routes that start within ``radius``
        metres of that point; ``until`` (YYYY-MM-DD) leaves out the newer ones."""
        point = None
        if near:
            lat, lon = map(float, near.split(","))
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise HTTPException(400, "near out of range")
            point = (lat, lon)
        return stats.activities(
            db, offset, limit, sort, order, group, source, min_distance, max_distance, point, radius, until
        )

    # --- activities added by hand, between two archive imports ---------------------------------

    class ManualIn(BaseModel):
        sport_type: str
        start: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")  # local time, YYYY-MM-DDTHH:MM
        tz: str = "UTC"
        distance: float = Field(ge=0, lt=1_000_000)  # metres
        moving_time: int = Field(gt=0, le=7 * 86400)  # seconds
        name: str = Field(default="", max_length=120)
        elevation_gain: float | None = Field(default=None, ge=0, lt=20_000)
        average_heartrate: float | None = Field(default=None, ge=30, le=250)
        max_heartrate: float | None = Field(default=None, ge=30, le=250)

    def manual_row(body: ManualIn, activity_id: int) -> dict[str, Any]:
        if body.sport_type not in sports.MANUAL_TYPES:
            raise HTTPException(422, {"code": "sport"})
        try:
            zone = ZoneInfo(body.tz)
            local = datetime.fromisoformat(body.start)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise HTTPException(422, {"code": "date"}) from exc
        started = local.replace(tzinfo=zone).astimezone(UTC)
        if started > datetime.now(UTC) + timedelta(minutes=5):
            raise HTTPException(422, {"code": "future"})
        return {
            "id": activity_id,
            "name": body.name.strip() or body.sport_type,
            "sport_type": body.sport_type,
            "start_date": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "start_date_local": local.isoformat(),
            "distance": round(body.distance, 1),
            "moving_time": body.moving_time,
            "elapsed_time": body.moving_time,
            "elevation_gain": round(body.elevation_gain or 0, 1),
            "average_speed": body.distance / body.moving_time if body.distance else None,
            "average_heartrate": body.average_heartrate,
            "max_heartrate": body.max_heartrate,
            "summary_polyline": None,
            "gear_id": None,
            "source": "manual",
            "raw": None,
        }

    def require_archive() -> None:
        # with the Strava API connected new activities arrive by themselves; demo has made-up data
        if db.get("mode") not in ("archive", "garmin"):
            raise HTTPException(409, "activities can be added by hand only with an imported archive")

    @app.post("/api/activities/manual")
    def add_manual(body: ManualIn) -> dict[str, Any]:
        """Adds an activity by hand (archive mode only), until the next archive import replaces it."""
        require_archive()
        activity_id = db.next_manual_id()
        db.upsert_activities([manual_row(body, activity_id)])
        return {"id": activity_id}

    @app.put("/api/activities/manual/{activity_id}")
    def edit_manual(activity_id: int, body: ManualIn) -> dict[str, Any]:
        """Changes an activity added by hand."""
        require_archive()
        found = stats.activity(db, activity_id)
        if not found or found["source"] != "manual":
            raise HTTPException(404, "no such activity added by hand")
        db.upsert_activities([manual_row(body, activity_id)])
        return {"id": activity_id}

    @app.delete("/api/activities/manual/{activity_id}")
    def delete_manual(activity_id: int) -> dict[str, bool]:
        """Deletes an activity added by hand."""
        if not db.delete_manual(activity_id):
            raise HTTPException(404, "no such activity added by hand")
        return {"ok": True}

    # --- Garmin Connect (experimental, unofficial API) -----------------------------------------

    class GarminLogin(BaseModel):
        email: str = Field(min_length=3, max_length=200)
        password: str = Field(min_length=1, max_length=200)
        tz: str = "UTC"

    class GarminCode(BaseModel):
        code: str = Field(pattern=r"^\d{4,8}$")

    class GarminSettings(BaseModel):
        hour: int | None = Field(ge=0, le=23)  # None: no daily fetch, only the button

    def garmin_error(exc: garmin.GarminError) -> HTTPException:
        status_code = {"rate_limited": 429, "login": 401, "unavailable": 503, "expired": 410}.get(
            exc.code, 502
        )
        return HTTPException(status_code, {"code": exc.code or "error", "detail": str(exc)[:300]})

    @app.post("/api/garmin/connect")
    def garmin_connect(body: GarminLogin) -> dict[str, bool]:
        """Signs in to Garmin Connect; the password is not stored, only the session tokens. When Garmin asks
        for a two-factor code, the answer says so and ``POST /api/garmin/code`` finishes the login."""
        if db.get("mode") in ("demo", "strava"):
            raise HTTPException(409, {"code": "mode"})
        try:
            ZoneInfo(body.tz)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise HTTPException(422, {"code": "timezone"}) from exc
        try:
            needs_code = garmin_sync.connect(body.email.strip(), body.password, body.tz)
        except garmin.GarminError as exc:
            raise garmin_error(exc) from exc
        if not needs_code and db.get("mode", "setup") == "setup":
            db.set("mode", "garmin")
        return {"code_needed": needs_code}

    @app.post("/api/garmin/code")
    def garmin_code(body: GarminCode) -> dict[str, bool]:
        """The two-factor code of a login started with ``POST /api/garmin/connect``."""
        try:
            garmin_sync.submit_code(body.code)
        except garmin.GarminError as exc:
            raise garmin_error(exc) from exc
        if db.get("mode", "setup") == "setup":
            db.set("mode", "garmin")
        return {"ok": True}

    @app.post("/api/garmin/sync")
    def garmin_fetch() -> dict[str, bool]:
        """Fetches new activities now (at most every 5 minutes; otherwise 429 with ``retry_after``)."""
        try:
            garmin_sync.trigger()
        except garmin.Cooldown as exc:
            raise HTTPException(429, {"code": "cooldown", "retry_after": exc.retry_after}) from exc
        except garmin.GarminError as exc:
            raise garmin_error(exc) from exc
        return {"ok": True}

    @app.put("/api/garmin")
    def garmin_settings(body: GarminSettings) -> dict[str, bool]:
        """The hour of the daily fetch (athlete's time zone), or ``null`` for the button only."""
        try:
            garmin_sync.set_hour(body.hour)
        except garmin.GarminError as exc:
            raise garmin_error(exc) from exc
        return {"ok": True}

    @app.delete("/api/garmin")
    def garmin_disconnect() -> dict[str, bool]:
        """Forgets the Garmin session tokens; activities already fetched stay."""
        garmin_sync.disconnect()
        return {"ok": True}

    # --- API documentation (Swagger UI from vendor/, no CDN) -----------------------------------

    @app.get("/api/docs", include_in_schema=False)
    def api_docs() -> HTMLResponse:
        vendor = "/static/vendor/swagger-ui"
        return get_swagger_ui_html(
            openapi_url="/openapi.json",
            title="Trailbook API",
            swagger_js_url=f"{vendor}/swagger-ui-bundle.js?v={__version__}",
            swagger_css_url=f"{vendor}/swagger-ui.css?v={__version__}",
            swagger_favicon_url="/static/icon.svg",
            swagger_ui_parameters={"validatorUrl": None},  # no calls to validator.swagger.io
        )

    @app.get("/api", include_in_schema=False)
    def api_root() -> RedirectResponse:
        return RedirectResponse("/api/docs")

    # sections of /api/docs, by the first part of the path
    for route in app.routes:
        if isinstance(route, APIRoute) and not route.tags:
            part = route.path.split("/")[2 if route.path.startswith("/api/") else 1]
            route.tags = [API_TAGS.get(part, "status")]

    # --- frontend -----------------------------------------------------------------------------

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.middleware("http")
    async def revalidate_static(request: Request, call_next):
        # Browsers must check static files on every load (a cheap 304 when unchanged); otherwise a phone
        # keeps an old app.js or style.css after an update.
        response = await call_next(request)
        if request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        return response

    # the version in asset URLs makes every release a new address, so nothing stale is reused
    # and the instance's own name (TRAILBOOK_NAME) where the page names itself
    page = (
        (STATIC / "index.html")
        .read_text(encoding="utf-8")
        .replace("{{version}}", __version__)
        .replace("{{name}}", html.escape(config.name))
    )

    @app.get("/", include_in_schema=False)
    def index() -> HTMLResponse:
        # the theme is in the page itself, so it does not flash the default colours while loading
        theme = db.get("theme", THEMES[0])
        return HTMLResponse(
            page.replace("{{theme}}", theme),
            headers={"Cache-Control": "no-cache", "Content-Security-Policy": CSP},
        )

    return app


def _cross_site(request: Request, public_url: str | None) -> bool:
    """Whether a browser sent this request from a page of another site (or another subdomain)."""
    fetch_site = request.headers.get("sec-fetch-site")
    if fetch_site:  # set by every current browser and impossible for a page to forge
        return fetch_site not in ("same-origin", "none")
    origin = request.headers.get("origin")
    if not origin:
        return False
    netloc = urlparse(origin).netloc.lower()
    own = {request.headers.get("host", "").lower()}
    if public_url:
        own.add(urlparse(public_url).netloc.lower())
    return not netloc or netloc not in own


def _enter_demo(db: Database) -> None:
    db.clear_activities()
    db.upsert_activities(demo.generate())
    db.add_workouts(demo.plan())
    db.replace_weights("0000-00-00", demo.weights())
    db.set("mode", "demo")
