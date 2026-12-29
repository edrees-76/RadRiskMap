"""Moving the database file to another folder."""

from __future__ import annotations

import contextlib
import errno
import os
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

from .backup import STAMP, CopyDiffersError, sha256
from .lock import FileLock, replace_retrying
from .secure import ConcurrentModificationError, SecureStore

LEGACY_WEIGHTS = "risk_config.json"  # next to the database in the first versions


def check_writable(folder: Path) -> None:
    """Raise the OSError that a new file in ``folder`` would meet."""
    with tempfile.TemporaryFile(prefix=".rrm-", dir=folder):
        pass


def move_database(store: SecureStore, lock: FileLock, target: Path) -> tuple[Path, FileLock]:
    """Move the file of an open database to ``target``; returns the old file and the new lock.

    The old file is not deleted but gets another name.  Under its old name another computer would go
    on working in it, and there would be two registers.  When any step fails, nothing has changed."""
    source, target = store.path, Path(target)
    if target.exists():
        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(target))
    if not lock.heartbeat() or not store.is_current():
        raise ConcurrentModificationError(str(source))
    kept = source.with_name(f"{source.stem}_{datetime.now().strftime(STAMP)}_moved.rrm")
    part = target.with_suffix(".move-part")
    weights = target.with_name(LEGACY_WEIGHTS)
    new_lock = FileLock(target, lock.info.user, lock.info.display)
    new_lock.acquire(force=True)  # one left behind: there is no database here
    placed, weights_placed = False, False
    try:
        shutil.copyfile(source, part)
        if sha256(part) != sha256(source):
            raise CopyDiffersError("the moved copy differs from the database")
        if source.with_name(LEGACY_WEIGHTS).exists() and not weights.exists():
            weights_placed = True
            shutil.copyfile(source.with_name(LEGACY_WEIGHTS), weights)
        part.rename(target)  # Windows refuses it when a file came there meanwhile
        placed = True
        replace_retrying(source, kept)
    except BaseException:
        with contextlib.suppress(OSError):
            if placed:
                target.unlink()
            if weights_placed:
                weights.unlink(missing_ok=True)
        new_lock.release()
        raise
    finally:
        with contextlib.suppress(OSError):
            part.unlink(missing_ok=True)
    store.path = target
    lock.release()
    return kept, new_lock
