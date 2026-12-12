from datetime import date, timedelta

from trailbook import demo, stats
from trailbook.db import Database

TODAY = date(2026, 10, 22)  # a Thursday


def run(i, day, km, sport="Run", hour=18):
    return {
        "id": 500 + i,
        "name": f"Run {i}",
        "sport_type": sport,
        "start_date": f"{day}T{hour - 2:02d}:00:00Z",
        "start_date_local": f"{day}T{hour:02d}:00:00",
        "distance": km * 1000,
        "moving_time": int(km * 360),
        "elapsed_time": int(km * 360),
        "elevation_gain": 10.0,
        "source": "archive",
    }


def workout(day, kind="easy", km=None, title="Run", **fields):
    return {"date": day, "kind": kind, "title": title, "distance": km * 1000 if km else None} | fields


def test_plan_states_and_week_totals(tmp_path):
    db = Database(tmp_path / "t.db")
    db.add_workouts(
        [
            workout("2026-10-20", km=8),  # Tuesday: run done
            workout("2026-10-19", "strength", title="Strength", duration=1200),  # Monday: nothing recorded
            workout("2026-10-21", "rest", title="Rest"),
            workout("2026-10-22", km=6),  # today
            workout("2026-10-24", "quality", km=5, title="parkrun"),
            workout("2026-10-25", "long", km=16),
        ]
    )
    db.upsert_activities(
        [run(1, "2026-10-20", 8.4), run(2, "2026-10-21", 3), run(3, "2026-10-21", 2, "Walk")]
    )
    p = stats.plan(db, today=TODAY)
    week = next(w for w in p["weeks"] if w["current"])
    states = {w["date"]: w["state"] for w in week["workouts"]}
    assert states == {
        "2026-10-19": "missed",
        "2026-10-20": "done",
        "2026-10-21": "rest",
        "2026-10-22": "today",
        "2026-10-24": "planned",
        "2026-10-25": "planned",
    }
    assert week["planned_distance"] == 35000  # running only
    assert week["done_distance"] == 11400  # every run of the week, planned or not
    assert [a["id"] for a in week["extra"]] == [502]  # the run on the rest day was not planned
    assert (week["past_count"], week["past_done"]) == (2, 1)  # rest days do not count
    assert p["weeks"][0]["start"] == "2026-10-12"  # last week and four ahead by default
    db.upsert_activities([run(4, "2026-10-14", 10)])  # last week, before the plan starts
    totals = stats.plan(db, today=TODAY)["totals"]
    assert totals["done_distance"] == 11400 and totals["planned_to_date"] == 8000  # today's 6 km not yet
    assert len(p["weeks"]) == 5 and p["range"] == {"first": "2026-10-19", "last": "2026-10-25"}


def test_today_counts_once_done(tmp_path):
    db = Database(tmp_path / "t.db")
    db.add_workouts(
        [workout("2026-10-20", km=8), workout("2026-10-22", km=6), workout("2026-10-22", "strength")]
    )
    db.upsert_activities([run(1, "2026-10-20", 8)])
    week = stats.plan(db, today=TODAY)["weeks"][1]
    assert (week["past_count"], week["past_done"]) == (1, 1)  # today's workouts not done yet
    assert stats.plan(db, today=TODAY)["totals"]["planned_to_date"] == 8000  # the morning: no shortfall
    db.upsert_activities([run(2, "2026-10-22", 6)])
    p = stats.plan(db, today=TODAY)
    week = p["weeks"][1]
    assert (week["past_count"], week["past_done"]) == (2, 2)  # today's run counts, strength still open
    assert p["totals"]["planned_to_date"] == 14000


def test_status_set_by_hand_wins(tmp_path):
    db = Database(tmp_path / "t.db")
    [wid, sid] = db.add_workouts([workout("2026-10-20", km=8), workout("2026-10-19", "strength")])
    db.set_workout_status(wid, "skipped")
    db.set_workout_status(sid, "done")  # strength at home, nothing recorded
    states = {w["kind"]: w["state"] for wk in stats.plan(db, today=TODAY)["weeks"] for w in wk["workouts"]}
    assert states == {"easy": "skipped", "strength": "done"}


def test_two_runs_on_one_day_take_one_activity_each(tmp_path):
    db = Database(tmp_path / "t.db")
    db.add_workouts([workout("2026-10-20", km=5, time="07:00"), workout("2026-10-20", km=8, time="19:00")])
    db.upsert_activities([run(1, "2026-10-20", 5, hour=7), run(2, "2026-10-20", 8, hour=19)])
    week = stats.plan(db, today=TODAY)["weeks"][1]
    assert [[a["id"] for a in w["activities"]] for w in week["workouts"]] == [[501], [502]]


def test_gym_counts_for_strength_not_for_cross_training(tmp_path):
    db = Database(tmp_path / "t.db")
    db.add_workouts([workout("2026-10-20", "cross", title="Bike"), workout("2026-10-20", "strength")])
    db.upsert_activities(
        [run(1, "2026-10-20", 0, "WeightTraining", hour=7), run(2, "2026-10-20", 20, "Ride", hour=18)]
    )
    week = stats.plan(db, today=TODAY)["weeks"][1]
    took = {w["kind"]: [a["id"] for a in w["activities"]] for w in week["workouts"]}
    assert took == {"cross": [502], "strength": [501]}


def test_plan_today_for_the_dashboard(tmp_path):
    db = Database(tmp_path / "t.db")
    assert stats.plan_today(db, TODAY) is None
    db.add_workouts([workout("2026-10-22", km=6), workout("2026-10-23", "rest"), workout("2026-10-27", km=8)])
    p = stats.plan_today(db, TODAY)
    assert [w["date"] for w in p["today"]] == ["2026-10-22"]
    assert p["next"]["date"] == "2026-10-27"  # the next workout, next week when this one has none left
    assert p["week"]["planned_distance"] == 6000


def test_plan_endpoints(client):
    days = [(date.today() + timedelta(days=i)).isoformat() for i in range(3)]
    body = {
        "workouts": [workout(days[0], km=8, time="21:00", notes="HR < 140"), workout(days[2], "long", km=20)]
    }
    ids = client.post("/api/plan", json=body).json()["ids"]
    assert len(ids) == 2
    p = client.get("/api/plan").json()
    found = [w for wk in p["weeks"] for w in wk["workouts"]]
    assert [w["notes"] for w in found] == ["HR < 140", ""] and found[0]["time"] == "21:00"

    assert client.post("/api/plan", json={"workouts": [workout(days[0], "jog")]}).status_code == 422
    assert client.post("/api/plan", json={"workouts": [workout("2026-02-30")]}).status_code == 422
    assert client.post("/api/plan", json={"workouts": [workout(days[0], time="25:00")]}).status_code == 422

    assert client.put(f"/api/plan/{ids[0]}", json=workout(days[1], km=10)).status_code == 200
    assert client.put("/api/plan/999", json=workout(days[1])).status_code == 404
    assert client.patch(f"/api/plan/{ids[0]}", json={"status": "done"}).status_code == 200
    assert client.patch(f"/api/plan/{ids[0]}", json={"status": "great"}).status_code == 422
    found = [w for wk in client.get("/api/plan").json()["weeks"] for w in wk["workouts"]]
    assert found[0]["date"] == days[1] and found[0]["distance"] == 10000 and found[0]["state"] == "done"

    # replace: the days the new plan covers are planned anew, others stay
    new = [workout(days[1], km=5), workout(days[2], km=6)]
    client.post("/api/plan", json={"workouts": new, "replace": True})
    found = [w for wk in client.get("/api/plan").json()["weeks"] for w in wk["workouts"]]
    assert [w["distance"] for w in found] == [5000, 6000]

    assert client.delete(f"/api/plan/{found[0]['id']}").status_code == 200
    assert client.delete("/api/plan").json()["deleted"] == 1
    assert client.get("/api/plan").json()["range"] is None
    assert client.get("/api/plan?start=2026-10-10&end=2026-10-01").status_code == 400


def test_demo_has_a_plan_and_leaving_it_clears_the_plan(client):
    client.post("/api/setup/demo")
    p = client.get("/api/plan").json()
    assert sum(len(wk["workouts"]) for wk in p["weeks"]) == len(demo.plan())
    assert client.get("/api/dashboard").json()["plan"]["week"]["workouts"] == 5
    client.post("/api/reset")
    assert client.get("/api/plan").json()["range"] is None
