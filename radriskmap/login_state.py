"""Local per-OS-account retry protection and pending authentication audit events.

No passwords, keys, or register contents are stored here. This is application
throttling, not a defense against an attacker who can edit files or run a KDF
directly. Encrypted audit transfer waits for an authenticated writable session.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .db import Database
    from .secure import SecureStore


class LoginDelayedError(Exception):
    def __init__(self, seconds: float):
        self.seconds = max(1, math.ceil(seconds))
        super().__init__(f"retry in {self.seconds} seconds")


class LoginStateError(OSError):
    """Retry-protection state could not be read or durably updated."""


def state_root() -> Path:
    if os.name == "nt":
        return Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming")) / "RadRiskMap/auth"
    return Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "RadRiskMap/auth"


class LoginLedger:
    def __init__(self, database: Path):
        canonical = os.path.normcase(str(Path(database).resolve()))
        self.database = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        con = None
        try:
            root = state_root()
            root.mkdir(parents=True, exist_ok=True, mode=0o700)
            con = sqlite3.connect(root / "login-state.sqlite3", timeout=5)
            con.row_factory = sqlite3.Row
            con.executescript("""
                CREATE TABLE IF NOT EXISTS attempts (
                    database_id TEXT, username TEXT, failures INTEGER NOT NULL,
                    blocked_until REAL NOT NULL, PRIMARY KEY(database_id,username));
                CREATE TABLE IF NOT EXISTS pending (
                    id TEXT PRIMARY KEY, database_id TEXT NOT NULL, username TEXT NOT NULL,
                    ts TEXT NOT NULL, failures INTEGER NOT NULL);
            """)
            con.execute("BEGIN IMMEDIATE")
            yield con
            con.commit()
        except (sqlite3.Error, OSError, ValueError, TypeError) as e:
            if con:
                con.rollback()
            raise LoginStateError(str(e)) from e
        finally:
            if con:
                con.close()

    @staticmethod
    def _username(username: str) -> str:
        return username.strip().lower()

    def _state(self, con: sqlite3.Connection, username: str) -> tuple[int, float]:
        row = con.execute(
            "SELECT failures,blocked_until FROM attempts WHERE database_id=? AND username=?",
            (self.database, self._username(username)),
        ).fetchone()
        if row is None:
            return 0, 0.0
        count, until = row
        if (
            type(count) is not int
            or not 0 <= count < 1_000_000_000
            or not isinstance(until, (int, float))
            or not math.isfinite(until)
            or until < 0
        ):
            raise ValueError("invalid login protection state")
        return count, until

    def check(self, username: str) -> None:
        with self._connection() as con:
            _, until = self._state(con, username)
        if until > time.time():
            raise LoginDelayedError(until - time.time())

    def failed(self, username: str) -> None:
        username = self._username(username)
        with self._connection() as con:
            count, _ = self._state(con, username)
            count += 1
            delay = 0 if count < 5 else min(300, 2 ** min(count - 4, 9))
            con.execute(
                "INSERT INTO attempts VALUES (?,?,?,?) ON CONFLICT(database_id,username) "
                "DO UPDATE SET failures=excluded.failures,blocked_until=excluded.blocked_until",
                (self.database, username, count, time.time() + delay),
            )
            con.execute(
                "INSERT INTO pending VALUES (?,?,?,?,?)",
                (
                    uuid.uuid4().hex,
                    self.database,
                    username,
                    datetime.now(UTC).isoformat(timespec="seconds"),
                    count,
                ),
            )

    def succeeded(self, username: str) -> None:
        with self._connection() as con:
            con.execute(
                "DELETE FROM attempts WHERE database_id=? AND username=?",
                (self.database, self._username(username)),
            )

    def pending(self) -> list[dict]:
        with self._connection() as con:
            return [
                dict(row)
                for row in con.execute(
                    "SELECT id,username,ts,failures FROM pending WHERE database_id=? ORDER BY ts,rowid",
                    (self.database,),
                )
            ]

    def acknowledge(self, ids: list[str]) -> None:
        with self._connection() as con:
            con.executemany(
                "DELETE FROM pending WHERE database_id=? AND id=?",
                [(self.database, identity) for identity in ids],
            )


def flush_login_failures(store: SecureStore, db: Database) -> None:
    """Called only with the current writable session; ack after encrypted durability."""
    if db.on_change is None:
        return
    ledger = LoginLedger(store.path)
    pending = ledger.pending()
    if not pending:
        return
    with db._transaction():
        for event in pending:
            details = json.dumps(
                {"event_id": event["id"], "failures": event["failures"]}, sort_keys=True
            )
            # Receipt is the event UUID in the encrypted audit entry, surviving
            # both save failure and save-success/ack-failure retry sequences.
            if not db.con.execute(
                "SELECT 1 FROM audit WHERE action='login_failed' AND details=?", (details,)
            ).fetchone():
                db.con.execute(
                    "INSERT INTO audit(ts,user,action,target,details) VALUES (?,?,?,?,?)",
                    (event["ts"], event["username"], "login_failed", event["username"], details),
                )
    before = store._nonce
    db._changed()
    if not store.dirty and store._nonce != before:
        ledger.acknowledge([event["id"] for event in pending])
