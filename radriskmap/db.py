"""Local SQLite store for facilities and sources (no network access)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import astuple, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from .audit import install_writer, verify
from .core.model import ACTION_STATUS, MISSING_STATUS, SOURCE_STATUS, Facility, Source
from .core.months import MonthFigure
from .core.validate import validate_facility
from .migrations import check_version, migrate

if TYPE_CHECKING:
    from .geo.overlay import Overlay

FEEDBACK_KIND = ("problem", "suggestion", "data", "question")
FEEDBACK_STATUS = ("new", "review", "done", "declined")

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
    notes TEXT NOT NULL DEFAULT '',
    rais_no TEXT NOT NULL DEFAULT ''  -- its number in RAIS+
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
    status TEXT NOT NULL DEFAULT 'in_use',
    rais_no TEXT NOT NULL DEFAULT ''  -- its number in RAIS+
);
CREATE TABLE IF NOT EXISTS rais_records (
    kind TEXT NOT NULL,             -- facility / source, or the name of a list of RAIS+
    no TEXT NOT NULL,               -- number in RAIS+, or the name of the list value
    rid TEXT NOT NULL DEFAULT '',   -- identifier in RAIS+, which its import page asks for
    data TEXT NOT NULL DEFAULT '{}',  -- the values as RAIS+ last gave them
    seen TEXT NOT NULL,             -- when they were read
    PRIMARY KEY (kind, no)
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
CREATE TABLE IF NOT EXISTS actions (
    id INTEGER PRIMARY KEY,
    inspection_id INTEGER NOT NULL,
    facility_id INTEGER NOT NULL,
    facility TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL,
    responsible TEXT NOT NULL DEFAULT '',
    due TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open',  -- open / in_progress / done / verified
    note TEXT NOT NULL DEFAULT '',
    done_date TEXT NOT NULL DEFAULT '',
    verified_date TEXT NOT NULL DEFAULT '',
    verified_by TEXT NOT NULL DEFAULT '',
    user TEXT NOT NULL DEFAULT '',
    ts TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,             -- lost / stolen
    state TEXT NOT NULL DEFAULT 'open',  -- open / found / written_off
    source_id INTEGER,
    facility_id INTEGER,
    facility TEXT NOT NULL DEFAULT '',
    nuclide TEXT NOT NULL,
    serial TEXT NOT NULL DEFAULT '',
    activity REAL NOT NULL,
    unit TEXT NOT NULL,
    ref_date TEXT NOT NULL,
    form TEXT NOT NULL DEFAULT 'sealed',
    discovered TEXT NOT NULL,       -- when the loss / theft was discovered
    lat REAL NOT NULL,              -- last known location
    lon REAL NOT NULL,
    location_note TEXT NOT NULL DEFAULT '',
    circumstances TEXT NOT NULL DEFAULT '',
    reported_to TEXT NOT NULL DEFAULT '',
    user TEXT NOT NULL DEFAULT '',
    ts TEXT NOT NULL,
    closed TEXT NOT NULL DEFAULT '',
    closed_by TEXT NOT NULL DEFAULT '',
    outcome_note TEXT NOT NULL DEFAULT '',
    found_lat REAL,
    found_lon REAL
);
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY,
    ts TEXT NOT NULL,
    user TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL,             -- problem / suggestion / data / question
    area TEXT NOT NULL DEFAULT 'other',
    priority TEXT NOT NULL DEFAULT 'normal',  -- normal / high
    text TEXT NOT NULL,
    context TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'new',  -- new / review / done / declined
    response TEXT NOT NULL DEFAULT '',
    responded_by TEXT NOT NULL DEFAULT '',
    responded TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY,
    year INTEGER NOT NULL,
    quarter INTEGER NOT NULL,
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    snapshot TEXT NOT NULL DEFAULT '{}',  -- the figures as they were when the review was saved
    attendees TEXT NOT NULL DEFAULT '',
    observations TEXT NOT NULL DEFAULT '',
    decisions TEXT NOT NULL DEFAULT '',
    followup TEXT NOT NULL DEFAULT '',
    next_date TEXT NOT NULL DEFAULT '',
    user TEXT NOT NULL DEFAULT '',
    ts TEXT NOT NULL,
    UNIQUE (year, quarter)
);
CREATE TABLE IF NOT EXISTS months (  -- when the figures of a month were last taken, with which weights
    month TEXT PRIMARY KEY,         -- 2026-12
    taken TEXT NOT NULL,
    weights TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS month_figures (  -- every facility as it was then, for comparison later
    month TEXT NOT NULL,
    facility_id INTEGER NOT NULL,
    facility TEXT NOT NULL,
    city TEXT NOT NULL,
    type TEXT NOT NULL,
    level TEXT NOT NULL,            -- empty: no sources
    score INTEGER NOT NULL,
    category INTEGER NOT NULL,
    sources INTEGER NOT NULL,
    PRIMARY KEY (month, facility_id)
) WITHOUT ROWID;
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
    "rais_no",
)
_SRC_COLS = (
    "nuclide",
    "activity",
    "unit",
    "ref_date",
    "form",
    "mobile",
    "serial",
    "status",
    "rais_no",
)


@dataclass(frozen=True)
class RaisRecord:
    """One facility, source or list value as RAIS+ last gave it."""

    kind: str
    no: str
    rid: str = ""
    data: dict = field(default_factory=dict)
    seen: str = ""


def _status_change(action: dict | sqlite3.Row, status: str) -> dict:
    return {
        "action": action["id"],
        "text": action["description"],
        "from": action["status"],
        "to": status,
    }


class ReadOnlyError(RuntimeError):
    """The database is open for viewing only: this change would never reach the file."""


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
        read_only: bool = False,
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
        self.read_only = read_only  # nothing is written, not even in memory
        self._last_facility: int | None = None  # highest number ever given, once it was looked up

    def close(self) -> None:
        self.con.close()

    def _changed(self) -> None:
        if self.on_change:
            self.on_change(self.con)

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        """Composable transactions: nested saves must not commit a bulk operation."""
        if self.read_only:
            raise ReadOnlyError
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
        if self.read_only:
            return  # the log is a part of the file: it belongs to whoever may write it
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
        with self._transaction():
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
        with self._transaction():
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
        with self._transaction():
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

    @classmethod
    def _same_source(cls, old: Source, new: Source) -> bool:
        """Another serial number in a row means another source, unless the row had none before or
        its number in RAIS+ says that it is the same one."""
        if cls.source_key(old) == cls.source_key(new):
            return True
        same_number = bool(old.rais_no) and old.rais_no == new.rais_no
        return old.id == new.id and (not old.serial.strip() or same_number)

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
                s.label,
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
        # source by source, not by serial number alone: two sources may carry the same one
        gone = list(old)
        before: dict[int, Source] = {}
        for same_row in (True, False):
            for s in fac.sources:
                if id(s) in before:
                    continue
                for o in gone:
                    if self._same_source(o, s) and (o.id == s.id or not same_row):
                        gone.remove(o)
                        before[id(s)] = o
                        break
        for s in gone:
            self._event("removed", s, fac.id, fac.name, s.status)
        for s in fac.sources:
            was = before.get(id(s))
            if was is None:
                prev = None
                if s.label:
                    prev = self.con.execute(
                        "SELECT * FROM source_events WHERE lower(serial)=? ORDER BY id DESC LIMIT 1",
                        (s.label.lower(),),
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
            if was.status != s.status:
                self._event("status", s, fac.id, fac.name, was.status, s.status)
            if self.source_key(was) != self.source_key(s):
                self._event("serial", s, fac.id, fac.name, was.serial.strip(), s.serial.strip())
            other = was.nuclide != s.nuclide  # named only when it is another one
            if other or (was.activity, was.unit, was.ref_date) != (s.activity, s.unit, s.ref_date):
                old_text, new_text = (
                    f"{x.nuclide + ' ' if other else ''}{x.activity:g} {x.unit} {x.ref_date}"
                    for x in (was, s)
                )
                self._event("activity", s, fac.id, fac.name, old_text, new_text)

    def add_location(
        self, s: Source, fac: Facility, lat: float, lon: float, note: str = ""
    ) -> None:
        """Where a mobile source is being used (field report)."""
        with self._transaction():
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

    # ------------------------------------------------------------------ incidents
    def incidents(self, open_only: bool = False) -> list[sqlite3.Row]:
        """Lost / stolen source incidents, open ones first, newest first."""
        where = " WHERE state='open'" if open_only else ""
        return self.con.execute(
            f"SELECT * FROM incidents{where} ORDER BY state='open' DESC, discovered DESC, id DESC"
        ).fetchall()

    def incident(self, iid: int) -> sqlite3.Row | None:
        return self.con.execute("SELECT * FROM incidents WHERE id=?", (iid,)).fetchone()

    def report_incident(
        self,
        fac: Facility,
        src: Source,
        kind: str,
        discovered: datetime,
        lat: float,
        lon: float,
        *,
        location_note: str = "",
        circumstances: str = "",
        reported_to: str = "",
        mark_incidents: bool = True,
    ) -> int:
        """Record a lost / stolen source: the source leaves the facility's assessment and the
        emergency stays open until :meth:`close_incident`."""
        if kind not in MISSING_STATUS:
            raise ValueError(kind)
        if src.id is None or fac.id is None:
            raise ValueError("saved facility and source required")
        row = self.con.execute(
            "SELECT status FROM sources WHERE id=? AND facility_id=?", (src.id, fac.id)
        ).fetchone()
        if row is None or row["status"] in MISSING_STATUS:
            raise ValueError("source is not held by this facility")
        now = datetime.now().isoformat(timespec="seconds")
        when = discovered.isoformat(timespec="minutes")
        with self._transaction():
            self.con.execute("UPDATE sources SET status=? WHERE id=?", (kind, src.id))
            if mark_incidents:
                self.con.execute("UPDATE facilities SET incidents=1 WHERE id=?", (fac.id,))
            self._event(
                "status",
                src,
                fac.id,
                fac.name,
                row["status"],
                kind,
                lat,
                lon,
                f"{when} {circumstances}".strip(),
            )
            iid = self.con.execute(
                "INSERT INTO incidents (kind, source_id, facility_id, facility, nuclide, serial, activity,"
                " unit, ref_date, form, discovered, lat, lon, location_note, circumstances, reported_to,"
                " user, ts) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    kind,
                    src.id,
                    fac.id,
                    fac.name,
                    src.nuclide,
                    src.serial.strip(),
                    src.activity,
                    src.unit,
                    src.ref_date.isoformat(),
                    src.form,
                    when,
                    lat,
                    lon,
                    location_note,
                    circumstances,
                    reported_to,
                    self.user,
                    now,
                ),
            ).lastrowid
            self.con.execute(
                "INSERT INTO audit (ts, user, action, target, details) VALUES (?,?,?,?,?)",
                (
                    now,
                    self.user,
                    "incident_report",
                    f"{fac.id}: {fac.name}",
                    json.dumps(
                        {
                            "incident": iid,
                            "kind": kind,
                            "nuclide": src.nuclide,
                            "serial": src.serial.strip(),
                        }
                    ),
                ),
            )
        self._changed()
        assert iid is not None
        return iid

    def close_incident(
        self,
        iid: int,
        outcome: str,
        note: str,
        *,
        found_lat: float | None = None,
        found_lon: float | None = None,
        status_after: str = "stored",
    ) -> None:
        """Close an open incident: the source was found (it returns to its facility with
        ``status_after``) or it is written off as permanently lost."""
        if outcome not in ("found", "written_off") or not note.strip():
            raise ValueError("outcome and note required")
        if outcome == "found" and status_after not in SOURCE_STATUS:
            raise ValueError(status_after)
        inc = self.incident(iid)
        if inc is None or inc["state"] != "open":
            raise ValueError("no open incident")
        now = datetime.now().isoformat(timespec="seconds")
        with self._transaction():
            self.con.execute(
                "UPDATE incidents SET state=?, closed=?, closed_by=?, outcome_note=?, found_lat=?,"
                " found_lon=? WHERE id=?",
                (outcome, now, self.user, note.strip(), found_lat, found_lon, iid),
            )
            row = self.con.execute(
                "SELECT * FROM sources WHERE id=? AND status=?", (inc["source_id"], inc["kind"])
            ).fetchone()
            if outcome == "found" and row is not None:
                self.con.execute(
                    "UPDATE sources SET status=? WHERE id=?", (status_after, row["id"])
                )
                fac = self.con.execute(
                    "SELECT name FROM facilities WHERE id=?", (row["facility_id"],)
                ).fetchone()
                src = Source(
                    nuclide=row["nuclide"],
                    activity=row["activity"],
                    serial=row["serial"],
                    rais_no=row["rais_no"],
                )
                self._event(
                    "status",
                    src,
                    row["facility_id"],
                    fac["name"] if fac else "",
                    inc["kind"],
                    status_after,
                    found_lat,
                    found_lon,
                    note.strip(),
                )
            self.con.execute(
                "INSERT INTO audit (ts, user, action, target, details) VALUES (?,?,?,?,?)",
                (
                    now,
                    self.user,
                    "incident_close",
                    f"{inc['facility_id']}: {inc['facility']}",
                    json.dumps(
                        {
                            "incident": iid,
                            "outcome": outcome,
                            "nuclide": inc["nuclide"],
                            "serial": inc["serial"],
                        }
                    ),
                ),
            )
        self._changed()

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

    def save_inspection(self, rec: dict, actions: list[dict] | None = None) -> int:
        """Insert or update an inspection; ``actions`` (when given) replaces its action list."""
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
        with self._transaction():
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
            if actions is not None:
                self._save_actions(iid, rec, actions, now)
            self.con.execute(
                "INSERT INTO audit (ts, user, action, target, details) VALUES (?,?,?,?,?)",
                (now, self.user, "inspection_save", rec.get("facility", ""), rec.get("date", "")),
            )
        self._changed()
        return iid

    def _note(self, now: str, action: str, target: str, details: dict) -> None:
        """An audit entry inside the transaction of the change it is about."""
        self.con.execute(
            "INSERT INTO audit (ts, user, action, target, details) VALUES (?,?,?,?,?)",
            (now, self.user, action, target, json.dumps(details, ensure_ascii=False)),
        )

    # ------------------------------------------------------------------ corrective actions
    def _stamp(self, old: dict | None, a: dict, today: str) -> tuple[str, str, str]:
        """done date, verified date, verified by: set when the status first gets there,
        cleared when it goes back."""
        status = a.get("status", "open")
        old = old or {}
        done = old.get("done_date", "") if old.get("status") in ("done", "verified") else ""
        if status in ("done", "verified"):
            done = done or today
        else:
            done = ""
        if status == "verified":
            if old.get("status") == "verified":
                return done, old["verified_date"], old["verified_by"]
            return done, today, self.user
        return done, "", ""

    def _save_actions(self, iid: int, rec: dict, actions: list[dict], now: str) -> None:
        """Every action that goes, and every change to one, leaves an audit entry."""
        today = now[:10]
        name = rec.get("facility", "")
        old = {
            r["id"]: dict(r)
            for r in self.con.execute("SELECT * FROM actions WHERE inspection_id=?", (iid,))
        }
        keep = set()
        for a in actions:
            desc = (a.get("description") or "").strip()
            if not desc:
                continue
            status = a.get("status", "open")
            if status not in ACTION_STATUS:
                raise ValueError(status)
            prev = old.get(a.get("id") or -1)
            done, vdate, vby = self._stamp(prev, a, today)
            vals = (
                desc,
                (a.get("responsible") or "").strip(),
                a.get("due") or "",
                status,
                (a.get("note") or "").strip(),
                done,
                vdate,
                vby,
            )
            if prev is not None:
                keep.add(prev["id"])
                fields = ("description", "responsible", "due", "status", "note")
                now_is = dict(zip(fields, vals, strict=False))
                if prev["status"] != status:
                    self._note(now, "action_status", name, _status_change(prev, status))
                changed = {
                    k: [prev[k], now_is[k]]
                    for k in fields
                    if k != "status" and prev[k] != now_is[k]
                }
                if changed:
                    text = {"action": prev["id"], "text": prev["description"]}
                    self._note(now, "action_update", name, text | changed)
                self.con.execute(
                    "UPDATE actions SET description=?, responsible=?, due=?, status=?, note=?, done_date=?,"
                    " verified_date=?, verified_by=?, facility=?, user=?, ts=? WHERE id=?",
                    (*vals, rec.get("facility", ""), self.user, now, prev["id"]),
                )
            else:
                self.con.execute(
                    "INSERT INTO actions (description, responsible, due, status, note, done_date, verified_date,"
                    " verified_by, inspection_id, facility_id, facility, user, ts)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (*vals, iid, rec["facility_id"], rec.get("facility", ""), self.user, now),
                )
        for aid in sorted(set(old) - keep):
            self._delete_action(old[aid], name, now)

    def _delete_action(self, a: dict, facility: str, now: str) -> None:
        self.con.execute("DELETE FROM actions WHERE id=?", (a["id"],))
        kept = {k: a[k] for k in ("status", "responsible", "due", "note") if a[k]}
        self._note(
            now, "action_delete", facility, {"action": a["id"], "text": a["description"]} | kept
        )

    def actions(
        self, facility_id: int | None = None, inspection_id: int | None = None
    ) -> list[sqlite3.Row]:
        """Corrective actions with their inspection date, oldest due date first."""
        q = (
            "SELECT a.*, i.date AS inspection_date, i.inspector AS inspector FROM actions a"
            " JOIN inspections i ON i.id = a.inspection_id"
        )
        conds, args = [], []
        if facility_id is not None:
            conds.append("a.facility_id=?")
            args.append(facility_id)
        if inspection_id is not None:
            conds.append("a.inspection_id=?")
            args.append(inspection_id)
        if conds:
            q += " WHERE " + " AND ".join(conds)
        return self.con.execute(q + " ORDER BY a.due = '', a.due, a.id", args).fetchall()

    def set_action_status(self, aid: int, status: str, note: str | None = None) -> None:
        """Quick change from the actions tracker (audited)."""
        if status not in ACTION_STATUS:
            raise ValueError(status)
        row = self.con.execute("SELECT * FROM actions WHERE id=?", (aid,)).fetchone()
        if row is None:
            raise ValueError("no such action")
        now = datetime.now().isoformat(timespec="seconds")
        done, vdate, vby = self._stamp(dict(row), {"status": status}, now[:10])
        with self._transaction():
            self.con.execute(
                "UPDATE actions SET status=?, note=?, done_date=?, verified_date=?, verified_by=?, user=?, ts=?"
                " WHERE id=?",
                (
                    status,
                    row["note"] if note is None else note.strip(),
                    done,
                    vdate,
                    vby,
                    self.user,
                    now,
                    aid,
                ),
            )
            self._note(now, "action_status", row["facility"], _status_change(row, status))
        self._changed()

    def delete_inspection(self, iid: int, label: str = "") -> None:
        """Remove an inspection and its actions; what they said stays in the audit log."""
        row = self.con.execute("SELECT * FROM inspections WHERE id=?", (iid,)).fetchone()
        if row is None:
            return
        now = datetime.now().isoformat(timespec="seconds")
        name = label or row["facility"]
        with self._transaction():
            gone = self.con.execute(
                "SELECT * FROM actions WHERE inspection_id=?", (iid,)
            ).fetchall()
            for a in gone:
                self._delete_action(dict(a), name, now)
            self.con.execute("DELETE FROM inspections WHERE id=?", (iid,))
            kept = {k: row[k] for k in ("date", "inspector", "findings") if row[k]}
            self._note(now, "inspection_delete", name, kept)
        self._changed()

    # ------------------------------------------------------------------ users' notes
    def add_feedback(
        self, kind: str, area: str, priority: str, text: str, context: str = ""
    ) -> int:
        if kind not in FEEDBACK_KIND or priority not in ("normal", "high"):
            raise ValueError("unknown feedback kind or priority")
        if not text.strip():
            raise ValueError("feedback text is required")
        now = datetime.now().isoformat(timespec="seconds")
        with self._transaction():
            cur = self.con.execute(
                "INSERT INTO feedback (ts, user, kind, area, priority, text, context) VALUES (?,?,?,?,?,?,?)",
                (now, self.user, kind, area, priority, text.strip(), context),
            )
            fid = int(cur.lastrowid or 0)
            self.con.execute(
                "INSERT INTO audit (ts, user, action, target, details) VALUES (?,?,?,?,?)",
                (
                    now,
                    self.user,
                    "feedback_add",
                    f"FB-{fid:04d}",
                    json.dumps({"kind": kind, "area": area}),
                ),
            )
        self._changed()
        return fid

    def feedback(self, user: str | None = None) -> list[sqlite3.Row]:
        """Every note, newest first; only ``user``'s own when given."""
        if user is None:
            return self.con.execute("SELECT * FROM feedback ORDER BY id DESC").fetchall()
        return self.con.execute(
            "SELECT * FROM feedback WHERE user=? ORDER BY id DESC", (user,)
        ).fetchall()

    def respond_feedback(self, fid: int, status: str, response: str) -> None:
        if status not in FEEDBACK_STATUS:
            raise ValueError(f"unknown feedback status {status!r}")
        now = datetime.now().isoformat(timespec="seconds")
        with self._transaction():
            cur = self.con.execute(
                "UPDATE feedback SET status=?, response=?, responded_by=?, responded=? WHERE id=?",
                (status, response.strip(), self.user, now, fid),
            )
            if not cur.rowcount:
                raise ValueError(f"no feedback {fid}")
            self.con.execute(
                "INSERT INTO audit (ts, user, action, target, details) VALUES (?,?,?,?,?)",
                (now, self.user, "feedback_status", f"FB-{fid:04d}", status),
            )
        self._changed()

    # ------------------------------------------------------------------ quarterly OODA reviews
    def reviews(self) -> list[sqlite3.Row]:
        return self.con.execute("SELECT * FROM reviews ORDER BY year DESC, quarter DESC").fetchall()

    def review(self, year: int, quarter: int) -> sqlite3.Row | None:
        return self.con.execute(
            "SELECT * FROM reviews WHERE year=? AND quarter=?", (year, quarter)
        ).fetchone()

    def save_review(self, rec: dict) -> int:
        """Insert or replace the review of ``rec['year']`` / ``rec['quarter']``."""
        if rec.get("quarter") not in (1, 2, 3, 4):
            raise ValueError("quarter must be 1..4")
        now = datetime.now().isoformat(timespec="seconds")
        cols = (
            "period_start",
            "period_end",
            "snapshot",
            "attendees",
            "observations",
            "decisions",
            "followup",
            "next_date",
        )
        vals = tuple(str(rec.get(c, "")) for c in cols)
        with self._transaction():
            old = self.review(rec["year"], rec["quarter"])
            if old is None:
                cur = self.con.execute(
                    f"INSERT INTO reviews (year, quarter, {','.join(cols)}, user, ts) VALUES (?,?,{','.join('?' * len(cols))},?,?)",
                    (rec["year"], rec["quarter"], *vals, self.user, now),
                )
                rid = int(cur.lastrowid or 0)
            else:
                rid = old["id"]
                self.con.execute(
                    f"UPDATE reviews SET {','.join(c + '=?' for c in cols)}, user=?, ts=? WHERE id=?",
                    (*vals, self.user, now, rid),
                )
            self.con.execute(
                "INSERT INTO audit (ts, user, action, target, details) VALUES (?,?,?,?,?)",
                (
                    now,
                    self.user,
                    "quarterly_review",
                    f"{rec['year']}-Q{rec['quarter']}",
                    "updated" if old else "created",
                ),
            )
        self._changed()
        return rid

    # ------------------------------------------------------------------ figures of the months
    def keep_month(
        self, month: str, figures: Sequence[MonthFigure], weights: str, save: bool = True
    ) -> bool:
        """Keep the figures of ``month`` ("2026-12") in place of those taken earlier in it; False when
        nothing changed.  ``save=False``: the caller writes something else right after.  Not a new
        schema version: older programs open the file and leave the two tables as they are."""
        row = self.con.execute("SELECT weights FROM months WHERE month=?", (month,)).fetchone()
        if row and row["weights"] == weights and self.month_figures(month) == list(figures):
            return False
        with self._transaction():
            self.con.execute("DELETE FROM month_figures WHERE month=?", (month,))
            self.con.executemany(
                f"INSERT INTO month_figures VALUES ({','.join('?' * 9)})",
                [(month, *astuple(f)) for f in figures],
            )
            self.con.execute(
                "INSERT OR REPLACE INTO months VALUES (?,?,?)",
                (month, date.today().isoformat(), weights),
            )
        if save:
            self._changed()
        return True

    def month_figures(self, month: str) -> list[MonthFigure] | None:
        """Every facility as it was in ``month``; None when the program was not used in it."""
        if not self.con.execute("SELECT 1 FROM months WHERE month=?", (month,)).fetchone():
            return None
        rows = self.con.execute(
            "SELECT facility_id, facility, city, type, level, score, category, sources"
            " FROM month_figures WHERE month=? ORDER BY facility_id",
            (month,),
        )
        return [MonthFigure(*row) for row in rows]

    def month_kept(self, month: str) -> sqlite3.Row | None:
        """When the figures of ``month`` were taken, and with which weights."""
        return self.con.execute("SELECT * FROM months WHERE month=?", (month,)).fetchone()

    def last_month_figures(self) -> dict[int, MonthFigure]:
        """Every facility as it was in the last month that knew it, also those deleted since."""
        rows = self.con.execute(
            "SELECT facility_id, facility, city, type, level, score, category, sources, max(month)"
            " FROM month_figures GROUP BY facility_id"
        )  # SQLite takes the other columns from the row with the highest month
        return {row[0]: MonthFigure(*tuple(row)[:8]) for row in rows}

    def register_log(self) -> list[sqlite3.Row]:
        """The entries about facilities added, changed, deleted and imported, the oldest first."""
        return self.con.execute(
            "SELECT id, ts, action, target FROM audit WHERE action IN ('facility_create',"
            " 'facility_update', 'facility_delete', 'import_excel', 'import_register', 'import_rais',"
            " 'demo_load') ORDER BY id"
        ).fetchall()

    def first_entry(self) -> str:
        """When the first entry of the audit log was written; empty when there is none."""
        return str(self.con.execute("SELECT min(ts) FROM audit").fetchone()[0] or "")

    def period_counts(self, start: str, end: str) -> dict[str, int]:
        """What happened between ``start`` and ``end`` (ISO dates, both included)."""
        last = end + "T99"  # timestamps of the last day sort before this

        def one(sql: str, *args: str) -> int:
            return int(self.con.execute(sql, args).fetchone()[0] or 0)

        audit = "SELECT count(*) FROM audit WHERE action=? AND ts>=? AND ts<?"
        # an import has one entry, whose target is the number of facilities it added
        imported = (
            "SELECT sum(CAST(target AS INTEGER)) FROM audit"
            " WHERE action IN ('import_excel','import_register','import_rais','demo_load')"
            " AND ts>=? AND ts<?"
        )
        events = "SELECT count(*) FROM source_events WHERE event=? AND ts>=? AND ts<?"
        return {
            "fac_created": one(audit, "facility_create", start, last) + one(imported, start, last),
            "fac_updated": one(audit, "facility_update", start, last),
            "fac_deleted": one(audit, "facility_delete", start, last),
            "src_added": one(events, "added", start, last),
            "src_removed": one(events, "removed", start, last),
            "src_status": one(events, "status", start, last),
            "inspections": one(
                "SELECT count(*) FROM inspections WHERE date>=? AND date<=?", start, end
            ),
            "inspected_facilities": one(
                "SELECT count(DISTINCT facility_id) FROM inspections WHERE date>=? AND date<=?",
                start,
                end,
            ),
            "actions_new": one(
                "SELECT count(*) FROM actions a JOIN inspections i ON i.id=a.inspection_id"
                " WHERE i.date>=? AND i.date<=?",
                start,
                end,
            ),
            "actions_done": one(
                "SELECT count(*) FROM actions WHERE done_date>=? AND done_date<=?", start, end
            ),
            "actions_verified": one(
                "SELECT count(*) FROM actions WHERE verified_date>=? AND verified_date<=?",
                start,
                end,
            ),
            "incidents_opened": one(
                "SELECT count(*) FROM incidents WHERE discovered>=? AND discovered<?", start, last
            ),
            "incidents_closed": one(
                "SELECT count(*) FROM incidents WHERE closed!='' AND closed>=? AND closed<?",
                start,
                last,
            ),
            "feedback": one("SELECT count(*) FROM feedback WHERE ts>=? AND ts<?", start, last),
            "feedback_done": one(
                "SELECT count(*) FROM feedback WHERE status IN ('done','declined')"
                " AND responded>=? AND responded<?",
                start,
                last,
            ),
        }

    # ------------------------------------------------------------------ RAIS+
    def rais_records(self) -> dict[tuple[str, str], RaisRecord]:
        """What RAIS+ last said about each facility, source and list value, by (kind, number or name)."""
        rows = self.con.execute("SELECT kind, no, rid, data, seen FROM rais_records")
        return {
            (r["kind"], r["no"]): RaisRecord(
                r["kind"], r["no"], r["rid"], json.loads(r["data"]), r["seen"]
            )
            for r in rows
        }

    def _keep_rais(self, records: Sequence[RaisRecord]) -> None:
        """A file without identifiers (a printed report) does not remove a known one."""
        self.con.executemany(
            "INSERT INTO rais_records (kind, no, rid, data, seen) VALUES (?,?,?,?,?)"
            " ON CONFLICT(kind, no) DO UPDATE SET data=excluded.data, seen=excluded.seen,"
            " rid=CASE excluded.rid WHEN '' THEN rid ELSE excluded.rid END",
            [
                (
                    r.kind,
                    r.no,
                    r.rid,
                    json.dumps(r.data, ensure_ascii=False, sort_keys=True),
                    r.seen,
                )
                for r in records
            ],
        )

    def rais_holder(self, number: str, source: bool, but: int | None = None) -> str:
        """Name of the facility that uses this RAIS+ number, for itself or for one of its sources,
        other than the facility ``but``; empty when it is free."""
        sql = (
            "SELECT f.name FROM sources s JOIN facilities f ON f.id=s.facility_id"
            " WHERE lower(s.rais_no)=? AND f.id IS NOT ?"
            if source
            else "SELECT name FROM facilities WHERE lower(rais_no)=? AND id IS NOT ?"
        )
        row = self.con.execute(sql, (number.strip().lower(), but)).fetchone()
        return row[0] if row else ""

    def found_sources(self) -> set[int]:
        """Ids of the sources whose loss was reported and that were found."""
        rows = self.con.execute("SELECT source_id FROM incidents WHERE state='found'")
        return {r[0] for r in rows if r[0] is not None}

    def last_status_dates(self) -> dict[tuple[str, str], str]:
        """When each source (serial number or RAIS+ number, nuclide) last came, moved or changed its status."""
        return {
            (r[0], r[1]): r[2]
            for r in self.con.execute(
                "SELECT lower(serial), nuclide, MAX(ts) FROM source_events"
                " WHERE event IN ('added','moved','status') AND serial != '' GROUP BY lower(serial), nuclide"
            )
        }

    def last_inspection_dates(self) -> dict[int, str]:
        return {
            r[0]: r[1]
            for r in self.con.execute(
                "SELECT facility_id, MAX(date) FROM inspections GROUP BY facility_id"
            )
        }

    def _new_facility_id(self) -> int:
        """A number no facility had before.  SQLite gives the number of a deleted last facility to the
        next one, which would then show the inspections, actions and history of the deleted one."""
        if self._last_facility is None:
            used = [
                "SELECT max(id) AS n FROM facilities",
                # "12: name": the only trace of a deleted facility without sources or inspections
                "SELECT max(CAST(target AS INTEGER)) FROM audit WHERE action='facility_delete'",
                *(
                    f"SELECT max(facility_id) FROM {table}"
                    for table in (
                        "inspections",
                        "actions",
                        "incidents",
                        "source_events",
                        "month_figures",
                    )
                ),
            ]
            row = self.con.execute(f"SELECT max(n) FROM ({' UNION ALL '.join(used)})").fetchone()
            self._last_facility = int(row[0] or 0)
        self._last_facility += 1
        return self._last_facility

    def _new_source_id(self) -> int:
        """A number that no source and no incident has: an incident keeps the number of its source, and
        closing it changes the source with that number."""
        row = self.con.execute(
            "SELECT max(coalesce((SELECT max(id) FROM sources), 0),"
            " coalesce((SELECT max(source_id) FROM incidents), 0))"
        ).fetchone()
        return int(row[0]) + 1

    def save(self, fac: Facility, log: bool = True) -> Facility:
        """Insert or update a facility together with its full source list."""
        validate_facility(fac)
        is_new = fac.id is None
        old_sources = [] if fac.id is None else self._old_sources(fac.id)
        vals = [getattr(fac, k) for k in _FAC_COLS]
        vals[_FAC_COLS.index("incidents")] = int(fac.incidents)
        with self._transaction():
            if fac.id is None:
                fac.id = self._new_facility_id()
                self.con.execute(
                    f"INSERT INTO facilities (id,{','.join(_FAC_COLS)}) VALUES (?,{','.join('?' * len(_FAC_COLS))})",
                    [fac.id, *vals],
                )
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
                    s.rais_no,
                )
                if matched is not None:
                    s.id = matched.id
                    remaining.pop(s.id)
                    self.con.execute(
                        f"UPDATE sources SET {','.join(k + '=?' for k in _SRC_COLS)} WHERE id=?",
                        (*values, s.id),
                    )
                else:
                    s.id = self._new_source_id()
                    self.con.execute(
                        f"INSERT INTO sources (id,facility_id,{','.join(_SRC_COLS)}) "
                        f"VALUES (?,?,{','.join('?' * len(_SRC_COLS))})",
                        (s.id, fac.id, *values),
                    )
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

    def save_many(
        self,
        facs: list[Facility],
        action: str,
        details: str = "",
        notes: Sequence[tuple[str, str, str]] = (),
        records: Sequence[RaisRecord] = (),
    ) -> None:
        """Several facilities (an import) in one transaction and one encrypted write.

        One audit entry counts the new facilities; a registered one that gets sources has its own,
        ``notes`` are further entries (action, target, details), and ``records`` is what a file
        from RAIS+ said."""
        hook, self.on_change = self.on_change, None
        identities = [(f, f.id, [(s, s.id, s.facility_id) for s in f.sources]) for f in facs]
        try:
            with self._transaction():
                for f in facs:
                    self.save(f, log=f.id is not None)
                self.log(action, f"{sum(fid is None for _, fid, _ in identities)}", details)
                for note in notes:
                    self.log(*note)
                self._keep_rais(records)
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
        with self._transaction():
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
