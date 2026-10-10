import json
from datetime import date
from pathlib import Path

from trailbook import demo, sports, stats
from trailbook.db import Database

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
