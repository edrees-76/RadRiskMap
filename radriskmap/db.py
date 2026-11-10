"""Local SQLite store for facilities and sources (no network access)."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from .audit import install_writer, verify
from .core.model import Facility, Source
from .core.validate import validate_facility
from .migrations import check_version, migrate

if TYPE_CHECKING:
    from .geo.overlay import Overlay

SCHEMA = """
CREATE TABLE IF NOT EXISTS facilities (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    type TEXT NOT NULL DEFAULT 'other',
    operator TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT '',
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    setting TEXT NOT NULL DEFAULT 'urban',
    security TEXT NOT NULL DEFAULT 'partial',
    threat TEXT NOT NULL DEFAULT 'low',
    incidents INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY,
    facility_id INTEGER NOT NULL REFERENCES facilities(id) ON DELETE CASCADE,
    nuclide TEXT NOT NULL,
    activity REAL NOT NULL,
    unit TEXT NOT NULL DEFAULT 'TBq',
    ref_date TEXT NOT NULL,
    form TEXT NOT NULL DEFAULT 'sealed',
    mobile INTEGER NOT NULL DEFAULT 0,
    serial TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'in_use'
);
CREATE TABLE IF NOT EXISTS source_events (
    id INTEGER PRIMARY KEY,
    ts TEXT NOT NULL,
    user TEXT NOT NULL,
    event TEXT NOT NULL,            -- added / removed / moved / status / activity / location
    serial TEXT NOT NULL DEFAULT '',
    nuclide TEXT NOT NULL DEFAULT '',
    facility_id INTEGER,
    facility TEXT NOT NULL DEFAULT '',
    old TEXT NOT NULL DEFAULT '',
    new TEXT NOT NULL DEFAULT '',
    lat REAL,
    lon REAL,
    note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS inspections (
    id INTEGER PRIMARY KEY,
    facility_id INTEGER NOT NULL,
    facility TEXT NOT NULL DEFAULT '',
    date TEXT NOT NULL,
    inspector TEXT NOT NULL DEFAULT '',
    security_found TEXT NOT NULL DEFAULT '',
    findings TEXT NOT NULL DEFAULT '',
    actions TEXT NOT NULL DEFAULT '',
    due TEXT NOT NULL DEFAULT '',
    closed INTEGER NOT NULL DEFAULT 0,
    user TEXT NOT NULL DEFAULT '',
    ts TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS overlays (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'kml',
    visible INTEGER NOT NULL DEFAULT 1,
    data TEXT NOT NULL,
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY,
    ts TEXT NOT NULL,
    user TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL DEFAULT '',
    details TEXT NOT NULL DEFAULT ''
);
"""

_FAC_COLS = (
    "name",
    "type",
    "operator",
    "city",
    "lat",
    "lon",
    "setting",
    "security",
    "threat",
    "incidents",
    "notes",
)
_SRC_COLS = ("nuclide", "activity", "unit", "ref_date", "form", "mobile", "serial", "status")


class Database:
    """Facilities, sources and the audit log.

    Either a plain SQLite file (``Database(path)``, used by tests and tools) or an
    in-memory connection whose every change is handed to ``on_change`` -- the
    encrypted store's save -- so the file on disk is never left unencrypted.
    """

    def __init__(
        self,
        path: Path | str | None = None,
        *,
        con: sqlite3.Connection | None = None,
        on_change: Callable[[sqlite3.Connection], None] | None = None,
        user: str = "",
        label: Path | str | None = None,
    ):
        self.path = Path(label or path or ":memory:")
        self.con = con if con is not None else sqlite3.connect(path or ":memory:")
        self.con.row_factory = sqlite3.Row
        check_version(self.con)
        self.con.execute("PRAGMA foreign_keys = ON")
        self.con.executescript(SCHEMA)
        migrate(self.con)
        install_writer(self.con)
        self.on_change = on_change
        self.user = user

    def close(self) -> None:
        self.con.close()

    def _changed(self) -> None:
        if self.on_change:
            self.on_change(self.con)

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        """Composable transactions: nested saves must not commit a bulk operation."""
        self.con.execute("SAVEPOINT rrm_write")
        try:
            yield
        except BaseException:
            self.con.execute("ROLLBACK TO rrm_write")
            self.con.execute("RELEASE rrm_write")
            raise
        else:
            self.con.execute("RELEASE rrm_write")

    # ------------------------------------------------------------------ audit
    def log(self, action: str, target: str = "", details: str = "") -> None:
        with self._transaction():
            self.con.execute(
                "INSERT INTO audit (ts, user, action, target, details) VALUES (?,?,?,?,?)",
                (datetime.now().isoformat(timespec="seconds"), self.user, action, target, details),
            )
        self._changed()

    # ------------------------------------------------------------------ imported layers
    def overlays(self) -> list:
        from .geo.overlay import Overlay

        return [
            Overlay.from_json(r["name"], r["source"], r["data"], r["id"], bool(r["visible"]))
            for r in self.con.execute("SELECT * FROM overlays ORDER BY id")
        ]

    def save_overlay(self, ov: Overlay, details: str = "") -> None:
        with self.con:
            if ov.id is None:
                cur = self.con.execute(
                    "INSERT INTO overlays (name, source, visible, data, created) VALUES (?,?,?,?,?)",
                    (
                        ov.name,
                        ov.source,
                        int(ov.visible),
                        ov.to_json(),
                        datetime.now().isoformat(timespec="seconds"),
                    ),
                )
                ov.id = cur.lastrowid
                self.con.execute(
                    "INSERT INTO audit (ts, user, action, target, details) VALUES (?,?,?,?,?)",
                    (
                        datetime.now().isoformat(timespec="seconds"),
                        self.user,
                        "overlay_import",
                        ov.name,
                        details,
                    ),
                )
            else:
                self.con.execute(
                    "UPDATE overlays SET name=?, visible=? WHERE id=?",
                    (ov.name, int(ov.visible), ov.id),
                )
        self._changed()

    def delete_overlay(self, overlay_id: int, name: str = "") -> None:
        with self.con:
            self.con.execute("DELETE FROM overlays WHERE id=?", (overlay_id,))
            self.con.execute(
                "INSERT INTO audit (ts, user, action, target, details) VALUES (?,?,?,?,?)",
                (
                    datetime.now().isoformat(timespec="seconds"),
                    self.user,
                    "overlay_delete",
                    name,
                    "",
                ),
            )
        self._changed()

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        row = self.con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.con:
            self.con.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
        self._changed()

    def audit(self, limit: int = 5000) -> list[sqlite3.Row]:
        return self.con.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,)).fetchall()

    def verify_audit(self) -> int | None:
        return verify(self.con)

    def facilities(self) -> list[Facility]:
        facs = {}
        for r in self.con.execute("SELECT * FROM facilities ORDER BY name"):
            f = Facility(**{k: r[k] for k in _FAC_COLS}, id=r["id"])
            f.incidents = bool(f.incidents)
            facs[f.id] = f
        for r in self.con.execute("SELECT * FROM sources ORDER BY id"):
            s = Source(**{k: r[k] for k in _SRC_COLS}, id=r["id"], facility_id=r["facility_id"])
            s.ref_date = date.fromisoformat(r["ref_date"])
            s.mobile = bool(s.mobile)
            if s.facility_id in facs:
                facs[s.facility_id].sources.append(s)
        return list(facs.values())

    # ------------------------------------------------------------------ source history
    @staticmethod
    def source_key(s: Source) -> str:
        """Serial identity across facilities, otherwise the persistent source row id."""
        return f"sn:{s.serial.strip().lower()}" if s.serial.strip() else f"id:{s.id}"

    def _event(
        self,
        event: str,
        s: Source,
        fac_id: int | None,
        fac_name: str,
        old: str = "",
        new: str = "",
        lat: float | None = None,
        lon: float | None = None,
        note: str = "",
    ) -> None:
        self.con.execute(
            "INSERT INTO source_events (ts, user, event, serial, nuclide, facility_id, facility, old, new, lat, lon, note)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                datetime.now().isoformat(timespec="seconds"),
                self.user,
                event,
                s.serial.strip(),
                s.nuclide,
                fac_id,
                fac_name,
                old,
                new,
                lat,
                lon,
                note,
            ),
        )

    def _old_sources(self, facility_id: int) -> list[Source]:
        out = []
        for r in self.con.execute(
            "SELECT * FROM sources WHERE facility_id=? ORDER BY id", (facility_id,)
        ):
            src = Source(**{k: r[k] for k in _SRC_COLS}, id=r["id"], facility_id=r["facility_id"])
            src.ref_date = date.fromisoformat(r["ref_date"])
            out.append(src)
        return out

    def _source_changes(self, fac: Facility, old: list[Source]) -> None:
        before = {self.source_key(s): s for s in old}
        after = {self.source_key(s): s for s in fac.sources}
        for k, s in before.items():
            if k not in after:
                self._event("removed", s, fac.id, fac.name, s.status)
        for k, s in after.items():
            o = before.get(k)
            if o is None:
                prev = None
                if s.serial.strip():
                    prev = self.con.execute(
                        "SELECT * FROM source_events WHERE lower(serial)=? ORDER BY id DESC LIMIT 1",
                        (s.serial.strip().lower(),),
                    ).fetchone()
                if (
                    prev is not None
                    and prev["event"] == "removed"
                    and prev["facility_id"] != fac.id
                ):
                    self._event("moved", s, fac.id, fac.name, prev["facility"], fac.name)
                else:
                    self._event(
                        "added", s, fac.id, fac.name, "", f"{s.activity:g} {s.unit} {s.ref_date}"
                    )
                continue
            if o.status != s.status:
                self._event("status", s, fac.id, fac.name, o.status, s.status)
            if (o.activity, o.unit, o.ref_date) != (s.activity, s.unit, s.ref_date):
                self._event(
                    "activity",
                    s,
                    fac.id,
                    fac.name,
                    f"{o.activity:g} {o.unit} {o.ref_date}",
                    f"{s.activity:g} {s.unit} {s.ref_date}",
                )

    def add_location(
        self, s: Source, fac: Facility, lat: float, lon: float, note: str = ""
    ) -> None:
        """Where a mobile source is being used (field report)."""
        with self.con:
            self._event(
                "location", s, fac.id, fac.name, "", f"{lat:.5f}, {lon:.5f}", lat, lon, note
            )
        self._changed()

    def source_events(
        self, facility_id: int | None = None, serial: str | None = None
    ) -> list[sqlite3.Row]:
        q = "SELECT * FROM source_events"
        args: list[int | str] = []
        conds = []
        if facility_id is not None:
            conds.append("facility_id=?")
            args.append(facility_id)
        if serial:
            conds.append("lower(serial)=?")
            args.append(serial.strip().lower())
        if conds:
            q += " WHERE " + " AND ".join(conds)
        return self.con.execute(q + " ORDER BY id DESC", args).fetchall()

    def last_locations(self) -> list[sqlite3.Row]:
        """Latest reported location of every source that has one."""
        return self.con.execute(
            "SELECT e.* FROM source_events e JOIN (SELECT serial, nuclide, MAX(id) AS mid FROM source_events "
            "WHERE event='location' GROUP BY serial, nuclide) m ON e.id = m.mid ORDER BY e.ts DESC"
        ).fetchall()

    # ------------------------------------------------------------------ inspections
    def inspections(self, facility_id: int | None = None) -> list[sqlite3.Row]:
        if facility_id is None:
            return self.con.execute(
                "SELECT * FROM inspections ORDER BY date DESC, id DESC"
            ).fetchall()
        return self.con.execute(
            "SELECT * FROM inspections WHERE facility_id=? ORDER BY date DESC, id DESC",
            (facility_id,),
        ).fetchall()

    def save_inspection(self, rec: dict) -> int:
        cols = (
            "facility_id",
            "facility",
            "date",
            "inspector",
            "security_found",
            "findings",
            "actions",
            "due",
            "closed",
        )
        vals = [rec.get(c, "") for c in cols]
        vals[cols.index("closed")] = int(bool(rec.get("closed")))
        now = datetime.now().isoformat(timespec="seconds")
        with self.con:
            if rec.get("id"):
                self.con.execute(
                    f"UPDATE inspections SET {','.join(c + '=?' for c in cols)}, user=?, ts=? WHERE id=?",
                    [*vals, self.user, now, rec["id"]],
                )
                iid = rec["id"]
            else:
                iid = self.con.execute(
                    f"INSERT INTO inspections ({','.join(cols)}, user, ts) VALUES ({','.join('?' * len(cols))},?,?)",
                    [*vals, self.user, now],
                ).lastrowid
            self.con.execute(
                "INSERT INTO audit (ts, user, action, target, details) VALUES (?,?,?,?,?)",
                (now, self.user, "inspection_save", rec.get("facility", ""), rec.get("date", "")),
            )
        self._changed()
        return iid

    def delete_inspection(self, iid: int, label: str = "") -> None:
        with self.con:
            self.con.execute("DELETE FROM inspections WHERE id=?", (iid,))
            self.con.execute(
                "INSERT INTO audit (ts, user, action, target, details) VALUES (?,?,?,?,?)",
                (
                    datetime.now().isoformat(timespec="seconds"),
                    self.user,
                    "inspection_delete",
                    label,
                    "",
                ),
            )
        self._changed()

    def last_inspection_dates(self) -> dict[int, str]:
        return {
            r[0]: r[1]
            for r in self.con.execute(
                "SELECT facility_id, MAX(date) FROM inspections GROUP BY facility_id"
            )
        }

    def save(self, fac: Facility, log: bool = True) -> Facility:
        """Insert or update a facility together with its full source list."""
        validate_facility(fac)
        is_new = fac.id is None
        old_sources = [] if fac.id is None else self._old_sources(fac.id)
        vals = [getattr(fac, k) for k in _FAC_COLS]
        vals[_FAC_COLS.index("incidents")] = int(fac.incidents)
        with self._transaction():
            if fac.id is None:
                cur = self.con.execute(
                    f"INSERT INTO facilities ({','.join(_FAC_COLS)}) VALUES ({','.join('?' * len(_FAC_COLS))})",
                    vals,
                )
                fac.id = cur.lastrowid
            else:
                self.con.execute(
                    f"UPDATE facilities SET {','.join(k + '=?' for k in _FAC_COLS)} WHERE id=?",
                    [*vals, fac.id],
                )
            remaining = {s.id: s for s in old_sources}
            for s in fac.sources:
                matched = remaining.get(s.id)
                if matched is None and s.id is None and s.serial.strip():
                    matched = next(
                        (o for o in remaining.values() if self.source_key(o) == self.source_key(s)),
                        None,
                    )
                values = (
                    s.nuclide,
                    s.activity,
                    s.unit,
                    s.ref_date.isoformat(),
                    s.form,
                    int(s.mobile),
                    s.serial,
                    s.status,
                )
                if matched is not None:
                    s.id = matched.id
                    remaining.pop(s.id)
                    self.con.execute(
                        f"UPDATE sources SET {','.join(k + '=?' for k in _SRC_COLS)} WHERE id=?",
                        (*values, s.id),
                    )
                else:
                    cur = self.con.execute(
                        f"INSERT INTO sources (facility_id,{','.join(_SRC_COLS)}) "
                        f"VALUES (?,{','.join('?' * len(_SRC_COLS))})",
                        (fac.id, *values),
                    )
                    s.id = cur.lastrowid
                s.facility_id = fac.id
            for sid in remaining:
                self.con.execute("DELETE FROM sources WHERE id=?", (sid,))
            self._source_changes(fac, old_sources)
            if log:
                self.con.execute(
                    "INSERT INTO audit (ts, user, action, target, details) VALUES (?,?,?,?,?)",
                    (
                        datetime.now().isoformat(timespec="seconds"),
                        self.user,
                        "facility_create" if is_new else "facility_update",
                        f"{fac.id}: {fac.name}",
                        ", ".join(f"{s.nuclide} {s.activity:g} {s.unit}" for s in fac.sources),
                    ),
                )
        self._changed()
        return fac

    def save_many(self, facs: list[Facility], action: str, details: str = "") -> None:
        """Several facilities (an import) with one audit entry and one encrypted write."""
        hook, self.on_change = self.on_change, None
        identities = [(f, f.id, [(s, s.id, s.facility_id) for s in f.sources]) for f in facs]
        try:
            with self._transaction():
                for f in facs:
                    self.save(f, log=False)
                self.log(action, f"{len(facs)}", details)
        except BaseException:
            for f, fid, sources in identities:
                f.id = fid
                for s, sid, owner in sources:
                    s.id, s.facility_id = sid, owner
            raise
        finally:
            self.on_change = hook
        self._changed()

    def delete(self, facility_id: int) -> None:
        row = self.con.execute("SELECT name FROM facilities WHERE id=?", (facility_id,)).fetchone()
        gone = self._old_sources(facility_id)
        with self.con:
            for src in gone:
                self._event(
                    "removed",
                    src,
                    facility_id,
                    row["name"] if row else "",
                    src.status,
                    "facility deleted",
                )
            self.con.execute("DELETE FROM facilities WHERE id=?", (facility_id,))
            self.con.execute(
                "INSERT INTO audit (ts, user, action, target, details) VALUES (?,?,?,?,?)",
                (
                    datetime.now().isoformat(timespec="seconds"),
                    self.user,
                    "facility_delete",
                    f"{facility_id}: {row['name'] if row else ''}",
                    "",
                ),
            )
        self._changed()
