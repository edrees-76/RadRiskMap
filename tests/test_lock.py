import time

import pytest

from radriskmap import lock, secure
from radriskmap.db import Database
from radriskmap.secure import ConcurrentModificationError, SecureStore


@pytest.fixture(autouse=True)
def fast_kdf(monkeypatch):
    monkeypatch.setattr(secure, "SCRYPT_N", 2 ** 10)


def test_second_user_is_refused_then_takes_over_stale(tmp_path, monkeypatch):
    db = tmp_path / "x.rrm"
    a = lock.FileLock(db, "sara", "Sara")
    assert a.acquire() is None and lock.read_lock(db).user == "sara"
    b = lock.FileLock(db, "omar", "Omar")
    holder = b.acquire()
    assert holder is not None and holder.user == "sara" and not holder.stale
    monkeypatch.setattr(time, "time", lambda: holder.beat + lock.STALE_S + 1)
    assert lock.read_lock(db).stale
    assert b.acquire(force=True) is None
    assert not a.heartbeat()          # sara notices she lost the lock
    a.release()                       # must not remove omar's lock
    assert lock.read_lock(db).user == "omar"
    b.release()
    assert lock.read_lock(db) is None


def test_save_refuses_to_overwrite_newer_file(tmp_path):
    p = tmp_path / "x.rrm"
    store, con, _ = SecureStore.create(p, "admin", "", "admin pass 1")
    # two copies opened from the same file
    s1 = SecureStore.read(p)
    c1, _ = s1.login("admin", "admin pass 1")
    s2 = SecureStore.read(p)
    c2, _ = s2.login("admin", "admin pass 1")
    Database(con=c1, on_change=s1.save, user="admin").log("edit by first")
    with pytest.raises(ConcurrentModificationError):
        Database(con=c2, on_change=s2.save, user="admin").log("edit by second")
    c3, _ = SecureStore.read(p).login("admin", "admin pass 1")
    assert [r["action"] for r in Database(con=c3).audit()][0] == "edit by first"
    # the first copy keeps saving normally
    Database(con=c1, on_change=s1.save, user="admin").log("again")
