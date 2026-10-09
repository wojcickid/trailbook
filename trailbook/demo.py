"""Deterministic fake running history for demo mode, screenshots and tests.

Contains no real data. The same seed and end date always give the same activities.
"""

import random
from datetime import date, datetime, timedelta
from typing import Any

DEMO_ID_BASE = 9_000_000_000  # far from real Strava IDs, which are the same 64-bit space


def _activity(
    i: int, start: datetime, name: str, sport: str, km: float, pace_s: float, elev: float, hr: float | None
) -> dict[str, Any]:
    distance = round(km * 1000, 1)
    moving = int(km * pace_s)
    return {
        "id": DEMO_ID_BASE + i,
        "name": name,
        "sport_type": sport,
        "start_date": (start - timedelta(hours=1)).isoformat() + "Z",
        "start_date_local": start.isoformat(),
        "distance": distance,
        "moving_time": moving,
        "elapsed_time": moving + int(moving * 0.03),
        "elevation_gain": round(elev, 1),
        "average_speed": round(distance / moving, 3) if moving else None,
        "average_heartrate": hr,
        "max_heartrate": round(hr + 18, 1) if hr else None,
        "summary_polyline": None,
        "gear_id": None,
        "source": "demo",
        "raw": None,
    }


def generate(end: date | None = None, days: int = 900, seed: int = 42) -> list[dict[str, Any]]:
    """About 2.5 years of running: easy runs, Saturday parkruns, Sunday long runs, a few races."""
    end = end or date.today()
    rnd = random.Random(seed)
    out: list[dict[str, Any]] = []
    start = end - timedelta(days=days)
    races = {
        days - 400: ("Mountain Trail 50K", 50, 2100),
        days - 120: ("Forest Ultra 100K", 100, 1800),
        days - 250: ("City Half Marathon", 21.1, 60),
    }
    for n in range(days + 1):
        day = start + timedelta(days=n)
        fitness = n / days  # slowly getting faster
        easy_pace = 345 - 25 * fitness + rnd.uniform(-10, 10)  # seconds per km
        weekday = day.weekday()
        if n in races:
            name, km, elev = races[n]
            pace = easy_pace + (60 if km > 42 else -40)
            when = datetime.combine(day, datetime.min.time()).replace(hour=6 if km > 42 else 9)
            out.append(
                _activity(len(out), when, name, "TrailRun" if elev > 500 else "Run", km, pace, elev, 156)
            )
        elif weekday == 5 and rnd.random() < 0.6:
            when = datetime.combine(day, datetime.min.time()).replace(hour=9)
            out.append(_activity(len(out), when, "parkrun", "Run", 5.0, easy_pace - 65, 22, 168))
        elif weekday == 6 and rnd.random() < 0.85:
            km = rnd.uniform(16, 28)
            trail = rnd.random() < 0.4
            when = datetime.combine(day, datetime.min.time()).replace(hour=7, minute=rnd.randrange(0, 60, 5))
            out.append(
                _activity(
                    len(out),
                    when,
                    "Long trail run" if trail else "Long run",
                    "TrailRun" if trail else "Run",
                    km,
                    easy_pace + (30 if trail else 10),
                    km * (35 if trail else 8),
                    145,
                )
            )
        elif weekday in (1, 3) and rnd.random() < 0.8:
            km = rnd.uniform(7, 13)
            when = datetime.combine(day, datetime.min.time()).replace(hour=18, minute=rnd.randrange(0, 60, 5))
            out.append(_activity(len(out), when, "Evening run", "Run", km, easy_pace, km * 6, 142))
        elif weekday == 2 and rnd.random() < 0.3:
            when = datetime.combine(day, datetime.min.time()).replace(hour=19)
            out.append(_activity(len(out), when, "Bike commute", "Ride", rnd.uniform(15, 30), 140, 90, 120))
    return out
