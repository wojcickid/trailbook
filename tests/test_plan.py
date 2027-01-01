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
    tile = client.get("/api/dashboard").json()["plan"]
    assert tile["week"]["workouts"] == len(tile["days"]) == 5
    client.post("/api/reset")
    assert client.get("/api/plan").json()["range"] is None


def test_plan_blocks_never_overlap(tmp_path):
    db = Database(tmp_path / "t.db")
    q4 = db.add_plan_block("Q4", "2026-10-18", "2026-12-31")
    january = db.add_plan_block("January", "2026-12-28", "2027-01-31")  # starts before Q4 ends
    spans = [(b["name"], b["start"], b["end"]) for b in db.plan_blocks()]
    assert spans == [("Q4", "2026-10-18", "2026-12-27"), ("January", "2026-12-28", "2027-01-31")]

    db.add_plan_block("Holiday", "2027-01-10", "2027-01-15")  # inside January: splits it in two
    spans = [(b["name"], b["start"], b["end"]) for b in db.plan_blocks()]
    assert spans[1:] == [
        ("January", "2026-12-28", "2027-01-09"),
        ("Holiday", "2027-01-10", "2027-01-15"),
        ("January", "2027-01-16", "2027-01-31"),
    ]
    db.add_plan_block("Winter", "2026-12-01", "2027-01-20")  # covers some blocks whole, cuts the others
    spans = [(b["name"], b["start"], b["end"]) for b in db.plan_blocks()]
    assert spans == [
        ("Q4", "2026-10-18", "2026-11-30"),
        ("Winter", "2026-12-01", "2027-01-20"),
        ("January", "2027-01-21", "2027-01-31"),
    ]
    assert db.plan_block(january) is None  # the first January block was inside Winter

    # moving a block's days: the others give way, the block itself is not cut
    assert db.update_plan_block(q4, "Autumn", "2026-10-18", "2026-12-10")
    spans = [(b["name"], b["start"], b["end"]) for b in db.plan_blocks()]
    assert spans[:2] == [("Autumn", "2026-10-18", "2026-12-10"), ("Winter", "2026-12-11", "2027-01-20")]
    assert not db.update_plan_block(999, "x", "2026-01-01", "2026-01-02")
    assert db.delete_plan_block(q4) and not db.delete_plan_block(q4)


def test_plan_block_totals_and_the_block_shown_first(tmp_path):
    db = Database(tmp_path / "t.db")
    db.add_workouts(
        [
            workout("2026-10-14", km=10),  # Q4: Wednesday of the week before TODAY
            workout("2026-10-18", "long", km=16),  # Q4: Sunday
            workout("2026-10-20", km=8),  # January (made-up dates): Tuesday of TODAY's week
            workout("2026-10-24", km=5),
        ]
    )
    db.upsert_activities([run(1, "2026-10-14", 10), run(2, "2026-10-18", 15), run(3, "2026-10-20", 8)])
    db.add_plan_block("Q4", "2026-10-14", "2026-10-18")
    db.add_plan_block("Next", "2026-10-19", "2026-10-31")

    blocks = stats.plan_blocks(db, TODAY)
    assert [(b["name"], b["when"]) for b in blocks] == [("Q4", "past"), ("Next", "current")]
    q4, nxt = (b["totals"] for b in blocks)
    assert (q4["planned_distance"], q4["done_distance"], q4["past_done"], q4["past_count"]) == (
        26000,
        25000,
        2,
        2,
    )
    # only the block's days: the run on Tuesday counts, the 15 km on Sunday (Q4) does not
    assert (nxt["planned_distance"], nxt["done_distance"], nxt["planned_to_date"]) == (13000, 8000, 8000)
    assert stats.default_block(blocks)["name"] == "Next"
    assert stats.default_block([b | {"when": "past"} for b in blocks])["name"] == "Next"  # the last one
    later = [blocks[0], blocks[1] | {"when": "next"}]
    assert stats.default_block(later)["name"] == "Next"
    assert stats.default_block([]) is None

    # a week cut by a block shows only the block's days
    p = stats.plan(db, date(2026, 10, 12), date(2026, 10, 18), TODAY, clip=("2026-10-14", "2026-10-18"))
    assert [w["date"] for w in p["weeks"][0]["workouts"]] == ["2026-10-14", "2026-10-18"]
    p = stats.plan(db, date(2026, 10, 12), date(2026, 10, 25), TODAY, clip=("2026-10-19", "2026-10-31"))
    assert [w["date"] for wk in p["weeks"] for w in wk["workouts"]] == ["2026-10-20", "2026-10-24"]


def test_plan_block_endpoints(client):
    today = date.today()
    day = lambda n: (today + timedelta(days=n)).isoformat()  # noqa: E731
    old = {"workouts": [workout(day(-20), km=8), workout(day(-15), km=10)], "name": "  Autumn  "}
    r = client.post("/api/plan", json=old).json()
    assert len(r["ids"]) == 2 and r["block"]
    new = {"workouts": [workout(day(-2), km=6), workout(day(10), km=12)], "name": "Now"}
    now_id = client.post("/api/plan", json=new).json()["block"]
    assert client.post("/api/plan", json={"workouts": [workout(day(30), km=5)]}).json()["block"] is None

    p = client.get("/api/plan").json()  # opens on the current block, only its days
    assert p["block"] == now_id and [b["name"] for b in p["blocks"]] == ["Autumn", "Now"]
    assert [w["date"] for wk in p["weeks"] for w in wk["workouts"]] == [day(-2), day(10)]
    assert p["totals"]["planned_distance"] == 18000 and p["range"]["first"] == day(-20)
    whole = client.get("/api/plan?block=all").json()
    assert whole["block"] is None and sum(len(wk["workouts"]) for wk in whole["weeks"]) == 5
    autumn = client.get(f"/api/plan?block={r['block']}").json()
    assert [w["date"] for wk in autumn["weeks"] for w in wk["workouts"]] == [day(-20), day(-15)]
    assert client.get("/api/plan?block=999").status_code == 404
    ranged = client.get(f"/api/plan?start={day(-20)}&end={day(-14)}").json()  # a range: no block
    assert ranged["block"] is None and len(ranged["blocks"]) == 2

    assert client.patch(f"/api/plan/blocks/{now_id}", json={"name": "January"}).status_code == 200
    blocks = client.get("/api/plan/blocks").json()
    assert [(b["name"], b["when"]) for b in blocks] == [("Autumn", "past"), ("January", "current")]
    assert client.patch(f"/api/plan/blocks/{now_id}", json={"name": " "}).status_code == 422
    assert client.patch(f"/api/plan/blocks/{now_id}", json={"end": day(-30)}).status_code == 422
    assert client.patch("/api/plan/blocks/999", json={"name": "x"}).status_code == 404
    assert (
        client.post("/api/plan/blocks", json={"name": "x", "start": day(1), "end": day(0)}).status_code == 422
    )
    assert (
        client.post("/api/plan/blocks", json={"name": "x", "start": "2026-02-30", "end": day(0)}).status_code
        == 422
    )
    extra = client.post("/api/plan/blocks", json={"name": "Later", "start": day(25), "end": day(35)}).json()[
        "id"
    ]
    assert [b["name"] for b in client.get("/api/plan/blocks").json()] == ["Autumn", "January", "Later"]

    # deleting a block keeps its workouts; deleting the whole plan takes the blocks too
    assert client.delete(f"/api/plan/blocks/{extra}").status_code == 200
    assert client.delete(f"/api/plan/blocks/{extra}").status_code == 404
    assert sum(len(wk["workouts"]) for wk in client.get("/api/plan?block=all").json()["weeks"]) == 5
    client.delete("/api/plan")
    assert client.get("/api/plan/blocks").json() == []


def test_running_goals_follow_the_training_plan(tmp_path):
    db = Database(tmp_path / "t.db")
    goal = {"id": 1, "sport_group": "run", "year": 2026, "metric": "distance", "target": 40000.0}
    week = lambda today, **f: stats.period_goal_progress(db, {**goal, "period": "week", **f}, today)  # noqa: E731
    db.upsert_activities([run(1, "2026-10-20", 7.9)])
    assert week(TODAY)["state"] == "behind" and week(TODAY)["training_plan"] is None  # even: 40 × 3/7
    db.add_workouts(
        [
            workout("2026-10-20", km=8),
            workout("2026-10-21", "strength", title="Strength", duration=1200),
            workout("2026-10-22", km=6),  # today
            workout("2026-10-24", "quality", km=5),
            workout("2026-10-25", "long", km=17),
        ]
    )
    g = week(TODAY)  # 36 km planned for a target of 40
    assert g["state"] == "on_track" and g["plan_today"] == 14000
    # today's run is due once there is one
    assert g["training_plan"] == {"due": 8000, "left": 28000, "short": 4100}
    assert week(date(2026, 10, 23), target=42000.0)["state"] == "close"  # Thursday missed: 14.5 % behind
    assert week(date(2026, 10, 25))["state"] == "behind"
    # a plan of more than the target is scaled down: 8 of 36 km are 4 of 18
    assert week(TODAY, target=18000.0)["training_plan"]["due"] == 4000
    # everything done as planned, still short on the last day: no "on track"
    db.upsert_activities([run(2, "2026-10-22", 6), run(3, "2026-10-24", 5), run(4, "2026-10-25", 17)])
    g = week(date(2026, 10, 25))
    assert g["state"] == "close" and g["training_plan"] == {"due": 40000, "left": 0, "short": 4100}
    # other sports and measures keep the even plan
    assert week(TODAY, metric="time")["training_plan"] is None
    assert week(TODAY, sport_group="all")["training_plan"] is None

    # a month: only this week has a plan, the other days get an even share of the target
    month = stats.period_goal_progress(db, {**goal, "period": "month", "target": 310000.0}, TODAY)
    assert month["plan_today"] == 18 * 10000 + 14000
    assert month["training_plan"]["short"] is None  # the plan does not say what the last week brings
    # a planned run without a distance: the plan cannot tell
    db.add_workouts([workout("2026-10-23")])
    assert week(TODAY)["training_plan"] is None
