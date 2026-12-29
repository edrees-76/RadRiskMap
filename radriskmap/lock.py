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
import math
import os
import socket
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

STALE_S = 120
# Windows refuses to replace a file that another program has open (a second user reading the
# lock, an antivirus scan): retry for up to about one second before giving up.
REPLACE_TRIES = 20
REPLACE_WAIT_S = 0.05


def replace_retrying(src: str | Path, dst: str | Path) -> None:
    """``os.replace`` that waits out a brief Windows sharing violation (antivirus scan,
    a reader on another computer) instead of failing the save at once."""
    for attempt in range(REPLACE_TRIES):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == REPLACE_TRIES - 1:
                raise
            time.sleep(REPLACE_WAIT_S)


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
    for attempt in range(3):
        try:
            info = LockInfo(**json.loads(p.read_text(encoding="utf-8")))
            if (
                any(not isinstance(v, str) for k, v in asdict(info).items() if k != "beat")
                or not info.token
                or type(info.beat) not in (int, float)
                or not math.isfinite(info.beat)
            ):
                raise ValueError("invalid lock")
            return info
        except FileNotFoundError:
            return None
        except (OSError, ValueError, TypeError) as e:
            if attempt == 2:
                raise OSError(f"unreadable lock: {p}") from e
            time.sleep(0.02)
    raise OSError(f"unreadable lock: {p}")


def is_stale(db_path: Path, info: LockInfo) -> bool:
    """Whether the lock has not been refreshed for ``STALE_S`` seconds.

    Both times come from the disk that holds the lock, because the clocks of two computers may be
    minutes apart; the time written inside the lock is used only when the folder takes no file."""
    p = lock_path(db_path)
    try:
        with tempfile.TemporaryFile(prefix=".rrm-lock-", dir=p.parent) as fh:
            fh.write(b"now")
            fh.flush()
            os.fsync(fh.fileno())
            now = os.fstat(fh.fileno()).st_mtime
        return now - p.stat().st_mtime > STALE_S
    except OSError:
        return info.stale


class FileLock:
    def __init__(self, db_path: Path, user: str, display: str):
        self.path = lock_path(db_path)
        self.info = LockInfo(
            user,
            display,
            socket.gethostname(),
            _account(),
            datetime.now().isoformat(timespec="seconds"),
            time.time(),
            uuid.uuid4().hex,
        )
        self.held = False

    def _write(self, exclusive: bool) -> None:
        data = json.dumps(asdict(self.info), ensure_ascii=False).encode("utf-8")
        if exclusive:
            with self.path.open("xb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            return
        fd, tmp = tempfile.mkstemp(prefix=".rrm-lock-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            replace_retrying(tmp, self.path)
        finally:
            Path(tmp).unlink(missing_ok=True)

    def acquire(self, force: bool = False) -> LockInfo | None:
        """Take the lock; returns None on success, else the current holder's info."""
        try:
            self._write(exclusive=True)
            self.held = True
            return None
        except FileExistsError:
            other = read_lock(self.path.with_name(self.path.name[:-5]))
            if other is None:
                return self.acquire(force=force)
            if force or other.token == self.info.token:
                self._write(exclusive=False)
                self.held = True
                return None
            return other

    def heartbeat(self) -> bool:
        """Refresh the lock; False if another user has taken it over meanwhile."""
        if not self.held:
            return False
        try:
            cur = read_lock(self.path.with_name(self.path.name[:-5]))
        except OSError:
            self.held = False
            return False
        if cur is None or cur.token != self.info.token:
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
        try:
            cur = read_lock(self.path.with_name(self.path.name[:-5]))
        except OSError:
            self.held = False
            return
        if cur is not None and cur.token == self.info.token:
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
