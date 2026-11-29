"""Deterministic fake running history for demo mode, screenshots and tests.

Contains no real data. The same seed and end date always give the same activities.
"""

import math
import random
from datetime import UTC, date, datetime, timedelta
from typing import Any

from . import tracks

DEMO_ID_BASE = 9_000_000_000  # far from real Strava IDs, which are the same 64-bit space
HOME = (50.0614, 19.9366)  # where the made-up routes start; any place would do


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
        elif weekday == 0 and rnd.random() < 0.5:
            when = datetime.combine(day, datetime.min.time()).replace(hour=20)
            swim_pace = rnd.uniform(1250, 1450)  # seconds per km: about 2:05–2:25 per 100 m
            km = rnd.choice([1.5, 2.0, 2.5])
            out.append(_activity(len(out), when, "Pool swim", "Swim", km, swim_pace, 0, 128))
        elif weekday == 4 and rnd.random() < 0.4:
            when = datetime.combine(day, datetime.min.time()).replace(hour=18)
            out.append(
                _activity(len(out), when, "Strength training", "WeightTraining", 0, 0, 0, 115)
                | {"moving_time": rnd.choice([2400, 2700, 3600]), "elapsed_time": 3600}
            )
        # walks happen on top of training, now and then a hike at the weekend
        if rnd.random() < 0.35:
            hike = weekday in (5, 6) and rnd.random() < 0.3
            km = rnd.uniform(8, 18) if hike else rnd.uniform(2, 6)
            when = datetime.combine(day, datetime.min.time()).replace(hour=11 if hike else 16, minute=30)
            out.append(
                _activity(
                    len(out),
                    when,
                    "Mountain hike" if hike else "Afternoon walk",
                    "Hike" if hike else "Walk",
                    km,
                    720 if hike else 680,
                    km * (60 if hike else 4),
                    112 if hike else 98,
                )
            )
    _add_routes(out, random.Random(seed + 1))
    return out


def plan(today: date | None = None) -> list[dict[str, Any]]:
    """A training plan from two weeks ago to four weeks ahead, in the rhythm of the made-up history."""
    today = today or date.today()
    monday = today - timedelta(days=today.weekday())
    out = []
    for week in range(-2, 4):
        start = monday + timedelta(weeks=week)
        light = week == 1  # a lighter week now and then
        long_km = 14 if light else 16 + 2 * (week + 2)
        workouts = [
            (1, "18:00", "easy", "Easy run", 8, None, "Heart rate under 140."),
            (
                3,
                "18:00",
                "quality" if week % 2 else "easy",
                "Hills" if week % 2 else "Easy run",
                10,
                None,
                "6× 1 min uphill hard, jog down." if week % 2 else "",
            ),
            (4, "18:00", "strength", "Strength", None, 30 * 60, "Squats, lunges, calf raises, plank."),
            (5, "09:00", "quality" if week % 3 == 0 else "easy", "parkrun", 5, None, ""),
            (6, "07:30", "long", "Long run", long_km, None, "Easy, eat every 40 min."),
        ]
        if light:
            workouts[1] = (3, "18:00", "rest", "Rest", None, None, "")
        for weekday, time, kind, title, km, seconds, notes in workouts:
            out.append(
                {
                    "date": (start + timedelta(days=weekday)).isoformat(),
                    "time": time,
                    "kind": kind,
                    "title": title,
                    "distance": km * 1000 if km else None,
                    "duration": seconds,
                    "notes": notes,
                }
            )
    return out


def _route(rnd: random.Random, km: float, heading: float, loop: bool) -> list[tuple[float, float]]:
    """A wobbly loop (or out-and-back) of about ``km`` starting near HOME."""
    lat0, lon0 = HOME[0] + rnd.gauss(0, 0.002), HOME[1] + rnd.gauss(0, 0.003)
    k_lat, k_lon = 1 / 110.54, 1 / (111.32 * math.cos(math.radians(lat0)))  # degrees per km
    steps = max(20, int(km * 20))  # a point every ~50 m
    points = []
    if loop:
        radius = km / (2 * math.pi)
        cx, cy = math.cos(heading) * radius, math.sin(heading) * radius
        for i in range(steps + 1):
            a = heading + math.pi + 2 * math.pi * i / steps
            r = radius * (1 + 0.15 * math.sin(3 * a) + rnd.uniform(-0.01, 0.01))
            points.append((lat0 + (cy + math.sin(a) * r) * k_lat, lon0 + (cx + math.cos(a) * r) * k_lon))
    else:
        half = steps // 2
        out = []
        for i in range(half + 1):
            d = km / 2 * i / half
            h = heading + 0.4 * math.sin(d / 3)
            out.append((lat0 + math.sin(h) * d * k_lat, lon0 + math.cos(h) * d * k_lon))
        points = out + out[::-1]
    return points


def _add_routes(activities: list[dict[str, Any]], rnd: random.Random) -> None:
    # a handful of favourite directions, so routes overlap the way real ones do
    favourites = [rnd.uniform(0, 2 * math.pi) for _ in range(6)]
    # and a few routes done again and again (for the courses view): (sport, km) → points
    regular: dict[tuple[str, float], list[tuple[float, float]]] = {}
    for a in activities:
        if a["sport_type"] in ("Swim", "WeightTraining") or not a["distance"]:
            continue
        km = a["distance"] / 1000
        same = [p for (s, k), p in regular.items() if s == a["sport_type"] and abs(k - km) <= 0.06 * k]
        if same and rnd.random() < 0.75:
            points = [(lat + rnd.gauss(0, 0.00004), lon + rnd.gauss(0, 0.00006)) for lat, lon in same[0]]
        else:
            heading = rnd.choice(favourites) + rnd.gauss(0, 0.25)
            loop = km < 25 and rnd.random() < 0.8
            points = _route(rnd, min(km, 60), heading, loop)
            if km < 25 and len(regular) < 24 and rnd.random() < 0.3:
                regular[(a["sport_type"], km)] = points
        a["summary_polyline"] = tracks.encode(tracks.simplify(points))


def weights(end: date | None = None, days: int = 400, seed: int = 7) -> list[dict[str, Any]]:
    """Made-up weigh-ins most mornings: a slow drift down with day-to-day water swings."""
    end = end or date.today()
    rnd = random.Random(seed)
    out = []
    for i in range(days, -1, -1):
        day = end - timedelta(days=i)
        if rnd.random() < 0.3:
            continue  # not every day
        kg = 78.5 - 3.5 * (days - i) / days + rnd.gauss(0, 0.4)
        fat = 19 - 2.5 * (days - i) / days + rnd.gauss(0, 0.3)
        out.append(
            {
                "id": 10**12 + i,
                "date": day.isoformat(),
                "time": int(datetime(day.year, day.month, day.day, 5, 30, tzinfo=UTC).timestamp() * 1000),
                "weight": round(kg, 2),
                "bmi": round(kg / 1.8**2, 1),
                "body_fat": round(fat, 1),
                "body_water": round(60 - fat * 0.4, 1),
                "muscle_mass": round(kg * 0.43, 2),
                "bone_mass": round(kg * 0.045, 2),
                "source": "demo",
            }
        )
    return out
