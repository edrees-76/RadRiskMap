import pytest

from radriskmap.core.model import Facility, Source
from radriskmap.db import Database


def test_bulk_failure_rolls_back_data_events_audit_and_ids(tmp_path, monkeypatch):
    writes = []
    db = Database(tmp_path / "bulk.db", on_change=lambda con: writes.append(1))
    existing = db.save(Facility("Before", 32, 13))
    baseline = len(db.audit())
    facs = [Facility("A", 32, 13, sources=[Source("Co-60", 1)]),
            Facility("B", 32, 13, sources=[Source("Cs-137", 2)])]
    save = db.save
    def fail(f, **kwargs):
        save(f, **kwargs)
        if f.name == "B":
            raise RuntimeError("mid-import")
    monkeypatch.setattr(db, "save", fail)
    with pytest.raises(RuntimeError):
        db.save_many(facs, "import")
    assert [f.name for f in db.facilities()] == [existing.name]
    assert len(db.audit()) == baseline and not db.source_events()
    assert all(f.id is None and f.sources[0].id is None for f in facs)
    assert writes == [1] and db.on_change is not None
    monkeypatch.setattr(db, "save", save)
    db.save_many(facs, "import")
    assert len(db.facilities()) == 3 and len(writes) == 2
    assert db.audit()[0]["action"] == "import"
