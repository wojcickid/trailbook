"""SQLite storage: settings (key/value JSON) and activities."""

import json
import sqlite3
from collections.abc import Iterable
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 2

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


class Database:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._migrate()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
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
                        source            TEXT NOT NULL,   -- 'strava' or 'demo'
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

    def clear_activities(self) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM activities")
            conn.execute("DELETE FROM races")

    def activity_count(self) -> int:
        with self.connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM activities").fetchone()[0]

    def latest_start(self) -> str | None:
        with self.connect() as conn:
            return conn.execute("SELECT MAX(start_date) FROM activities").fetchone()[0]
