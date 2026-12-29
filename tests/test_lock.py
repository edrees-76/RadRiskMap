import os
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
    assert holder is not None and holder.user == "sara" and not lock.is_stale(db, holder)
    old = time.time() - lock.STALE_S - 5
    os.utime(a.path, (old, old))
    assert lock.is_stale(db, holder)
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


def test_unreadable_lock_never_taken_over_or_deleted(tmp_path):
    p = tmp_path / "x.rrm"
    a = lock.FileLock(p, "a", "A")
    a.acquire()
    a.path.write_text("{", encoding="utf-8")
    b = lock.FileLock(p, "b", "B")
    with pytest.raises(OSError):
        b.acquire(force=True)
    assert not b.held and a.path.read_text() == "{"
    assert not a.heartbeat()
    a.release()
    assert a.path.exists()


def test_transient_read_retried_and_refresh_atomic(tmp_path, monkeypatch):
    p = tmp_path / "x.rrm"
    a = lock.FileLock(p, "a", "A")
    a.acquire()
    original = lock.Path.read_text
    calls = []
    def read(path, *args, **kwargs):
        calls.append(1)
        return "" if len(calls) < 3 else original(path, *args, **kwargs)
    monkeypatch.setattr(lock.Path, "read_text", read)
    assert lock.read_lock(p).token == a.info.token
    assert len(calls) == 3
    replaced = []
    replace = lock.os.replace
    def atomic(src, dest):
        assert lock.read_lock(p).token == a.info.token
        replaced.append(1)
        replace(src, dest)
    monkeypatch.setattr(lock.os, "replace", atomic)
    assert a.heartbeat() and replaced
    a.path.unlink()
    assert not a.heartbeat() and not a.path.exists()


def test_refresh_retries_while_the_lock_is_open_elsewhere(tmp_path, monkeypatch):
    """Windows: os.replace fails while another program reads the lock; that is not a lost lock."""
    db = tmp_path / "x.rrm"
    a = lock.FileLock(db, "sara", "Sara")
    assert a.acquire() is None
    real, calls = lock.os.replace, []

    def busy_twice(src, dst):
        calls.append(dst)
        if len(calls) <= 2:
            raise PermissionError(13, "in use")
        real(src, dst)

    monkeypatch.setattr(lock, "REPLACE_WAIT_S", 0)
    monkeypatch.setattr(lock.os, "replace", busy_twice)
    assert a.heartbeat() is True and len(calls) == 3
    assert lock.read_lock(db).token == a.info.token
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".rrm-lock-")]


@pytest.mark.parametrize("minutes", [-10, 10])
def test_a_clock_that_is_wrong_does_not_make_a_lock_stale_or_fresh(tmp_path, monkeypatch, minutes):
    """The other computer's clock differs by minutes: only the age of the lock file counts."""
    db = tmp_path / "x.rrm"
    here = time.time()
    monkeypatch.setattr(time, "time", lambda: here + 60 * minutes)
    a = lock.FileLock(db, "sara", "Sara")
    a.acquire()
    monkeypatch.undo()
    holder = lock.FileLock(db, "omar", "Omar").acquire()
    assert not lock.is_stale(db, holder)
    os.utime(a.path, (here - 500, here - 500))
    assert lock.is_stale(db, holder)
    assert [p.name for p in tmp_path.iterdir()] == [a.path.name]


def test_the_time_in_the_lock_is_used_when_the_folder_takes_no_file(tmp_path, monkeypatch):
    db = tmp_path / "x.rrm"
    a = lock.FileLock(db, "sara", "Sara")
    a.acquire()

    def refused(**kw):
        raise PermissionError(13, "read-only folder")

    monkeypatch.setattr(lock.tempfile, "TemporaryFile", refused)
    assert not lock.is_stale(db, a.info)
    a.info.beat -= lock.STALE_S + 1
    assert lock.is_stale(db, a.info)


def test_a_file_saved_by_another_during_the_encryption_is_not_overwritten(tmp_path, monkeypatch):
    p = tmp_path / "x.rrm"
    SecureStore.create(p, "admin", "", "admin pass 1")
    first, second = SecureStore.read(p), SecureStore.read(p)
    c1, _ = first.login("admin", "admin pass 1")
    c2, _ = second.login("admin", "admin pass 1")
    second.save(c2)
    theirs = p.read_bytes()
    first._nonce = second._nonce  # up to here the file is the one that was read
    real, done = secure.os.fsync, []

    def slow(fd):
        real(fd)
        if not done:
            done.append(1)
            second.save(c2)

    monkeypatch.setattr(secure.os, "fsync", slow)
    with pytest.raises(ConcurrentModificationError):
        first.save(c1)
    assert p.read_bytes() != theirs and SecureStore.read(p)._nonce == second._nonce
    assert not list(tmp_path.glob(".rrm-*")) and first.dirty
