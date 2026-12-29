"""Ordered, transactional SQLite migrations for encrypted and plain stores."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Sequence

from .audit import migrate_audit_chain


class SchemaVersionError(ValueError):
    """This application cannot safely open a newer database schema."""


def source_identity_baseline(con: sqlite3.Connection) -> None:
    """P1 source identity uses the existing INTEGER PRIMARY KEY; preserve it as-is.

    Version 1 records this baseline without rewriting IDs or historical events.
    """
    con.execute("SELECT id, facility_id FROM sources LIMIT 0")


def incident_register(con: sqlite3.Connection) -> None:
    """Version 3: lost / stolen source incidents (table created by the schema script).

    Older programs refuse a version-3 file instead of mishandling "lost" / "stolen" sources.
    """
    con.execute("SELECT id, state FROM incidents LIMIT 0")


def inspection_actions(con: sqlite3.Connection) -> None:
    """Version 4: each required action of an inspection is its own row (responsible party,
    due date, open -> in progress -> done -> verified).  The old single text per inspection
    becomes one action ("completed" -> done), and the old columns are emptied."""
    con.execute(
        "INSERT INTO actions (inspection_id, facility_id, facility, description, due, status, done_date,"
        " user, ts) SELECT id, facility_id, facility, trim(actions), due,"
        " CASE closed WHEN 1 THEN 'done' ELSE 'open' END, CASE closed WHEN 1 THEN substr(ts, 1, 10)"
        " ELSE '' END, user, ts FROM inspections WHERE trim(actions) != ''"
    )
    con.execute("UPDATE inspections SET actions='', due='', closed=0 WHERE trim(actions) != ''")


def feedback_and_reviews(con: sqlite3.Connection) -> None:
    """Version 5: users' notes and suggestions, and the quarterly OODA reviews (tables created
    by the schema script).  Older programs refuse the file instead of ignoring them."""
    con.execute("SELECT id, status FROM feedback LIMIT 0")
    con.execute("SELECT id, year, quarter FROM reviews LIMIT 0")


def rais_numbers(con: sqlite3.Connection) -> None:
    """Version 6: facilities and sources carry their number in RAIS+, and what RAIS+ last said about each
    record is kept (table created by the schema script), so that both registers can be compared."""
    for table in ("facilities", "sources"):
        if "rais_no" not in {row[1] for row in con.execute(f"PRAGMA table_info({table})")}:
            con.execute(f"ALTER TABLE {table} ADD COLUMN rais_no TEXT NOT NULL DEFAULT ''")
    con.execute("SELECT kind, no, rid FROM rais_records LIMIT 0")


MIGRATIONS: tuple[Callable[[sqlite3.Connection], None], ...] = (
    source_identity_baseline,
    migrate_audit_chain,
    incident_register,
    inspection_actions,
    feedback_and_reviews,
    rais_numbers,
)


def check_version(con: sqlite3.Connection) -> int:
    version = con.execute("PRAGMA user_version").fetchone()[0]
    if version > len(MIGRATIONS):
        raise SchemaVersionError(f"unsupported schema version {version}")
    return version


def outdated(con: sqlite3.Connection) -> bool:
    """Whether ``migrate`` changes the register of an older program, which cannot open it afterwards.

    A new file without any table holds nothing yet.
    """
    older = check_version(con) < len(MIGRATIONS)
    return older and con.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone() is not None


def migrate(
    con: sqlite3.Connection,
    migrations: Sequence[Callable[[sqlite3.Connection], None]] | None = None,
) -> None:
    steps = MIGRATIONS if migrations is None else migrations
    version = con.execute("PRAGMA user_version").fetchone()[0]
    if version > len(steps):
        raise SchemaVersionError(f"unsupported schema version {version}")
    con.execute("SAVEPOINT rrm_migrate")
    try:
        for number, step in enumerate(steps, start=1):
            if number > version:
                step(con)
                con.execute(f"PRAGMA user_version = {number}")
        con.execute("RELEASE rrm_migrate")
    except BaseException:
        con.execute("ROLLBACK TO rrm_migrate")
        con.execute("RELEASE rrm_migrate")
        raise
