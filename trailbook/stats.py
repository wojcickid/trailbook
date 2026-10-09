"""Aggregations for the dashboard. All dates use the athlete's local time."""

from datetime import date, timedelta
from typing import Any

from . import sports
from .db import Database


def _totals(db: Database, group: str, start: date, end: date) -> dict[str, Any]:
    """Activities of ``group`` with start_date_local in [start, end] (whole days)."""
    where, params = sports.sql_filter(group)
    with db.connect() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS count, COALESCE(SUM(distance), 0) AS distance, "
            "COALESCE(SUM(moving_time), 0) AS moving_time, "
            "COALESCE(SUM(elevation_gain), 0) AS elevation_gain "
            f"FROM activities WHERE {where} AND start_date_local >= ? AND start_date_local < ?",
            (*params, start.isoformat(), (end + timedelta(days=1)).isoformat()),
        ).fetchone()
    return dict(row)


def _year_ago(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:  # 29 February
        return d.replace(year=d.year - 1, day=28)


def _period(db: Database, group: str, start: date, today: date) -> dict[str, Any]:
    return {
        "start": start.isoformat(),
        "current": _totals(db, group, start, today),
        # same period one year earlier, up to the same day, for a fair comparison
        "previous_year": _totals(db, group, _year_ago(start), _year_ago(today)),
    }


def _weekly(db: Database, group: str, today: date, weeks: int) -> list[dict[str, Any]]:
    monday = today - timedelta(days=today.weekday())
    out = []
    for back in range(weeks - 1, -1, -1):
        start = monday - timedelta(weeks=back)
        totals = _totals(db, group, start, start + timedelta(days=6))
        out.append({"week_start": start.isoformat(), **totals})
    return out


def _streak(db: Database, group: str, today: date) -> int:
    """Consecutive weeks with an activity of the group, ending this week (or last week if empty)."""
    monday = today - timedelta(days=today.weekday())
    streak, back = 0, 0
    while True:
        start = monday - timedelta(weeks=back)
        if _totals(db, group, start, start + timedelta(days=6))["count"]:
            streak += 1
        elif back > 0:
            break
        back += 1
        if back > 520:
            break
    return streak


RECENT_DAYS = 365  # the dashboard only offers groups with activity in this window


def group_counts(db: Database, since: date | None = None) -> dict[str, int]:
    """Number of activities per sport group (only groups that have any), optionally since a day."""
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT sport_type, COUNT(*) AS n FROM activities "
            "WHERE start_date_local >= ? GROUP BY sport_type",
            ((since or date(1970, 1, 1)).isoformat(),),
        ).fetchall()
    counts: dict[str, int] = {}
    for row in rows:
        group = sports.group_of(row["sport_type"])
        counts[group] = counts.get(group, 0) + row["n"]
    return {g: counts[g] for g in sports.GROUPS if counts.get(g)}


def default_group(db: Database, counts: dict[str, int] | None = None) -> str:
    """The user's choice from settings, otherwise the group with the most activities."""
    counts = group_counts(db) if counts is None else counts
    chosen = db.get("default_group")
    if chosen in sports.NAMES and (chosen == sports.ALL or chosen in counts):
        return chosen
    return max(counts, key=counts.get) if counts else "run"


def _with_group(row: dict[str, Any]) -> dict[str, Any]:
    return {**row, "group": sports.group_of(row["sport_type"])}


def dashboard(db: Database, group: str | None = None, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    # a group with nothing in the last year would only show zeros, so the dashboard leaves it out;
    # without any recent activity at all, fall back to the whole history rather than an empty page
    counts = group_counts(db, today - timedelta(days=RECENT_DAYS - 1)) or group_counts(db)
    group = group if group in sports.NAMES else default_group(db, counts)
    where, params = sports.sql_filter(group)
    with db.connect() as conn:
        recent = [
            _with_group(dict(r))
            for r in conn.execute(
                "SELECT id, name, sport_type, start_date_local, distance, moving_time, elevation_gain, "
                f"source FROM activities WHERE {where} ORDER BY start_date_local DESC LIMIT 8",
                params,
            )
        ]
        first = conn.execute(
            f"SELECT MIN(start_date_local) FROM activities WHERE {where}", params
        ).fetchone()[0]
    return {
        "today": today.isoformat(),
        "group": group,
        "groups": counts,
        "measure": "distance" if group in sports.DISTANCE_GROUPS else "time",
        "week": _period(db, group, today - timedelta(days=today.weekday()), today),
        "month": _period(db, group, today.replace(day=1), today),
        "year": _period(db, group, today.replace(month=1, day=1), today),
        "all_time": _totals(db, group, date(1970, 1, 1), today) | {"since": first[:10] if first else None},
        "weekly": _weekly(db, group, today, 12),
        "streak_weeks": _streak(db, group, today),
        "recent": recent,
    }


SORT_COLUMNS = {
    "date": "start_date_local",
    "distance": "distance",
    "time": "moving_time",
    "elevation": "elevation_gain",
}


def activities(
    db: Database,
    offset: int = 0,
    limit: int = 50,
    sort: str = "date",
    order: str = "desc",
    group: str = sports.ALL,
) -> dict[str, Any]:
    column = SORT_COLUMNS.get(sort, "start_date_local")
    direction = "ASC" if order == "asc" else "DESC"
    limit = max(1, min(limit, 200))
    where, params = sports.sql_filter(group if group in sports.NAMES else sports.ALL)
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id, name, sport_type, start_date_local, distance, moving_time, elapsed_time, "
            "elevation_gain, average_speed, average_heartrate, max_heartrate, source "
            f"FROM activities WHERE {where} ORDER BY {column} {direction}, id DESC LIMIT ? OFFSET ?",
            (*params, limit, max(0, offset)),
        ).fetchall()
        total = conn.execute(f"SELECT COUNT(*) FROM activities WHERE {where}", params).fetchone()[0]
    return {"total": total, "groups": group_counts(db), "items": [_with_group(dict(r)) for r in rows]}


# --- period summary (opened from the dashboard tiles) -----------------------------------------

PERIOD_KINDS = ("week", "month", "year", "all")


def _add_months(d: date, months: int) -> date:
    index = d.year * 12 + d.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def _bounds(db: Database, group: str, kind: str, anchor: date, today: date) -> tuple[date, date]:
    """First and last day of the period of ``kind`` that contains ``anchor``."""
    if kind == "week":
        start = anchor - timedelta(days=anchor.weekday())
        return start, start + timedelta(days=6)
    if kind == "month":
        start = anchor.replace(day=1)
        return start, _add_months(start, 1) - timedelta(days=1)
    if kind == "year":
        return date(anchor.year, 1, 1), date(anchor.year, 12, 31)
    where, params = sports.sql_filter(group)
    with db.connect() as conn:
        first = conn.execute(
            f"SELECT MIN(start_date_local) FROM activities WHERE {where}", params
        ).fetchone()[0]
    return (date.fromisoformat(first[:10]) if first else today), today


def _shift(kind: str, start: date, steps: int) -> date:
    if kind == "week":
        return start + timedelta(weeks=steps)
    if kind == "month":
        return _add_months(start, steps)
    return date(start.year + steps, 1, 1)


def _buckets(db: Database, group: str, kind: str, start: date, end: date) -> list[dict[str, Any]]:
    """Chart data: days for a week or month, months for a year, years for the whole history."""
    out = []
    if kind in ("week", "month"):
        day = start
        while day <= end:
            out.append({"start": day.isoformat(), **_totals(db, group, day, day)})
            day += timedelta(days=1)
    elif kind == "year":
        for m in range(12):
            first = _add_months(start, m)
            out.append(
                {
                    "start": first.isoformat(),
                    **_totals(db, group, first, _add_months(first, 1) - timedelta(days=1)),
                }
            )
    else:
        for year in range(start.year, end.year + 1):
            out.append({"start": f"{year}-01-01", **_totals(db, group, date(year, 1, 1), date(year, 12, 31))})
    return out


def _highlights(items: list[dict[str, Any]], group: str) -> dict[str, Any]:
    """Longest, highest and fastest activity of the period (ids into ``items``)."""
    if not items:
        return {}
    by_time = group not in sports.DISTANCE_GROUPS
    out = {"longest": max(items, key=lambda a: a["moving_time"] if by_time else a["distance"])["id"]}
    if group in ("run", "walk", "ride"):
        climbs = [a for a in items if a["elevation_gain"] > 0]
        if climbs:
            out["highest"] = max(climbs, key=lambda a: a["elevation_gain"])["id"]
    minimum = {"run": 3000, "walk": 3000, "ride": 10000, "swim": 400}.get(group)
    timed = [a for a in items if minimum and a["distance"] >= minimum and a["moving_time"]]
    if timed:
        out["fastest"] = max(timed, key=lambda a: a["distance"] / a["moving_time"])["id"]
    return out


def _period_groups(db: Database, current: str, start: date, end: date) -> dict[str, int]:
    """Groups with activities in [start, end]; the viewed group is kept even when empty."""
    where_end = (end + timedelta(days=1)).isoformat()
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT sport_type, COUNT(*) AS n FROM activities "
            "WHERE start_date_local >= ? AND start_date_local < ? GROUP BY sport_type",
            (start.isoformat(), where_end),
        ).fetchall()
    counts: dict[str, int] = {}
    for row in rows:
        group = sports.group_of(row["sport_type"])
        counts[group] = counts.get(group, 0) + row["n"]
    if current in sports.GROUPS:
        counts.setdefault(current, 0)
    return {g: counts[g] for g in sports.GROUPS if g in counts}


def period(
    db: Database, group: str, kind: str, anchor: date | None = None, today: date | None = None
) -> dict[str, Any]:
    today = today or date.today()
    kind = kind if kind in PERIOD_KINDS else "week"
    group = group if group in sports.NAMES else default_group(db)
    anchor = min(anchor or today, today)
    start, end = _bounds(db, group, kind, anchor, today)
    # comparisons cover the same number of days: a running week is compared up to the same weekday
    upto = min(end, today)
    length = upto - start
    previous = None
    if kind != "all":
        prev_start = _shift(kind, start, -1)
        prev_end = start - timedelta(days=1)  # a finished period is compared with the whole previous one
        if upto < end:  # a running period (WTD/MTD/YTD) with the same stretch of the previous one
            prev_end = _year_ago(upto) if kind == "year" else min(prev_start + length, prev_end)
        previous = _totals(db, group, prev_start, prev_end)
    where, params = sports.sql_filter(group)
    with db.connect() as conn:
        items = [
            _with_group(dict(r))
            for r in conn.execute(
                "SELECT id, name, sport_type, start_date_local, distance, moving_time, elapsed_time, "
                "elevation_gain, average_speed, average_heartrate, max_heartrate, source "
                f"FROM activities WHERE {where} AND start_date_local >= ? AND start_date_local < ? "
                "ORDER BY start_date_local DESC",
                (*params, start.isoformat(), (end + timedelta(days=1)).isoformat()),
            )
        ]
    next_start = _shift(kind, start, 1) if kind != "all" else None
    return {
        "kind": kind,
        "group": group,
        # only groups with something in this period (no tabs full of zeros), plus the one being viewed
        "groups": _period_groups(db, group, start, end),
        "measure": "distance" if group in sports.DISTANCE_GROUPS else "time",
        "start": start.isoformat(),
        "end": end.isoformat(),
        "current": _totals(db, group, start, end),
        "running": upto < end,  # week/month/year to date; finished periods are compared as a whole
        "previous": previous,
        "previous_start": _shift(kind, start, -1).isoformat() if kind != "all" else None,
        "previous_year_start": _year_ago(start).isoformat() if kind != "all" else None,
        "previous_year": None if kind == "all" else _totals(db, group, _year_ago(start), _year_ago(upto)),
        "buckets": _buckets(db, group, kind, start, end),
        "highlights": _highlights(items, group),
        "items": items,
        "prev_anchor": _shift(kind, start, -1).isoformat() if kind != "all" else None,
        "next_anchor": next_start.isoformat() if next_start and next_start <= today else None,
    }


# --- running records by distance --------------------------------------------------------------

# Whole runs whose measured distance falls in a range around the race distance (GPS is never exact,
# and ultra courses are rarely exactly 50 or 100 km). Ranges do not overlap.
RECORD_DISTANCES = (
    ("5k", 5000, 4850, 5400),
    ("10k", 10000, 9700, 10800),
    ("half", 21097.5, 20600, 22500),
    ("marathon", 42195, 41500, 44500),
    ("50k", 50000, 48000, 56000),
    ("100k", 100000, 95000, 115000),
)


def records(db: Database, today: date | None = None, top: int = 5) -> list[dict[str, Any]]:
    """Per race distance: number of runs, best time (elapsed: what a race result is), best in the last
    12 months, best per year and the top runs. Distances without any run are left out."""
    today = today or date.today()
    where, params = sports.sql_filter("run")
    recent_from = (today - timedelta(days=RECENT_DAYS - 1)).isoformat()
    out = []
    for key, meters, low, high in RECORD_DISTANCES:
        with db.connect() as conn:
            runs = [
                _with_group(dict(r))
                for r in conn.execute(
                    "SELECT id, name, sport_type, start_date_local, distance, moving_time, elapsed_time, "
                    "elevation_gain, average_speed, average_heartrate, max_heartrate, source "
                    f"FROM activities WHERE {where} AND distance >= ? AND distance < ? AND elapsed_time > 0 "
                    "ORDER BY elapsed_time, start_date_local",
                    (*params, low, high),
                )
            ]
        if not runs:
            continue
        per_year: dict[str, dict[str, Any]] = {}
        for run in runs:  # fastest first, so the first run of each year is that year's best
            per_year.setdefault(run["start_date_local"][:4], run)
        recent = [r for r in runs if r["start_date_local"] >= recent_from]
        out.append(
            {
                "key": key,
                "meters": meters,
                "count": len(runs),
                "best": runs[0],
                "best_recent": recent[0] if recent else None,
                "per_year": [per_year[y] for y in sorted(per_year, reverse=True)],
                "top": runs[:top],
                "last": max(runs, key=lambda r: r["start_date_local"]),
            }
        )
    return out
