import json
from datetime import date, datetime
from pathlib import Path

import pytest

from trailbook import demo, sports, stats
from trailbook.db import SCHEMA_VERSION, Database

I18N = Path(__file__).parent.parent / "trailbook" / "static" / "i18n"


def test_demo_is_deterministic_and_fake():
    a, b = demo.generate(end=date(2026, 1, 31)), demo.generate(end=date(2026, 1, 31))
    assert a == b and len(a) > 300
    assert all(x["source"] == "demo" and x["id"] >= demo.DEMO_ID_BASE for x in a)


def test_period_totals_and_year_comparison(tmp_path):
    db = Database(tmp_path / "t.db")

    def run(i, day, km):
        return {
            "id": i,
            "name": "r",
            "sport_type": "Run",
            "start_date": f"{day}T07:00:00Z",
            "start_date_local": f"{day}T09:00:00",
            "distance": km * 1000,
            "moving_time": 3000,
            "elapsed_time": 3100,
            "elevation_gain": 10,
            "source": "demo",
        }

    db.upsert_activities(
        [
            run(1, "2026-03-02", 10),
            run(2, "2026-03-04", 5),
            run(3, "2025-03-03", 8),
            {**run(4, "2026-03-03", 30), "sport_type": "Ride"},
        ]
    )
    d = stats.dashboard(db, "run", today=date(2026, 3, 4))
    assert d["week"]["current"]["count"] == 2 and d["week"]["current"]["distance"] == 15000
    assert d["month"]["previous_year"]["distance"] == 8000  # rides are not counted
    assert d["streak_weeks"] == 1
    assert len(d["weekly"]) == 12 and d["weekly"][-1]["distance"] == 15000


def test_translations_have_the_same_keys():
    en = json.loads((I18N / "en.json").read_text())
    pl = json.loads((I18N / "pl.json").read_text())
    assert en.keys() == pl.keys()


def test_sport_groups():
    assert sports.group_of("TrailRun") == "run" and sports.group_of("Hike") == "walk"
    assert sports.group_of("GravelRide") == "ride" and sports.group_of("Yoga") == "other"
    where, params = sports.sql_filter("other")
    assert where.startswith("sport_type NOT IN") and "Run" in params and "Swim" in params


def test_default_group_follows_activities(tmp_path):
    db = Database(tmp_path / "t.db")
    rides = [
        {
            "id": i,
            "name": "r",
            "sport_type": "Ride",
            "start_date": "2026-03-02T07:00:00Z",
            "start_date_local": "2026-03-02T09:00:00",
            "distance": 30000,
            "moving_time": 3600,
            "elapsed_time": 3700,
            "elevation_gain": 100,
            "source": "demo",
        }
        for i in range(3)
    ]
    db.upsert_activities([*rides, {**rides[0], "id": 99, "sport_type": "Run"}])
    assert stats.default_group(db) == "ride"
    assert stats.dashboard(db, today=date(2026, 3, 4))["week"]["current"]["distance"] == 90000
    db.set("default_group", "swim")  # no swims: falls back to the most frequent group
    assert stats.default_group(db) == "ride"


def test_dashboard_offers_only_groups_active_in_the_last_year(tmp_path):
    db = Database(tmp_path / "t.db")

    def act(i, sport, day):
        return {
            "id": i,
            "name": "a",
            "sport_type": sport,
            "start_date": f"{day}T07:00:00Z",
            "start_date_local": f"{day}T09:00:00",
            "distance": 1000,
            "moving_time": 600,
            "elapsed_time": 600,
            "elevation_gain": 0,
            "source": "demo",
        }

    db.upsert_activities(
        [act(1, "Run", "2026-03-01"), act(2, "Swim", "2024-06-01"), act(3, "Ride", "2025-03-05")]
    )
    d = stats.dashboard(db, today=date(2026, 3, 4))
    assert set(d["groups"]) == {"run", "ride"}  # the swim from 2024 is older than a year
    assert set(stats.activities(db)["groups"]) == {"run", "ride", "swim"}  # history keeps every group
    db.set("default_group", "swim")
    assert stats.dashboard(db, today=date(2026, 3, 4))["group"] == "run"
    # nothing in the last year at all: the dashboard still shows the history
    assert set(stats.dashboard(db, today=date(2030, 1, 1))["groups"]) == {"run", "ride", "swim"}


def test_period_summary_bounds_navigation_and_highlights(tmp_path):
    db = Database(tmp_path / "t.db")
    db.upsert_activities(demo.generate(end=date(2026, 10, 9)))
    today = date(2026, 10, 9)

    week = stats.period(db, "run", "week", today=today)
    assert (week["start"], week["end"]) == ("2026-10-05", "2026-10-11")
    assert len(week["buckets"]) == 7 and week["next_anchor"] is None and week["prev_anchor"] == "2026-09-28"

    march = stats.period(db, "run", "month", date(2026, 3, 15), today=today)
    assert (march["start"], march["end"], len(march["buckets"])) == ("2026-03-01", "2026-03-31", 31)
    assert march["next_anchor"] == "2026-04-01"
    assert march["current"]["count"] == len(march["items"]) == sum(b["count"] for b in march["buckets"])
    longest = max(march["items"], key=lambda a: a["distance"])
    assert march["highlights"]["longest"] == longest["id"]

    year = stats.period(db, "run", "year", today=today)
    assert len(year["buckets"]) == 12 and year["previous"]["count"] > 0
    everything = stats.period(db, "all", "all", today=today)
    assert everything["previous"] is None and everything["measure"] == "time"
    assert everything["current"]["count"] == sum(stats.group_counts(db).values())


def test_period_offers_only_groups_with_activities_in_it(tmp_path):
    db = Database(tmp_path / "t.db")

    def act(i, sport, day):
        return {
            "id": i,
            "name": "a",
            "sport_type": sport,
            "start_date": f"{day}T07:00:00Z",
            "start_date_local": f"{day}T09:00:00",
            "distance": 1000,
            "moving_time": 600,
            "elapsed_time": 600,
            "elevation_gain": 0,
            "source": "demo",
        }

    db.upsert_activities(
        [act(1, "Run", "2026-03-02"), act(2, "Swim", "2026-04-02"), act(3, "Ride", "2026-02-27")]
    )
    march = stats.period(db, "run", "month", date(2026, 3, 10), today=date(2026, 5, 1))
    assert march["groups"] == {"run": 1}
    empty = stats.period(db, "swim", "month", date(2026, 3, 10), today=date(2026, 5, 1))
    assert empty["groups"] == {"run": 1, "swim": 0}  # the viewed group stays, even with nothing in it


def test_period_comparisons_ytd_mtd_and_full_periods(tmp_path):
    db = Database(tmp_path / "t.db")

    def run(i, day):
        return {
            "id": i,
            "name": "r",
            "sport_type": "Run",
            "start_date": f"{day}T07:00:00Z",
            "start_date_local": f"{day}T09:00:00",
            "distance": 1000,
            "moving_time": 300,
            "elapsed_time": 300,
            "elevation_gain": 0,
            "source": "demo",
        }

    days = [
        "2024-12-31",
        "2025-02-28",
        "2025-03-01",
        "2025-03-03",
        "2025-03-31",
        "2025-10-05",
        "2025-10-20",
        "2026-09-05",
        "2026-09-20",
        "2026-10-05",
    ]
    db.upsert_activities([run(i, d) for i, d in enumerate(days)])
    today = date(2026, 10, 9)

    # finished month: the whole February, not "31 days from 1 February" (which would reach into March)
    march = stats.period(db, "run", "month", date(2025, 3, 15), today=today)
    assert march["current"]["count"] == 3 and march["previous"]["count"] == 1

    # finished year: all of 2024 including 31 December (2024 is a leap year)
    y2025 = stats.period(db, "run", "year", date(2025, 6, 1), today=today)
    assert y2025["previous"]["count"] == 1 and y2025["previous_year"]["count"] == 1

    # running month (MTD): 1–9 October 2026 vs 1–9 September 2026 and 1–9 October 2025
    october = stats.period(db, "run", "month", today=today)
    assert october["current"]["count"] == 1
    assert october["previous"]["count"] == 1  # 5 Sep counts, 20 Sep does not
    assert october["previous_year"]["count"] == 1  # 5 Oct 2025 counts, 20 Oct 2025 does not

    # running year (YTD): up to 9 October in both years
    year = stats.period(db, "run", "year", today=today)
    assert year["previous"]["count"] == year["previous_year"]["count"] == 5


def test_records_by_distance(tmp_path):
    db = Database(tmp_path / "t.db")

    def run(i, day, meters, elapsed, moving=None, sport="Run"):
        return {
            "id": i,
            "name": f"r{i}",
            "sport_type": sport,
            "start_date": f"{day}T07:00:00Z",
            "start_date_local": f"{day}T09:00:00",
            "distance": meters,
            "moving_time": moving or elapsed,
            "elapsed_time": elapsed,
            "elevation_gain": 0,
            "source": "demo",
        }

    db.upsert_activities(
        [
            run(1, "2024-05-04", 5030, 1500),  # 5k, 2024
            run(2, "2025-05-03", 4990, 1380),  # 5k, fastest ever
            run(3, "2026-05-02", 5100, 1450),  # 5k, best of the last 12 months
            run(4, "2026-06-01", 5600, 1300),  # 5.6 km: outside the 5k range
            run(5, "2026-03-01", 42700, 15000, 13800),  # marathon: elapsed counts, not moving time
            run(6, "2026-03-08", 42300, 14000, 14000),
            run(7, "2026-04-01", 106500, 52000),  # an ultra a bit longer than 100 km
            run(8, "2026-04-02", 5000, 900, sport="Ride"),  # rides are not running records
        ]
    )
    recs = {r["key"]: r for r in stats.records(db, today=date(2026, 10, 10))}
    assert set(recs) == {"5k", "marathon", "100k"}  # distances without runs are left out
    five = recs["5k"]
    assert five["count"] == 3 and five["best"]["id"] == 2 and five["best_recent"]["id"] == 3
    assert [r["id"] for r in five["per_year"]] == [3, 2, 1]
    assert [r["id"] for r in five["top"]] == [2, 3, 1]
    assert recs["marathon"]["best"]["id"] == 6  # 14000 s elapsed beats 15000 s elapsed (13800 moving)
    assert recs["100k"]["count"] == 1


def test_calendar_days(tmp_path):
    db = Database(tmp_path / "t.db")

    def act(i, sport, day, meters, seconds):
        return {
            "id": i,
            "name": "a",
            "sport_type": sport,
            "start_date": f"{day}T07:00:00Z",
            "start_date_local": f"{day}T09:00:00",
            "distance": meters,
            "moving_time": seconds,
            "elapsed_time": seconds,
            "elevation_gain": 0,
            "source": "demo",
        }

    db.upsert_activities(
        [
            act(1, "Run", "2026-03-02", 5000, 1500),
            act(2, "Run", "2026-03-02", 3000, 900),
            act(3, "Ride", "2026-03-03", 20000, 3600),
            act(4, "Run", "2026-02-28", 4000, 1200),
        ]
    )
    cal = stats.calendar(db, "run", date(2026, 3, 1), date(2026, 3, 31))
    assert cal["days"] == {"2026-03-02": {"n": 2, "d": 8000, "t": 2400}}  # rides and February left out
    assert stats.calendar(db, "all", date(2026, 3, 1), date(2026, 3, 31))["measure"] == "time"


def test_year_review(tmp_path):
    db = Database(tmp_path / "t.db")

    def act(i, sport, when, meters, seconds, elev=0):
        return {
            "id": i,
            "name": f"a{i}",
            "sport_type": sport,
            "start_date": f"{when}Z",
            "start_date_local": when,
            "distance": meters,
            "moving_time": seconds,
            "elapsed_time": seconds,
            "elevation_gain": elev,
            "source": "demo",
        }

    db.upsert_activities(
        [
            act(1, "Run", "2025-03-01T08:00:00", 5000, 1400),  # Saturday morning, 5k PB
            act(2, "Run", "2025-03-02T19:00:00", 21300, 7000, 300),  # Sunday evening
            act(3, "Run", "2025-03-03T13:00:00", 10000, 3000),  # Monday afternoon: 3 days in a row
            act(4, "Walk", "2025-07-05T08:30:00", 4000, 3000, 50),
            act(5, "WeightTraining", "2025-07-07T18:00:00", 0, 3600),
            act(6, "Run", "2024-05-04T09:00:00", 5000, 1500),  # 2024: slower 5k, previous year
        ]
    )
    y = stats.year_review(db, 2025, today=date(2026, 1, 10))
    assert y["total"]["count"] == 5 and y["previous"]["count"] == 1 and y["running"] is False
    assert y["active_days"] == 5 and y["best_streak"] == 3 and y["days_in_period"] == 365
    assert set(y["by_group"]) == {"run", "walk", "other"} and y["by_group"]["run"]["count"] == 3
    assert y["months"][2]["count"] == 3 and y["weekdays"][5] == 2  # March; Saturdays
    assert y["parts_of_day"] == {"morning": 2, "afternoon": 1, "evening": 2, "night": 0}
    assert y["longest"]["id"] == 2 and y["longest_time"]["id"] == 2 and y["highest"]["id"] == 2
    recs = {r["key"]: r for r in y["records"]}
    assert recs["5k"]["personal_best"] is True and recs["half"]["run"]["id"] == 2
    assert y["years"] == [2025, 2024]
    everything = stats.year_review(db, None, today=date(2026, 1, 10))  # the whole history
    assert everything["total"]["count"] == 6 and everything["previous"] is None
    assert everything["start"] == "2024-05-04" and [x["year"] for x in everything["per_year"]] == [
        2024,
        2025,
        2026,
    ]
    assert all(r["personal_best"] for r in everything["records"]) and everything["records"][0]["count"] == 2
    running = stats.year_review(db, 2025, today=date(2025, 3, 2))  # still running: to the same day
    assert running["running"] and running["total"]["count"] == 2 and running["days_in_period"] == 61
    walks = stats.year_review(db, 2025, today=date(2026, 1, 10), group="walk")  # one sport group
    assert walks["group"] == "walk" and walks["total"]["count"] == 1 and walks["previous"]["count"] == 0
    assert walks["groups"] == {"run": 3, "walk": 1, "ride": 0, "swim": 0, "other": 1}
    assert walks["by_sport"] == {
        "Walk": {"count": 1, "distance": 4000, "moving_time": 3000, "elevation_gain": 50}
    }
    assert walks["records"] == [] and walks["longest"]["id"] == 4 and walks["active_days"] == 1
    runs = stats.year_review(db, None, today=date(2026, 1, 10), group="run")
    assert runs["total"]["count"] == 4 and runs["records"] and set(runs["by_sport"]) == {"Run"}
    assert stats.year_review(db, 2025, today=date(2026, 1, 10))["by_sport"] == {}


def _run(i, day, meters, seconds, hr=None, sport="Run"):
    return {
        "id": i,
        "name": f"r{i}",
        "sport_type": sport,
        "start_date": f"{day}T07:00:00Z",
        "start_date_local": f"{day}T09:00:00",
        "distance": meters,
        "moving_time": seconds,
        "elapsed_time": seconds,
        "elevation_gain": 10,
        "average_heartrate": hr,
        "source": "demo",
    }


def test_races_and_preparation(tmp_path):
    db = Database(tmp_path / "t.db")
    db.upsert_activities(
        [
            _run(1, "2026-03-01", 20000, 7200),  # 5 weeks before the race (week -5)
            _run(2, "2026-03-22", 30000, 10800),  # week -2: the longest run
            _run(3, "2026-03-28", 8000, 2600),  # week -1
            _run(4, "2026-04-04", 42500, 15000),  # the race itself
            _run(5, "2026-03-25", 50000, 7200, sport="Ride"),  # rides do not count
        ]
    )
    race_id = db.add_race("City Marathon", "2026-04-04", 42500, activity_id=4)
    planned = db.add_race("Next one", "2026-06-01", 21097.5)
    db.add_race(
        "City Marathon (renamed)", "2026-04-04", 42500, activity_id=4
    )  # same activity: no second race
    assert len(db.races()) == 2
    listed = stats.races(db, today=date(2026, 4, 10))
    assert [r["id"] for r in listed] == [planned, race_id]  # upcoming first
    assert listed[0]["days_to_go"] == 52 and listed[1]["activity"]["id"] == 4

    prep = stats.race_prep(db, race_id, weeks=6, today=date(2026, 4, 10))
    weeks = {w["week"]: w for w in prep["weeks"]}
    assert len(prep["weeks"]) == 6 and weeks[-1]["start"] == "2026-03-28" and weeks[-1]["end"] == "2026-04-03"
    assert weeks[-2]["distance"] == 30000 and weeks[-5]["distance"] == 20000 and weeks[-1]["runs"] == 1
    s = prep["summary"]
    assert s["distance"] == 58000 and s["longest"]["id"] == 2 and s["peak_week"]["week"] == -2
    assert s["taper"] == pytest.approx(1 - (30000 + 8000) / 2 / 30000)

    future = stats.race_prep(db, planned, weeks=12, today=date(2026, 4, 10))
    assert any(w["future"] for w in future["weeks"]) and future["summary"]["taper"] is None
    db.delete_race(planned)
    assert len(db.races()) == 1


def test_form_efficiency(tmp_path):
    db = Database(tmp_path / "t.db")
    db.upsert_activities(
        [
            _run(1, "2025-10-01", 10000, 3300, hr=150),  # a year ago: 5:30/km at 150 bpm
            _run(2, "2026-09-20", 10000, 3000, hr=150),  # now: 5:00/km at 150 bpm
            _run(3, "2026-09-25", 10000, 3000, hr=150),
            _run(4, "2026-09-28", 10000, 2000, sport="TrailRun", hr=150),  # trail: not counted
            _run(5, "2026-09-29", 2000, 600, hr=150),  # too short
            _run(6, "2026-09-30", 10000, 3000),  # no heart rate
        ]
    )
    f = stats.form(db, today=date(2026, 10, 1))
    assert f["runs"] == 3
    assert f["now"]["runs"] == 2 and f["now"]["pace_at_hr"] == pytest.approx(300)
    assert f["year_ago"]["pace_at_hr"] == pytest.approx(330)
    assert [m["month"] for m in f["monthly"]] == ["2025-10", "2026-09"] and len(f["recent"]) == 2


def test_upgrade_from_schema_1(tmp_path):
    path = tmp_path / "old.db"
    db = Database(path)
    db.upsert_activities([_run(1, "2026-01-01", 5000, 1500)])
    with db.connect() as conn:  # make it look like a database created by Trailbook 0.5
        conn.execute("DROP TABLE races")
        conn.execute("PRAGMA user_version = 1")
    upgraded = Database(path)
    assert upgraded.activity_count() == 1 and upgraded.races() == []
    with upgraded.connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        indexes = {r[1] for r in conn.execute("PRAGMA index_list(activities)")}
    assert "idx_activities_source" in indexes  # schema 3


def test_long_preparation_for_an_ultra(tmp_path):
    db = Database(tmp_path / "t.db")
    race_id = db.add_race("Ultra", "2027-04-17", 103000)
    assert len(stats.race_prep(db, race_id, weeks=30, today=date(2026, 10, 10))["weeks"]) == 30
    assert len(stats.race_prep(db, race_id, weeks=99, today=date(2026, 10, 10))["weeks"]) == 52


def test_yearly_goal_progress(tmp_path):
    db = Database(tmp_path / "t.db")
    weekly = ["2026-09-26", "2026-09-19", "2026-09-12", "2026-09-05", "2026-08-29", "2026-08-22"]
    db.upsert_activities(
        [
            _run(1, "2025-03-01", 60000, 21600),
            _run(2, "2025-11-01", 40000, 14400),
            _run(3, "2026-01-10", 50000, 18000),
            _run(4, "2026-10-03", 100000, 50000),  # a 100 km race last week
            _run(5, "2026-10-10", 5000, 1500),  # this week (Monday 5 October)
            *[_run(10 + i, day, 10000, 3000) for i, day in enumerate(weekly)],
            _run(30, "2026-10-01", 9000, 3600, sport="Walk"),  # another group
        ]
    )
    today = date(2026, 10, 11)  # a Sunday, day 284 of 365
    fixed = stats.goal_progress(
        db,
        {
            "id": 1,
            "sport_group": "run",
            "year": 2026,
            "metric": "distance",
            "target": 400000,
            "beat_year": None,
        },
        today,
    )
    assert fixed["done"] == 215000 and fixed["day"] == 283 and fixed["remaining_days"] == 81
    assert fixed["plan_today"] == pytest.approx(400000 * 284 / 365)
    assert fixed["need_per_week"] == pytest.approx(185000 * 7 / 82)  # today still counts
    assert (
        fixed["week_pace"] == 10000
    )  # median of [5, 100, 10, 10, 10, 10, 10, 10] km: the race does not count
    assert fixed["projection"] == pytest.approx(215000 + 10000 * 81 / 7)
    assert fixed["state"] == "behind"  # projection 331 km < 90 % of 400 km
    assert fixed["week_done"] == 5000 and fixed["week_need"] == pytest.approx(190000 * 7 / 88)
    assert len(fixed["cumulative"]) == 284 and fixed["cumulative"][-1] == 215000 and fixed["beat"] is None

    beat = stats.goal_progress(
        db,
        {
            "id": 2,
            "sport_group": "run",
            "year": 2026,
            "metric": "distance",
            "target": None,
            "beat_year": 2025,
        },
        today,
    )
    assert beat["target"] == 100000 and beat["state"] == "done" and beat["beat_today"] == 60000
    assert len(beat["beat"]) == 365

    close = stats.goal_progress(db, {**fixed, "target": 350000}, today)
    assert close["state"] == "close"  # 331 km is within 90 % of 350 km
    assert stats.goal_progress(db, {**fixed, "target": 320000}, today)["state"] == "on_track"
    hours = stats.goal_progress(db, {**fixed, "metric": "time", "target": 3600 * 30}, today)
    assert hours["done"] == 18000 + 50000 + 1500 + 6 * 3000

    past = stats.goal_progress(db, {**fixed, "year": 2025, "target": 150000}, today)
    assert past["state"] == "missed" and past["remaining_days"] == 0 and past["need_per_week"] is None
    assert past["week_done"] == 0  # a past year has no "this week"
    # the last day of the year is not lost yet: what is left can still be run today
    new_years_eve = stats.goal_progress(db, {**fixed, "target": 220000}, date(2026, 12, 31))
    assert new_years_eve["state"] != "missed" and new_years_eve["open"]
    assert new_years_eve["need_per_week"] == pytest.approx((220000 - new_years_eve["done"]) * 7)
    future = stats.goal_progress(db, {**fixed, "year": 2027}, today)
    assert future["done"] == 0 and future["day"] == -1 and future["cumulative"] == []
    assert future["state"] == "upcoming"  # no verdict before the year begins

    totals = stats.year_totals(db)
    assert totals["run"][2025]["distance"] == 100000 and totals["all"][2026]["distance"] == 224000
    assert totals["walk"][2026]["distance"] == 9000 and 2025 not in totals["walk"]


def test_training_load_last_7_days_against_the_usual_week(tmp_path):
    db = Database(tmp_path / "t.db")
    today = date(2026, 10, 13)
    # base: 4 weeks before the last 7 days (9.09–6.10), 40 km and 400 m of climbing a week
    base = [
        {**_run(i, f"2026-09-{d:02d}", 20000, 7200), "elevation_gain": 200}
        for i, d in enumerate((15, 18, 22, 25, 29), 1)
    ] + [
        {**_run(10 + i, f"2026-10-{d:02d}", 20000, 7200), "elevation_gain": 200}
        for i, d in enumerate((2, 6), 1)
    ]
    base.append({**_run(20, "2026-09-09", 20000, 7200), "elevation_gain": 200})  # first base day
    base.append(_run(21, "2026-09-08", 90000, 30000))  # one day too early: not in the base
    db.upsert_activities(base)
    assert stats.load(db, "run", today)["base"]["distance"] == 40000  # 8 × 20 km / 4 weeks

    # last 7 days (7.10–13.10): 44 km, but with 1 000 m of climbing
    db.upsert_activities(
        [
            {**_run(30, "2026-10-07", 22000, 8000), "elevation_gain": 500},
            {**_run(31, "2026-10-13", 22000, 8000), "elevation_gain": 500},
        ]
    )
    d = stats.load(db, "run", today)
    assert d["recent"]["distance"] == 44000 and d["ratios"]["distance"] == pytest.approx(1.1)
    assert d["ratios"]["elevation_gain"] == pytest.approx(2.5)
    assert d["lead"] == "elevation_gain" and d["state"] == "high"  # the climbing decides
    assert stats.dashboard(db, "run", today)["load"]["state"] == "high"

    # a rolling window: a day later 7.10 drops out of the last 7 days
    assert stats.load(db, "run", date(2026, 10, 14))["recent"]["distance"] == 22000
    # time groups compare time, with no elevation
    assert set(stats.load(db, "all", today)["ratios"]) == {"moving_time"}
    # too few activities in the base weeks: no comparison
    assert stats.load(db, "walk", today) is None


def test_training_load_states():
    assert [stats._load_state(x) for x in (1.6, 1.5, 1.35, 1.0, 0.8, 0.5)] == [
        "high",
        "high",
        "rising",
        "steady",
        "steady",
        "lower",
    ]


def test_recovery_after_a_race(tmp_path):
    db = Database(tmp_path / "t.db")
    db.upsert_activities(
        [
            _run(1, "2026-10-03", 106500, 80000),  # the race
            _run(2, "2026-10-03", 2000, 700),  # a cool-down the same day: not the first run after
            _run(3, "2026-10-09", 6000, 2400),  # 6 days later
            _run(4, "2026-10-11", 10000, 3600),  # week +2
            _run(5, "2026-10-08", 30000, 9000, sport="Ride"),  # rides do not count
        ]
    )
    race_id = db.add_race("Bison", "2026-10-03", 106500, activity_id=1)
    r = stats.race_prep(db, race_id, weeks=8, today=date(2026, 10, 13))["recovery"]
    assert r["first_run"]["id"] == 3 and r["days_to_first_run"] == 6 and r["days_since"] == 10
    assert [w["week"] for w in r["weeks"]] == [1, 2]  # week +3 has not started yet
    assert r["weeks"][0]["start"] == "2026-10-04" and r["weeks"][0]["distance"] == 6000
    assert r["weeks"][1]["distance"] == 10000 and r["weeks"][1]["partial"]
    assert not r["weeks"][0]["partial"]

    planned = db.add_race("Next", "2026-11-20", 50000)
    assert stats.race_prep(db, planned, today=date(2026, 10, 13))["recovery"] is None
    # the day of the race: nothing to show yet
    assert stats.race_prep(db, race_id, today=date(2026, 10, 3))["recovery"] is None


def test_month_to_date_against_the_previous_month(tmp_path):
    db = Database(tmp_path / "t.db")
    db.upsert_activities(
        [
            _run(1, "2026-09-05", 10000, 3600),
            _run(2, "2026-09-13", 8000, 3000),  # the same day of the month as today: counts
            _run(3, "2026-09-14", 30000, 9000),  # after it: not in the comparison
            _run(4, "2026-10-02", 12000, 4000),
        ]
    )
    m = stats.dashboard(db, "run", today=date(2026, 10, 13))["month"]
    assert m["current"]["distance"] == 12000 and m["previous_month"]["distance"] == 18000
    assert m["previous_month_start"] == "2026-09-01"
    # 31 October: September has 30 days, so the whole of it
    m = stats.dashboard(db, "run", today=date(2026, 10, 31))["month"]
    assert m["previous_month"]["distance"] == 48000
    # January compares with December of the year before
    assert stats.dashboard(db, "run", today=date(2027, 1, 5))["month"]["previous_month_start"] == "2026-12-01"


def test_weekly_and_monthly_goal_progress(tmp_path):
    db = Database(tmp_path / "t.db")
    walk = lambda i, day, km: _run(i, day, km * 1000, km * 720, sport="Walk")  # noqa: E731
    db.upsert_activities(
        [
            walk(1, "2026-11-23", 3),  # this week: Monday 23 November
            walk(2, "2026-11-24", 2),
            walk(3, "2026-11-17", 10),  # last week: hit
            walk(4, "2026-11-12", 6),  # the week before: missed
            walk(5, "2026-10-05", 40),
            _run(6, "2026-11-24", 8000, 2400),  # another group
        ]
    )
    today = date(2026, 11, 25)  # a Wednesday
    goal = {"id": 1, "sport_group": "walk", "year": 2026, "metric": "distance", "target": 10000.0}
    week = stats.period_goal_progress(db, {**goal, "period": "week", "beat_year": None}, today)
    assert week["start"] == "2026-11-23" and week["end"] == "2026-11-29" and week["day"] == 2
    assert week["done"] == 5000 and week["days_done"] == [3000, 2000, 0]
    assert week["plan_today"] == pytest.approx(10000 * 3 / 7) and week["state"] == "on_track"
    assert week["need_per_day"] == pytest.approx(5000 / 5) and week["remaining_days"] == 4
    assert len(week["history"]) == 8 and week["history"][-1] == {
        "start": "2026-11-16",
        "done": 10000,
        "target": 10000,
        "hit": True,
    }
    assert (
        week["history"][-2]["done"] == 6000 and week["hits"] == 2 and week["streak"] == 1
    )  # 5 Oct week hit too
    # set on 18 November: the hit weeks before it are shown but not counted
    set_late = stats.period_goal_progress(
        db, {**goal, "period": "week", "beat_year": None, "created": "2026-11-18"}, today
    )
    assert set_late["history"][-1].get("before_goal") is None and set_late["history"][-2]["before_goal"]
    assert set_late["hits"] == 1 and set_late["streak"] == 1
    set_today = stats.period_goal_progress(
        db, {**goal, "period": "week", "beat_year": None, "created": "2026-11-25"}, today
    )
    assert set_today["hits"] == 0 and set_today["streak"] == 0  # last week's 10 km was before the goal
    behind = stats.period_goal_progress(db, {**week, "target": 20000.0}, today)
    assert behind["state"] == "behind"  # 5 km < 20 × 2/7
    close = stats.period_goal_progress(db, {**week, "target": 14000.0}, today)
    assert close["state"] == "close"  # 5 km < 6 km planned by tonight, ≥ 4 km by last night

    month = stats.period_goal_progress(db, {**goal, "period": "month", "target": 5000.0}, today)
    assert month["start"] == "2026-11-01" and month["end"] == "2026-11-30" and month["days"] == 30
    assert month["done"] == 21000 and month["state"] == "done" and month["need_per_day"] == 0
    assert [h["start"] for h in month["history"]][-2:] == ["2026-09-01", "2026-10-01"]
    assert month["history"][-1]["done"] == 40000 and month["streak"] == 2  # October and November
    hours = stats.period_goal_progress(
        db, {**goal, "period": "month", "metric": "time", "target": 3600.0}, today
    )
    assert hours["done"] == 21 * 720
    december = stats.period_goal_progress(db, {**goal, "period": "month"}, date(2026, 12, 31))
    assert december["start"] == "2026-12-01" and december["days"] == 31 and december["remaining_days"] == 0


def test_period_goal_changes_keep_the_targets_periods_had(tmp_path):
    db = Database(tmp_path / "t.db")
    walk = lambda i, day, km: _run(i, day, km * 1000, km * 720, sport="Walk")  # noqa: E731
    db.upsert_activities(
        [
            walk(1, "2026-11-30", 16),  # this week: Monday 30 November
            walk(2, "2026-11-23", 18),  # last week
            walk(3, "2026-11-16", 22),
        ]
    )
    today = date(2026, 12, 2)
    goal_id = db.add_goal("walk", 2026, "distance", 20000.0, None, "week")
    progress = lambda: stats.period_goal_progress(  # noqa: E731
        db, next(g for g in db.goals() if g["id"] == goal_id), today
    )
    assert progress()["target"] == 20000 and progress()["history"][-1]["hit"] is False

    # 15 km from this week on: last weeks keep 20 km, this one is done
    db.change_goal(goal_id, "2026-11-30", False, {"mode": "fixed", "target": 15000.0})
    g = progress()
    assert g["target"] == 15000 and g["state"] == "done" and g["rule"]["start"] == "2026-11-30"
    assert [h["target"] for h in g["history"][-2:]] == [20000, 20000]
    assert [h["hit"] for h in g["history"][-2:]] == [True, False]

    # 25 km from next week: shown as upcoming, this week unchanged
    later = db.change_goal(goal_id, "2026-12-07", False, {"mode": "fixed", "target": 25000.0})
    g = progress()
    assert g["target"] == 15000 and g["upcoming"]["target"] == 25000 and g["upcoming"]["id"] == later
    assert stats.period_goal_progress(db, db.goals()[0], date(2026, 12, 8))["target"] == 25000

    # this week only: 12 km, usually 15; a change from this week on replaces both
    db.change_goal(goal_id, "2026-11-30", True, {"mode": "fixed", "target": 12000.0})
    g = progress()
    assert g["target"] == 12000 and g["usual"] == 15000 and g["only"]["target"] == 12000
    assert stats.period_goal_progress(db, db.goals()[0], date(2026, 12, 8))["target"] == 25000
    db.change_goal(goal_id, "2026-11-30", False, {"mode": "fixed", "target": 17000.0})
    g = progress()
    assert g["target"] == 17000 and g["only"] is None and g["upcoming"] is None and g["state"] == "on_track"

    # taking back a change for this week brings back the first target; the first one stays
    assert db.undo_goal_change(goal_id, g["rule"]["id"], "2026-11-30")
    assert progress()["target"] == 20000
    first = db.goals()[0]["changes"][0]["id"]
    assert not db.undo_goal_change(goal_id, first, "2026-11-30")
    db.delete_goal(goal_id)
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM goal_changes").fetchone()[0] == 0


def test_auto_period_goal_follows_the_periods_before(tmp_path):
    db = Database(tmp_path / "t.db")
    walk = lambda i, day, km: _run(i, day, km * 1000, km * 720, sport="Walk")  # noqa: E731
    db.upsert_activities(
        [
            walk(1, "2026-11-23", 20),  # the 4 weeks before 30 November: 20, 18, 0, 22 → mean 15
            walk(2, "2026-11-16", 18),
            walk(3, "2026-11-02", 22),
            walk(4, "2026-11-30", 5),
        ]
    )
    rule = {"mode": "auto", "increase": 10.0, "min_target": 5000.0, "max_target": None}
    goal_id = db.add_goal("walk", 2026, "distance", None, None, "week", rule)
    goal = db.goals()[0]
    g = stats.period_goal_progress(db, goal, date(2026, 12, 2))
    assert g["auto_base"] == 15000 and g["target"] == 16500  # 15 km + 10 %, by 0.5 km
    assert g["rule"]["mode"] == "auto" and g["auto_periods"] == 4
    week_23 = g["history"][-1]  # 18, 0, 22, 0 before it → 10 km + 10 % = 11 km: hit with 20
    assert week_23["target"] == 11000 and week_23["hit"]
    assert g["history"][0]["target"] == 5000  # nothing before: the minimum
    capped = {**goal, "changes": [{**goal["changes"][0], "max_target": 12000.0}]}
    assert stats.period_goal_progress(db, capped, date(2026, 12, 2))["target"] == 12000
    # one week with a fixed target, then auto again
    db.change_goal(goal_id, "2026-11-30", True, {"mode": "fixed", "target": 8000.0})
    g = stats.period_goal_progress(db, db.goals()[0], date(2026, 12, 2))
    assert g["target"] == 8000 and g["usual"] == 16500


def test_upgrade_keeps_weekly_goal_targets(tmp_path):
    path = tmp_path / "old.db"
    db = Database(path)
    goal_id = db.add_goal("run", 2026, "distance", 20000.0, None, "week")
    year_id = db.add_goal("run", 2026, "distance", 1e6, None)
    with db.connect() as conn:  # as before schema 9
        conn.execute("DROP TABLE goal_changes")
        conn.execute("PRAGMA user_version = 8")
    goals = {g["id"]: g for g in Database(path).goals()}
    assert [(c["mode"], c["target"], c["start"]) for c in goals[goal_id]["changes"]] == [
        ("fixed", 20000.0, None)
    ]
    assert "changes" not in goals[year_id]


def test_weight_trend_and_changes(tmp_path):
    db = Database(tmp_path / "t.db")
    assert stats.weight(db)["latest"] is None
    row = lambda i, day, kg, hour=5: {  # noqa: E731
        "id": i,
        "date": day,
        "time": int(date.fromisoformat(day).toordinal() * 86400000 + hour * 3600000),
        "weight": kg,
    }
    db.replace_weights(
        "0000-00-00",
        [
            row(1, "2026-10-01", 80.0),
            row(2, "2026-10-20", 79.0),
            row(3, "2026-11-10", 78.0),
            row(4, "2026-11-14", 77.0),
            row(5, "2026-11-17", 76.0),  # the last of the day counts
            row(6, "2026-11-17", 76.6, hour=20),
        ],
    )
    w = stats.weight(db, 90, date(2026, 11, 20))
    assert [d["date"] for d in w["days"]] == [
        "2026-10-01",
        "2026-10-20",
        "2026-11-10",
        "2026-11-14",
        "2026-11-17",
    ]
    assert w["latest"]["weight"] == 76.6 and w["count"] == 5 and w["first"] == "2026-10-01"
    assert w["days"][-1]["trend"] == pytest.approx((77.0 + 76.6) / 2)  # 14 and 17 Nov are within 7 days
    assert w["change_7"] == pytest.approx(76.8 - 78.0)  # vs the trend on 10 Nov
    assert w["change_30"] == pytest.approx(76.8 - 80.0)  # 20 Oct is less than 30 days back: 1 Oct
    assert [d["date"] for d in stats.weight(db, 30, date(2026, 11, 20))["days"]] == [
        "2026-11-10",
        "2026-11-14",
        "2026-11-17",
    ]
    assert len(stats.weight(db, None, date(2026, 11, 20))["days"]) == 5
    assert db.replace_weights("2026-11-01", [row(4, "2026-11-14", 77.0)]) == 0  # 10 and 17 Nov deleted
    assert [r["date"] for r in db.weights()] == ["2026-10-01", "2026-10-20", "2026-11-14"]


def test_weight_goal(tmp_path):
    today = date(2026, 11, 25)
    day = lambda n: date.fromordinal(today.toordinal() - n).isoformat()  # noqa: E731
    days = [
        {"date": day(56), "trend": 90.0},
        {"date": day(28), "trend": 89.5},
        {"date": day(14), "trend": 89.0},
        {"date": day(0), "trend": 88.5},
    ]
    assert stats.weight_goal(None, days, today) is None
    assert stats.weight_goal({"target": 80, "by": None, "since": day(0)}, [], today)["state"] == "no_data"

    # set 28 days ago at 89.5, to 80 in 28 + 140 days
    goal = {"target": 80.0, "by": day(-140), "since": day(28)}
    g = stats.weight_goal(goal, days, today)
    assert g["start"] == 89.5 and g["current"] == 88.5 and g["left"] == 8.5
    assert g["done_pct"] == pytest.approx(100 / 9.5)
    assert g["pace"] == pytest.approx(-0.25)  # 1 kg down in 28 days
    assert g["need_per_week"] == pytest.approx(8.5 / 20, abs=0.01)
    assert g["planned_today"] == pytest.approx(89.5 - 9.5 * 28 / 168, abs=0.01)
    assert g["state"] == "behind"  # 88.5 vs about 87.9 planned
    assert g["eta"] == date.fromordinal(today.toordinal() + round(8.5 / 0.25 * 7)).isoformat()
    assert stats.weight_goal({**goal, "target": 86.0}, days, today)["state"] == "on_track"
    assert stats.weight_goal({**goal, "target": 89.0}, days, today)["state"] == "done"
    assert stats.weight_goal({**goal, "by": None}, days, today)["state"] == "on_track"  # going the right way
    gain = stats.weight_goal({"target": 92.0, "by": None, "since": day(28)}, days, today)
    assert gain["left"] == 3.5 and gain["state"] == "in_progress" and gain["eta"] is None


def test_recap_of_a_year(tmp_path):
    db = Database(tmp_path / "t.db")
    db.upsert_activities(
        [
            _run(1, "2025-03-02", 10000, 3000),
            _run(2, "2025-03-03", 21100, 6600),
            _run(3, "2025-07-10", 5000, 1500),
            _run(4, "2024-05-05", 8000, 2400),
            _run(5, "2025-04-01", 3000, 1800, sport="Walk"),
        ]
    )
    db.add_goal("run", 2025, "distance", 30000.0, None)
    db.add_goal("run", 2026, "distance", 1e6, None)  # another year
    weekly = db.add_goal("run", 2025, "distance", 10000.0, None, "week")
    with db.connect() as conn:  # set at the start of March 2025
        conn.execute("UPDATE goals SET created = '2025-03-01' WHERE id = ?", (weekly,))
    r = stats.recap(db, 2025, today=date(2026, 1, 10))
    assert not r["running"] and r["total"]["count"] == 4 and r["previous"]["count"] == 1
    assert r["active_dates"] == ["2025-03-02", "2025-03-03", "2025-04-01", "2025-07-10"]
    assert r["goals"] == [
        {
            "sport_group": "run",
            "metric": "distance",
            "target": 30000.0,
            "beat_year": None,
            "done": 36100.0,
            "state": "done",
        }
    ]
    # weeks from the one of 1 March (Monday 24 February) to the last one starting in 2025
    week = r["period_goals"][0]
    assert (
        week["period"] == "week" and week["count"] == 45 and week["hits"] == 2
    )  # Sunday 2 and Monday 3 March
    assert r["races"] == [] and r["routes"] == [] and r["courses"]["favourite"] is None
    walk = stats.recap(db, 2025, "walk", today=date(2026, 1, 10))
    assert walk["total"]["count"] == 1 and walk["goals"] == [] and walk["period_goals"] == []
    # while the year runs, the current week counts once it is hit
    # the week of 29 December 2025 is in the 2025 recap only, not again in 2026
    next_year = stats.recap(db, 2026, today=date(2026, 1, 10))
    assert next_year["period_goals"] == []  # the week of 5 January is still running and not hit
    running = stats.recap(db, 2025, today=date(2025, 3, 4))
    assert running["running"] and running["period_goals"][0] == {**week, "hits": 2, "count": 2}


def test_recap_of_chosen_sports(tmp_path):
    db = Database(tmp_path / "t.db")
    db.upsert_activities(
        [
            _run(1, "2025-03-02", 10000, 3000),
            _run(2, "2025-03-03", 30000, 4000, sport="Ride"),
            _run(3, "2025-03-04", 5000, 3600, sport="Walk"),
            _run(4, "2025-03-05", 0, 3600, sport="Yoga"),
        ]
    )
    db.add_goal("walk", 2025, "distance", 1000.0, None)
    db.add_goal("all", 2025, "distance", 1000.0, None)
    assert sports.selection("ride,run") == "run,ride" and sports.selection("run") == "run"
    assert sports.selection("run,walk,ride,swim,other") == "all" and sports.selection("run,bogus") is None
    assert sports.selection("") is None and sports.selection("all,run") == "all"
    r = stats.recap(db, 2025, "run,ride", today=date(2026, 1, 1))
    assert r["total"]["count"] == 2 and r["total"]["distance"] == 40000
    assert set(r["by_group"]) == {"run", "ride"} and r["by_sport"] == {} and r["goals"] == []
    assert r["active_dates"] == ["2025-03-02", "2025-03-03"]
    assert [g["sport_group"] for g in stats.recap(db, 2025, today=date(2026, 1, 1))["goals"]] == [
        "walk",
        "all",
    ]
    assert stats.recap(db, 2025, "walk,other", today=date(2026, 1, 1))["total"]["count"] == 2


def test_automatic_goal_rounds_halves_up():
    assert stats._round_half_up(11250, 500) == 11500
    assert stats._round_half_up(11249, 500) == 11000


def test_beat_a_leap_year_by_calendar_date():
    leap = [float(i + 1) for i in range(366)]  # 1 on 1 January … 366 on 31 December 2024
    over_2025 = stats._same_dates(leap, 2024, 2025)
    assert len(over_2025) == 365 and over_2025[59] == 61.0  # 1 March 2025 against 1 March 2024
    assert over_2025[-1] == 366.0  # the whole year to beat
    plain = [float(i + 1) for i in range(365)]
    over_2028 = stats._same_dates(plain, 2027, 2028)
    assert len(over_2028) == 366 and over_2028[59] == 59.0 and over_2028[60] == 60.0  # 29.02 = 28.02


def test_comparisons_leave_today_out_before_six(tmp_path):
    # Sunday 13 December 2026; last year's 13 December had a long run that the morning must not count
    db = Database(tmp_path / "t.db")
    db.upsert_activities(
        [
            _run(1, "2026-12-07", 10000, 3600),
            _run(2, "2026-12-13", 22000, 8000),  # today
            _run(3, "2025-12-08", 10000, 3600),
            _run(4, "2025-12-13", 30000, 11000),  # the same day last year
            _run(5, "2026-11-13", 15000, 5000),  # the same day last month
        ]
    )
    today = date(2026, 12, 13)
    early = stats.dashboard(db, "run", today=today, refreshed=datetime(2026, 12, 13, 5, 59))
    assert early["compared_to"] == "2026-12-12"
    for key in ("week", "month", "year"):
        p = early[key]
        assert p["current"]["distance"] >= 32000  # the numbers themselves still show today
        assert p["compared"]["distance"] == p["current"]["distance"] - 22000
        assert p["previous_year"]["distance"] == 10000  # up to 12 December 2025
    assert early["month"]["previous_month"]["distance"] == 0  # up to 12 November
    later = stats.dashboard(db, "run", today=today, refreshed=datetime(2026, 12, 13, 6, 0))
    assert later["compared_to"] == "2026-12-13"
    assert later["week"]["compared"] == later["week"]["current"]
    assert later["week"]["previous_year"]["distance"] == 40000
    assert later["month"]["previous_month"]["distance"] == 15000

    # the period page: the week is still running at 5:59 on its last day
    w = stats.period(db, "run", "week", today=today, refreshed=datetime(2026, 12, 13, 5, 59))
    assert w["running"] and w["compared"]["distance"] == 10000 and w["current"]["distance"] == 32000
    assert w["previous_year"]["distance"] == 10000
    w = stats.period(db, "run", "week", today=today, refreshed=datetime(2026, 12, 13, 7, 0))
    assert not w["running"] and w["compared"] == w["current"]
    # a Monday before 6:00: nothing of the week to compare yet
    m = stats.dashboard(db, "run", today=date(2026, 12, 14), refreshed=datetime(2026, 12, 14, 3, 0))
    assert m["week"]["compared"]["distance"] == 0 and m["week"]["previous_year"]["distance"] == 0
    # the 1st of a month before 6:00 likewise
    m = stats.dashboard(db, "run", today=date(2027, 1, 1), refreshed=datetime(2027, 1, 1, 3, 0))
    assert m["month"]["previous_month"]["distance"] == 0 and m["year"]["previous_year"]["distance"] == 0
    # no refresh since yesterday evening: today is not known yet, whatever the clock says
    m = stats.dashboard(db, "run", today=today, refreshed=datetime(2026, 12, 12, 21, 0))
    assert m["compared_to"] == "2026-12-12"


def test_compare_day_follows_the_last_refresh(tmp_path):
    db = Database(tmp_path / "t.db")
    today = date(2026, 12, 13)
    assert stats.last_refresh(db) is None
    assert stats.dashboard(db, "run", today=today)["compared_to"] == "2026-12-13"  # nothing known
    db.set("last_sync", datetime(2026, 12, 13, 5, 30).timestamp())  # Strava before 6:00
    assert stats.dashboard(db, "run", today=today)["compared_to"] == "2026-12-12"
    db.set("garmin_last", {"last_success": datetime(2026, 12, 13, 9, 15).timestamp()})  # Garmin later
    assert stats.last_refresh(db) == datetime(2026, 12, 13, 9, 15)
    assert stats.dashboard(db, "run", today=today)["compared_to"] == "2026-12-13"
    assert stats.period(db, "run", "month", today=today)["compared"] is not None
