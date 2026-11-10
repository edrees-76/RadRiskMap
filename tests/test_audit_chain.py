import sqlite3

import pytest

from radriskmap.audit import HEAD_KEY
from radriskmap.core.model import Facility, Source
from radriskmap.db import Database, SCHEMA


def test_legacy_backfill_once_and_all_writes_chained(tmp_path):
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA)
    con.execute("INSERT INTO audit (ts,user,action) VALUES ('2020','admin','legacy')")
    con.commit()
    db = Database(con=con)
    first = db.audit()[0]["chain_hash"]
    db.log("login")
    f = db.save(Facility("A", 32, 13, sources=[Source("Co-60", 1)]))
    db.save_inspection({"facility_id": f.id, "date": "2020-01-01"})
    db.delete_inspection(db.inspections()[0]["id"])
    db.save_many([Facility("B", 32, 13)], "import")
    db.delete(f.id)
    assert db.verify_audit() is None
    db.con.execute("UPDATE audit SET details='tampered' WHERE id=1")
    db.con.commit()
    Database(con=con)
    assert db.verify_audit() == 1
    assert con.execute("SELECT chain_hash FROM audit WHERE id=1").fetchone()[0] == first


@pytest.mark.parametrize("mutation,broken", [
    ("UPDATE audit SET action='changed' WHERE id=2", 2),
    ("UPDATE audit SET chain_hash='' WHERE id=2", 2),
    ("UPDATE audit SET details=X'00FF' WHERE id=2", 2),
    ("DELETE FROM audit WHERE id=2", 3),
    ("DELETE FROM audit WHERE id=3", 3),
    ("DELETE FROM audit", 1),
])
def test_detects_edit_and_deletion(tmp_path, mutation, broken):
    db = Database(tmp_path / "audit.db")
    for _ in range(3):
        db.log("event")
    db.con.execute(mutation)
    assert db.verify_audit() == broken


def test_chain_anchor_rolls_back_with_transaction(tmp_path):
    db = Database(tmp_path / "audit.db")
    db.log("first")
    old = db.get_setting(HEAD_KEY)
    with pytest.raises(RuntimeError):
        with db._transaction():
            db.con.execute("INSERT INTO audit (ts,user,action) VALUES ('t','u','rolled_back')")
            raise RuntimeError()
    assert db.get_setting(HEAD_KEY) == old and db.verify_audit() is None


def test_truncation_remains_evident_after_more_logging(tmp_path):
    db = Database(tmp_path / "audit.db")
    db.log("first")
    db.log("deleted")
    db.con.execute("DELETE FROM audit WHERE id=2")
    db.con.commit()
    db.log("replacement")
    db.log("later")
    assert db.verify_audit() == 2


@pytest.mark.parametrize("allowed,broken,expected", [(False, 2, None), (True, 2, "warning"),
                                                   (True, None, "information")])
def test_admin_verification_permission_and_result(allowed, broken, expected, monkeypatch):
    from types import SimpleNamespace
    from radriskmap.gui import app
    calls = []
    monkeypatch.setattr(app.QMessageBox, "warning", lambda *a: calls.append("warning"))
    monkeypatch.setattr(app.QMessageBox, "information", lambda *a: calls.append("information"))
    def verify():
        assert allowed, "unauthorized users must not verify the audit"
        return broken
    window = SimpleNamespace(can=lambda permission: allowed, db=SimpleNamespace(verify_audit=verify))
    app.MainWindow.verify_audit(window)
    assert calls == ([] if expected is None else [expected])


def test_saved_file_has_no_trigger_older_versions_cannot_run():
    """The chain trigger stays in the connection, so an older version can still
    log in to an upgraded file; what it appends without a hash is reported."""
    db = Database(con=sqlite3.connect(":memory:"))
    db.log("login")
    old = sqlite3.connect(":memory:")  # what an older version gets from the saved bytes
    old.deserialize(db.con.serialize())
    assert not old.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall()
    old.execute("INSERT INTO audit (ts,user,action) VALUES ('2026','old','login')")
    assert Database(con=old).verify_audit() == 2
