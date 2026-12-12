"""Repeated routes ("courses"): activities grouped by where they start and end, how long they are and the
way they go, and the completion index – the largest n such that n courses were each done n times.

Two activities are the same course when, in the same sport group, both start within ``ENDPOINT_M`` and
both end within ``ENDPOINT_M`` of each other, their lengths differ by at most ``LENGTH_TOLERANCE``, and
nearly all of each route lies close to the other. The direction counts: a loop run the other way round is
a different course. Grouping is greedy in date order, each activity is compared with the first activity of
the courses that start nearby, so a course keeps its id (its first activity) as new activities arrive.
"""

import math
import threading
from collections import Counter, defaultdict
from statistics import median
from typing import Any

from . import sports, tracks
from .db import Database

ENDPOINT_M = 250.0  # start and end may be this far apart (GPS fix, another door, across a road)
LENGTH_TOLERANCE = 0.10  # lengths may differ by this share of the longer one
NEAR_M = 100.0  # a sample point is "on" the other route when it is this close to it
ON_ROUTE_SHARE = 0.9  # ... and this share of the samples must be, in both directions
SAMPLES = 48  # points taken at equal distances along each route for the comparison
MIN_LENGTH_M = 1000.0  # shorter routes (a warm-up, a stroll to the shop) are left out
CELL_M = 500.0  # grid of start points used to find candidate courses quickly (> ENDPOINT_M)
THUMB_TOLERANCE_M = 40.0  # the route shown with a course is simplified more: it is only a thumbnail

Point = tracks.Point

_cache: dict[str, Any] = {}
_cache_lock = threading.Lock()


class _Route:
    __slots__ = ("id", "group", "length", "start", "end", "samples", "polyline")

    def __init__(self, activity_id: int, group: str, points: list[Point], polyline: str):
        self.id = activity_id
        self.group = group
        self.polyline = polyline
        self.start, self.end = points[0], points[-1]
        self.length, self.samples = _resample(points, SAMPLES)


def _xy(p: Point, origin: Point, kx: float) -> tuple[float, float]:
    """Metres east and north of ``origin`` (flat projection, fine within a few dozen kilometres)."""
    return (p[1] - origin[1]) * kx, (p[0] - origin[0]) * 110_540


def _resample(points: list[Point], n: int) -> tuple[float, list[Point]]:
    """Length of the route in metres and ``n`` points at equal distances along it, both ends included."""
    cum = [0.0]
    for a, b in zip(points, points[1:], strict=False):
        cum.append(cum[-1] + tracks.metres_between(a, b))
    total = cum[-1]
    if total == 0:
        return 0.0, [points[0]] * n
    out, j = [], 0
    for k in range(n):
        target = total * k / (n - 1)
        while j < len(cum) - 2 and cum[j + 1] < target:
            j += 1
        seg = cum[j + 1] - cum[j]
        f = (target - cum[j]) / seg if seg else 0.0
        (la1, lo1), (la2, lo2) = points[j], points[j + 1]
        out.append((la1 + (la2 - la1) * f, lo1 + (lo2 - lo1) * f))
    return total, out


def _share_near(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> float:
    """Share of the points of ``a`` within NEAR_M of the line through the points of ``b``."""
    limit = NEAR_M * NEAR_M
    segments = list(zip(b, b[1:], strict=False))
    near = 0
    for px, py in a:
        for (x1, y1), (x2, y2) in segments:
            dx, dy = x2 - x1, y2 - y1
            ll = dx * dx + dy * dy
            f = 0.0 if ll == 0 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / ll))
            ex, ey = x1 + f * dx - px, y1 + f * dy - py
            if ex * ex + ey * ey <= limit:
                near += 1
                break
    return near / len(a)


def same_course(a: _Route, b: _Route) -> bool:
    if a.group != b.group:
        return False
    if abs(a.length - b.length) > LENGTH_TOLERANCE * max(a.length, b.length):
        return False
    if max(tracks.metres_between(a.start, b.start), tracks.metres_between(a.end, b.end)) > ENDPOINT_M:
        return False
    origin = a.start
    kx = 111_320 * math.cos(math.radians(origin[0]))
    xa = [_xy(p, origin, kx) for p in a.samples]
    xb = [_xy(p, origin, kx) for p in b.samples]
    # quick rejection: points at the same share of the way are far apart on most of the route
    aligned = sorted(math.hypot(p[0] - q[0], p[1] - q[1]) for p, q in zip(xa, xb, strict=True))
    if aligned[len(aligned) // 2] > 4 * NEAR_M:
        return False
    return _share_near(xa, xb) >= ON_ROUTE_SHARE and _share_near(xb, xa) >= ON_ROUTE_SHARE


def _cell(p: Point) -> tuple[int, int]:
    kx = 111_320 * math.cos(math.radians(p[0]))
    return math.floor(p[1] * kx / CELL_M), math.floor(p[0] * 110_540 / CELL_M)


def cluster(routes: list[_Route]) -> list[list[_Route]]:
    """Greedy grouping in the given order; each group is compared through its first route."""
    groups: list[list[_Route]] = []
    by_cell: dict[tuple[int, int], list[int]] = defaultdict(list)
    for r in routes:
        cx, cy = _cell(r.start)
        found = None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for gi in by_cell.get((cx + dx, cy + dy), ()):
                    if same_course(groups[gi][0], r):
                        found = gi
                        break
                if found is not None:
                    break
            if found is not None:
                break
        if found is None:
            by_cell[(cx, cy)].append(len(groups))
            groups.append([r])
        else:
            groups[found].append(r)
    return groups


# --- the index -----------------------------------------------------------------------------------


def completion_index(counts: list[int]) -> int:
    """The largest n such that at least n courses were completed at least n times each."""
    ordered = sorted(counts, reverse=True)
    n = 0
    while n < len(ordered) and ordered[n] >= n + 1:
        n += 1
    return n


def missing_for(counts: list[int], target: int) -> int:
    """How many more completions it takes, at the least, to reach index ``target``."""
    ordered = sorted(counts, reverse=True)[:target]
    ordered += [0] * (target - len(ordered))
    return sum(max(0, target - c) for c in ordered)


# --- query -----------------------------------------------------------------------------------------


ACTIVITY_COLUMNS = (
    "id, name, sport_type, start_date_local, distance, moving_time, elapsed_time, elevation_gain, "
    "average_speed, average_heartrate, max_heartrate, source"
)


def _fingerprint(db: Database) -> tuple:
    with db.connect() as conn:
        return tuple(
            conn.execute(
                "SELECT COUNT(*), MAX(id), TOTAL(LENGTH(summary_polyline)), MAX(start_date_local), "
                # a changed sport (Run → Hike) moves an activity to another group of courses
                "TOTAL(id * (LENGTH(sport_type) * 1000 + unicode(sport_type))) "
                "FROM activities WHERE summary_polyline IS NOT NULL AND summary_polyline != ''"
            ).fetchone()
        )


def _all_courses(db: Database) -> list[dict[str, Any]]:
    """Every course with its activities (ids, in date order) and thumbnail; cached until routes change."""
    key = (str(db.path), _fingerprint(db))
    with _cache_lock:
        if _cache.get("key") == key:
            return _cache["courses"]
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id, sport_type, summary_polyline FROM activities "
            "WHERE summary_polyline IS NOT NULL AND summary_polyline != '' ORDER BY start_date_local, id"
        ).fetchall()
    routes = []
    for r in rows:
        try:
            points = tracks.decode(r["summary_polyline"])
        except IndexError:  # a cut-off polyline
            continue
        if len(points) < 2:
            continue
        route = _Route(r["id"], sports.group_of(r["sport_type"]), points, r["summary_polyline"])
        if route.length >= MIN_LENGTH_M:
            routes.append(route)
    courses = []
    for members in cluster(routes):
        first = members[0]
        thumb = tracks.encode(tracks.simplify(tracks.decode(first.polyline), THUMB_TOLERANCE_M))
        courses.append(
            {"id": first.id, "group": first.group, "length": first.length, "polyline": thumb,
             "ids": [m.id for m in members]}
        )  # fmt: skip
    with _cache_lock:
        _cache.update(key=key, courses=courses)
    return courses


def courses(db: Database, group: str = sports.ALL, year: int | None = None) -> dict[str, Any]:
    """Courses of one sport group, counted in one year or in all, most completed first, with the index."""
    group = sports.selection(group) or sports.ALL
    every = _all_courses(db)
    with db.connect() as conn:
        acts = {
            r["id"]: dict(r)
            for r in conn.execute(
                f"SELECT {ACTIVITY_COLUMNS} FROM activities "
                "WHERE summary_polyline IS NOT NULL AND summary_polyline != ''"
            )
        }
    groups: Counter[str] = Counter()
    years: set[int] = set()
    out = []
    for c in every:
        members = [acts[i] for i in c["ids"] if i in acts]
        if not members:
            continue
        years.update(int(m["start_date_local"][:4]) for m in members)
        if year:
            members = [m for m in members if m["start_date_local"].startswith(f"{year}-")]
        if not members:
            continue
        groups[c["group"]] += 1
        if not sports.includes(group, c["group"]):
            continue
        for m in members:
            m["group"] = c["group"]
        names = Counter(m["name"] for m in members)
        top = max(names.values())
        # the most frequent name; on a tie the one used last
        name = next(m["name"] for m in reversed(members) if names[m["name"]] == top)
        best = min(members, key=lambda m: (m["moving_time"] or math.inf, m["start_date_local"]))
        out.append(
            {
                "id": c["id"],
                "name": name,
                "group": c["group"],
                "sport_type": members[-1]["sport_type"],
                "distance": median(m["distance"] for m in members),
                "count": len(members),
                "count_all": len(c["ids"]),
                "first": members[0]["start_date_local"],
                "last": members[-1]["start_date_local"],
                "best": {"id": best["id"], "moving_time": best["moving_time"]},
                "polyline": c["polyline"],
                "activities": members[::-1],  # newest first
            }
        )
    out.sort(key=lambda c: c["last"], reverse=True)
    out.sort(key=lambda c: c["count"], reverse=True)  # stable: equal counts keep the most recent first
    counts = [c["count"] for c in out]
    index = completion_index(counts)
    return {
        "index": index,
        "next": {"target": index + 1, "missing": missing_for(counts, index + 1)},
        "repeated": sum(1 for n in counts if n > 1),
        "courses": out,
        "groups": {g: groups[g] for g in sports.GROUPS if g in groups},
        "years": sorted(years, reverse=True),
    }
