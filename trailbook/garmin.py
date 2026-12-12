"""Activities from Garmin Connect (experimental).

Garmin offers no API to individuals, so this goes through the unofficial ``python-garminconnect`` library, the
same way the Garmin Connect app signs in. It can stop working whenever Garmin changes something; the data
already fetched stays. The password is never stored: only the session tokens, in ``<data>/garmin``.

Fetching is deliberately rare: once a day at a chosen hour, plus a button (at most every few minutes). A
normal day costs a handful of requests: one page of the activity list and the original file of each new
activity for its route.
"""

import io
import json
import logging
import shutil
import threading
import time
import zipfile
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import sports, tracks
from .db import Database

log = logging.getLogger("trailbook.garmin")

ID_BASE = 10**15  # Garmin activity ids live in the same range as Strava's; this keeps them apart
PAGE = 100  # activities per list request
RAW_PAGES = 20  # list pages read at most to fill in summaries of activities fetched before 0.18
ROUTES_PER_RUN = 100  # route files downloaded per run; the rest come with the next runs
MANUAL_COOLDOWN = 300  # seconds between two runs started with the button
LOGIN_TTL = 600  # seconds a login waits for its two-factor code
CATCH_UP = 24 * 3600  # a run is due at start-up when the last good one is older than this
DEFAULT_HOUR = 5
# activities of the last days are read again: a distance fixed in Garmin Connect comes through
REFRESH_DAYS = 7
# weigh-ins of the last days are read again: deleted or changed in Garmin Connect
WEIGHT_REFRESH_DAYS = 30

# Garmin activity type keys → Strava sport types (which the rest of Trailbook groups)
TYPES = {
    "running": "Run",
    "street_running": "Run",
    "track_running": "Run",
    "treadmill_running": "Run",
    "indoor_running": "Run",
    "trail_running": "TrailRun",
    "ultra_run": "TrailRun",
    "virtual_run": "VirtualRun",
    "walking": "Walk",
    "casual_walking": "Walk",
    "speed_walking": "Walk",
    "indoor_walking": "Walk",
    "treadmill_walking": "Walk",
    "hiking": "Hike",
    "cycling": "Ride",
    "road_biking": "Ride",
    "mountain_biking": "MountainBikeRide",
    "gravel_cycling": "GravelRide",
    "indoor_cycling": "VirtualRide",
    "virtual_ride": "VirtualRide",
    "e_bike_fitness": "EBikeRide",
    "e_bike_mountain": "EMountainBikeRide",
    "lap_swimming": "Swim",
    "open_water_swimming": "Swim",
    "swimming": "Swim",
    "strength_training": "WeightTraining",
    "yoga": "Yoga",
    "pilates": "Pilates",
    "hiit": "HighIntensityIntervalTraining",
    "cardio": "Workout",
    "indoor_cardio": "Workout",
    "fitness_equipment": "Workout",
    "rowing": "Rowing",
    "indoor_rowing": "Rowing",
    "elliptical": "Elliptical",
    "stair_climbing": "StairStepper",
    "resort_skiing_snowboarding_ws": "AlpineSki",
    "resort_skiing": "AlpineSki",
    "backcountry_skiing": "BackcountrySki",
    "cross_country_skiing_ws": "NordicSki",
    "cross_country_skiing": "NordicSki",
    "kayaking_v2": "Kayaking",
    "kayaking": "Kayaking",
    "stand_up_paddleboarding_v2": "StandUpPaddling",
    "stand_up_paddleboarding": "StandUpPaddling",
}


class GarminError(Exception):
    """``code`` is what the UI translates: login, rate_limited, unavailable, code or None (generic)."""

    def __init__(self, message: str, code: str | None = None):
        super().__init__(message)
        self.code = code


class Cooldown(Exception):
    def __init__(self, retry_after: int):
        super().__init__(f"try again in {retry_after} s")
        self.retry_after = retry_after


def available() -> bool:
    try:
        import garminconnect  # noqa: F401
    except ImportError:
        return False
    return True


class GarminClient:
    """Thin layer over ``garminconnect``; tests replace it with a fake."""

    def __init__(self, token_dir: Path):
        self.token_dir = token_dir
        self._api: Any = None

    def _call(self, fn: Callable[[], Any]) -> Any:
        try:
            import garminconnect as gc
        except ImportError as exc:
            raise GarminError("python-garminconnect is not installed", "unavailable") from exc
        try:
            return fn()
        except gc.GarminConnectTooManyRequestsError as exc:
            raise GarminError(str(exc), "rate_limited") from exc
        except gc.GarminConnectAuthenticationError as exc:
            raise GarminError(str(exc), "login") from exc
        except GarminError:
            raise
        except Exception as exc:  # network and the library's own errors
            raise GarminError(f"{type(exc).__name__}: {exc}") from exc

    def start_login(self, email: str, password: str) -> bool:
        """Signs in; True when Garmin wants a two-factor code (then call :meth:`finish_login`)."""

        def go() -> bool:
            import garminconnect as gc

            self._api = gc.Garmin(email, password, return_on_mfa=True)
            status, state = self._api.login()
            if status == "needs_mfa":
                self._mfa_state = state
                return True
            self._save()
            return False

        return self._call(go)

    def finish_login(self, code: str) -> None:
        def go() -> None:
            self._api.resume_login(self._mfa_state, code)
            self._save()

        self._call(go)

    def _save(self) -> None:
        self.token_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._api.client.dump(str(self.token_dir))

    def resume(self) -> None:
        """Signs in with the saved tokens (refreshed and saved again by the library when needed)."""

        def go() -> None:
            import garminconnect as gc

            if not self.token_dir.exists():
                raise GarminError("not connected", "login")
            self._api = gc.Garmin()
            self._api.login(str(self.token_dir))

        self._call(go)

    def activities(self, start: int, limit: int) -> list[dict[str, Any]]:
        """A page of activity summaries, newest first."""
        return self._call(lambda: self._api.get_activities(start, limit)) or []

    def body_composition(self, start: str, end: str) -> list[dict[str, Any]]:
        """Weigh-ins between two days (inclusive), from a Garmin scale or entered in the app."""
        data = self._call(lambda: self._api.get_body_composition(start, end)) or {}
        return data.get("dateWeightList") or []

    def original_file(self, activity_id: int) -> bytes:
        def go() -> bytes:
            fmt = self._api.ActivityDownloadFormat.ORIGINAL
            return self._api.download_activity(str(activity_id), dl_fmt=fmt)

        return self._call(go)

    # workouts in the Garmin calendar (garmin_plan)

    def upload_workout(self, workout: dict[str, Any]) -> int:
        """Adds a workout to the library; returns its id."""
        return int(self._call(lambda: self._api.upload_workout(workout))["workoutId"])

    def schedule_workout(self, workout_id: int, day: str) -> int:
        """Puts a library workout on a calendar day; returns the id of that entry."""
        return int(self._call(lambda: self._api.schedule_workout(workout_id, day))["workoutScheduleId"])

    def unschedule_workout(self, schedule_id: int) -> None:
        self._call(lambda: self._api.unschedule_workout(schedule_id))

    def delete_workout(self, workout_id: int) -> None:
        self._call(lambda: self._api.delete_workout(workout_id))

    def forget(self) -> None:
        shutil.rmtree(self.token_dir, ignore_errors=True)


# --- mapping ----------------------------------------------------------------------------------


def _iso(text: str) -> str:
    return text.strip().replace(" ", "T")[:19]


def sport_type_of(type_key: str) -> str:
    """Strava sport type of a Garmin type key; walks Garmin adds later still count as walks."""
    if type_key in TYPES:
        return TYPES[type_key]
    return "Walk" if "walk" in type_key else "Workout"


def to_activity(a: dict[str, Any]) -> dict[str, Any]:
    """A Garmin activity summary as a Trailbook activity row."""
    type_key = (a.get("activityType") or {}).get("typeKey", "")
    distance = float(a.get("distance") or 0)
    duration = float(a.get("duration") or 0)
    moving = int(a.get("movingDuration") or duration)
    return {
        "id": ID_BASE + int(a["activityId"]),
        "name": a.get("activityName") or sport_type_of(type_key),
        "sport_type": sport_type_of(type_key),
        "start_date": _iso(a["startTimeGMT"]) + "Z",
        "start_date_local": _iso(a["startTimeLocal"]),
        "distance": round(distance, 1),
        "moving_time": moving,
        "elapsed_time": int(a.get("elapsedDuration") or duration or moving),
        "elevation_gain": round(float(a.get("elevationGain") or 0), 1),
        "average_speed": a.get("averageSpeed") or (distance / moving if distance and moving else None),
        "average_heartrate": a.get("averageHR"),
        "max_heartrate": a.get("maxHR"),
        "summary_polyline": None,
        "gear_id": None,
        "source": "garmin",
        "raw": json.dumps(a, separators=(",", ":")),
    }


def _kg(grams: float | None) -> float | None:
    return round(grams / 1000, 2) if grams else None


def to_weight(w: dict[str, Any]) -> dict[str, Any] | None:
    """A Garmin weigh-in as a row: masses from grams to kg; None without a weight."""
    if not w.get("weight") or not w.get("calendarDate"):
        return None
    return {
        "id": int(w["samplePk"]),
        "date": w["calendarDate"],
        "time": int(w.get("timestampGMT") or w.get("date") or 0),
        "weight": _kg(w["weight"]),
        "bmi": w.get("bmi"),
        "body_fat": w.get("bodyFat"),
        "body_water": w.get("bodyWater"),
        "muscle_mass": _kg(w.get("muscleMass")),
        "bone_mass": _kg(w.get("boneMass")),
        "source": w.get("sourceType"),
    }


def route_from_original(data: bytes) -> str | None:
    """Encoded route from Garmin's "original" download: a ZIP with the FIT file (or the FIT file itself)."""
    if data[:2] != b"PK":
        return tracks.polyline_from_file("activity.fit", data)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for name in archive.namelist():
            if name.lower().endswith((".fit", ".gpx", ".tcx")):
                return tracks.polyline_from_file(name, tracks.read_member(archive, name))
    return None


def _epoch(utc: str) -> float:
    return datetime.fromisoformat(utc.replace("Z", "+00:00")).timestamp()


# --- syncing ----------------------------------------------------------------------------------


@dataclass
class GarminState:
    running: bool = False
    added: int = 0  # activities saved by the current/last run
    replaced: int = 0  # activities added by hand that the last run replaced
    weights: int = 0  # new weigh-ins from the last run
    routes_left: int = 0  # routes still to download (next runs)
    error: str | None = None
    error_code: str | None = None
    last_run: float = 0
    last_success: float = 0
    last_manual: float = 0


class GarminSync:
    def __init__(self, db: Database, data_dir: Path, client_factory=GarminClient, clock=time.time):
        self.db = db
        self.token_dir = data_dir / "garmin"
        self.client_factory = client_factory
        self.clock = clock
        last = db.get("garmin_last") or {}
        self.state = GarminState(**{k: v for k, v in last.items() if k in GarminState.__dataclass_fields__})
        self.state.running = False
        self._pending: tuple[Any, float, str] | None = None  # client waiting for a code, until, time zone
        self._lock = threading.Lock()
        self._requested = False  # a run asked for by the button or a new connection
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # --- settings and status ------------------------------------------------------------------

    def settings(self) -> dict[str, Any] | None:
        return self.db.get("garmin")  # {"tz": ..., "hour": 5 or None} while connected

    def status(self) -> dict[str, Any]:
        cfg = self.settings()
        next_run = self.next_run()
        return {
            "available": available() or self.client_factory is not GarminClient,
            "connected": cfg is not None,
            "hour": cfg.get("hour") if cfg else DEFAULT_HOUR,
            "next_run": next_run,
            "waiting_for_code": self._pending is not None and self._pending[1] > self.clock(),
            "cooldown_until": self.state.last_manual + MANUAL_COOLDOWN if self.state.last_manual else 0,
            "since": self.history_end(),
            **asdict(self.state),
        }

    def set_hour(self, hour: int | None) -> None:
        cfg = self.settings()
        if cfg is None:
            raise GarminError("not connected", "login")
        self.db.set("garmin", cfg | {"hour": hour})
        self._wake.set()  # the loop picks the new time

    def next_run(self, now: float | None = None) -> float | None:
        """UNIX time of the next daily run, at ``hour`` o'clock in the athlete's time zone."""
        cfg = self.settings()
        if not cfg or cfg.get("hour") is None:
            return None
        try:
            zone = ZoneInfo(cfg.get("tz") or "UTC")
        except ZoneInfoNotFoundError:
            zone = ZoneInfo("UTC")
        local = datetime.fromtimestamp(now if now is not None else self.clock(), zone)
        due = local.replace(hour=cfg["hour"], minute=0, second=0, microsecond=0)
        if due <= local:
            due = (due + timedelta(days=1)).replace(hour=cfg["hour"])  # wall clock, also across DST changes
        return due.timestamp()

    # --- connecting ---------------------------------------------------------------------------

    def connect(self, email: str, password: str, tz: str) -> bool:
        """Signs in; True when a two-factor code is needed (then :meth:`submit_code`)."""
        client = self.client_factory(self.token_dir)
        if client.start_login(email, password):
            self._pending = (client, self.clock() + LOGIN_TTL, tz)
            return True
        self._connected(tz)
        return False

    def submit_code(self, code: str) -> None:
        if not self._pending or self._pending[1] < self.clock():
            self._pending = None
            raise GarminError("the login expired, sign in again", "expired")
        client, _, tz = self._pending
        client.finish_login(code)  # a wrong code raises and keeps the login waiting for another try
        self._pending = None
        self._connected(tz)

    def _connected(self, tz: str) -> None:
        old = self.settings() or {}
        self.db.set("garmin", {"tz": tz, "hour": old.get("hour", DEFAULT_HOUR)})
        self.state.error = self.state.error_code = None
        self._request()  # the first fetch starts right away

    def disconnect(self) -> None:
        self.client_factory(self.token_dir).forget()
        self.db.delete("garmin", "garmin_last", "garmin_no_route")
        self._pending = None
        self.state = GarminState()

    # --- fetching -----------------------------------------------------------------------------

    def history_end(self) -> str | None:
        """Start (UTC) of the newest activity from the Strava archive or API: Garmin brings what is newer."""
        with self.db.connect() as conn:
            return conn.execute(
                "SELECT MAX(start_date) FROM activities WHERE source IN ('archive', 'strava')"
            ).fetchone()[0]

    def boundary(self) -> str | None:
        """Garmin fills in after this (UTC): the newest activity from Garmin, else the newest from another
        source (the Strava archive or API) – earlier history stays as it came from there."""
        with self.db.connect() as conn:
            newest = conn.execute(
                "SELECT MAX(start_date) FROM activities WHERE source = 'garmin'"
            ).fetchone()[0]
        return newest or self.history_end()

    def first_activity(self) -> str | None:
        """Start (UTC) of the oldest activity from Garmin; an archive import adds only what is older."""
        with self.db.connect() as conn:
            return conn.execute("SELECT MIN(start_date) FROM activities WHERE source = 'garmin'").fetchone()[
                0
            ]

    def trigger(self) -> None:
        """The button: a run now, at most every MANUAL_COOLDOWN seconds."""
        if self.settings() is None:
            raise GarminError("not connected", "login")
        wait = self.state.last_manual + MANUAL_COOLDOWN - self.clock()
        if wait > 0 and self.state.last_manual:
            raise Cooldown(int(wait) + 1)
        self.state.last_manual = self.clock()
        self._save_state()
        self._request()

    def run_once(self) -> None:
        if self.settings() is None or not self._lock.acquire(blocking=False):
            return
        try:
            self.state.running, self.state.added, self.state.replaced, self.state.weights = True, 0, 0, 0
            self.state.error = self.state.error_code = None
            self.state.last_run = self.clock()
            client = self.client_factory(self.token_dir)
            client.resume()
            new = self._fetch_new(client)
            rows = self._without_duplicates([to_activity(a) for a in new])
            with self.db.connect() as conn:
                known = {r[0] for r in conn.execute("SELECT id FROM activities WHERE source = 'garmin'")}
            self.db.upsert_activities(rows)  # the refreshed ones get Garmin's current values
            self.state.added = sum(r["id"] not in known for r in rows)
            if rows:
                last_day = max(r["start_date_local"] for r in rows)[:10]
                added = [r["id"] for r in rows if r["id"] not in known]
                self.state.replaced = self.db.replace_manual(last_day, sports.group_of, added)["removed"]
            self._fetch_weights(client)
            self._fill_raw(client)
            self._fetch_routes(client)
            self.state.last_success = self.clock()
        except GarminError as error:
            log.warning("Garmin fetch failed: %s", error)
            self.state.error, self.state.error_code = str(error), error.code
        except Exception as error:  # report it; the next run tries again
            log.exception("Garmin fetch failed")
            self.state.error = f"{type(error).__name__}: {error}"
        finally:
            self.state.running = False
            self._save_state()
            self._lock.release()

    def _fetch_new(self, client: Any) -> list[dict[str, Any]]:
        """Activities that started after the boundary, oldest first, and again those of the REFRESH_DAYS
        before it (never earlier than the Strava history), so later fixes in Garmin Connect come through."""
        since = self.boundary()
        if since:
            since = (datetime.fromisoformat(since[:19]) - timedelta(days=REFRESH_DAYS)).isoformat() + "Z"
            history = self.history_end()
            if history and history > since:
                since = history
        found: list[dict[str, Any]] = []
        start = 0
        while not self._stop.is_set():
            page = client.activities(start, PAGE)
            fresh = [a for a in page if not since or _iso(a["startTimeGMT"]) + "Z" > since]
            found.extend(fresh)
            if len(page) < PAGE or len(fresh) < len(page):
                break
            start += PAGE
        return found[::-1]

    def _without_duplicates(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Leaves out activities already there from another source: start within a minute, distance ±2 %."""
        if not rows:
            return rows
        with self.db.connect() as conn:
            others = conn.execute(
                "SELECT start_date, distance FROM activities WHERE source NOT IN ('garmin', 'manual') "
                "AND start_date >= ?",
                (min(r["start_date"] for r in rows)[:10],),
            ).fetchall()
        seen = [(_epoch(o["start_date"]), o["distance"]) for o in others]

        def same(row: dict[str, Any]) -> bool:
            t = _epoch(row["start_date"])
            return any(
                abs(t - s) <= 60 and abs(row["distance"] - d) <= max(0.02 * max(row["distance"], d), 50)
                for s, d in seen
            )

        return [r for r in rows if not same(r)]

    def _fetch_weights(self, client: Any) -> None:
        """Weigh-ins: the whole history the first time (one request), then the last WEIGHT_REFRESH_DAYS."""
        last = self.db.last_weight_day()
        today = datetime.now().date()
        since = (
            (datetime.fromisoformat(last).date() - timedelta(days=WEIGHT_REFRESH_DAYS)).isoformat()
            if last
            else "2000-01-01"
        )
        found = [
            to_weight(w) for w in client.body_composition(since, (today + timedelta(days=1)).isoformat())
        ]
        self.state.weights = self.db.replace_weights(since, [w for w in found if w])

    def _fill_raw(self, client: Any) -> None:
        """Activities fetched before Trailbook kept Garmin's summary get it from the list, once."""
        with self.db.connect() as conn:
            rows = conn.execute("SELECT id FROM activities WHERE source = 'garmin' AND raw IS NULL")
            missing = {r[0] for r in rows}
        start = 0
        while missing and start < RAW_PAGES * PAGE and not self._stop.is_set():
            page = client.activities(start, PAGE)
            found = [(json.dumps(a, separators=(",", ":")), ID_BASE + int(a["activityId"])) for a in page]
            found = [(raw, i) for raw, i in found if i in missing]
            if found:
                with self.db.connect() as conn:
                    conn.executemany("UPDATE activities SET raw = ? WHERE id = ?", found)
                missing -= {i for _, i in found}
            if len(page) < PAGE:
                break
            start += PAGE

    def _fetch_routes(self, client: Any) -> None:
        skip = set(self.db.get("garmin_no_route", []))
        with self.db.connect() as conn:
            todo = [
                r[0]
                for r in conn.execute(
                    "SELECT id FROM activities WHERE source = 'garmin' AND summary_polyline IS NULL "
                    "AND distance > 0 ORDER BY start_date DESC"
                )
                if r[0] not in skip
            ]
        for activity_id in todo[:ROUTES_PER_RUN]:
            if self._stop.is_set():
                break
            try:
                line = route_from_original(client.original_file(activity_id - ID_BASE))
            except GarminError as exc:
                if exc.code in ("rate_limited", "login", "expired", "unavailable"):
                    raise
                # one file Garmin does not give (or a network hiccup) must not stop the others;
                # it is tried again next time
                log.info("Route of %s not downloaded: %s", activity_id, exc)
                continue
            except (tracks.TrackError, zipfile.BadZipFile) as exc:
                log.info("No route for %s: %s", activity_id, exc)
                line = None
            except Exception:  # a file the readers choke on: skipped for good, the rest go on
                log.exception("Route of %s not readable", activity_id)
                line = None
            if line:
                self.db.set_polylines([(line, activity_id)])
            else:
                skip.add(activity_id)  # treadmill, strength, … – not asked for again
        self.db.set("garmin_no_route", sorted(skip))
        self.state.routes_left = max(0, len(todo) - ROUTES_PER_RUN)

    def _save_state(self) -> None:
        keep = (
            "added",
            "replaced",
            "weights",
            "routes_left",
            "error",
            "error_code",
            "last_run",
            "last_success",
            "last_manual",
        )
        if self.settings() is not None:
            self.db.set("garmin_last", {k: getattr(self.state, k) for k in keep})

    # --- background loop ----------------------------------------------------------------------

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="trailbook-garmin", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def due_at_start(self) -> bool:
        cfg = self.settings()
        return bool(cfg and cfg.get("hour") is not None and self.clock() - self.state.last_success > CATCH_UP)

    def _request(self) -> None:
        self._requested = True
        self._wake.set()

    def _loop(self) -> None:
        if self.due_at_start():  # e.g. the server was off at the usual hour
            self.run_once()
        while not self._stop.is_set():
            due = self.next_run()
            self._wake.wait(max(1.0, due - self.clock()) if due else None)
            self._wake.clear()
            if self._stop.is_set():
                break
            if self._requested or (due and self.clock() >= due):
                self._requested = False
                self.run_once()
