"""Single-writer lock for a database file shared on a network folder.

``radriskmap.rrm.lock`` next to the database names the user and computer that have it open for
editing, and is refreshed every 30 s.  A second user is offered read-only access; a lock that
has not been refreshed for ``STALE_S`` seconds (the program was killed or the computer lost
power) may be taken over.  The lock is advisory: the encrypted store also refuses to overwrite
a file that changed on disk since it was read (see SecureStore.save).
"""
from __future__ import annotations

import getpass
import json
import os
import socket
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

STALE_S = 120


@dataclass
class LockInfo:
    user: str
    display: str
    host: str
    account: str
    since: str
    beat: float
    token: str

    @property
    def stale(self) -> bool:
        return time.time() - self.beat > STALE_S


def lock_path(db_path: Path) -> Path:
    db_path = Path(db_path)
    return db_path.with_name(db_path.name + ".lock")


def read_lock(db_path: Path) -> LockInfo | None:
    p = lock_path(db_path)
    try:
        return LockInfo(**json.loads(p.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return None


class FileLock:
    def __init__(self, db_path: Path, user: str, display: str):
        self.path = lock_path(db_path)
        self.info = LockInfo(user, display, socket.gethostname(), _account(),
                             datetime.now().isoformat(timespec="seconds"), time.time(), uuid.uuid4().hex)
        self.held = False

    def _write(self, exclusive: bool) -> None:
        data = json.dumps(asdict(self.info), ensure_ascii=False).encode("utf-8")
        flags = os.O_WRONLY | os.O_CREAT | (os.O_EXCL if exclusive else os.O_TRUNC)
        fd = os.open(self.path, flags | getattr(os, "O_BINARY", 0))
        try:
            os.write(fd, data)
        finally:
            os.close(fd)

    def acquire(self, force: bool = False) -> LockInfo | None:
        """Take the lock; returns None on success, else the current holder's info."""
        try:
            self._write(exclusive=True)
            self.held = True
            return None
        except FileExistsError:
            other = read_lock(self.path.with_name(self.path.name[:-5]))
            if other is None or force or other.token == self.info.token:
                self._write(exclusive=False)
                self.held = True
                return None
            return other

    def heartbeat(self) -> bool:
        """Refresh the lock; False if another user has taken it over meanwhile."""
        if not self.held:
            return False
        cur = read_lock(self.path.with_name(self.path.name[:-5]))
        if cur is not None and cur.token != self.info.token:
            self.held = False
            return False
        self.info.beat = time.time()
        try:
            self._write(exclusive=False)
        except OSError:
            return False
        return True

    def release(self) -> None:
        if not self.held:
            return
        cur = read_lock(self.path.with_name(self.path.name[:-5]))
        if cur is None or cur.token == self.info.token:
            try:
                self.path.unlink()
            except OSError:
                pass
        self.held = False


def _account() -> str:
    try:
        return getpass.getuser()
    except Exception:  # no login name available
        return ""
