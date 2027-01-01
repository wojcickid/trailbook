"""Aggregations for the dashboard. All dates use the athlete's local time."""

import math
from datetime import date, datetime, timedelta
from typing import Any

from . import courses, details, sports, tracks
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


# Comparisons with earlier periods run up to the same day on both sides: the last day the data was
# refreshed by. A refresh before DAY_STARTS_AT o'clock does not count that day yet: early in the
# morning the day is still empty, while last year's same day is complete, so counting it would make
# every comparison look worse until the day's training is in.
DAY_STARTS_AT = 6


def last_refresh(db: Database) -> datetime | None:
    """When activities were last fetched: Strava or Garmin sync, or an archive import."""
    garmin = db.get("garmin_last") or {}
    imported = db.get("last_import") or {}
    times = [db.get("last_sync"), garmin.get("last_success"), imported.get("at")]
    latest = max((t for t in times if t), default=None)
    return datetime.fromtimestamp(latest) if latest else None


def compare_day(today: date, refreshed: datetime | None) -> date:
    """The last day comparisons count: the day of the last refresh (the day before when that was
    before DAY_STARTS_AT), never after ``today``; ``today`` when nothing says when data came in."""
    if refreshed is None:
        return today
    day = refreshed.date() - timedelta(days=1 if refreshed.hour < DAY_STARTS_AT else 0)
    return min(day, today)


def _period(db: Database, group: str, start: date, today: date, upto: date) -> dict[str, Any]:
    current = _totals(db, group, start, today)
    return {
        "start": start.isoformat(),
        "current": current,
        # what the comparisons use: this period up to ``upto`` (current itself when that is today)
        "compared": current if upto == today else _totals(db, group, start, upto),
        # same period one year earlier, up to the same day, for a fair comparison
        "previous_year": _totals(db, group, _year_ago(start), _year_ago(upto)),
    }


def _month_to_date(db: Database, group: str, today: date, upto: date) -> dict[str, Any]:
    """This month so far, also against the previous month up to the same day (its last day when it is
    shorter, so 31 October compares with the whole of September)."""
    start = today.replace(day=1)
    previous = _add_months(start, -1)
    if upto < start:  # the 1st before DAY_STARTS_AT: nothing to compare yet
        previous_end = previous - timedelta(days=1)
    else:
        try:
            previous_end = previous.replace(day=upto.day)
        except ValueError:  # the previous month is shorter
            previous_end = start - timedelta(days=1)
    return {
        **_period(db, group, start, today, upto),
        "previous_month_start": previous.isoformat(),
        "previous_month": _totals(db, group, previous, previous_end),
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


# --- training load: the last 7 days against the usual week ---------------------------------------

LOAD_BASE_WEEKS = 4
LOAD_MIN_BASE_ACTIVITIES = 3  # fewer activities in the base weeks say nothing about the usual week
# ratio of the last 7 days to the average week before them; > 1.3 is a quick rise, > 1.5 a big jump
LOAD_HIGH, LOAD_RISING, LOAD_LOWER = 1.5, 1.3, 0.8
LOAD_MIN_ELEVATION = 100  # metres per base week; below it, elevation ratios are noise


def _load_state(ratio: float) -> str:
    if ratio >= LOAD_HIGH:
        return "high"
    if ratio >= LOAD_RISING:
        return "rising"
    return "steady" if ratio >= LOAD_LOWER else "lower"


def load(db: Database, group: str, today: date | None = None) -> dict[str, Any] | None:
    """The last 7 days (today included) against the average week of the 4 weeks before them. Rolling
    windows rather than calendar weeks, so a Monday does not look like a sudden drop. Distance groups
    are compared by distance and elevation gain (except swimming), the others by time. None when the
    base weeks hold too few activities."""
    today = today or date.today()
    recent = _totals(db, group, today - timedelta(days=6), today)
    base_total = _totals(
        db, group, today - timedelta(days=7 * (LOAD_BASE_WEEKS + 1) - 1), today - timedelta(days=7)
    )
    if base_total["count"] < LOAD_MIN_BASE_ACTIVITIES:
        return None
    base = {
        k: base_total[k] / LOAD_BASE_WEEKS for k in ("count", "distance", "moving_time", "elevation_gain")
    }
    main = "distance" if group in sports.DISTANCE_GROUPS else "moving_time"
    ratios = {main: recent[main] / base[main] if base[main] else None}
    if main == "distance" and group != "swim" and base["elevation_gain"] >= LOAD_MIN_ELEVATION:
        ratios["elevation_gain"] = recent["elevation_gain"] / base["elevation_gain"]
    known = {k: v for k, v in ratios.items() if v is not None}
    if not known:
        return None
    # the measure that rose the most decides: a flat week with twice the climbing is still a jump
    lead = max(known, key=known.get)
    return {
        "recent": recent,
        "base": base,
        "base_weeks": LOAD_BASE_WEEKS,
        "ratios": ratios,
        "lead": lead,
        "state": _load_state(known[lead]),
    }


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


def dashboard(
    db: Database,
    group: str | None = None,
    today: date | None = None,
    refreshed: datetime | None = None,
) -> dict[str, Any]:
    today = today or date.today()
    upto = compare_day(today, refreshed or last_refresh(db))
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
        "compared_to": upto.isoformat(),
        "week": _period(db, group, today - timedelta(days=today.weekday()), today, upto),
        "month": _month_to_date(db, group, today, upto),
        "year": _period(db, group, today.replace(month=1, day=1), today, upto),
        "all_time": _totals(db, group, date(1970, 1, 1), today) | {"since": first[:10] if first else None},
        "weekly": _weekly(db, group, today, 12),
        "streak_weeks": _streak(db, group, today),
        "load": load(db, group, today),
        "plan": plan_today(db, today),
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
    source: str | None = None,
    min_distance: float | None = None,
    max_distance: float | None = None,
    near: tuple[float, float] | None = None,
    radius: float = 300,
    until: date | None = None,
) -> dict[str, Any]:
    """``until`` starts the list at that day, for a jump to an older month; ``matching`` counts without it
    and the first page lists the ``months`` with activities. ``near`` keeps the activities whose route
    starts within ``radius`` metres of that point; those without a route (added by hand, or from an
    archive without files) are left out then."""
    column = SORT_COLUMNS.get(sort, "start_date_local")
    direction = "ASC" if order == "asc" else "DESC"
    limit = max(1, min(limit, 200))
    where, params = sports.sql_filter(group if group in sports.NAMES else sports.ALL)
    if source:  # e.g. only the activities added by hand
        where, params = f"{where} AND source = ?", (*params, source)
    if min_distance is not None:
        where, params = f"{where} AND distance >= ?", (*params, min_distance)
    if max_distance is not None:
        where, params = f"{where} AND distance <= ?", (*params, max_distance)
    if near is not None:
        where, params = f"{where} AND start_within(summary_polyline, ?, ?, ?)", (*params, *near, radius)
    every, every_params = where, params
    if until is not None:
        where, params = (
            f"{where} AND start_date_local < ?",
            (*params, (until + timedelta(days=1)).isoformat()),
        )
    with db.connect() as conn:
        conn.create_function("start_within", 4, _start_within, deterministic=True)
        rows = conn.execute(
            "SELECT id, name, sport_type, start_date_local, distance, moving_time, elapsed_time, "
            "elevation_gain, average_speed, average_heartrate, max_heartrate, source "
            f"FROM activities WHERE {where} ORDER BY {column} {direction}, id DESC LIMIT ? OFFSET ?",
            (*params, limit, max(0, offset)),
        ).fetchall()
        total = conn.execute(f"SELECT COUNT(*) FROM activities WHERE {where}", params).fetchone()[0]
        months = None
        if offset <= 0:
            months = conn.execute(
                f"SELECT substr(start_date_local, 1, 7) AS month, COUNT(*) FROM activities WHERE {every} "
                "GROUP BY month ORDER BY month DESC",
                every_params,
            ).fetchall()
        matching = total
        if until is not None:
            matching = conn.execute(
                f"SELECT COUNT(*) FROM activities WHERE {every}", every_params
            ).fetchone()[0]
    return {
        "total": total,
        "matching": matching,
        "groups": group_counts(db),
        "items": [_with_group(dict(r)) for r in rows],
    } | ({"months": [m for m, _ in months]} if months is not None else {})


def _start_within(polyline: str | None, lat: float, lon: float, radius: float) -> bool:
    point = tracks.start(polyline)
    return point is not None and tracks.metres_between(point, (lat, lon)) <= radius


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
    db: Database,
    group: str,
    kind: str,
    anchor: date | None = None,
    today: date | None = None,
    refreshed: datetime | None = None,
) -> dict[str, Any]:
    today = today or date.today()
    kind = kind if kind in PERIOD_KINDS else "week"
    group = group if group in sports.NAMES else default_group(db)
    anchor = min(anchor or today, today)
    start, end = _bounds(db, group, kind, anchor, today)
    # comparisons cover the same number of days: a running week is compared up to the same weekday
    upto = min(end, compare_day(today, refreshed or last_refresh(db)))
    running = kind != "all" and upto < end  # WTD/MTD/YTD; finished periods compare as a whole
    length = upto - start
    previous = None
    if kind != "all":
        prev_start = _shift(kind, start, -1)
        prev_end = start - timedelta(days=1)  # a finished period is compared with the whole previous one
        if running:  # a running period (WTD/MTD/YTD) with the same stretch of the previous one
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
        "current": (current := _totals(db, group, start, end)),
        "running": running,
        # what the comparisons use: a running period up to the compare day (see DAY_STARTS_AT)
        "compared": current if upto >= min(end, today) else _totals(db, group, start, upto),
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


# --- heatmap ----------------------------------------------------------------------------------


def heatmap(db: Database, group: str = sports.ALL, year: int | None = None) -> dict[str, Any]:
    """Encoded routes for the map, filtered by sport group and year, with the choices that have routes."""
    where, params = sports.sql_filter(sports.selection(group) or sports.ALL)
    sql = (
        f"SELECT id, sport_type, summary_polyline FROM activities WHERE {where} "
        "AND summary_polyline IS NOT NULL AND summary_polyline != ''"
    )
    args: list[Any] = list(params)
    if year:
        sql += " AND start_date_local >= ? AND start_date_local < ?"
        args += [f"{year}-01-01", f"{year + 1}-01-01"]
    with db.connect() as conn:
        rows = conn.execute(sql + " ORDER BY start_date_local", args).fetchall()
        mapped = conn.execute(
            "SELECT sport_type, substr(start_date_local, 1, 4) AS y, COUNT(*) AS n FROM activities "
            "WHERE summary_polyline IS NOT NULL AND summary_polyline != '' GROUP BY sport_type, y"
        ).fetchall()
    groups: dict[str, int] = {}
    years: set[int] = set()
    for r in mapped:
        g = sports.group_of(r["sport_type"])
        groups[g] = groups.get(g, 0) + r["n"]
        years.add(int(r["y"]))
    return {
        "routes": [
            {"id": r["id"], "g": sports.group_of(r["sport_type"]), "p": r["summary_polyline"]} for r in rows
        ],
        "groups": {g: groups[g] for g in sports.GROUPS if g in groups},
        "years": sorted(years, reverse=True),
    }


def activity(db: Database, activity_id: int) -> dict[str, Any] | None:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT id, name, sport_type, start_date_local, distance, moving_time, elapsed_time, "
            "elevation_gain, average_speed, average_heartrate, max_heartrate, source, summary_polyline, raw "
            "FROM activities WHERE id = ?",
            (activity_id,),
        ).fetchone()
    if not row:
        return None
    found = dict(row)
    raw = found.pop("raw")
    return _with_group(found) | {"extras": details.extras(found["source"], found["sport_type"], raw)}


# --- activity calendar -------------------------------------------------------------------------


def calendar(db: Database, group: str, start: date, end: date) -> dict[str, Any]:
    """Per day in [start, end]: distance, moving time and number of activities of the group."""
    group = group if group in sports.NAMES else sports.ALL
    where, params = sports.sql_filter(group)
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT substr(start_date_local, 1, 10) AS day, COUNT(*) AS n, COALESCE(SUM(distance), 0) AS d, "
            "COALESCE(SUM(moving_time), 0) AS t FROM activities "
            f"WHERE {where} AND start_date_local >= ? AND start_date_local < ? GROUP BY day",
            (*params, start.isoformat(), (end + timedelta(days=1)).isoformat()),
        ).fetchall()
    return {
        "group": group,
        "measure": "distance" if group in sports.DISTANCE_GROUPS else "time",
        "start": start.isoformat(),
        "end": end.isoformat(),
        "days": {r["day"]: {"n": r["n"], "d": r["d"], "t": r["t"]} for r in rows},
    }


# --- year in review ----------------------------------------------------------------------------

EVEREST_M = 8848.86
EARTH_KM = 40075


def year_review(
    db: Database, year: int | None, today: date | None = None, group: str = sports.ALL
) -> dict[str, Any]:
    """Everything about one year – or, with ``year=None``, the whole history – for all sports together or
    one sport group: totals, sports, rhythm, highlights and best results."""
    today = today or date.today()
    where, params = sports.sql_filter(group)
    if year is None:
        with db.connect() as conn:
            first = conn.execute(
                f"SELECT MIN(start_date_local) FROM activities WHERE {where}", params
            ).fetchone()[0]
        start, end = (date.fromisoformat(first[:10]) if first else today), today
    else:
        start, end = date(year, 1, 1), date(year, 12, 31)
    upto = min(end, today)
    with db.connect() as conn:
        every = [
            _with_group(dict(r))
            for r in conn.execute(
                "SELECT id, name, sport_type, start_date_local, distance, moving_time, elapsed_time, "
                "elevation_gain, average_speed, average_heartrate, max_heartrate, source FROM activities "
                "WHERE start_date_local >= ? AND start_date_local < ? ORDER BY start_date_local",
                (start.isoformat(), (upto + timedelta(days=1)).isoformat()),  # a running year: up to today
            )
        ]
        rows = [a for a in every if sports.includes(group, a["group"])]
        years = [
            int(r[0])
            for r in conn.execute(
                "SELECT DISTINCT substr(start_date_local, 1, 4) FROM activities ORDER BY 1 DESC"
            )
        ]

    def totals(items: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "count": len(items),
            "distance": sum(a["distance"] for a in items),
            "moving_time": sum(a["moving_time"] for a in items),
            "elevation_gain": sum(a["elevation_gain"] for a in items),
        }

    by_group = {g: totals([a for a in rows if a["group"] == g]) for g in sports.GROUPS}
    # within one group the sports card shows its sport types instead (run, trail run, …)
    by_sport = (
        {}
        if group == sports.ALL or "," in group
        else {
            t: totals(items)
            for t in sorted({a["sport_type"] for a in rows})
            if (items := [a for a in rows if a["sport_type"] == t])
        }
    )
    days = sorted({a["start_date_local"][:10] for a in rows})
    streak = best_streak = 0
    previous_day: date | None = None
    for iso in days:
        day = date.fromisoformat(iso)
        streak = streak + 1 if previous_day and day - previous_day == timedelta(days=1) else 1
        best_streak, previous_day = max(best_streak, streak), day
    months = [totals([a for a in rows if int(a["start_date_local"][5:7]) == m]) for m in range(1, 13)]
    # for the whole history the rhythm over time is per year instead of per month
    per_year = (
        [
            {"year": y, **totals([a for a in rows if a["start_date_local"][:4] == str(y)])}
            for y in range(start.year, upto.year + 1)
        ]
        if year is None
        else []
    )
    weekdays = [0] * 7
    parts = {"morning": 0, "afternoon": 0, "evening": 0, "night": 0}
    for a in rows:
        weekdays[date.fromisoformat(a["start_date_local"][:10]).weekday()] += 1
        hour = int(a["start_date_local"][11:13])
        parts[
            "morning"
            if 5 <= hour < 12
            else "afternoon"
            if 12 <= hour < 18
            else "evening"
            if 18 <= hour < 23
            else "night"
        ] += 1
    moving = [a for a in rows if a["distance"]]
    # best result of the year on each record distance, marked when it is also the all-time best
    year_records = []
    for rec in records(db, today) if sports.includes(group, "run") else []:  # records are running ones
        best_this_year = (
            rec["best"]
            if year is None
            else next((r for r in rec["per_year"] if r["start_date_local"][:4] == str(year)), None)
        )
        if best_this_year:
            year_records.append(
                {
                    "key": rec["key"],
                    "run": best_this_year,
                    "count": rec["count"],
                    "personal_best": best_this_year["id"] == rec["best"]["id"],
                }
            )
    total = totals(rows)
    # the previous year up to the same day while this year is still running (nothing for all time)
    prev_upto = _year_ago(upto)
    with db.connect() as conn:
        prev = (
            None
            if year is None
            else conn.execute(
                "SELECT COUNT(*) AS count, COALESCE(SUM(distance), 0) AS distance, "
                "COALESCE(SUM(moving_time), 0) AS moving_time, "
                "COALESCE(SUM(elevation_gain), 0) AS elevation_gain "
                f"FROM activities WHERE {where} AND start_date_local >= ? AND start_date_local < ?",
                (*params, date(year - 1, 1, 1).isoformat(), (prev_upto + timedelta(days=1)).isoformat()),
            ).fetchone()
        )
    return {
        "year": year,
        "group": group,
        "groups": {g: sum(1 for a in every if a["group"] == g) for g in sports.GROUPS},  # for the chips
        "years": years,
        "start": start.isoformat(),
        "running": year is not None and upto < end,
        "upto": upto.isoformat(),
        "total": total,
        "previous": dict(prev) if prev else None,
        "everest": total["elevation_gain"] / EVEREST_M,
        "earth": total["distance"] / 1000 / EARTH_KM,
        "active_days": len(days),
        "days_in_period": (upto - start).days + 1,
        "best_streak": best_streak,
        "by_group": {g: v for g, v in by_group.items() if v["count"]},
        "by_sport": by_sport,
        "months": months,
        "per_year": per_year,
        "weekdays": weekdays,
        "parts_of_day": parts,
        "longest": max(moving, key=lambda a: a["distance"]) if moving else None,
        "longest_time": max(rows, key=lambda a: a["moving_time"]) if rows else None,
        "highest": max(moving, key=lambda a: a["elevation_gain"]) if moving else None,
        "records": year_records,
    }


# --- races and race preparation ----------------------------------------------------------------


def _activity_summary(db: Database, activity_id: int | None) -> dict[str, Any] | None:
    return activity(db, activity_id) if activity_id else None


def races(db: Database, today: date | None = None) -> list[dict[str, Any]]:
    """Marked races (past, with their activity) and planned ones (future, with a countdown)."""
    today = today or date.today()
    out = []
    for race in db.races():
        day = date.fromisoformat(race["date"])
        act = _activity_summary(db, race["activity_id"])
        if act:
            act.pop("summary_polyline", None)
        out.append({**race, "activity": act, "days_to_go": (day - today).days if day >= today else None})
    # upcoming first (soonest first), then past ones (latest first, as db.races() returns them)
    upcoming = sorted((r for r in out if r["days_to_go"] is not None), key=lambda r: r["days_to_go"])
    return upcoming + [r for r in out if r["days_to_go"] is None]


def race_prep(
    db: Database, race_id: int, weeks: int = 12, today: date | None = None
) -> dict[str, Any] | None:
    """The weeks before a race: running volume per week (week -1 is the 7 days before race day), the
    longest runs, totals and the taper (last two weeks compared with the peak week)."""
    today = today or date.today()
    race = next((r for r in races(db, today) if r["id"] == race_id), None)
    if not race:
        return None
    weeks = max(4, min(weeks, 52))
    race_day = date.fromisoformat(race["date"])
    where, params = sports.sql_filter("run")
    rows_out = []
    with db.connect() as conn:
        for i in range(weeks, 0, -1):
            start, end = race_day - timedelta(days=7 * i), race_day - timedelta(days=7 * (i - 1) + 1)
            runs = [
                _with_group(dict(r))
                for r in conn.execute(
                    "SELECT id, name, sport_type, start_date_local, distance, moving_time, elapsed_time, "
                    f"elevation_gain FROM activities WHERE {where} AND start_date_local >= ? "
                    "AND start_date_local < ? ORDER BY distance DESC",
                    (*params, start.isoformat(), (end + timedelta(days=1)).isoformat()),
                )
            ]
            if race["activity_id"]:
                runs = [r for r in runs if r["id"] != race["activity_id"]]
            rows_out.append(
                {
                    "week": -i,
                    "start": start.isoformat(),
                    "end": end.isoformat(),
                    "future": start > today,
                    "runs": len(runs),
                    "distance": sum(r["distance"] for r in runs),
                    "moving_time": sum(r["moving_time"] for r in runs),
                    "elevation_gain": sum(r["elevation_gain"] for r in runs),
                    "longest": runs[0] if runs else None,
                }
            )
    done = [w for w in rows_out if not w["future"]]
    peak = max(done, key=lambda w: w["distance"]) if done else None
    last_two = rows_out[-2:]
    taper = None
    if peak and peak["distance"] and all(not w["future"] for w in last_two):
        taper = 1 - (sum(w["distance"] for w in last_two) / 2) / peak["distance"]
    longest = max((w["longest"] for w in done if w["longest"]), key=lambda r: r["distance"], default=None)
    total = sum(w["distance"] for w in done)
    return {
        "race": race,
        "weeks": rows_out,
        "recovery": _recovery(db, race_day, today) if race_day < today else None,
        "summary": {
            "distance": total,
            "per_week": total / len(done) if done else 0,
            "moving_time": sum(w["moving_time"] for w in done),
            "elevation_gain": sum(w["elevation_gain"] for w in done),
            "runs": sum(w["runs"] for w in done),
            "peak_week": peak,
            "longest": longest,
            "taper": taper,
        },
    }


RECOVERY_WEEKS = 4


def _recovery(db: Database, race_day: date, today: date) -> dict[str, Any]:
    """After a race: the first run after race day and the running volume of the 4 weeks after it
    (week +1 = the 7 days after race day). Weeks that have not ended yet are marked."""
    where, params = sports.sql_filter("run")
    after = (race_day + timedelta(days=1)).isoformat()
    with db.connect() as conn:
        first = conn.execute(
            "SELECT id, name, sport_type, start_date_local, distance, moving_time, elapsed_time, "
            f"elevation_gain FROM activities WHERE {where} AND start_date_local >= ? "
            "ORDER BY start_date_local LIMIT 1",
            (*params, after),
        ).fetchone()
    weeks = []
    for i in range(1, RECOVERY_WEEKS + 1):
        start = race_day + timedelta(days=7 * (i - 1) + 1)
        end = start + timedelta(days=6)
        if start > today:
            break
        totals = _totals(db, "run", start, min(end, today))
        weeks.append(
            {
                "week": i,
                "start": start.isoformat(),
                "end": end.isoformat(),
                "partial": end > today,
                "runs": totals["count"],
                "distance": totals["distance"],
                "moving_time": totals["moving_time"],
                "elevation_gain": totals["elevation_gain"],
            }
        )
    first_run = _with_group(dict(first)) if first else None
    return {
        "first_run": first_run,
        "days_to_first_run": (date.fromisoformat(first_run["start_date_local"][:10]) - race_day).days
        if first_run
        else None,
        "days_since": (today - race_day).days,
        "weeks": weeks,
    }


# --- fitness: pace against heart rate ----------------------------------------------------------

FORM_TYPES = ("Run",)  # trail and treadmill paces say little about fitness
FORM_MIN_DISTANCE = 3000
FORM_MIN_TIME = 900
REFERENCE_HR = 150


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2


def form(db: Database, today: date | None = None) -> dict[str, Any]:
    """Running efficiency: metres covered per heartbeat (speed / average heart rate) for road runs with a
    heart rate. Rising means fitter; ``pace_at_hr`` turns it into the pace at 150 bpm."""
    today = today or date.today()
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id, name, sport_type, start_date_local, distance, moving_time, average_heartrate "
            f"FROM activities WHERE sport_type IN ({', '.join('?' * len(FORM_TYPES))}) AND distance >= ? "
            "AND moving_time >= ? AND average_heartrate BETWEEN 90 AND 210 ORDER BY start_date_local",
            (*FORM_TYPES, FORM_MIN_DISTANCE, FORM_MIN_TIME),
        ).fetchall()
    runs = []
    for r in rows:
        speed = r["distance"] / r["moving_time"] * 60  # metres per minute
        runs.append(
            {
                "id": r["id"],
                "name": r["name"],
                "date": r["start_date_local"][:10],
                "distance": r["distance"],
                "hr": r["average_heartrate"],
                "pace": r["moving_time"] / (r["distance"] / 1000),  # s/km
                "ef": speed / r["average_heartrate"],
            }
        )

    def window(days_ago: int, width: int = 30) -> dict[str, Any]:
        """Median efficiency of the runs in a window centred ``days_ago`` days back (or ending today)."""
        end = today - timedelta(days=max(0, days_ago - width // 2))
        start = end - timedelta(days=width)
        picked = [x["ef"] for x in runs if start.isoformat() < x["date"] <= end.isoformat()]
        ef = _median(picked)
        return {"ef": ef, "runs": len(picked), "pace_at_hr": 1000 / (ef * REFERENCE_HR) * 60 if ef else None}

    months: dict[str, list[float]] = {}
    for x in runs:
        months.setdefault(x["date"][:7], []).append(x["ef"])
    recent_from = (today - timedelta(days=90)).isoformat()
    return {
        "reference_hr": REFERENCE_HR,
        "runs": len(runs),
        "now": window(0),
        "three_months_ago": window(90),
        "year_ago": window(365),
        "monthly": [
            {
                "month": m,
                "ef": _median(v),
                "runs": len(v),
                "pace_at_hr": 1000 / (_median(v) * REFERENCE_HR) * 60,
            }
            for m, v in sorted(months.items())
        ],
        "recent": [x for x in runs if x["date"] >= recent_from],
    }


# --- yearly goals ------------------------------------------------------------------------------

GOAL_METRICS = {"distance": "distance", "time": "moving_time", "elevation": "elevation_gain"}
PACE_WEEKS = 8  # the projection uses the median of this many 7-day stretches ending today


def _daily(db: Database, group: str, metric: str, year: int) -> list[float]:
    """Cumulative total at the end of each day of ``year`` (index 0 = 1 January)."""
    where, params = sports.sql_filter(group)
    days = (date(year + 1, 1, 1) - date(year, 1, 1)).days
    per_day = [0.0] * days
    with db.connect() as conn:
        for day, value in conn.execute(
            f"SELECT substr(start_date_local, 1, 10), SUM({GOAL_METRICS[metric]}) FROM activities "
            f"WHERE {where} AND start_date_local >= ? AND start_date_local < ? GROUP BY 1",
            (*params, f"{year}-01-01", f"{year + 1}-01-01"),
        ):
            per_day[(date.fromisoformat(day) - date(year, 1, 1)).days] += value or 0
    total, out = 0.0, []
    for v in per_day:
        total += v
        out.append(round(total, 1))
    return out


def _same_dates(cumulative: list[float], from_year: int, to_year: int) -> list[float]:
    """A cumulative curve of ``from_year`` laid over the days of ``to_year`` by calendar date, so a leap
    year compares 1 March with 1 March (29 February takes 28 February's value when it is missing)."""
    first = date(from_year, 1, 1)
    out = []
    day = date(to_year, 1, 1)
    while day.year == to_year:
        try:
            same = day.replace(year=from_year)
        except ValueError:  # 29 February in a year without it
            same = date(from_year, 2, 28)
        out.append(cumulative[(same - first).days])
        day += timedelta(days=1)
    return out


def year_totals(db: Database) -> dict[str, dict[int, dict[str, float]]]:
    """Per sport group and year: distance, time and elevation, for "beat year X" goals."""
    out: dict[str, dict[int, dict[str, float]]] = {g: {} for g in sports.NAMES}
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT sport_type, CAST(substr(start_date_local, 1, 4) AS INTEGER) y, SUM(distance), "
            "SUM(moving_time), SUM(elevation_gain) FROM activities GROUP BY sport_type, y"
        ).fetchall()
    for sport_type, year, dist, secs, elev in rows:
        for group in (sports.group_of(sport_type), sports.ALL):
            t = out[group].setdefault(year, {"distance": 0.0, "time": 0.0, "elevation": 0.0})
            t["distance"] += dist or 0
            t["time"] += secs or 0
            t["elevation"] += elev or 0
    return {g: dict(sorted(years.items(), reverse=True)) for g, years in out.items() if years}


def goal_progress(db: Database, goal: dict[str, Any], today: date | None = None) -> dict[str, Any]:
    """Where a yearly goal stands: done, the linear plan for today, the pace needed for the rest of
    the year, a projection from recent weeks, and cumulative curves for the chart."""
    today = today or date.today()
    year, group, metric = goal["year"], goal["sport_group"], goal["metric"]
    first, last = date(year, 1, 1), date(year, 12, 31)
    days = (last - first).days + 1
    cumulative = _daily(db, group, metric, year)
    beat = (
        _same_dates(_daily(db, group, metric, goal["beat_year"]), goal["beat_year"], year)
        if goal["beat_year"]
        else None
    )
    target = goal["target"] if goal["target"] else (beat[-1] if beat else 0.0)

    # day index of today within the goal's year: -1 before it starts, days - 1 once it is over
    day = min(max((today - first).days, -1), days - 1)
    done = cumulative[day] if day >= 0 else 0.0
    remaining_days = days - 1 - day  # after today
    is_open = today <= last  # today still counts, the last day of the year included
    days_to_go = remaining_days + 1 if is_open and day >= 0 else remaining_days
    left = max(0.0, target - done)

    # recent pace: the median of the last 8 seven-day stretches, so one long race does not inflate it
    where, params = sports.sql_filter(group)
    with db.connect() as conn:
        rows = conn.execute(
            f"SELECT substr(start_date_local, 1, 10), {GOAL_METRICS[metric]} FROM activities "
            f"WHERE {where} AND start_date_local >= ? AND start_date_local < ?",
            (
                *params,
                (today - timedelta(days=7 * PACE_WEEKS - 1)).isoformat(),
                (today + timedelta(days=1)).isoformat(),
            ),
        ).fetchall()
    weeks = [0.0] * PACE_WEEKS
    for day_iso, value in rows:
        weeks[(today - date.fromisoformat(day_iso)).days // 7] += value or 0
    week_pace = _median(weeks) or 0.0

    # this calendar week: what is done and what it should be (the need as it was on Monday)
    monday = max(first, today - timedelta(days=today.weekday()))
    before = cumulative[(monday - first).days - 1] if first < monday <= last else 0.0
    days_from_monday = (last - monday).days + 1
    week_need = max(0.0, target - before) * 7 / days_from_monday if first <= monday <= last else 0.0

    projection = done + week_pace * remaining_days / 7
    if day < 0:
        state = "upcoming"  # the year has not begun: no verdict yet
    elif done >= target > 0:
        state = "done"
    elif not is_open:
        state = "missed"
    elif projection >= target:
        state = "on_track"
    elif projection >= 0.9 * target:
        state = "close"
    else:
        state = "behind"
    return {
        **goal,
        "target": target,
        "done": done,
        "day": day,
        "days": days,
        "plan_today": target * (day + 1) / days if day >= 0 else 0.0,
        "beat_today": beat[min(day, len(beat) - 1)] if beat and day >= 0 else None,
        "remaining_days": remaining_days,
        "need_per_week": left * 7 / days_to_go if days_to_go else None,
        "open": is_open,
        "week_pace": week_pace,
        "week_done": done - before if is_open and day >= 0 else 0.0,  # nothing this week in a past year
        "week_need": week_need,
        "projection": projection,
        "state": state,
        "cumulative": cumulative[: day + 1] if day >= 0 else [],
        "beat": beat,
    }


# --- weekly and monthly goals: a target every week (Monday–Sunday) or calendar month -----------------
# The target is fixed (and can change from a period on, or for one period only) or auto: the mean of the
# periods before plus a few per cent, within limits, set when the period starts.

GOAL_PERIODS = ("year", "month", "week")
GOAL_MODES = ("fixed", "auto")
PERIOD_HISTORY = {"week": 8, "month": 6}  # finished periods shown next to the current one
AUTO_BASE = {"week": 4, "month": 3}  # an auto target follows the mean of this many periods before
AUTO_STEP = {"distance": 500.0, "time": 900.0, "elevation": 50.0}  # auto targets rounded to these
AUTO_STEP_SWIM = 100.0


def period_start(period: str, day: date) -> date:
    return day - timedelta(days=day.weekday()) if period == "week" else day.replace(day=1)


def period_after(period: str, start: date) -> date:
    if period == "week":
        return start + timedelta(days=7)
    return date(start.year + start.month // 12, start.month % 12 + 1, 1)


def period_before(period: str, start: date) -> date:
    return period_start(period, start - timedelta(days=1))


def _goal_rules(goal: dict[str, Any], start: str) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The rule of a period goal for the period from ``start``: the one in force from a period on, and
    the one for that period only, if any."""
    changes = goal.get("changes") or [
        {"id": None, "start": None, "only": 0, "mode": "fixed", "target": goal["target"]}
    ]
    base = changes[0]
    for c in changes:  # the first without a start, then by start
        if not c["only"] and (c["start"] is None or c["start"] <= start):
            base = c
    only = next((c for c in changes if c["only"] and c["start"] == start), None)
    return base, only


def _rule(c: dict[str, Any]) -> dict[str, Any]:
    keys = ("id", "start", "only", "mode", "target", "increase", "min_target", "max_target")
    return {k: c.get(k) for k in keys}


PLAN_SLACK = (0.05, 0.15)  # of the target: this far behind the training plan is still on track / close


def _training_plan_share(
    db: Database, start: date, end: date, today: date, target: float, ran_today: bool
) -> dict[str, Any] | None:
    """What a running distance goal asks for by today when the training plan says which days carry the
    kilometres: following the plan is on track even with the long run on Sunday. Weeks without a planned
    run get an even share. A plan of more than the target is scaled down to it. None without a plan."""
    monday = start - timedelta(days=start.weekday())
    sunday = end + timedelta(days=(7 - end.weekday()) % 7 - 1)
    runs = [w for w in db.workouts(monday.isoformat(), sunday.isoformat()) if w["kind"] in RUN_KINDS]
    inside = [w for w in runs if start.isoformat() <= w["date"] < end.isoformat()]
    if target <= 0 or not inside or any(not w["distance"] for w in runs):
        return None
    planned: dict[str, float] = {}
    for w in runs:
        planned[w["date"]] = planned.get(w["date"], 0.0) + w["distance"]
    covered = {date.fromisoformat(d) - timedelta(days=date.fromisoformat(d).weekday()) for d in planned}
    days = [start + timedelta(days=i) for i in range((end - start).days)]
    has_plan = [d - timedelta(days=d.weekday()) in covered for d in days]
    share = [
        planned.get(d.isoformat(), 0.0) if c else target / len(days)
        for d, c in zip(days, has_plan, strict=True)
    ]
    scale = min(1.0, target / sum(share))
    day = (today - start).days
    # today's run counts once there is one, so the morning shows no shortfall
    now = sum(share[: day + ran_today]) * scale
    if day == len(days) - 1 and (ran_today or not share[day]):
        now = target  # nothing more to come
    todo = [
        w["distance"]
        for w in inside
        if w["status"] is None
        and (w["date"] > today.isoformat() or (w["date"] == today.isoformat() and not ran_today))
    ]
    return {
        "today": sum(share[: day + 1]) * scale,
        "now": now,
        "left": sum(todo),
        "covered": all(has_plan[day:]),  # the plan says what the rest of the period brings
    }


def period_goal_progress(
    db: Database, goal: dict[str, Any], today: date | None = None, history_periods: int | None = None
) -> dict[str, Any]:
    """Where a weekly or monthly goal stands: done in the current period against the training plan (a
    running distance with planned runs) or an even one, what is
    needed per day for the rest of it, and the finished periods before it (each against the target it
    had, hit or not, the streak)."""
    today = today or date.today()
    period, group, metric = goal["period"], goal["sport_group"], goal["metric"]
    start = period_start(period, today)
    end = period_after(period, start)
    starts = [start]
    for _ in range(PERIOD_HISTORY[period] if history_periods is None else history_periods):
        starts.insert(0, period_before(period, starts[0]))
    first = starts[0]
    for _ in range(AUTO_BASE[period]):  # what the auto target of the oldest one shown follows
        first = period_before(period, first)

    where, params = sports.sql_filter(group)
    per_day: dict[str, float] = {}
    with db.connect() as conn:
        for day_iso, value in conn.execute(
            f"SELECT substr(start_date_local, 1, 10), SUM({GOAL_METRICS[metric]}) FROM activities "
            f"WHERE {where} AND start_date_local >= ? AND start_date_local < ? GROUP BY 1",
            (*params, first.isoformat(), end.isoformat()),
        ):
            per_day[day_iso] = value or 0.0

    def total(a: date, b: date) -> float:
        return round(sum(v for d, v in per_day.items() if a.isoformat() <= d < b.isoformat()), 1)

    step = AUTO_STEP_SWIM if metric == "distance" and group == "swim" else AUTO_STEP[metric]

    def auto_base(s: date) -> float:
        before, sums = s, []
        for _ in range(AUTO_BASE[period]):
            before = period_before(period, before)
            sums.append(total(before, period_after(period, before)))
        return sum(sums) / len(sums)

    def target_of(s: date, with_only: bool = True) -> float:
        base, only = _goal_rules(goal, s.isoformat())
        rule = (only if with_only else None) or base
        if rule["mode"] != "auto":
            return rule["target"] or 0.0
        value = _round_half_up(auto_base(s) * (1 + (rule["increase"] or 0) / 100), step)
        if rule["max_target"]:
            value = min(value, rule["max_target"])
        return max(value, rule["min_target"] or step)

    # periods before the goal was set are shown, but do not count as hits or for the streak
    created = goal.get("created")
    since = period_start(period, date.fromisoformat(created[:10])).isoformat() if created else ""
    history = []
    for s in starts[:-1]:
        d, tgt = total(s, period_after(period, s)), target_of(s)
        entry = {"start": s.isoformat(), "done": d, "target": tgt, "hit": d >= tgt}
        if s.isoformat() < since:
            entry["before_goal"] = True
        history.append(entry)
    base, only = _goal_rules(goal, start.isoformat())
    target = target_of(start)
    usual = target_of(start, with_only=False) if only else None  # without the change for this period
    days = (end - start).days
    day = (today - start).days  # index of today within the period
    done = total(start, end)
    plan_today = target * (day + 1) / days
    plan_yesterday = target * day / days
    training = None
    if group == "run" and metric == "distance":
        ran_today = per_day.get(today.isoformat(), 0.0) > 0
        training = _training_plan_share(db, start, end, today, target, ran_today)
    if training:
        plan_today = training["today"]
    if done >= target:
        state = "done"
    elif training:
        behind = (training["now"] - done) / target
        state = "on_track" if behind <= PLAN_SLACK[0] else "close" if behind <= PLAN_SLACK[1] else "behind"
    elif done >= plan_today:
        state = "on_track"
    elif done >= plan_yesterday:
        state = "close"  # on plan once today's share is done
    else:
        state = "behind"
    streak = int(done >= target)
    for h in reversed(history):
        if not h["hit"] or h.get("before_goal"):
            break
        streak += 1
    upcoming = [
        _rule(c)
        for c in goal.get("changes", [])
        if not c["only"] and c["start"] and c["start"] > start.isoformat()
    ]
    result = {k: v for k, v in goal.items() if k != "changes"}
    return {
        **result,
        "target": target,
        "rule": _rule(base),
        "only": _rule(only) if only else None,
        "usual": usual,
        "auto_base": auto_base(start) if base["mode"] == "auto" else None,
        "auto_periods": AUTO_BASE[period],
        "upcoming": upcoming[0] if upcoming else None,
        "start": start.isoformat(),
        "end": (end - timedelta(days=1)).isoformat(),
        "next_start": end.isoformat(),
        "done": done,
        "day": day,
        "days": days,
        "plan_today": plan_today,
        # by the training plan: due so far, planned for the rest, and what that leaves short of the target
        "training_plan": {
            "due": training["now"],
            "left": training["left"],
            "short": max(0.0, target - done - training["left"]) if training["covered"] else None,
        }
        if training
        else None,
        "remaining_days": days - 1 - day,
        "need_per_day": max(0.0, target - done) / (days - day),
        "days_done": [
            total(start + timedelta(days=i), start + timedelta(days=i + 1)) for i in range(day + 1)
        ],
        "state": state,
        "history": history,
        "hits": sum(h["hit"] and not h.get("before_goal") for h in history),
        "streak": streak,
    }


def goals(db: Database, today: date | None = None) -> dict[str, Any]:
    return {
        "goals": [
            goal_progress(db, g, today) if g["period"] == "year" else period_goal_progress(db, g, today)
            for g in db.goals()
        ],
        "year_totals": year_totals(db),
    }


# --- year recap: what a year's story and reel images show ---------------------------------------------


def recap(db: Database, year: int, group: str = sports.ALL, today: date | None = None) -> dict[str, Any]:
    """One year for the images to share: the year in numbers, the previous year's totals (up to the same
    day while the year runs), its goals, races, repeated routes and the routes for the map."""
    today = today or date.today()
    review = year_review(db, year, today, group)
    last_day = min(date(year, 12, 31), today)

    yearly, periodic = [], []
    for g in db.goals():
        if (
            g["sport_group"] == sports.ALL
            and group != sports.ALL
            or not sports.includes(group, g["sport_group"])
        ):
            continue
        if g["period"] == "year":
            if g["year"] == year:
                p = goal_progress(db, g, last_day)
                yearly.append(
                    {k: p[k] for k in ("sport_group", "metric", "target", "beat_year", "done", "state")}
                )
            continue
        since = max(
            date(year, 1, 1), date.fromisoformat(g["created"]) if g.get("created") else date(year, 1, 1)
        )
        if since > last_day:
            continue
        start = period_start(g["period"], since)
        count, s = 0, period_start(g["period"], last_day)
        while s > start:
            s, count = period_before(g["period"], s), count + 1
        p = period_goal_progress(db, g, last_day, count)
        periods = [h for h in p["history"] if h["start"] >= start.isoformat()]
        if not review["running"] or p["state"] == "done":  # the current period counts once it is over or hit
            periods.append(
                {"start": p["start"], "done": p["done"], "target": p["target"], "hit": p["state"] == "done"}
            )
        # a week across New Year belongs to the year it starts in, so it is not counted in both
        periods = [h for h in periods if h["start"][:4] == str(year)]
        if periods:
            periodic.append(
                {
                    "sport_group": g["sport_group"],
                    "metric": g["metric"],
                    "period": g["period"],
                    "hits": sum(h["hit"] for h in periods),
                    "count": len(periods),
                }
            )

    race_list = []
    for r in races(db, today):
        act = r["activity"]
        if (
            r["date"].startswith(f"{year}-")
            and act
            and sports.includes(group, sports.group_of(act["sport_type"]))
        ):
            race_list.append(
                {
                    "name": r["name"],
                    "date": r["date"],
                    "distance": r["distance"] or act["distance"],
                    "moving_time": act["moving_time"],
                    "elapsed_time": act["elapsed_time"],
                }
            )
    race_list.sort(key=lambda r: r["date"])

    where, params = sports.sql_filter(group)
    with db.connect() as conn:
        active = [
            r[0]
            for r in conn.execute(
                f"SELECT DISTINCT substr(start_date_local, 1, 10) FROM activities WHERE {where} "
                "AND start_date_local >= ? AND start_date_local < ? ORDER BY 1",
                (*params, f"{year}-01-01", f"{year + 1}-01-01"),
            )
        ]
    c = courses.courses(db, group, year)
    favourite = c["courses"][0] if c["courses"] and c["courses"][0]["count"] > 1 else None
    return {
        **review,
        "goals": yearly,
        "period_goals": periodic,
        "races": race_list,
        "courses": {
            "index": c["index"],
            "repeated": c["repeated"],
            "favourite": {k: favourite[k] for k in ("name", "group", "count", "distance", "polyline")}
            if favourite
            else None,
        },
        "active_dates": active,
        "routes": [r["p"] for r in heatmap(db, group, year)["routes"]],
    }


# --- weight -------------------------------------------------------------------------------------

TREND_DAYS = 7  # the trend is the mean of the weigh-ins of this many days, so one day does not swing it


def weight(db: Database, days: int | None = 90, today: date | None = None) -> dict[str, Any]:
    """Weigh-ins of the last ``days`` (None: all), one per day (the last), with a 7-day trend and the
    trend's change over 7 and 30 days; the latest weigh-in in full."""
    today = today or date.today()
    per_day: dict[str, dict[str, Any]] = {}
    for r in db.weights():  # in time order: the last of a day wins
        per_day[r["date"]] = r
    if not per_day:
        return {
            "goal": weight_goal(db.get("weight_goal"), [], today),
            "latest": None,
            "days": [],
            "count": 0,
            "first": None,
            "change_7": None,
            "change_30": None,
        }
    out: list[dict[str, Any]] = []
    window: list[dict[str, Any]] = []
    for d in sorted(per_day):
        day = date.fromisoformat(d)
        window = [w for w in window if (day - date.fromisoformat(w["date"])).days < TREND_DAYS]
        window.append(per_day[d])
        out.append({**per_day[d], "trend": round(sum(w["weight"] for w in window) / len(window), 2)})

    def change(back: int) -> float | None:
        last = date.fromisoformat(out[-1]["date"])
        before = [o for o in out if (last - date.fromisoformat(o["date"])).days >= back]
        return round(out[-1]["trend"] - before[-1]["trend"], 2) if before else None

    since = (today - timedelta(days=days)).isoformat() if days else ""
    return {
        "goal": weight_goal(db.get("weight_goal"), out, today),
        "latest": out[-1],
        "days": [o for o in out if o["date"] > since],
        "count": len(out),
        "first": out[0]["date"],
        "change_7": change(7),
        "change_30": change(30),
    }


PACE_DAYS = 28  # the current pace: the trend's change over this many days, per week
GOAL_MARGIN = 0.3  # kg: within this of the planned line still counts as on track


def weight_goal(
    goal: dict[str, Any] | None, days: list[dict[str, Any]], today: date
) -> dict[str, Any] | None:
    """Where a weight goal stands: from the 7-day average when it was set to the target, an even plan to its
    day (if any), what is left, the pace needed and the pace of the last 4 weeks, when it would be reached."""
    if not goal:
        return None
    out: dict[str, Any] = {**goal, "start": None, "current": None, "left": None, "state": "no_data"}
    if not days:
        return out
    since = goal["since"]
    before = [d for d in days if d["date"] <= since]
    start = (before[-1] if before else days[0])["trend"]
    current, target = days[-1]["trend"], goal["target"]
    sign = 1 if target >= start else -1  # +1 gaining, -1 losing
    left = (target - current) * sign  # how far is still to go (≤ 0: reached)
    last = date.fromisoformat(days[-1]["date"])
    earlier = [d for d in days if (last - date.fromisoformat(d["date"])).days >= PACE_DAYS]
    pace = None
    if earlier and (last - date.fromisoformat(earlier[-1]["date"])).days <= 2 * PACE_DAYS:
        span = (last - date.fromisoformat(earlier[-1]["date"])).days
        pace = round((current - earlier[-1]["trend"]) * 7 / span, 2)  # kg a week, + up / − down
    out.update(
        start=start,
        current=current,
        left=round(max(0.0, left), 2),
        done_pct=max(0.0, min(100.0, 100 * (current - start) / (target - start)))
        if target != start
        else 100.0,
        pace=pace,
        need_per_week=None,
        planned_today=None,
        eta=None,
    )
    if pace and pace * sign > 0 and left > 0:
        out["eta"] = (today + timedelta(days=round(left / abs(pace) * 7))).isoformat()
    if left <= 0:
        out["state"] = "done"
        return out
    if goal.get("by"):
        by, set_on = date.fromisoformat(goal["by"]), date.fromisoformat(since)
        weeks_left = max((by - today).days, 0) / 7
        out["need_per_week"] = round(left / weeks_left, 2) if weeks_left else None
        share = min(1.0, max(0.0, (today - set_on).days / max(1, (by - set_on).days)))
        out["planned_today"] = round(start + (target - start) * share, 2)
        behind = (current - out["planned_today"]) * -sign  # > 0: further from the target than planned
        out["state"] = "missed" if today > by else "on_track" if behind <= GOAL_MARGIN else "behind"
    else:
        out["state"] = "on_track" if pace is not None and pace * sign > 0 else "in_progress"
    return out


# --- training plan ----------------------------------------------------------------------------

PLAN_KINDS = ("easy", "long", "quality", "race", "strength", "cross", "rest")
RUN_KINDS = ("easy", "long", "quality", "race")
# which activities count as doing a planned workout
KIND_GROUPS: dict[str, tuple[str, ...]] = {
    **{k: ("run",) for k in RUN_KINDS},
    "strength": ("other",),
    "cross": ("walk", "ride", "swim", "other"),
    "rest": (),
}
PLAN_WEEKS_AROUND = (1, 4)  # without a range: last week and four weeks ahead, or the whole plan around them


def _workout_state(w: dict[str, Any], today: date) -> str:
    if w["status"]:
        return w["status"]  # done or skipped, set by hand
    if w["kind"] == "rest":
        return "rest"
    if w["activities"]:
        return "done"
    day = date.fromisoformat(w["date"])
    return "missed" if day < today else "today" if day == today else "planned"


def _match(workouts: list[dict[str, Any]], acts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Gives each workout of a day the activities of its sport groups, one each in time order (the last
    workout of a kind takes what is left). Returns the activities no workout took."""
    left = list(acts)
    # the narrowest kinds choose first: a gym session goes to "strength", not to "cross" next to it
    ordered = sorted(workouts, key=lambda w: len(KIND_GROUPS[w["kind"]]))
    for i, w in enumerate(ordered):
        groups = KIND_GROUPS[w["kind"]]
        mine = [a for a in left if a["group"] in groups]
        later = any(set(KIND_GROUPS[o["kind"]]) & set(groups) for o in ordered[i + 1 :])
        w["activities"] = mine[:1] if later else mine
        left = [a for a in left if a not in w["activities"]]
    return left


def plan(
    db: Database,
    first: date | None = None,
    last: date | None = None,
    today: date | None = None,
    clip: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """Planned workouts week by week (Monday to Sunday), each with the activities that did it and a state:
    done, skipped, missed, today, planned or rest. Weeks also count running that was not planned.
    ``clip`` (first and last day, of a block) keeps only those days in the weeks and the totals."""
    today = today or date.today()
    all_days = [w["date"] for w in db.workouts()]
    plan_range = {"first": min(all_days), "last": max(all_days)} if all_days else None
    monday = today - timedelta(days=today.weekday())
    if first is None:
        first = monday - timedelta(weeks=PLAN_WEEKS_AROUND[0])
        if plan_range:
            first = min(first, date.fromisoformat(plan_range["first"]))
    if last is None:
        last = monday + timedelta(weeks=PLAN_WEEKS_AROUND[1], days=-1)
        if plan_range:
            last = max(last, date.fromisoformat(plan_range["last"]))
    first -= timedelta(days=first.weekday())
    last += timedelta(days=6 - last.weekday())
    workouts = db.workouts(first.isoformat(), last.isoformat())
    with db.connect() as conn:
        acts = [
            _with_group(dict(r))
            for r in conn.execute(
                "SELECT id, name, sport_type, start_date_local, distance, moving_time, elevation_gain, "
                "source FROM activities WHERE start_date_local >= ? AND start_date_local < ? "
                "ORDER BY start_date_local",
                (first.isoformat(), (last + timedelta(days=1)).isoformat()),
            )
        ]
    by_day: dict[str, list[dict[str, Any]]] = {}
    for a in acts:
        by_day.setdefault(a["start_date_local"][:10], []).append(a)
    planned_by_day: dict[str, list[dict[str, Any]]] = {}
    for w in workouts:
        planned_by_day.setdefault(w["date"], []).append(w)
    extra_by_day = {day: _match(ws, by_day.get(day, [])) for day, ws in planned_by_day.items()}

    weeks = []
    start = first
    while start <= last:
        end = start + timedelta(days=6)
        days = [(start + timedelta(days=i)).isoformat() for i in range(7)]
        if clip:
            days = [d for d in days if clip[0] <= d <= clip[1]]
        items = [w for d in days for w in planned_by_day.get(d, [])]
        for w in items:
            w["state"] = _workout_state(w, today)
        runs = [a for d in days for a in by_day.get(d, []) if a["group"] == "run"]
        extra = [
            a
            for d in days
            for a in (extra_by_day[d] if d in extra_by_day else by_day.get(d, []))
            if a["group"] == "run"
        ]
        # past days, and today once its workout is done or skipped, like the distance done to date
        past = [
            w
            for w in items
            if w["kind"] != "rest"
            and (
                w["date"] < today.isoformat()
                or (w["date"] == today.isoformat() and w["state"] in ("done", "skipped"))
            )
        ]
        weeks.append(
            {
                "start": start.isoformat(),
                "end": end.isoformat(),
                "current": start <= today <= end,
                "workouts": items,
                "extra": extra,  # runs on days without a planned run
                "planned_distance": sum(w["distance"] or 0 for w in items if w["kind"] in RUN_KINDS),
                "done_distance": sum(a["distance"] for a in runs),
                "planned_count": sum(1 for w in items if w["kind"] != "rest"),
                "done_count": sum(1 for w in items if w["state"] == "done"),
                "past_count": len(past),
                "past_done": sum(1 for w in past if w["state"] == "done"),
            }
        )
        start += timedelta(weeks=1)
    # planned up to today: today's run only once it is done or skipped, so the morning shows no shortfall
    to_date = [
        w
        for wk in weeks
        for w in wk["workouts"]
        if w["kind"] in RUN_KINDS
        and (
            w["date"] < today.isoformat()
            or (w["date"] == today.isoformat() and w["state"] in ("done", "skipped"))
        )
    ]
    return {
        "today": today.isoformat(),
        "start": first.isoformat(),
        "end": last.isoformat(),
        "range": plan_range,
        "weeks": weeks,
        "totals": {
            "planned_distance": sum(wk["planned_distance"] for wk in weeks),
            "planned_to_date": sum(w["distance"] or 0 for w in to_date),
            # running since the first day of the plan (or block), so weeks shown before it do not count
            "done_distance": sum(
                a["distance"]
                for a in acts
                if a["group"] == "run"
                and plan_range
                and (clip[0] if clip else plan_range["first"])
                <= a["start_date_local"][:10]
                <= min(today.isoformat(), clip[1] if clip else today.isoformat())
            ),
            "past_count": sum(wk["past_count"] for wk in weeks),
            "past_done": sum(wk["past_done"] for wk in weeks),
        },
    }


def plan_blocks(db: Database, today: date | None = None) -> list[dict[str, Any]]:
    """The blocks of the plan, each with its totals (as :func:`plan` gives them for the block) and when it
    is: past, current or next."""
    today = today or date.today()
    out = []
    for b in db.plan_blocks():
        first, last = date.fromisoformat(b["start"]), date.fromisoformat(b["end"])
        totals = plan(db, first, last, today, clip=(b["start"], b["end"]))["totals"]
        when = "past" if last < today else "next" if first > today else "current"
        out.append(b | {"when": when, "totals": totals})
    return out


def default_block(blocks: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The block the plan opens on: the current one, else the next, else the last that is over."""
    for when in ("current", "next"):
        found = [b for b in blocks if b["when"] == when]
        if found:
            return found[0]
    return blocks[-1] if blocks else None


def plan_today(db: Database, today: date | None = None) -> dict[str, Any] | None:
    """For the dashboard: this week of the plan with its workouts, today's and the next one. None without a
    plan for this week."""
    today = today or date.today()
    monday = today - timedelta(days=today.weekday())
    week = plan(db, monday, monday + timedelta(days=6), today)["weeks"][0]
    if not week["workouts"]:
        return None
    upcoming = [w for w in week["workouts"] if w["date"] > today.isoformat() and w["kind"] != "rest"]
    if not upcoming:
        later = db.workouts((today + timedelta(days=1)).isoformat())
        upcoming = [w for w in later if w["kind"] != "rest"]
    return {
        "week": {k: v for k, v in week.items() if k != "workouts"} | {"workouts": len(week["workouts"])},
        "today": [w for w in week["workouts"] if w["date"] == today.isoformat()],
        "days": week["workouts"],
        "next": upcoming[0] if upcoming else None,
    }


def _round_half_up(value: float, step: float) -> float:
    """To the nearest ``step``, halves up (round() would go to the even one: 11 250 m → 11 000)."""
    return math.floor(value / step + 0.5) * step
