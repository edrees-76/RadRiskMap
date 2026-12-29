"""Scheduled backups of the encrypted database file.

A backup is a byte-for-byte copy of the ``.rrm`` file -- still encrypted, so it
opens only with a user's password -- named ``<stem>_YYYY-MM-DD_HHMMSS.rrm``.
The time of the last backup is read from the newest file name in the backup
folder, so no extra state is kept anywhere.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
import shutil
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path

from .lock import replace_retrying

FREQUENCIES = ("off", "daily", "weekly", "monthly")
_INTERVAL = {"daily": timedelta(days=1), "weekly": timedelta(days=7), "monthly": timedelta(days=30)}
STAMP = "%Y-%m-%d_%H%M%S"
_WAYS_BACK = ("_prerestore", "_preupgrade", "_moved")


class CopyDiffersError(OSError):
    """The copy is not the same as the file it was made from."""


@dataclass
class BackupPolicy:
    frequency: str = "weekly"
    folder: str = ""
    keep: int = 10

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, text: str | None) -> BackupPolicy:
        if not text:
            return cls()
        d = json.loads(text)
        return cls(**{k: v for k, v in d.items() if k in ("frequency", "folder", "keep")})


@dataclass
class BackupFile:
    path: Path
    time: datetime
    size: int


def _pattern(stem: str) -> re.Pattern:
    return re.compile(re.escape(stem) + r"_(\d{4}-\d{2}-\d{2}_\d{6})(?:_[a-z]+)?\.rrm$")


def list_backups(folder: Path, stem: str) -> list[BackupFile]:
    """Backups of database ``stem`` in ``folder``, newest first."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    pat, out = _pattern(stem), []
    for p in folder.iterdir():
        m = pat.match(p.name)
        with contextlib.suppress(OSError):  # OneDrive or another computer removed it just now
            if m and p.is_file():
                out.append(BackupFile(p, datetime.strptime(m.group(1), STAMP), p.stat().st_size))
    return sorted(out, key=lambda b: b.time, reverse=True)


def last_backup(policy: BackupPolicy, db_path: Path) -> datetime | None:
    files = list_backups(Path(policy.folder), db_path.stem) if policy.folder else []
    return files[0].time if files else None


def is_due(policy: BackupPolicy, db_path: Path, now: datetime | None = None) -> bool:
    if policy.frequency == "off" or not policy.folder:
        return False
    last = last_backup(policy, db_path)
    return last is None or (now or datetime.now()) - last >= _INTERVAL[policy.frequency]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def make_backup(db_path: Path, folder: Path, now: datetime | None = None, tag: str = "") -> Path:
    """Copy the database into ``folder`` and verify the copy; returns its path."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now()).strftime(STAMP)
    target = folder / f"{db_path.stem}_{stamp}{'_' + tag if tag else ''}.rrm"
    tmp = target.with_suffix(".part")
    try:
        shutil.copyfile(db_path, tmp)
        if sha256(tmp) != sha256(db_path):
            raise CopyDiffersError("backup verification failed")
        replace_retrying(tmp, target)
    finally:  # no piece of a copy stays behind when the disk is full
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
    return target


def prune(folder: Path, stem: str, keep: int) -> list[Path]:
    """Delete all but the ``keep`` newest scheduled backups; returns the removed files.

    Copies tagged ``_prerestore`` and ``_preupgrade`` are kept: they are the way back from a restore
    and from a new version of the program.  A file in use (being synchronised, for example) is left
    for the next time.
    """
    files = [b for b in list_backups(folder, stem) if not b.path.stem.endswith(_WAYS_BACK)]
    removed = []
    for b in files[max(keep, 1) :]:
        with contextlib.suppress(OSError):
            b.path.unlink()
            removed.append(b.path)
    return removed


def run_if_due(policy: BackupPolicy, db_path: Path, now: datetime | None = None) -> Path | None:
    if not is_due(policy, db_path, now):
        return None
    path = make_backup(db_path, Path(policy.folder), now)
    prune(Path(policy.folder), db_path.stem, policy.keep)
    return path


def before_upgrade(db_path: Path) -> Path:
    """Keep the file of an older version next to the database, before this version changes it."""
    return make_backup(db_path, db_path.parent, tag="preupgrade")


def restore(backup: Path, db_path: Path, folder: Path) -> Path:
    """Replace the database with ``backup``; the current file is kept first as a
    ``_prerestore`` copy in ``folder``, whose path is returned."""
    from .secure import SecureStore

    SecureStore.read(backup)  # refuse anything that is not a RadRiskMap secure file
    safety = make_backup(db_path, folder, tag="prerestore")
    tmp = db_path.with_suffix(".restore-part")
    try:
        shutil.copyfile(backup, tmp)
        if sha256(tmp) != sha256(backup):
            raise CopyDiffersError("restored copy differs from the backup")
        replace_retrying(tmp, db_path)
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
    return safety
