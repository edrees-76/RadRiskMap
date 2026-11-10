import sqlite3

import pytest

from radriskmap.db import Database, SCHEMA
from radriskmap.migrations import MIGRATIONS, SchemaVersionError, migrate


def test_unversioned_database_preserves_sources_and_history(tmp_path):
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA)
    con.execute("INSERT INTO facilities (id,name,lat,lon) VALUES (7,'A',32,13)")
    con.execute("INSERT INTO sources (id,facility_id,nuclide,activity,ref_date) VALUES (42,7,'Co-60',1,'2020-01-01')")
    con.execute("INSERT INTO audit (ts,user,action) VALUES ('2020-01-01','admin','old')")
    con.commit()
    db = Database(con=con)
    assert db.facilities()[0].sources[0].id == 42
    assert db.audit()[0]["action"] == "old"
    assert con.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    Database(con=con)
    assert len(db.audit()) == 1 and db.facilities()[0].id == 7


def test_migration_failure_rolls_back_all_steps_and_version():
    con = sqlite3.connect(":memory:")
    def first(c):
        c.execute("CREATE TABLE first (id INTEGER)")
    def fail(c):
        c.execute("INSERT INTO first VALUES (1)")
        raise RuntimeError("failed migration")
    with pytest.raises(RuntimeError):
        migrate(con, (first, fail))
    assert con.execute("PRAGMA user_version").fetchone()[0] == 0
    assert not con.execute("SELECT name FROM sqlite_master WHERE name='first'").fetchall()


def test_future_schema_refused_before_modification():
    con = sqlite3.connect(":memory:")
    con.execute("PRAGMA user_version=999")
    with pytest.raises(SchemaVersionError):
        Database(con=con)
    assert not con.execute("SELECT name FROM sqlite_master").fetchall()
