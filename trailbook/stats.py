"""Aggregations for the dashboard. All dates use the athlete's local time."""

from datetime import date, timedelta
from typing import Any

from .db import Database

RUN_TYPES = ("Run", "TrailRun", "VirtualRun")
_RUNS = f"sport_type IN ({', '.join('?' * len(RUN_TYPES))})"


def _totals(db: Database, start: date, end: date) -> dict[str, Any]:
    """Runs with start_date_local in [start, end] (whole days)."""
    with db.connect() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS count, COALESCE(SUM(distance), 0) AS distance, "
            "COALESCE(SUM(moving_time), 0) AS moving_time, "
            "COALESCE(SUM(elevation_gain), 0) AS elevation_gain "
            f"FROM activities WHERE {_RUNS} AND start_date_local >= ? AND start_date_local < ?",
            (*RUN_TYPES, start.isoformat(), (end + timedelta(days=1)).isoformat()),
        ).fetchone()
    return dict(row)


def _year_ago(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:  # 29 February
        return d.replace(year=d.year - 1, day=28)


def _period(db: Database, start: date, today: date) -> dict[str, Any]:
    return {
        "start": start.isoformat(),
        "current": _totals(db, start, today),
        # same period one year earlier, up to the same day, for a fair comparison
        "previous_year": _totals(db, _year_ago(start), _year_ago(today)),
    }


def _weekly(db: Database, today: date, weeks: int) -> list[dict[str, Any]]:
    monday = today - timedelta(days=today.weekday())
    out = []
    for back in range(weeks - 1, -1, -1):
        start = monday - timedelta(weeks=back)
        totals = _totals(db, start, start + timedelta(days=6))
        out.append({"week_start": start.isoformat(), **totals})
    return out


def _streak(db: Database, today: date) -> int:
    """Consecutive weeks with at least one run, ending this week (or last week if this one is empty)."""
    monday = today - timedelta(days=today.weekday())
    streak, back = 0, 0
    while True:
        start = monday - timedelta(weeks=back)
        if _totals(db, start, start + timedelta(days=6))["count"]:
            streak += 1
        elif back > 0:
            break
        back += 1
        if back > 520:
            break
    return streak


def dashboard(db: Database, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    with db.connect() as conn:
        recent = [
            dict(r)
            for r in conn.execute(
                "SELECT id, name, sport_type, start_date_local, distance, moving_time, elevation_gain, "
                "source FROM activities ORDER BY start_date_local DESC LIMIT 8"
            )
        ]
        first = conn.execute(
            f"SELECT MIN(start_date_local) FROM activities WHERE {_RUNS}", RUN_TYPES
        ).fetchone()[0]
    return {
        "today": today.isoformat(),
        "week": _period(db, today - timedelta(days=today.weekday()), today),
        "month": _period(db, today.replace(day=1), today),
        "year": _period(db, today.replace(month=1, day=1), today),
        "all_time": _totals(db, date(1970, 1, 1), today) | {"since": first[:10] if first else None},
        "weekly": _weekly(db, today, 12),
        "streak_weeks": _streak(db, today),
        "recent": recent,
    }


SORT_COLUMNS = {
    "date": "start_date_local",
    "distance": "distance",
    "time": "moving_time",
    "elevation": "elevation_gain",
}


def activities(
    db: Database, offset: int = 0, limit: int = 50, sort: str = "date", order: str = "desc"
) -> dict[str, Any]:
    column = SORT_COLUMNS.get(sort, "start_date_local")
    direction = "ASC" if order == "asc" else "DESC"
    limit = max(1, min(limit, 200))
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id, name, sport_type, start_date_local, distance, moving_time, elapsed_time, "
            "elevation_gain, average_speed, average_heartrate, max_heartrate, source "
            f"FROM activities ORDER BY {column} {direction}, id DESC LIMIT ? OFFSET ?",
            (limit, max(0, offset)),
        ).fetchall()
        total = conn.execute("SELECT COUNT(*) FROM activities").fetchone()[0]
    return {"total": total, "items": [dict(r) for r in rows]}
