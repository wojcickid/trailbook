"""Databases made by released versions open with the current code: migrated to the current schema,
nothing lost.

tests/data/old-db/v<schema>-<release>.sql: the first release of each schema version ran its own
Database and stored 40 days of demo.generate() activities and a race, dumped with iterdump() (plus the
PRAGMA user_version it leaves out). A new schema version adds a dump of the last release before it."""

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from trailbook import stats
from trailbook.db import Database

OLD = sorted((Path(__file__).parent / "data" / "old-db").glob("v*.sql"))


def schema(path: Path) -> dict[str, list[tuple]]:
    with sqlite3.connect(path) as conn:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        return {t: sorted(r[1:3] for r in conn.execute(f"PRAGMA table_info({t})")) for t in sorted(tables)}


def load(dump: Path, path: Path) -> None:
    with sqlite3.connect(path) as conn:
        conn.executescript(dump.read_text(encoding="utf-8"))


@pytest.mark.parametrize("dump", OLD, ids=[d.stem for d in OLD])
def test_old_database_is_migrated(dump, tmp_path):
    old = tmp_path / "old.db"
    load(dump, old)
    with sqlite3.connect(old) as conn:
        activities = conn.execute("SELECT COUNT(*), TOTAL(distance) FROM activities").fetchone()
        races = conn.execute("SELECT COUNT(*) FROM races").fetchone()[0] if "races" in schema(old) else 0
    db = Database(old)
    fresh = Database(tmp_path / "fresh.db")
    assert schema(old) == schema(fresh.path)
    with db.connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == _current_version(fresh)
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert (
            tuple(conn.execute("SELECT COUNT(*), TOTAL(distance) FROM activities").fetchone()) == activities
        )
        assert conn.execute("SELECT COUNT(*) FROM races").fetchone()[0] == races
    assert db.get("mode") == "archive"
    # the statistics work on it
    assert stats.dashboard(db, "run", date(2026, 1, 31))["all_time"]["count"] > 0
    Database(old)  # opening it again changes nothing
    assert schema(old) == schema(fresh.path)


def _current_version(db: Database) -> int:
    with db.connect() as conn:
        return conn.execute("PRAGMA user_version").fetchone()[0]


def test_every_schema_version_has_a_dump(tmp_path):
    """A new schema version needs a dump of the last release before it (see the module docstring)."""
    versions = {int(d.name.split("-")[0][1:]) for d in OLD}
    assert versions == set(range(1, _current_version(Database(tmp_path / "t.db"))))
