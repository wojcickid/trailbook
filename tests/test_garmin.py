import io
import zipfile
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.test_archive import CSV  # three runs in 2024, archive mode
from trailbook import garmin, tracks
from trailbook.app import create_app
from trailbook.config import Config
from trailbook.db import Database


def summary(i: int, start: str, km: float = 10, kind: str = "running", **extra) -> dict[str, Any]:
    """A Garmin activity summary; ``start`` is local time, two hours ahead of UTC."""
    local = datetime.fromisoformat(start)
    gmt = local.replace(hour=local.hour - 2)
    return {
        "activityId": 9000 + i,
        "activityName": f"Bieg {i}",
        "activityType": {"typeKey": kind},
        "startTimeLocal": local.strftime("%Y-%m-%d %H:%M:%S"),
        "startTimeGMT": gmt.strftime("%Y-%m-%d %H:%M:%S"),
        "distance": km * 1000,
        "duration": km * 360 + 30,
        "movingDuration": km * 360,
        "elapsedDuration": km * 360 + 30,
        "elevationGain": 40.0,
        "averageHR": 138.0,
        "maxHR": 160.0,
    } | extra


def fit_zip() -> bytes:
    gpx = (
        b'<gpx><trk><trkseg><trkpt lat="51.24" lon="22.56"/><trkpt lat="51.25" lon="22.57"/>'
        b'<trkpt lat="51.26" lon="22.58"/></trkseg></trk></gpx>'
    )
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("123_ACTIVITY.gpx", gpx)
    return out.getvalue()


class FakeGarmin:
    """Stands in for GarminClient: activities newest first, records calls."""

    items: list[dict[str, Any]] = []
    weights: list[dict[str, Any]] = []  # weigh-ins as Garmin gives them
    needs_code = False
    fail: str | None = None  # error code raised by the next call
    calls: list[tuple] = []
    library: dict[int, dict[str, Any]] = {}  # workouts (templates) by id
    calendar: dict[int, tuple[int, str]] = {}  # entries: id → (workout id, day)
    fail_on: dict[str, str] = {}  # method → error code it raises (every time)
    bad_files: dict[int, Any] = {}  # activity id → exception or bytes original_file gives instead

    def __init__(self, token_dir):
        self.token_dir = token_dir

    def _maybe_fail(self):
        if FakeGarmin.fail:
            code, FakeGarmin.fail = FakeGarmin.fail, None
            raise garmin.GarminError("fake", code)

    def start_login(self, email, password):
        FakeGarmin.calls.append(("login", email))
        self._maybe_fail()
        if not FakeGarmin.needs_code:
            self.token_dir.mkdir(parents=True, exist_ok=True)
        return FakeGarmin.needs_code

    def finish_login(self, code):
        if code != "123456":
            raise garmin.GarminError("wrong code", "code")
        self.token_dir.mkdir(parents=True, exist_ok=True)

    def resume(self):
        self._maybe_fail()
        if not self.token_dir.exists():
            raise garmin.GarminError("not connected", "login")

    def activities(self, start, limit):
        FakeGarmin.calls.append(("list", start, limit))
        items = sorted(FakeGarmin.items, key=lambda a: a["startTimeGMT"], reverse=True)
        return items[start : start + limit]

    def body_composition(self, start, end):
        FakeGarmin.calls.append(("weights", start, end))
        return [w for w in FakeGarmin.weights if start <= w["calendarDate"] <= end]

    def original_file(self, activity_id):
        FakeGarmin.calls.append(("file", activity_id))
        bad = FakeGarmin.bad_files.get(activity_id)
        if isinstance(bad, Exception):
            raise bad
        return bad if bad is not None else fit_zip()

    def forget(self):
        FakeGarmin.calls.append(("forget",))

    def _check(self, method):
        FakeGarmin.calls.append((method,))
        if method in FakeGarmin.fail_on:
            raise garmin.GarminError("fake", FakeGarmin.fail_on[method])

    def upload_workout(self, workout):
        self._check("upload")
        workout_id = 700 + len(FakeGarmin.calls)
        FakeGarmin.library[workout_id] = workout
        return workout_id

    def schedule_workout(self, workout_id, day):
        self._check("schedule")
        if workout_id not in FakeGarmin.library:  # deleted in Garmin Connect
            raise garmin.GarminError("404 workout not found")
        entry = 800 + len(FakeGarmin.calls)
        FakeGarmin.calendar[entry] = (workout_id, day)
        return entry

    def unschedule_workout(self, entry):
        self._check("unschedule")
        if FakeGarmin.calendar.pop(entry, None) is None:
            raise garmin.GarminError("not found")

    def delete_workout(self, workout_id):
        self._check("delete")
        FakeGarmin.library.pop(workout_id)


@pytest.fixture
def fake_garmin():
    FakeGarmin.items, FakeGarmin.needs_code, FakeGarmin.fail, FakeGarmin.calls = [], False, None, []
    FakeGarmin.weights = []
    FakeGarmin.library, FakeGarmin.calendar, FakeGarmin.fail_on = {}, {}, {}
    FakeGarmin.bad_files = {}
    return FakeGarmin


@pytest.fixture
def app(tmp_path, fake_strava, fake_garmin):
    config = Config(data_dir=tmp_path, public_url=None, sync_interval=3600, demo=False)
    return create_app(config, client_factory=fake_strava, garmin_factory=fake_garmin)


@pytest.fixture
def gclient(app):
    return TestClient(app, follow_redirects=False)


def connect(client, tz="Europe/Warsaw"):
    return client.post("/api/garmin/connect", json={"email": "a@b.pl", "password": "x", "tz": tz})


def test_mapping():
    row = garmin.to_activity(summary(1, "2026-10-17T09:05:00", 5.0, "trail_running"))
    assert row["id"] == garmin.ID_BASE + 9001 and row["source"] == "garmin"
    assert row["sport_type"] == "TrailRun" and row["distance"] == 5000
    assert row["start_date"] == "2026-10-17T07:05:00Z" and row["start_date_local"] == "2026-10-17T09:05:00"
    assert row["moving_time"] == 1800 and row["elapsed_time"] == 1830 and row["average_heartrate"] == 138
    assert garmin.to_activity(summary(2, "2026-10-17T21:00:00", 0, "strength_training"))["sport_type"] == (
        "WeightTraining"
    )
    assert garmin.to_activity(summary(3, "2026-10-17T21:00:00", 0, "paragliding"))["sport_type"] == "Workout"
    for kind in ("indoor_walking", "treadmill_walking", "some_new_walking"):  # walks on a treadmill too
        assert garmin.to_activity(summary(4, "2026-10-17T21:00:00", 3, kind))["sport_type"] == "Walk"


def test_route_from_the_original_download():
    assert tracks.decode(garmin.route_from_original(fit_zip()))[0] == pytest.approx((51.24, 22.56))


def test_connect_with_a_code_then_fetch_after_the_archive(gclient, app, fake_garmin):
    assert gclient.post("/api/import?tz=Europe/Warsaw", content=CSV.encode()).status_code == 200
    last_archive = app.state.db.get("mode") and app.state.garmin.boundary()
    fake_garmin.needs_code = True
    assert connect(gclient).json() == {"code_needed": True}
    assert gclient.get("/api/status").json()["garmin"]["waiting_for_code"]
    assert gclient.post("/api/garmin/code", json={"code": "000000"}).status_code == 502  # wrong code
    assert gclient.post("/api/garmin/code", json={"code": "123456"}).json() == {"ok": True}
    status = gclient.get("/api/status").json()
    assert status["mode"] == "archive" and status["garmin"]["connected"] and status["garmin"]["hour"] == 5

    # one run before the archive's last activity (already there), two after it
    archive_day = last_archive[:10]
    fake_garmin.items = [
        summary(1, f"{archive_day}T05:00:00"),
        summary(2, "2026-10-17T09:05:00", 5),
        summary(3, "2026-10-18T09:00:00", 8),
    ]
    app.state.garmin.run_once()
    state = gclient.get("/api/status").json()["garmin"]
    assert state["added"] == 2 and state["error"] is None and state["last_success"]
    ids = {a["id"] for a in gclient.get("/api/activities?limit=50").json()["items"]}
    assert garmin.ID_BASE + 9001 not in ids and garmin.ID_BASE + 9003 in ids
    assert gclient.get(f"/api/activity/{garmin.ID_BASE + 9003}").json()[
        "summary_polyline"
    ]  # route from the file

    # the next run asks only for what is newer than the newest Garmin activity
    fake_garmin.items.append(summary(4, "2026-10-19T21:00:00", 6))
    fake_garmin.calls.clear()
    app.state.garmin.run_once()
    assert app.state.garmin.state.added == 1
    assert [c for c in fake_garmin.calls if c[0] == "file"] == [("file", 9004)]  # only the new route

    # a distance fixed in Garmin Connect within the last week comes through, without counting as new
    fake_garmin.items[2] = summary(3, "2026-10-18T09:00:00", 8.4)
    app.state.garmin.run_once()
    assert app.state.garmin.state.added == 0
    assert gclient.get(f"/api/activity/{garmin.ID_BASE + 9003}").json()["distance"] == 8400


def test_manual_activities_are_replaced_up_to_the_newest_garmin_day(gclient, app, fake_garmin):
    gclient.post("/api/import?tz=Europe/Warsaw", content=CSV.encode())

    def manual(start):
        return {
            "sport_type": "Run",
            "start": start,
            "tz": "Europe/Warsaw",
            "distance": 5000,
            "moving_time": 1700,
        }

    first = gclient.post("/api/activities/manual", json=manual("2026-10-16T09:05")).json()["id"]
    later = gclient.post("/api/activities/manual", json=manual("2026-10-16T20:00")).json()["id"]
    gclient.post("/api/races", json={"activity_id": first, "name": "parkrun"})
    connect(gclient)
    fake_garmin.items = [summary(2, "2026-10-16T09:05:00", 5)]
    app.state.garmin.run_once()
    assert app.state.garmin.state.replaced == 1  # one Garmin run replaces one run added by hand
    assert gclient.get(f"/api/activity/{first}").status_code == 404  # the one at the same time
    assert gclient.get(f"/api/activity/{later}").status_code == 200  # no counterpart: kept
    race = gclient.get("/api/races").json()["races"][0]
    assert race["activity_id"] == garmin.ID_BASE + 9002  # the race moved to the Garmin activity

    # a walk recorded on a later day does not delete a run added by hand before it
    walk_day = gclient.post("/api/activities/manual", json=manual("2026-10-16T12:00")).json()["id"]
    fake_garmin.items.append(summary(3, "2026-10-17T10:00:00", 3, kind="walking"))
    app.state.garmin.run_once()
    assert gclient.get(f"/api/activity/{walk_day}").status_code == 200

    # a run added by hand after the newest Garmin day stays
    keep = gclient.post("/api/activities/manual", json=manual("2026-10-17T07:00")).json()["id"]
    fake_garmin.items.append(summary(5, "2026-10-16T21:00:00", 6))
    app.state.garmin.run_once()
    assert gclient.get(f"/api/activity/{keep}").status_code == 200


def test_duplicates_from_another_source_are_skipped(tmp_path, fake_garmin):
    db = Database(tmp_path / "t.db")
    sync = garmin.GarminSync(db, tmp_path, fake_garmin)
    db.set("garmin", {"tz": "UTC", "hour": 5})
    (tmp_path / "garmin").mkdir()
    db.upsert_activities(
        [garmin.to_activity(summary(1, "2026-10-01T09:00:00")) | {"id": 77, "source": "archive"}]
    )
    # the same run arriving from Garmin, a few seconds and metres apart, starts before the boundary anyway;
    # move the archive boundary back to test the duplicate check on its own
    db.upsert_activities(
        [garmin.to_activity(summary(9, "2026-09-01T09:00:00")) | {"id": 78, "source": "archive"}]
    )
    rows = [
        garmin.to_activity(summary(1, "2026-10-01T09:00:20", 10.05)),
        garmin.to_activity(summary(2, "2026-10-01T15:00:00")),
    ]
    assert [r["id"] for r in sync._without_duplicates(rows)] == [garmin.ID_BASE + 9002]


def test_archive_import_with_garmin_adds_only_older_activities(gclient, app, fake_garmin):
    connect(gclient)
    fake_garmin.items = [summary(1, "2024-04-01T09:00:00")]
    app.state.garmin.run_once()  # no archive yet: Garmin brings everything
    body = gclient.post("/api/import?tz=Europe/Warsaw", content=CSV.encode()).json()
    assert body["skipped_after_garmin"] + body["imported"] == 3 and body["skipped_after_garmin"] >= 1


def test_button_cooldown_errors_and_disconnect(gclient, app, fake_garmin):
    assert gclient.post("/api/garmin/sync").status_code == 401  # not connected
    assert connect(gclient).json() == {"code_needed": False}
    assert gclient.get("/api/status").json()["mode"] == "garmin"  # connected from the wizard
    assert gclient.post("/api/garmin/sync").status_code == 200
    second = gclient.post("/api/garmin/sync")
    assert second.status_code == 429 and second.json()["detail"]["code"] == "cooldown"
    assert 0 < second.json()["detail"]["retry_after"] <= garmin.MANUAL_COOLDOWN

    fake_garmin.fail = "rate_limited"
    app.state.garmin.run_once()
    assert gclient.get("/api/status").json()["garmin"]["error_code"] == "rate_limited"

    assert gclient.put("/api/garmin", json={"hour": None}).status_code == 200
    assert gclient.get("/api/status").json()["garmin"]["next_run"] is None
    assert gclient.put("/api/garmin", json={"hour": 24}).status_code == 422

    assert gclient.delete("/api/garmin").status_code == 200
    assert ("forget",) in fake_garmin.calls
    assert not gclient.get("/api/status").json()["garmin"]["connected"]

    fake_garmin.fail = "rate_limited"
    login = connect(gclient)
    assert login.status_code == 429 and login.json()["detail"]["code"] == "rate_limited"


def test_no_garmin_in_demo(gclient):
    gclient.post("/api/setup/demo")
    assert connect(gclient).status_code == 409


def test_next_run_is_at_the_hour_in_the_athletes_time_zone(tmp_path, fake_garmin):
    db = Database(tmp_path / "t.db")
    db.set("garmin", {"tz": "Europe/Warsaw", "hour": 5})
    sync = garmin.GarminSync(db, tmp_path, fake_garmin)
    at = lambda *a: datetime(*a, tzinfo=UTC).timestamp()  # noqa: E731
    # 17 Oct 2026 02:00 UTC is 04:00 in Warsaw (summer time): today 05:00 = 03:00 UTC
    assert sync.next_run(at(2026, 10, 17, 2, 0)) == at(2026, 10, 17, 3, 0)
    # after 05:00 Warsaw: tomorrow; on 25 Oct winter time starts, 05:00 is then 04:00 UTC
    assert sync.next_run(at(2026, 10, 24, 12, 0)) == at(2026, 10, 25, 4, 0)
    sync.state.last_success = at(2026, 10, 16, 3, 0)
    sync.clock = lambda: at(2026, 10, 17, 12, 0)
    assert sync.due_at_start()  # more than a day without a good run


def weigh_in(pk: int, day: str, kg: float, fat: float | None = 20.0) -> dict[str, Any]:
    return {
        "samplePk": pk,
        "calendarDate": day,
        "timestampGMT": int(datetime.fromisoformat(f"{day}T05:00:00").timestamp() * 1000),
        "weight": kg * 1000,
        "bmi": 24.1,
        "bodyFat": fat,
        "bodyWater": 55.0,
        "muscleMass": 33000,
        "boneMass": 3500,
        "sourceType": "INDEX_SCALE",
    }


def test_weigh_ins_whole_history_then_recent_days(gclient, app, fake_garmin):
    connect(gclient)
    today = datetime.now().date()
    day = lambda n: (today - timedelta(days=n)).isoformat()  # noqa: E731
    fake_garmin.weights = [weigh_in(1, day(400), 80), weigh_in(2, day(10), 78.4), weigh_in(3, day(1), 78)]
    app.state.garmin.run_once()
    assert app.state.garmin.state.weights == 3 and app.state.garmin.state.error is None
    assert ("weights", "2000-01-01", (today + timedelta(days=1)).isoformat()) in fake_garmin.calls
    rows = app.state.db.weights()
    assert (
        [r["weight"] for r in rows] == [80, 78.4, 78]
        and rows[-1]["muscle_mass"] == 33
        and rows[-1]["bone_mass"] == 3.5
    )
    assert rows[-1]["body_fat"] == 20 and rows[-1]["source"] == "INDEX_SCALE"

    # later: only the last 30 days before the newest are asked for; one deleted in Garmin goes away here too
    fake_garmin.calls.clear()
    fake_garmin.weights = [weigh_in(1, day(400), 80), weigh_in(3, day(1), 78.2), weigh_in(4, day(0), 77.9)]
    app.state.garmin.run_once()
    assert ("weights", day(31), (today + timedelta(days=1)).isoformat()) in fake_garmin.calls
    assert app.state.garmin.state.weights == 1
    assert [r["weight"] for r in app.state.db.weights()] == [80, 78.2, 77.9]
    assert gclient.get("/api/status").json()["garmin"]["weights"] == 1
    assert garmin.to_weight({"samplePk": 5, "calendarDate": day(0), "weight": None}) is None


def test_one_bad_route_does_not_stop_the_others(gclient, app, fake_garmin):
    connect(gclient)
    fake_garmin.items = [summary(i, f"2026-10-1{i}T09:00:00") for i in (1, 2, 3, 4)]
    fake_garmin.bad_files = {
        9001: garmin.GarminError("500 server error"),  # tried again next time
        9002: b"PK\x03\x04 broken",  # not a ZIP: no route, not asked again
        9003: b"\x00" * 50,  # a FIT file the reader cannot parse
    }
    app.state.garmin.run_once()
    assert app.state.garmin.state.error is None
    assert gclient.get(f"/api/activity/{garmin.ID_BASE + 9004}").json()["summary_polyline"]
    skipped = set(app.state.db.get("garmin_no_route"))
    assert garmin.ID_BASE + 9001 not in skipped and garmin.ID_BASE + 9002 in skipped

    fake_garmin.bad_files = {9001: garmin.GarminError("slow down", "rate_limited")}
    fake_garmin.calls.clear()
    app.state.garmin.run_once()
    assert app.state.garmin.state.error_code == "rate_limited"  # this one does stop the run
