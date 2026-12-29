"""Deterministic audit hash chain; evidence of alteration, not an external signature."""

from __future__ import annotations

import hashlib
import json
import sqlite3

GENESIS = "0" * 64
HEAD_KEY = "_audit_chain_head"
BROKEN_KEY = "_audit_chain_broken"
FIELDS = ("id", "ts", "user", "action", "target", "details")


def digest(previous: str, *values: object) -> str:
    content = json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(previous.encode("ascii") + content).hexdigest()


def migrate_audit_chain(con: sqlite3.Connection) -> None:
    con.execute("ALTER TABLE audit ADD COLUMN chain_hash TEXT NOT NULL DEFAULT ''")
    previous, last_id = GENESIS, 0
    for row in con.execute(
        "SELECT id,ts,user,action,target,details FROM audit ORDER BY id"
    ).fetchall():
        previous = digest(previous, *row)
        last_id = row[0]
        con.execute("UPDATE audit SET chain_hash=? WHERE id=?", (previous, last_id))
    con.execute(
        "INSERT OR REPLACE INTO settings (key,value) VALUES (?,?)",
        (HEAD_KEY, json.dumps([last_id, previous], separators=(",", ":"))),
    )


def install_writer(con: sqlite3.Connection) -> None:
    """Cover every existing audit INSERT, in the same transaction as its owner.

    The trigger is TEMP: it lives only in this connection and is never saved
    into the file.  A stored trigger would call ``rrm_audit_hash``, which older
    versions do not define, so they could no longer log in to an upgraded
    database (shared network folder, computers upgraded one at a time).  Rows
    such an older version appends have no hash and show up in verify().
    """
    con.create_function("rrm_audit_hash", 7, digest, deterministic=True)
    con.execute("DROP TRIGGER IF EXISTS main.rrm_audit_append")  # stored by pre-release builds
    con.execute("""CREATE TEMP TRIGGER IF NOT EXISTS rrm_audit_append AFTER INSERT ON main.audit
    BEGIN
        INSERT OR IGNORE INTO settings(key,value)
        SELECT '_audit_chain_broken', CAST(NEW.id AS TEXT)
        WHERE (SELECT value FROM settings WHERE key='_audit_chain_head') IS NOT
            ('[' || COALESCE((SELECT id FROM audit WHERE id < NEW.id ORDER BY id DESC LIMIT 1),0) || ',"' ||
             COALESCE((SELECT chain_hash FROM audit WHERE id < NEW.id ORDER BY id DESC LIMIT 1),
                      '0000000000000000000000000000000000000000000000000000000000000000') || '"]');
        UPDATE audit SET chain_hash=rrm_audit_hash(
            COALESCE((SELECT chain_hash FROM audit WHERE id < NEW.id ORDER BY id DESC LIMIT 1),
                     '0000000000000000000000000000000000000000000000000000000000000000'),
            NEW.id,NEW.ts,NEW.user,NEW.action,NEW.target,NEW.details) WHERE id=NEW.id;
        INSERT INTO settings(key,value) VALUES ('_audit_chain_head',
            '[' || NEW.id || ',"' || (SELECT chain_hash FROM audit WHERE id=NEW.id) || '"]')
        ON CONFLICT(key) DO UPDATE SET value=excluded.value;
    END""")


def verify(con: sqlite3.Connection) -> int | None:
    """First broken row ID, or None. The stored head also detects tail deletion."""
    previous, last_id = GENESIS, 0
    for row in con.execute(
        "SELECT id,ts,user,action,target,details,chain_hash FROM audit ORDER BY id"
    ):
        try:
            expected = digest(previous, *tuple(row)[:6])
        except (TypeError, ValueError, UnicodeError):
            return row[0]
        if row[6] != expected:
            return row[0]
        previous, last_id = row[6], row[0]
    head = con.execute("SELECT value FROM settings WHERE key=?", (HEAD_KEY,)).fetchone()
    try:
        saved = json.loads(head[0]) if head else None
        if saved != [last_id, previous]:
            return last_id + 1
    except (ValueError, TypeError):
        return last_id + 1
    broken = con.execute("SELECT value FROM settings WHERE key=?", (BROKEN_KEY,)).fetchone()
    if broken:
        try:
            return int(broken[0])
        except (ValueError, TypeError):
            return 1
    return None
