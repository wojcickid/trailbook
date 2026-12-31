"""SQLite storage: settings (key/value JSON) and activities."""

import json
import sqlite3
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 11

ACTIVITY_COLUMNS = (
    "id",
    "name",
    "sport_type",
    "start_date",
    "start_date_local",
    "distance",
    "moving_time",
    "elapsed_time",
    "elevation_gain",
    "average_speed",
    "average_heartrate",
    "max_heartrate",
    "summary_polyline",
    "gear_id",
    "source",
    "raw",
)


class _Connection(sqlite3.Connection):
    """``with db.connect() as conn:`` commits (or rolls back) and also closes the connection; a plain
    sqlite3 connection only commits and stays open until the garbage collector finds it."""

    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.close()


class Database:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._migrate()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10, factory=_Connection)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
        except sqlite3.Error:  # e.g. not a database file: do not leave it open
            conn.close()
            raise
        return conn

    def _migrate(self) -> None:
        with self.connect() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version < 1:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS settings (
                        key   TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS activities (
                        id                INTEGER PRIMARY KEY,
                        name              TEXT NOT NULL,
                        sport_type        TEXT NOT NULL,
                        start_date        TEXT NOT NULL,   -- UTC, ISO 8601
                        start_date_local  TEXT NOT NULL,   -- athlete's local time, no offset
                        distance          REAL NOT NULL,   -- metres
                        moving_time       INTEGER NOT NULL, -- seconds
                        elapsed_time      INTEGER NOT NULL, -- seconds
                        elevation_gain    REAL NOT NULL,   -- metres
                        average_speed     REAL,            -- m/s
                        average_heartrate REAL,
                        max_heartrate     REAL,
                        summary_polyline  TEXT,
                        gear_id           TEXT,
                        source            TEXT NOT NULL,   -- 'strava', 'archive', 'manual' or 'demo'
                        raw               TEXT             -- original API payload, for future features
                    );
                    CREATE INDEX IF NOT EXISTS idx_activities_start ON activities(start_date_local);
                    """
                )
            if version < 2:
                # races: past ones point at their activity, future ones only have a date and distance
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS races (
                        id          INTEGER PRIMARY KEY AUTOINCREMENT,
                        name        TEXT NOT NULL,
                        date        TEXT NOT NULL,   -- YYYY-MM-DD, local
                        distance    REAL NOT NULL,   -- metres
                        activity_id INTEGER UNIQUE   -- NULL for a race that has not happened yet
                    );
                    """
                )
            if version < 3:
                # activities added by hand (source 'manual', negative ids) until the next archive import
                conn.execute("CREATE INDEX IF NOT EXISTS idx_activities_source ON activities(source)")
            if version < 4:
                # yearly goals: a fixed target, or "beat year X" (the target is that year's total)
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS goals (
                        id          INTEGER PRIMARY KEY AUTOINCREMENT,
                        sport_group TEXT NOT NULL,     -- run, walk, ride, swim, other or all
                        year        INTEGER NOT NULL,
                        metric      TEXT NOT NULL,     -- distance (m), time (s) or elevation (m)
                        target      REAL,              -- NULL when beat_year is set
                        beat_year   INTEGER,
                        dashboard   INTEGER NOT NULL DEFAULT 1  -- shown as a tile on the dashboard
                    );
                    """
                )
            if version < 5:
                # training plan: workouts planned on days, compared with the activities of those days
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS plan_workouts (
                        id        INTEGER PRIMARY KEY AUTOINCREMENT,
                        date      TEXT NOT NULL,   -- YYYY-MM-DD, local
                        time      TEXT,            -- HH:MM, local; NULL when any time of day will do
                        kind      TEXT NOT NULL,   -- easy, long, quality, race, strength, cross or rest
                        title     TEXT NOT NULL,
                        distance  REAL,            -- metres
                        duration  INTEGER,         -- seconds
                        notes     TEXT NOT NULL DEFAULT '',
                        status    TEXT             -- NULL: from the activities, or 'done'/'skipped' by hand
                    );
                    CREATE INDEX IF NOT EXISTS idx_plan_date ON plan_workouts(date);
                    """
                )
            if version < 6:
                # workout steps (JSON, see garmin_plan) and where a workout stands in the Garmin calendar:
                # its entry there, '<template hash>@<day>' as sent, why the last sending failed
                have = {r[1] for r in conn.execute("PRAGMA table_info(plan_workouts)")}
                for column, kind in (
                    ("steps", "TEXT"),
                    ("garmin_schedule", "INTEGER"),
                    ("garmin_sent", "TEXT"),
                    ("garmin_error", "TEXT"),
                ):
                    if column not in have:
                        conn.execute(f"ALTER TABLE plan_workouts ADD COLUMN {column} {kind}")
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS garmin_templates (
                        hash       TEXT PRIMARY KEY,  -- the workout's content (garmin_plan.fingerprint)
                        workout_id INTEGER NOT NULL,  -- in the Garmin library
                        kept       INTEGER NOT NULL DEFAULT 0  -- used by entries left on Garmin: kept there
                    );
                    """
                )
            # goals for every week or month besides the yearly ones (their year is when they were set)
            if version < 7 and "period" not in {r[1] for r in conn.execute("PRAGMA table_info(goals)")}:
                conn.execute("ALTER TABLE goals ADD COLUMN period TEXT NOT NULL DEFAULT 'year'")
            if version < 8:
                # weigh-ins from Garmin Connect (a smart scale or entered in the app); masses in kg
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS weights (
                        id          INTEGER PRIMARY KEY,  -- Garmin's samplePk
                        date        TEXT NOT NULL,        -- local day, YYYY-MM-DD
                        time        INTEGER NOT NULL,     -- UTC, ms since 1970
                        weight      REAL NOT NULL,
                        bmi         REAL,
                        body_fat    REAL,                 -- %
                        body_water  REAL,                 -- %
                        muscle_mass REAL,
                        bone_mass   REAL,
                        source      TEXT
                    );
                    CREATE INDEX IF NOT EXISTS idx_weights_date ON weights(date);
                    """
                )
            if version < 9:
                # what a weekly or monthly goal asks for, and since when: the rule set with the goal (no
                # start), changes from a period on, and a different target for one period only
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS goal_changes (
                        id         INTEGER PRIMARY KEY AUTOINCREMENT,
                        goal_id    INTEGER NOT NULL,
                        start      TEXT,              -- first day of the period it applies from; NULL: always
                        only       INTEGER NOT NULL DEFAULT 0,  -- 1: that one period only
                        mode       TEXT NOT NULL DEFAULT 'fixed',  -- fixed, or auto (from the periods before)
                        target     REAL,              -- fixed
                        increase   REAL,              -- auto: % over the mean of the periods before
                        min_target REAL,              -- auto: never below
                        max_target REAL               -- auto: never above (NULL: no limit)
                    );
                    CREATE INDEX IF NOT EXISTS idx_goal_changes_goal ON goal_changes(goal_id);
                    INSERT INTO goal_changes (goal_id, mode, target)
                        SELECT id, 'fixed', target FROM goals
                        WHERE period != 'year' AND id NOT IN (SELECT goal_id FROM goal_changes);
                    """
                )
            # the day a goal was set: a weekly or monthly one counts in a year's recap from then on
            if version < 10 and "created" not in {r[1] for r in conn.execute("PRAGMA table_info(goals)")}:
                conn.execute("ALTER TABLE goals ADD COLUMN created TEXT")
            if version < 11:
                # named blocks of the plan ("Q4", "January"): spans of days that never overlap, so a workout
                # belongs to the block its day falls in, whichever way it was added
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS plan_blocks (
                        id    INTEGER PRIMARY KEY AUTOINCREMENT,
                        name  TEXT NOT NULL,
                        start TEXT NOT NULL,  -- first day, YYYY-MM-DD
                        end   TEXT NOT NULL   -- last day, included
                    );
                    """
                )
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    # --- settings -----------------------------------------------------------------------------

    def get(self, key: str, default: Any = None) -> Any:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    def set(self, key: str, value: Any) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, json.dumps(value)),
            )

    def delete(self, *keys: str) -> None:
        with self.connect() as conn:
            conn.executemany("DELETE FROM settings WHERE key = ?", [(k,) for k in keys])

    # --- activities ---------------------------------------------------------------------------

    def upsert_activities(self, activities: Iterable[dict[str, Any]]) -> int:
        rows = [tuple(a.get(c) for c in ACTIVITY_COLUMNS) for a in activities]
        if not rows:
            return 0
        placeholders = ", ".join("?" * len(ACTIVITY_COLUMNS))
        # a route is kept when the new data has none (the archive CSV has no geometry, the files do)
        updates = ", ".join(
            f"{c} = COALESCE(excluded.{c}, activities.{c})"
            if c == "summary_polyline"
            else f"{c} = excluded.{c}"
            for c in ACTIVITY_COLUMNS
            if c != "id"
        )
        with self.connect() as conn:
            conn.executemany(
                f"INSERT INTO activities ({', '.join(ACTIVITY_COLUMNS)}) VALUES ({placeholders}) "
                f"ON CONFLICT(id) DO UPDATE SET {updates}",
                rows,
            )
        return len(rows)

    def set_polylines(self, updates: Iterable[tuple[str, int]]) -> None:
        """(encoded polyline, activity id) pairs."""
        with self.connect() as conn:
            conn.executemany("UPDATE activities SET summary_polyline = ? WHERE id = ?", list(updates))

    def ids_with_polyline(self) -> frozenset[int]:  # inside this class `set` is the settings method
        with self.connect() as conn:
            rows = conn.execute("SELECT id FROM activities WHERE summary_polyline IS NOT NULL")
            return frozenset(r[0] for r in rows)

    # --- races --------------------------------------------------------------------------------

    def races(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM races ORDER BY date DESC, id DESC")]

    def add_race(self, name: str, day: str, distance: float, activity_id: int | None = None) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO races (name, date, distance, activity_id) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(activity_id) DO UPDATE SET name = excluded.name",
                (name, day, distance, activity_id),
            )
            return cur.lastrowid

    def delete_race(self, race_id: int) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM races WHERE id = ?", (race_id,))

    # --- activities added by hand -------------------------------------------------------------

    def next_manual_id(self) -> int:
        """Activities added by hand get negative ids, so they never meet a Strava id."""
        with self.connect() as conn:
            lowest = conn.execute("SELECT MIN(id) FROM activities WHERE id < 0").fetchone()[0]
        return (lowest or 0) - 1

    def delete_manual(self, activity_id: int) -> bool:
        """Deletes an activity added by hand, and the race marked on it."""
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM activities WHERE id = ? AND source = 'manual'", (activity_id,))
            if cur.rowcount:
                conn.execute("DELETE FROM races WHERE activity_id = ?", (activity_id,))
            return bool(cur.rowcount)

    def replace_manual(
        self, until_day: str, group_of: Callable[[str], str], new_ids: Iterable[int]
    ) -> dict[str, int]:
        """After an archive import or a Garmin fetch: deletes activities added by hand up to ``until_day``
        (YYYY-MM-DD, the last day in the new data) that now have a real counterpart among ``new_ids``
        (the activities just added): one of the same day and sport group with a similar distance, each
        used once, the closest start first. One added by hand with no counterpart stays. A race marked
        on a replaced one moves to its counterpart."""
        new_ids = set(new_ids)
        with self.connect() as conn:
            manual = conn.execute(
                "SELECT id, sport_type, start_date_local, distance FROM activities "
                "WHERE source = 'manual' AND substr(start_date_local, 1, 10) <= ? "
                "ORDER BY start_date_local",
                (until_day,),
            ).fetchall()
            used: set[int] = set()
            replaced: list[tuple[int, int]] = []  # (manual id, counterpart id)
            for m in manual:
                day = m["start_date_local"][:10]
                candidates = [
                    c
                    for c in conn.execute(
                        "SELECT id, sport_type, start_date_local, distance FROM activities "
                        "WHERE source != 'manual' AND substr(start_date_local, 1, 10) = ?",
                        (day,),
                    )
                    if c["id"] in new_ids
                    and c["id"] not in used
                    and group_of(c["sport_type"]) == group_of(m["sport_type"])
                    and _similar_distance(m["distance"], c["distance"])
                ]
                best = min(
                    candidates,
                    key=lambda c: abs(_minutes(c["start_date_local"]) - _minutes(m["start_date_local"])),
                    default=None,
                )
                if best:
                    used.add(best["id"])
                    replaced.append((m["id"], best["id"]))
            moved = 0
            for manual_id, real_id in replaced:
                race = conn.execute("SELECT id FROM races WHERE activity_id = ?", (manual_id,)).fetchone()
                if not race:
                    continue
                taken = conn.execute("SELECT 1 FROM races WHERE activity_id = ?", (real_id,)).fetchone()
                if taken:  # the real one already has its race: this one stays without an activity
                    conn.execute("UPDATE races SET activity_id = NULL WHERE id = ?", (race["id"],))
                    continue
                distance = conn.execute("SELECT distance FROM activities WHERE id = ?", (real_id,)).fetchone()
                conn.execute(
                    "UPDATE races SET activity_id = ?, distance = ? WHERE id = ?",
                    (real_id, distance[0], race["id"]),
                )
                moved += 1
            conn.executemany("DELETE FROM activities WHERE id = ?", [(m,) for m, _ in replaced])
        return {"removed": len(replaced), "races_moved": moved}

    def sources(self) -> dict[str, Any]:
        """Where the data comes from: up to which day the archive reaches, how many were added by hand."""
        with self.connect() as conn:
            archive = conn.execute(
                "SELECT COUNT(*), MAX(start_date_local) FROM activities WHERE source = 'archive'"
            ).fetchone()
            manual = conn.execute(
                "SELECT COUNT(*), MIN(start_date_local), MAX(start_date_local) FROM activities "
                "WHERE source = 'manual'"
            ).fetchone()
        return {
            "archive_count": archive[0],
            "archive_until": archive[1],
            "manual_count": manual[0],
            "manual_from": manual[1],
            "manual_to": manual[2],
        }

    # --- goals --------------------------------------------------------------------------------

    GOAL_RULE = ("mode", "target", "increase", "min_target", "max_target")

    def goals(self) -> list[dict[str, Any]]:
        """All goals; weekly and monthly ones with their ``changes`` (the first one without a start)."""
        with self.connect() as conn:
            goals = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM goals ORDER BY "
                    "CASE period WHEN 'week' THEN 0 WHEN 'month' THEN 1 ELSE 2 END, year DESC, id"
                )
            ]
            changes: dict[int, list[dict[str, Any]]] = {}
            for r in conn.execute("SELECT * FROM goal_changes ORDER BY start IS NOT NULL, start, id"):
                changes.setdefault(r["goal_id"], []).append(dict(r))
        for g in goals:
            if g["period"] != "year":
                g["changes"] = changes.get(g["id"], [])
        return goals

    def add_goal(
        self,
        sport_group: str,
        year: int,
        metric: str,
        target: float | None,
        beat_year: int | None,
        period: str = "year",
        rule: dict[str, Any] | None = None,
    ) -> int:
        """A goal; a weekly or monthly one with its ``rule`` (mode, target or increase/min/max)."""
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO goals (sport_group, year, metric, target, beat_year, period, created) "
                "VALUES (?, ?, ?, ?, ?, ?, date('now', 'localtime'))",
                (sport_group, year, metric, target, beat_year, period),
            )
            if period != "year":
                rule = rule or {"mode": "fixed", "target": target}
                conn.execute(
                    "INSERT INTO goal_changes (goal_id, mode, target, increase, min_target, max_target) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (cur.lastrowid, *(rule.get(c) for c in self.GOAL_RULE)),
                )
            return cur.lastrowid

    def change_goal(self, goal_id: int, start: str, only: bool, rule: dict[str, Any]) -> int | None:
        """A weekly or monthly goal asks for ``rule`` from the period starting on ``start`` (only then,
        with ``only``). A change from a period on replaces whatever was set for it and after it."""
        with self.connect() as conn:
            if not conn.execute(
                "SELECT 1 FROM goals WHERE id = ? AND period != 'year'", (goal_id,)
            ).fetchone():
                return None
            if only:
                conn.execute(
                    "DELETE FROM goal_changes WHERE goal_id = ? AND only = 1 AND start = ?", (goal_id, start)
                )
            else:
                conn.execute("DELETE FROM goal_changes WHERE goal_id = ? AND start >= ?", (goal_id, start))
            cur = conn.execute(
                "INSERT INTO goal_changes (goal_id, start, only, mode, target, increase, min_target, "
                "max_target) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (goal_id, start, int(only), *(rule.get(c) for c in self.GOAL_RULE)),
            )
            return cur.lastrowid

    def undo_goal_change(self, goal_id: int, change_id: int, since: str) -> bool:
        """Takes back a change that applies from ``since`` or later (never the goal's first rule)."""
        with self.connect() as conn:
            cur = conn.execute(
                "DELETE FROM goal_changes WHERE id = ? AND goal_id = ? AND start >= ?",
                (change_id, goal_id, since),
            )
            return bool(cur.rowcount)

    def show_goal_on_dashboard(self, goal_id: int, show: bool) -> bool:
        with self.connect() as conn:
            cur = conn.execute("UPDATE goals SET dashboard = ? WHERE id = ?", (int(show), goal_id))
            return bool(cur.rowcount)

    def delete_goal(self, goal_id: int) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM goal_changes WHERE goal_id = ?", (goal_id,))
            conn.execute("DELETE FROM goals WHERE id = ?", (goal_id,))

    # --- training plan ------------------------------------------------------------------------

    WORKOUT_COLUMNS = ("date", "time", "kind", "title", "distance", "duration", "notes", "steps")

    @staticmethod
    def _workout(row: sqlite3.Row) -> dict[str, Any]:
        w = dict(row)
        w["steps"] = json.loads(w["steps"]) if w["steps"] else None
        return w

    def _workout_values(self, workout: dict[str, Any]) -> tuple[Any, ...]:
        w = {"notes": ""} | workout
        w["steps"] = json.dumps(w["steps"], ensure_ascii=False) if w.get("steps") else None
        return tuple(w.get(c) for c in self.WORKOUT_COLUMNS)

    def workouts(self, first: str | None = None, last: str | None = None) -> list[dict[str, Any]]:
        """Planned workouts between two days (YYYY-MM-DD, both included), in day and time order."""
        with self.connect() as conn:
            return [
                self._workout(r)
                for r in conn.execute(
                    "SELECT * FROM plan_workouts WHERE date >= ? AND date <= ? "
                    "ORDER BY date, time IS NULL, time, id",
                    (first or "0000-00-00", last or "9999-99-99"),
                )
            ]

    def workout(self, workout_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM plan_workouts WHERE id = ?", (workout_id,)).fetchone()
        return self._workout(row) if row else None

    def replaced_workouts(self, workouts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The workouts :meth:`add_workouts` with ``replace`` would delete."""
        days = [w["date"] for w in workouts]
        return self.workouts(min(days), max(days)) if days else []

    def add_workouts(self, workouts: Iterable[dict[str, Any]], replace: bool = False) -> list[int]:
        """Adds workouts; with ``replace``, first deletes the plan between their first and last day."""
        rows = [self._workout_values(w) for w in workouts]
        with self.connect() as conn:
            if replace and rows:
                days = [r[0] for r in rows]
                conn.execute(
                    "DELETE FROM plan_workouts WHERE date >= ? AND date <= ?", (min(days), max(days))
                )
            return [
                conn.execute(
                    f"INSERT INTO plan_workouts ({', '.join(self.WORKOUT_COLUMNS)}) "
                    f"VALUES ({', '.join('?' * len(self.WORKOUT_COLUMNS))})",
                    row,
                ).lastrowid
                for row in rows
            ]

    def update_workout(self, workout_id: int, workout: dict[str, Any]) -> bool:
        with self.connect() as conn:
            columns = ", ".join(f"{c} = ?" for c in self.WORKOUT_COLUMNS)
            cur = conn.execute(
                f"UPDATE plan_workouts SET {columns} WHERE id = ?",
                (*self._workout_values(workout), workout_id),
            )
            return bool(cur.rowcount)

    def set_workout_status(self, workout_id: int, status: str | None) -> bool:
        with self.connect() as conn:
            cur = conn.execute("UPDATE plan_workouts SET status = ? WHERE id = ?", (status, workout_id))
            return bool(cur.rowcount)

    def delete_workouts(self, first: str | None = None, last: str | None = None) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                "DELETE FROM plan_workouts WHERE date >= ? AND date <= ?",
                (first or "0000-00-00", last or "9999-99-99"),
            )
            return cur.rowcount

    def delete_workout(self, workout_id: int) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM plan_workouts WHERE id = ?", (workout_id,))

    # --- blocks of the plan -------------------------------------------------------------------

    def plan_blocks(self) -> list[dict[str, Any]]:
        """The blocks of the plan in day order."""
        with self.connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM plan_blocks ORDER BY start, id")]

    def plan_block(self, block_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM plan_blocks WHERE id = ?", (block_id,)).fetchone()
        return dict(row) if row else None

    @staticmethod
    def _make_room(conn: sqlite3.Connection, start: str, end: str, keep: int | None = None) -> None:
        """Cuts the days start–end out of the other blocks: one inside goes, one that overlaps is shortened,
        one around them is split in two."""
        day = timedelta(days=1)
        before = (date.fromisoformat(start) - day).isoformat()
        after = (date.fromisoformat(end) + day).isoformat()
        rows = conn.execute(
            "SELECT * FROM plan_blocks WHERE start <= ? AND end >= ? AND id IS NOT ?", (end, start, keep)
        ).fetchall()
        for b in rows:
            if b["start"] >= start and b["end"] <= end:
                conn.execute("DELETE FROM plan_blocks WHERE id = ?", (b["id"],))
            elif b["start"] < start and b["end"] > end:
                conn.execute("UPDATE plan_blocks SET end = ? WHERE id = ?", (before, b["id"]))
                conn.execute(
                    "INSERT INTO plan_blocks (name, start, end) VALUES (?, ?, ?)",
                    (b["name"], after, b["end"]),
                )
            elif b["start"] < start:
                conn.execute("UPDATE plan_blocks SET end = ? WHERE id = ?", (before, b["id"]))
            else:
                conn.execute("UPDATE plan_blocks SET start = ? WHERE id = ?", (after, b["id"]))

    def add_plan_block(self, name: str, start: str, end: str) -> int:
        """A new block over start–end (both included); the blocks it overlaps give way."""
        with self.connect() as conn:
            self._make_room(conn, start, end)
            cur = conn.execute(
                "INSERT INTO plan_blocks (name, start, end) VALUES (?, ?, ?)", (name, start, end)
            )
            return cur.lastrowid

    def update_plan_block(self, block_id: int, name: str, start: str, end: str) -> bool:
        with self.connect() as conn:
            if not conn.execute("SELECT 1 FROM plan_blocks WHERE id = ?", (block_id,)).fetchone():
                return False
            self._make_room(conn, start, end, keep=block_id)
            conn.execute(
                "UPDATE plan_blocks SET name = ?, start = ?, end = ? WHERE id = ?",
                (name, start, end, block_id),
            )
            return True

    def delete_plan_block(self, block_id: int) -> bool:
        """Deletes a block; its workouts stay in the plan."""
        with self.connect() as conn:
            return bool(conn.execute("DELETE FROM plan_blocks WHERE id = ?", (block_id,)).rowcount)

    def delete_plan_blocks(self) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM plan_blocks")

    # --- the plan in the Garmin calendar (garmin_plan) ----------------------------------------

    def set_garmin_sent(self, workout_id: int, schedule: int | None, sent: str | None) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE plan_workouts SET garmin_schedule = ?, garmin_sent = ?, garmin_error = NULL "
                "WHERE id = ?",
                (schedule, sent, workout_id),
            )

    def set_garmin_error(self, workout_id: int, error: str) -> None:
        with self.connect() as conn:
            conn.execute("UPDATE plan_workouts SET garmin_error = ? WHERE id = ?", (error, workout_id))

    def garmin_template(self, template: str) -> int | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT workout_id FROM garmin_templates WHERE hash = ?", (template,)
            ).fetchone()
        return row[0] if row else None

    def set_garmin_template(self, template: str, workout_id: int) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO garmin_templates (hash, workout_id) VALUES (?, ?)",
                (template, workout_id),
            )

    def garmin_template_used(self, template: str) -> bool:
        """True while a planned workout's entry or one left on Garmin uses the template."""
        with self.connect() as conn:
            kept = conn.execute("SELECT kept FROM garmin_templates WHERE hash = ?", (template,)).fetchone()
            used = conn.execute(
                "SELECT 1 FROM plan_workouts WHERE garmin_sent LIKE ? LIMIT 1", (f"{template}@%",)
            ).fetchone()
        return bool(used or (kept and kept[0]))

    def keep_garmin_templates(self, templates: Iterable[str]) -> None:
        with self.connect() as conn:
            conn.executemany("UPDATE garmin_templates SET kept = 1 WHERE hash = ?", [(t,) for t in templates])

    def delete_garmin_template(self, template: str) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM garmin_templates WHERE hash = ?", (template,))

    # --- weigh-ins ----------------------------------------------------------------------------

    def replace_weights(self, since: str, rows: list[dict[str, Any]]) -> int:
        """Weigh-ins from ``since`` (a day) as they are now: new ones added, changed ones updated, the ones
        deleted at the source removed. Returns how many are new."""
        columns = (
            "id",
            "date",
            "time",
            "weight",
            "bmi",
            "body_fat",
            "body_water",
            "muscle_mass",
            "bone_mass",
            "source",
        )
        with self.connect() as conn:
            known = {r[0] for r in conn.execute("SELECT id FROM weights WHERE date >= ?", (since,))}
            ids = {r["id"] for r in rows}
            conn.executemany("DELETE FROM weights WHERE id = ?", [(i,) for i in known - ids])
            placeholders = ", ".join("?" * len(columns))
            conn.executemany(
                f"INSERT OR REPLACE INTO weights ({', '.join(columns)}) VALUES ({placeholders})",
                [tuple(r.get(c) for c in columns) for r in rows],
            )
        return len(ids - known)

    def weights(self, since: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            return [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM weights WHERE date >= ? ORDER BY time", (since or "0000-00-00",)
                )
            ]

    def last_weight_day(self) -> str | None:
        with self.connect() as conn:
            return conn.execute("SELECT MAX(date) FROM weights").fetchone()[0]

    def clear_activities(self) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM weights")
            conn.execute("DELETE FROM activities")
            conn.execute("DELETE FROM races")
            conn.execute("DELETE FROM goal_changes")
            conn.execute("DELETE FROM goals")
            conn.execute("DELETE FROM plan_workouts")
            conn.execute("DELETE FROM plan_blocks")
            conn.execute("DELETE FROM garmin_templates")

    def stored_counts(self) -> dict[str, int]:
        """What clear_activities would delete, for the question before it."""
        tables = {
            "activities": "activities",
            "workouts": "plan_workouts",
            "goals": "goals",
            "races": "races",
            "weights": "weights",
        }
        with self.connect() as conn:
            return {
                k: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for k, table in tables.items()
            }

    def activity_count(self) -> int:
        with self.connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM activities").fetchone()[0]

    def latest_start(self) -> str | None:
        with self.connect() as conn:
            return conn.execute("SELECT MAX(start_date) FROM activities").fetchone()[0]


def _similar_distance(manual: float, real: float) -> bool:
    """A distance typed by hand is rough: within 25 % or 1 km. Without one (a gym session) any matches."""
    if not manual or not real:
        return True
    return abs(manual - real) <= max(0.25 * manual, 1000)


def _minutes(local: str) -> int:
    return int(local[11:13] or 0) * 60 + int(local[14:16] or 0)
