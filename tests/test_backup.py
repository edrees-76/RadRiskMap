from datetime import datetime, timedelta

import pytest

from radriskmap import backup, secure
from radriskmap.backup import BackupPolicy
from radriskmap.secure import FileFormatError, SecureStore

T0 = datetime(2026, 10, 7, 9, 0, 0)


@pytest.fixture(autouse=True)
def fast_kdf(monkeypatch):
    monkeypatch.setattr(secure, "SCRYPT_N", 2 ** 10)


@pytest.fixture
def db(tmp_path):
    p = tmp_path / "data" / "radriskmap.rrm"
    store, con, _ = SecureStore.create(p, "admin", "", "admin pass 1")
    con.execute("CREATE TABLE t (x)")
    con.execute("INSERT INTO t VALUES ('v1')")
    store.save(con)
    return p, store, con


def test_schedule(db, tmp_path):
    p, *_ = db
    pol = BackupPolicy("weekly", str(tmp_path / "bk"), 3)
    assert backup.is_due(pol, p, T0)                       # never backed up
    first = backup.run_if_due(pol, p, T0)
    assert first and first.read_bytes() == p.read_bytes()
    assert backup.run_if_due(pol, p, T0 + timedelta(days=6)) is None
    assert backup.run_if_due(pol, p, T0 + timedelta(days=7))
    assert backup.last_backup(pol, p) == T0 + timedelta(days=7)
    assert not backup.is_due(BackupPolicy("off", str(tmp_path / "bk")), p, T0 + timedelta(days=99))
    assert not backup.is_due(BackupPolicy("daily", ""), p, T0)


def test_retention_keeps_newest(db, tmp_path):
    p, *_ = db
    pol = BackupPolicy("daily", str(tmp_path / "bk"), 3)
    for d in range(6):
        backup.run_if_due(pol, p, T0 + timedelta(days=d))
    files = backup.list_backups(tmp_path / "bk", p.stem)
    assert [f.time for f in files] == [T0 + timedelta(days=d) for d in (5, 4, 3)]


def test_restore_keeps_a_safety_copy(db, tmp_path):
    p, store, con = db
    bk = tmp_path / "bk"
    old = backup.make_backup(p, bk, T0)
    con.execute("UPDATE t SET x = 'v2'")
    store.save(con)
    safety = backup.restore(old, p, bk)
    con2, _ = SecureStore.read(p).login("admin", "admin pass 1")
    assert con2.execute("SELECT x FROM t").fetchone()[0] == "v1"
    con3, _ = SecureStore.read(safety).login("admin", "admin pass 1")
    assert con3.execute("SELECT x FROM t").fetchone()[0] == "v2"
    # the safety copy survives pruning
    backup.prune(bk, p.stem, 1)
    assert safety.exists()


def test_restore_rejects_other_files(db, tmp_path):
    p, *_ = db
    bad = tmp_path / "radriskmap_2026-01-01_000000.rrm"
    bad.write_bytes(b"not a database")
    with pytest.raises(FileFormatError):
        backup.restore(bad, p, tmp_path / "bk")


def test_policy_json_roundtrip():
    pol = BackupPolicy("monthly", r"E:\نسخ", 12)
    assert BackupPolicy.from_json(pol.to_json()) == pol
    assert BackupPolicy.from_json(None) == BackupPolicy()


def test_a_restored_copy_that_differs_is_refused(db, tmp_path, monkeypatch):
    path, _, _ = db
    copy = backup.make_backup(path, tmp_path / "b")
    before = path.read_bytes()
    real = backup.shutil.copyfile

    def torn(src, dst):
        real(src, dst)
        if str(dst).endswith(".restore-part"):
            with open(dst, "r+b") as fh:
                fh.truncate(100)

    monkeypatch.setattr(backup.shutil, "copyfile", torn)
    with pytest.raises(backup.CopyDiffersError):
        backup.restore(copy, path, tmp_path / "b")
    assert path.read_bytes() == before and not list(path.parent.glob("*.restore-part"))


def test_a_backup_that_goes_away_while_the_folder_is_read_is_left_out(db, tmp_path, monkeypatch):
    path, _, _ = db
    kept = backup.make_backup(path, tmp_path / "b", datetime(2026, 1, 1))
    gone = backup.make_backup(path, tmp_path / "b", datetime(2026, 1, 2))
    real = backup.Path.stat

    def stat(self, **kw):
        if self == gone:
            raise FileNotFoundError(2, "gone")
        return real(self, **kw)

    monkeypatch.setattr(backup.Path, "stat", stat)
    monkeypatch.setattr(backup.Path, "is_file", lambda self: True)
    assert [b.path for b in backup.list_backups(tmp_path / "b", path.stem)] == [kept]
