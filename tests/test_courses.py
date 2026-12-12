import math
import random

from trailbook import courses, tracks
from trailbook.db import Database

HOME = (50.06, 19.94)
K_LAT, K_LON = 1 / 110_540, 1 / (111_320 * math.cos(math.radians(HOME[0])))


def loop(km: float, jitter_m: float = 0.0, seed: int = 0, shift_m: tuple[float, float] = (0, 0), squash=1.0):
    """A loop of about ``km`` starting and ending at HOME (plus ``shift_m`` east/north), anticlockwise."""
    rnd = random.Random(seed)
    r = km * 1000 / (2 * math.pi)
    pts = []
    for i in range(201):
        a = 2 * math.pi * i / 200
        x = r * math.sin(a) + shift_m[0] + rnd.gauss(0, jitter_m)
        y = squash * r * (1 - math.cos(a)) + shift_m[1] + rnd.gauss(0, jitter_m)
        pts.append((HOME[0] + y * K_LAT, HOME[1] + x * K_LON))
    return pts


def act(i, day, points, sport="Run", name="Loop", moving=3000):
    return {
        "id": i,
        "name": name,
        "sport_type": sport,
        "start_date": f"{day}T07:00:00Z",
        "start_date_local": f"{day}T09:00:00",
        "distance": 5000,
        "moving_time": moving,
        "elapsed_time": moving + 60,
        "elevation_gain": 10,
        "summary_polyline": tracks.encode(tracks.simplify(points)) if points else None,
        "source": "demo",
    }


def test_completion_index():
    assert courses.completion_index([]) == 0
    assert courses.completion_index([1, 1, 1]) == 1
    assert courses.completion_index([2, 2]) == 2
    assert courses.completion_index([5, 3, 3, 1]) == 3
    assert courses.completion_index([10]) == 1
    assert courses.missing_for([5, 3, 3, 1], 4) == 1 + 1 + 3  # the 4th course needs 3 more, two need 1
    assert courses.missing_for([], 1) == 1


def test_same_route_is_one_course_despite_gps_noise(tmp_path):
    db = Database(tmp_path / "t.db")
    base = loop(5)
    db.upsert_activities(
        [
            act(1, "2025-03-01", loop(5, jitter_m=8, seed=1), moving=1700),
            act(2, "2025-04-01", loop(5, jitter_m=8, seed=2), name="Easy loop", moving=1600),
            act(3, "2026-05-01", loop(5, jitter_m=8, seed=3), name="Easy loop", moving=1650),
            act(4, "2026-05-02", base[::-1]),  # the other way round
            act(5, "2026-05-03", loop(6)),  # longer
            act(6, "2026-05-04", loop(5, shift_m=(600, 0))),  # starts elsewhere
            act(7, "2026-05-05", loop(5, squash=0.6)),  # same start and length, other streets
            act(8, "2026-05-06", loop(5), sport="Ride"),  # another sport
            act(9, "2026-05-07", None),  # no route
            act(10, "2026-05-08", loop(0.5)),  # too short
        ]
    )
    data = courses.courses(db, "run")
    top = data["courses"][0]
    assert [a["id"] for a in top["activities"]] == [3, 2, 1]  # newest first
    assert top["id"] == 1 and top["count"] == 3 and top["name"] == "Easy loop"
    assert top["best"] == {"id": 2, "moving_time": 1600}
    assert len(data["courses"]) == 5 and all(c["count"] == 1 for c in data["courses"][1:])
    assert data["index"] == 1 and data["next"] == {"target": 2, "missing": 1}
    assert data["groups"] == {"run": 5, "ride": 1} and data["years"] == [2026, 2025]

    in_2026 = courses.courses(db, "run", 2026)
    first = next(c for c in in_2026["courses"] if c["id"] == 1)
    assert first["count"] == 1 and first["count_all"] == 3 and first["first"].startswith("2026-05-01")
    assert courses.courses(db, "all")["groups"]["ride"] == 1


def test_cache_follows_new_routes(tmp_path):
    db = Database(tmp_path / "t.db")
    db.upsert_activities([act(1, "2026-01-01", loop(5)), act(2, "2026-01-02", loop(5, jitter_m=5))])
    assert courses.courses(db, "run")["index"] == 1
    db.upsert_activities([act(3, "2026-01-03", loop(8)), act(4, "2026-01-04", loop(8, jitter_m=5))])
    assert courses.courses(db, "run")["index"] == 2
    with db.connect() as conn:  # the newer course turns out to be hikes (Garmin refreshes the sport)
        conn.execute("UPDATE activities SET sport_type = 'Hike' WHERE id IN (3, 4)")
    assert courses.courses(db, "run")["index"] == 1
