import json
from datetime import date
from pathlib import Path

from trailbook import demo, stats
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
    d = stats.dashboard(db, today=date(2026, 3, 4))
    assert d["week"]["current"]["count"] == 2 and d["week"]["current"]["distance"] == 15000
    assert d["month"]["previous_year"]["distance"] == 8000  # rides are not counted
    assert d["streak_weeks"] == 1
    assert len(d["weekly"]) == 12 and d["weekly"][-1]["distance"] == 15000


def test_translations_have_the_same_keys():
    en = json.loads((I18N / "en.json").read_text())
    pl = json.loads((I18N / "pl.json").read_text())
    assert en.keys() == pl.keys()
