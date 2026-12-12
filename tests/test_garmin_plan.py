import pytest

from tests.test_garmin import app, connect, fake_garmin, gclient  # noqa: F401 (fixtures)
from trailbook import garmin_plan

STRIDES = [
    {"type": "warmup", "time": 900},
    {
        "repeat": 6,
        "steps": [{"type": "interval", "time": 20, "note": "Fast"}, {"type": "recovery", "time": 60}],
    },
    {"type": "cooldown", "distance": 3500, "hr": [90, 140]},
]
STRENGTH = [
    {"type": "warmup", "time": 180, "note": "Band walks"},
    {"exercise": "LUNGE/DUMBBELL_BULGARIAN_SPLIT_SQUAT", "sets": 3, "reps": 10, "rest": 30, "weight": 12},
    {"exercise": "PLANK/PLANK", "sets": 3, "time": 45, "rest": 20},
]


@pytest.fixture
def sender(app):  # noqa: F811
    app.state.plan_sender.pause = 0
    app.state.plan_sender.today = lambda: "2026-10-22"
    return app.state.plan_sender


def add(client, *workouts, replace=False):
    return client.post("/api/plan", json={"workouts": list(workouts), "replace": replace})


def plan(client):
    return {w["title"]: w for wk in client.get("/api/plan").json()["weeks"] for w in wk["workouts"]}


def run(day, title="Easy", km=6, **extra):
    return {"date": day, "kind": "easy", "title": title, "distance": km * 1000} | extra


# --- steps ------------------------------------------------------------------------------------


def test_steps_are_checked():
    assert garmin_plan.check_steps(None, "easy") is None and garmin_plan.check_steps([], "easy") is None
    assert garmin_plan.check_steps(STRIDES, "quality") == STRIDES
    assert garmin_plan.check_steps(STRENGTH, "strength") == STRENGTH
    bad = [
        ({"type": "sprint"}, "type"),
        ({"type": "interval", "distance": 100, "time": 30}, "distance_or_time"),
        ({"type": "interval", "hr": [150, 140]}, "hr"),
        ({"type": "interval", "hr": [90, 140], "pace": [300, 330]}, "hr_or_pace"),
        ({"type": "interval", "speed": 3}, "unknown:speed"),
        ({"repeat": 2, "steps": [{"repeat": 2, "steps": [{"type": "interval"}]}]}, "nested_repeat"),
        ({"exercise": "PLANK/PLANK", "time": 30}, "exercise_kind"),
    ]
    for step, code in bad:
        with pytest.raises(garmin_plan.StepsError) as err:
            garmin_plan.check_steps([step], "easy")
        assert err.value.code == code
    with pytest.raises(garmin_plan.StepsError) as err:
        garmin_plan.check_steps([{"exercise": "PLANK/PLANK", "reps": 3, "time": 30}], "strength")
    assert err.value.code == "reps_or_time" and err.value.path == "1"
    with pytest.raises(garmin_plan.StepsError) as err:
        garmin_plan.check_steps([{"type": "interval"}] * 51, "easy")
    assert err.value.code == "too_many"
    with pytest.raises(garmin_plan.StepsError):
        garmin_plan.check_steps([{"type": "interval"}], "rest")


def test_unknown_exercise_when_the_catalog_is_installed():
    pytest.importorskip("garminconnect.exercises")
    with pytest.raises(garmin_plan.StepsError) as err:
        garmin_plan.check_steps([{"exercise": "PLANK/FLYING_PLANK", "time": 30}], "strength")
    assert err.value.code == "exercise"


def test_running_workout_for_garmin():
    w = {
        "kind": "quality",
        "title": "Strides",
        "distance": 8000,
        "duration": None,
        "notes": "Easy",
        "steps": STRIDES,
    }
    g = garmin_plan.to_garmin(w)
    assert g["workoutName"] == "Strides 8 km" and g["sportType"]["sportTypeKey"] == "running"
    assert g["description"] == "Easy" and g["estimatedDurationInSecs"] == 8 * 390
    warmup, repeat, cooldown = g["workoutSegments"][0]["workoutSteps"]
    assert warmup["stepType"]["stepTypeKey"] == "warmup" and warmup["endConditionValue"] == 900
    assert repeat["type"] == "RepeatGroupDTO" and repeat["numberOfIterations"] == 6
    assert [s["stepType"]["stepTypeKey"] for s in repeat["workoutSteps"]] == ["interval", "recovery"]
    assert repeat["workoutSteps"][0]["description"] == "Fast"
    assert (
        cooldown["endCondition"]["conditionTypeKey"] == "distance" and cooldown["endConditionValue"] == 3500
    )
    assert (cooldown["targetValueOne"], cooldown["targetValueTwo"]) == (90, 140)
    orders = [warmup["stepOrder"], repeat["stepOrder"], *(s["stepOrder"] for s in repeat["workoutSteps"])]
    assert orders + [cooldown["stepOrder"]] == [1, 2, 3, 4, 5]


def test_pace_target_and_a_workout_without_steps():
    g = garmin_plan.to_garmin(
        {
            "kind": "easy",
            "title": "Run",
            "distance": 10000,
            "steps": [{"type": "interval", "pace": [300, 330]}],
        }
    )
    step = g["workoutSegments"][0]["workoutSteps"][0]
    assert step["targetType"]["workoutTargetTypeKey"] == "pace.zone"
    assert step["targetValueOne"] == pytest.approx(1000 / 330) and step["targetValueTwo"] == pytest.approx(
        1000 / 300
    )
    plain = garmin_plan.to_garmin(
        {"kind": "long", "title": "Long", "distance": 16093.44, "steps": None}, imperial=True
    )
    assert plain["workoutName"] == "Long 10 mi"
    (step,) = plain["workoutSegments"][0]["workoutSteps"]
    assert step["endCondition"]["conditionTypeKey"] == "distance" and "targetValueOne" not in step
    cross = garmin_plan.to_garmin({"kind": "cross", "title": "Bike", "duration": 3600})
    assert cross["workoutName"] == "Bike 60 min" and cross["sportType"]["sportTypeKey"] == "cardio_training"
    assert cross["workoutSegments"][0]["workoutSteps"][0]["endConditionValue"] == 3600
    assert garmin_plan.to_garmin({"kind": "rest", "title": "Rest"}) is None


def test_strength_workout_for_garmin():
    g = garmin_plan.to_garmin({"kind": "strength", "title": "Strength", "duration": 1200, "steps": STRENGTH})
    assert g["sportType"]["sportTypeKey"] == "strength_training"
    warmup, squat, plank = g["workoutSegments"][0]["workoutSteps"]
    assert warmup["description"] == "Band walks"
    assert squat["type"] == "RepeatGroupDTO" and squat["numberOfIterations"] == 3
    exercise, rest = squat["workoutSteps"]
    assert (exercise["category"], exercise["exerciseName"]) == ("LUNGE", "DUMBBELL_BULGARIAN_SPLIT_SQUAT")
    assert exercise["endCondition"]["conditionTypeKey"] == "reps" and exercise["endConditionValue"] == 10
    assert exercise["weightValue"] == 12  # kilograms as they are (see _exercise)
    assert rest["stepType"]["stepTypeKey"] == "rest" and rest["endConditionValue"] == 30
    assert plank["workoutSteps"][0]["endCondition"]["conditionTypeKey"] == "time"
    single = garmin_plan.to_garmin(
        {"kind": "strength", "title": "S", "steps": [{"exercise": "PLANK/SIDE_PLANK", "time": 30}]}
    )
    assert single["workoutSegments"][0]["workoutSteps"][0]["exerciseName"] == "SIDE_PLANK"


# --- the API ----------------------------------------------------------------------------------


def test_steps_through_the_api(gclient):  # noqa: F811
    assert add(gclient, run("2026-10-23", steps=STRIDES)).status_code == 200
    assert plan(gclient)["Easy"]["steps"] == STRIDES
    bad = add(gclient, run("2026-10-24", steps=[{"type": "interval", "hr": [1, 2]}]))
    assert bad.status_code == 422 and bad.json()["detail"] == {"code": "steps", "step": "1", "error": "hr"}


def test_send_needs_garmin(gclient, sender):  # noqa: F811
    add(gclient, run("2026-10-23"))
    assert gclient.post("/api/plan/garmin", json={}).status_code == 401


def test_send_from_today_with_shared_templates(gclient, sender, fake_garmin):  # noqa: F811
    connect(gclient)
    add(
        gclient,
        run("2026-10-21"),
        run("2026-10-22"),
        run("2026-10-24"),  # the same content as today's: one template
        {"date": "2026-10-25", "kind": "rest", "title": "Rest"},
        {"date": "2026-10-26", "kind": "strength", "title": "Strength", "duration": 1200, "steps": STRENGTH},
    )
    assert gclient.post("/api/plan/garmin", json={}).json() == {"queued": 3}
    sender.wait()
    status = gclient.get("/api/status").json()["garmin"]["plan"]
    assert status["sent"] == 3 and status["done"] == 3 and not status["running"] and status["error"] is None
    assert len(fake_garmin.library) == 2
    assert sorted(d for _, d in fake_garmin.calendar.values()) == ["2026-10-22", "2026-10-24", "2026-10-26"]
    weeks = gclient.get("/api/plan").json()["weeks"]
    by_day = {w["date"]: w for wk in weeks for w in wk["workouts"]}
    assert [by_day[f"2026-10-{d}"]["garmin"] for d in (21, 22, 24, 25, 26)] == [
        None,
        "sent",
        "sent",
        None,
        "sent",
    ]
    assert "garmin_sent" not in by_day["2026-10-22"]
    assert gclient.post("/api/plan/garmin", json={}).json() == {"queued": 0}  # nothing changed


def test_edited_workout_is_sent_again_and_its_old_template_deleted(gclient, sender, fake_garmin):  # noqa: F811
    connect(gclient)
    add(gclient, run("2026-10-23", "A"))
    gclient.post("/api/plan/garmin", json={})
    sender.wait()
    (old,) = fake_garmin.library
    w = plan(gclient)["A"]
    gclient.put(f"/api/plan/{w['id']}", json=run("2026-10-23", "A", km=8))
    assert plan(gclient)["A"]["garmin"] == "changed"
    assert gclient.post("/api/plan/garmin", json={"ids": [w["id"]]}).json() == {"queued": 1}
    sender.wait()
    assert plan(gclient)["A"]["garmin"] == "sent" and old not in fake_garmin.library
    assert len(fake_garmin.library) == 1 and len(fake_garmin.calendar) == 1


def test_send_again_makes_a_fresh_entry(gclient, sender, fake_garmin):  # noqa: F811
    connect(gclient)
    add(gclient, run("2026-10-22", "Today"))
    gclient.post("/api/plan/garmin", json={})
    sender.wait()
    (entry,) = fake_garmin.calendar
    w = plan(gclient)["Today"]
    assert gclient.post("/api/plan/garmin", json={"ids": [w["id"]]}).json() == {"queued": 0}
    assert gclient.post("/api/plan/garmin", json={"ids": [w["id"]], "again": True}).json() == {"queued": 1}
    sender.wait()
    assert list(fake_garmin.calendar) != [entry] and len(fake_garmin.calendar) == 1
    assert len(fake_garmin.library) == 1 and not any(c == ("upload",) for c in fake_garmin.calls[-3:])


def test_remove_and_delete_with_or_without_garmin(gclient, sender, fake_garmin):  # noqa: F811
    connect(gclient)
    add(gclient, run("2026-10-23", "A"), run("2026-10-24", "B"), run("2026-10-25", "C", km=7))
    gclient.post("/api/plan/garmin", json={})
    sender.wait()
    p = plan(gclient)
    assert gclient.delete(f"/api/plan/{p['A']['id']}/garmin").status_code == 202
    sender.wait()
    assert plan(gclient)["A"]["garmin"] is None and len(fake_garmin.calendar) == 2
    assert len(fake_garmin.library) == 2  # B still uses the template
    gclient.delete(f"/api/plan/{p['B']['id']}?garmin=true")
    sender.wait()
    assert len(fake_garmin.calendar) == 1 and len(fake_garmin.library) == 1  # A and B's template gone
    gclient.delete(f"/api/plan/{p['C']['id']}")  # left on Garmin, with its template
    sender.wait()
    assert len(fake_garmin.calendar) == 1 and len(fake_garmin.library) == 1
    with gclient.app.state.db.connect() as conn:
        assert [tuple(r) for r in conn.execute("SELECT kept FROM garmin_templates")] == [(1,)]


def test_replacing_the_plan_takes_the_old_entries_off(gclient, sender, fake_garmin):  # noqa: F811
    connect(gclient)
    add(gclient, run("2026-10-23", "A"), run("2026-10-24", "B"))
    gclient.post("/api/plan/garmin", json={})
    sender.wait()
    gclient.post("/api/plan", json={"workouts": [run("2026-10-23", "New")], "replace": True, "garmin": True})
    sender.wait()
    entries = sorted(d for _, d in fake_garmin.calendar.values())
    assert entries == ["2026-10-24"] and plan(gclient)["New"]["garmin"] is None


def test_rate_limit_stops_the_run_and_other_errors_fail_one_workout(gclient, sender, fake_garmin):  # noqa: F811
    connect(gclient)
    add(gclient, run("2026-10-23", "A"), run("2026-10-24", "B", km=7))
    fake_garmin.fail_on = {"schedule": "rate_limited"}
    gclient.post("/api/plan/garmin", json={})
    sender.wait()
    status = gclient.get("/api/status").json()["garmin"]["plan"]
    assert status["error_code"] == "rate_limited" and status["sent"] == 0 and status["done"] == 0
    fake_garmin.fail_on = {"schedule": None}
    gclient.post("/api/plan/garmin", json={})
    sender.wait()
    p = plan(gclient)
    assert p["A"]["garmin"] == "error" and p["A"]["garmin_error"] == "fake"
    status = gclient.get("/api/status").json()["garmin"]["plan"]
    assert status["failed"] == 2 and status["error"] is None
    fake_garmin.fail_on = {}
    assert gclient.post("/api/plan/garmin", json={}).json() == {"queued": 2}  # errors are tried again
    sender.wait()
    assert {w["garmin"] for w in plan(gclient).values()} == {"sent"}


def test_entry_already_gone_from_garmin(gclient, sender, fake_garmin):  # noqa: F811
    connect(gclient)
    add(gclient, run("2026-10-23", "A"))
    gclient.post("/api/plan/garmin", json={})
    sender.wait()
    fake_garmin.calendar.clear()  # removed by hand in Garmin Connect
    w = plan(gclient)["A"]
    gclient.post("/api/plan/garmin", json={"ids": [w["id"]], "again": True})
    sender.wait()
    assert plan(gclient)["A"]["garmin"] == "sent" and len(fake_garmin.calendar) == 1


def test_template_deleted_in_garmin_connect_is_uploaded_again(gclient, sender, fake_garmin):  # noqa: F811
    connect(gclient)
    add(gclient, run("2026-10-22"), run("2026-10-24"))
    gclient.post("/api/plan/garmin", json={})
    sender.wait()
    assert len(fake_garmin.library) == 1 and len(fake_garmin.calendar) == 2
    fake_garmin.library.clear()  # the user deleted the workout in Garmin Connect
    gclient.post("/api/plan/garmin", json={"again": True})
    sender.wait()
    status = gclient.get("/api/status").json()["garmin"]["plan"]
    assert status["failed"] == 0 and status["error"] is None
    assert len(fake_garmin.library) == 1 and len(fake_garmin.calendar) == 2
