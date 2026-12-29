"""The file of a facility: everything that is recorded about it, one document for each facility."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from html import escape
from pathlib import Path
from sqlite3 import Row

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QTextDocument

from ..core.model import MISSING_STATUS, PENDING_ACTION, Facility, Source, held, is_ranked
from ..core.risk import LEVEL_COLORS, FacilityRisk, RiskConfig
from ..geo import nearest_place
from . import actions_dialogs, incident_dialogs, paper, theme
from .actions_dialogs import days_late, status_text
from .help_dialogs import breakdown_body
from .i18n import counted, enum, fmt_ad, is_rtl, isolated, language, level, tr
from .map_view import RiskMapView
from .progress import Step
from .report import ASSETS, PICTURE, _cell, _row, _side, approval_line, masthead, on_screen, sources_table, surroundings
from .report_choice import Choice, left_out

DECIMALS = None  # the exact place, until another choice is made
ONE_EACH = True  # a PDF of its own for every facility
_TIME = re.compile(r"(\d{4}-\d\d-\d\d)T(\d\d:\d\d)")  # as the program writes it into a note
NEAR = 3000.0  # metres around the facility on its map, at least

_T = {
    "en": {
        "title": "Facility file",
        "nothing": "No facility meets the conditions.",
        "each": "This part of the register holds {n}: a PDF is saved for each. The preview shows the first. To see "
                "another one, choose it under “Facilities by name”.",
        "asof": "Everything recorded about the facility, as on {date}.",
        "facts": "The facility", "place": "Location", "coords": "{lat} N, {lon} E",
        "rounded": "Rounded to {n}; people and distances are calculated for the rounded place.",
        "held": "Sources held", "rais": "Number in RAIS+", "last": "Last inspection", "next": "Next inspection",
        "late": "{d} (overdue)", "never": "None recorded", "past": "Previous incidents",
        "risk": "Risk", "sources": "Sources", "no_sources": "No source is recorded.",
        "missing": "Lost or stolen, so no longer at the facility: {n}.",
        "visits": "Inspections", "no_visits": "No inspection is recorded.",
        "actions": "Corrective actions", "no_actions": "No corrective action is recorded.",
        "incidents": "Incidents", "no_incidents": "No lost or stolen source is recorded.",
        "history": "History of the sources", "no_history": "No change of a source is recorded.",
        "around": "Surroundings", "map_note": "The marker shows the facility.",
        "map_rounded": "The marker shows the rounded place, not the facility itself.",
        "c_visit": "Inspection", "c_source": "Source", "c_details": "Details", "c_user": "User",
        "days": "{n} late", "since": "on {d}", "by": "by {who}",
        "circ": "Circumstances: {x}", "where": "Last seen: {x}", "to": "Reported to: {x}", "end": "Outcome: {x}",
        "who": "Reported by: {x}", "closed": "Closed {d}", "closed_by": "Closed {d} by {who}",
    },
    "ar": {
        "title": "ملف المنشأة",
        "nothing": "لا توجد منشأة تحقق الشروط.",
        "each": "في هذا الجزء من السجل {n}، ويُحفظ لكل منشأة ملف PDF مستقل. تعرض المعاينة أول منشأة. لرؤية غيرها "
                "اخترها من «منشآت بالاسم».",
        "asof": "كل ما هو مسجّل عن المنشأة، حسب البيانات في {date}.",
        "facts": "بيانات المنشأة", "place": "الموقع", "coords": "{lat} شمالاً، {lon} شرقاً",
        "rounded": "الموقع مقرّب إلى {n}، وحُسب السكان والمسافات للموقع المقرّب.",
        "held": "المصادر الموجودة", "rais": "الرقم في RAIS+", "last": "آخر تفتيش", "next": "التفتيش القادم",
        "late": "{d} (متأخر)", "never": "غير مسجّل", "past": "حوادث سابقة",
        "risk": "الخطر", "sources": "المصادر", "no_sources": "لا يوجد مصدر مسجّل.",
        "missing": "المفقود أو المسروق، ولم يعد في المنشأة: {n}.",
        "visits": "عمليات التفتيش", "no_visits": "لا يوجد تفتيش مسجّل.",
        "actions": "الإجراءات التصحيحية", "no_actions": "لا يوجد إجراء تصحيحي مسجّل.",
        "incidents": "الحوادث", "no_incidents": "لا يوجد مصدر مفقود أو مسروق مسجّل.",
        "history": "تاريخ المصادر", "no_history": "لا يوجد تغيير مسجّل على المصادر.",
        "around": "محيط المنشأة", "map_note": "تشير العلامة إلى المنشأة.",
        "map_rounded": "تشير العلامة إلى الموقع المقرّب، لا إلى المنشأة نفسها.",
        "c_visit": "التفتيش", "c_source": "المصدر", "c_details": "التفاصيل", "c_user": "المستخدم",
        "days": "متأخر {n}", "since": "في {d}", "by": "{who}",
        "circ": "الظروف: {x}", "where": "آخر مكان معروف: {x}", "to": "أُبلغت: {x}", "end": "النتيجة: {x}",
        "who": "المُبلِّغ: {x}", "closed": "أُغلقت في {d}", "closed_by": "أُغلقت في {d}، أغلقها {who}",
    },
}


def t(key: str, **kw) -> str:
    text = _T.get(language(), _T["en"])[key]
    return text.format(**kw) if kw else text


def boxes(full: bool) -> tuple[str, ...]:
    """What this report may leave out."""
    return ("serials", "location", "risk", "threat", "security", "people", "notes", "incidents")


@dataclass
class File:
    """What is recorded about one facility, at the place that the report may tell."""

    facility: Facility
    risk: FacilityRisk
    choice: Choice
    cfg: RiskConfig = field(default_factory=RiskConfig)
    due: date | None = None  # its next inspection in the plan
    visits: Sequence[Row] = ()
    actions: Sequence[Row] = ()
    incidents: Sequence[Row] = ()
    events: Sequence[Row] = ()
    approval: dict = field(default_factory=dict)
    head: str = ""  # who prints it, when and from which database

    @property
    def name(self) -> str:
        return isolated(self.facility.name)

    @property
    def about(self) -> str:
        f = self.facility
        return " · ".join(x for x in (t("title"), enum(f.type), isolated(f.city)) if x)

    @property
    def title(self) -> str:
        return f"{t('title')} — {self.name}"


@dataclass
class Files:
    """The facilities that were chosen; what is recorded about each is read when its file is made."""

    items: list[tuple[Facility, FacilityRisk]]  # by city and name, like the inventory
    choice: Choice
    window: object
    due: dict[int, date]
    head: str
    approval: dict

    @classmethod
    def chosen(cls, window, choice: Choice) -> Files:
        from .plan_dialog import current_plan
        from .settings_dialog import load_approval

        items = sorted(choice.selection.of(window.items), key=lambda i: (not i[0].city, i[0].city, i[0].name))
        due = {p.facility_id: p.due for p in current_plan(window)}
        head = paper.head(window, person=choice.shows("people"))
        return cls(items, choice, window, due, head, load_approval(window.db))

    @property
    def title(self) -> str:
        return self.file(0).title if len(self.items) == 1 else t("title")

    def file(self, i: int) -> File:
        f, r = self.items[i]
        db, n = self.window.db, self.choice.decimals
        if n is not None:
            f = replace(f, lat=round(f.lat, n), lon=round(f.lon, n))
        incidents = [x for x in db.incidents() if x["facility_id"] == f.id]
        return File(f, r, self.choice, self.window.cfg, self.due.get(f.id), db.inspections(f.id), db.actions(f.id),
                    incidents, db.source_events(f.id), self.approval, self.head)


# ------------------------------------------------------------------ building blocks
def _name(key: str) -> str:
    """The name of a field of the forms, without its colon."""
    return tr(key).rstrip(":")


def typed(text: str) -> str:
    """What somebody typed, in its own direction and with its lines."""
    text = _TIME.sub(r"\1 \2", text.strip())
    return "<br>".join(escape(isolated(line)) for line in text.splitlines())


def table(columns: Iterable[tuple[str, float, bool, list[str]]]) -> str:
    """A table from its columns: heading, width, whether it is shown, and the cells."""
    shown = [c for c in columns if c[2]]
    whole = sum(c[1] for c in shown)
    # a wide column holds sentences, a narrow one a word or a date
    sides = [_side() if c[1] >= 20 else "center" for c in shown]
    rows = [_row(*(_cell(x or "—", side) for x, side in zip(line, sides, strict=True)))
            for line in zip(*(c[3] for c in shown), strict=True)]
    return paper.grid([escape(c[0]) for c in shown], rows, fine=True, widths=[100 * c[1] / whole for c in shown])


def _facts(file: File) -> str:
    f, show = file.facility, file.choice.shows
    digits = 5 if file.choice.decimals is None else file.choice.decimals
    last = file.visits[0]["date"] if file.visits else t("never")
    due = "—" if file.due is None else t("late", d=file.due) if file.due < date.today() else str(file.due)
    known = [
        (_name("f_operator"), isolated(f.operator), True),
        (_name("f_type"), enum(f.type), True),
        (_name("f_city"), isolated(f.city), True),
        (t("place"), t("coords", lat=f"{f.lat:.{digits}f}", lon=f"{f.lon:.{digits}f}"), show("location")),
        (_name("f_setting"), enum(f.setting), True),
        (_name("f_security"), enum(f.security), show("security")),
        (_name("f_threat"), enum(f.threat), show("threat")),
        (t("past"), tr("yes") if f.incidents else tr("no"), show("incidents")),
        (t("held"), str(len(held(f.sources))), True),
        (t("rais"), isolated(f.rais_no), bool(f.rais_no)),
        (t("last"), last, True),
        # the time between the two follows from them
        (t("next"), due, all(show(box) for box in ("risk", "security", "incidents"))),
    ]
    cells = [_cell(f"<b>{escape(name)}</b>", _side()) + _cell(escape(value) or "—", _side())
             for name, value, shown in known if shown]
    if len(cells) % 2:
        cells.append(_cell("") * 2)
    out = paper.GRID + "".join(_row(a, b) for a, b in zip(cells[::2], cells[1::2], strict=True)) + "</table>"
    if show("location") and file.choice.decimals is not None:
        out += f"<p class='small'>{t('rounded', n=counted(file.choice.decimals, 'place'))}</p>"
    if show("notes") and f.notes.strip():
        out += f"<p><b>{escape(tr('f_notes'))}</b> {typed(f.notes)}</p>"
    return out


def _risk(file: File) -> str:
    f, r, show = file.facility, file.risk, file.choice.shows
    if not is_ranked(f):
        return f"<p>{escape(tr('empty_unranked'))}</p>"
    if all(show(box) for box in ("security", "threat", "incidents")):
        return breakdown_body(f, file.cfg, table=paper.GRID) + approval_line(file.approval, show("people"))
    # the calculation would tell what is left out: only its result
    badge = f"<span style='background:{LEVEL_COLORS[r.level]};color:#111111'>&nbsp;<b>{escape(level(r.level))}</b>&nbsp;</span>"
    score = tr("rep_fac_scores", ad=fmt_ad(r.aggregate_ad), cat=r.category or "—", c=r.consequence, l=r.likelihood,
               s=r.score)
    return f"<p>{badge}</p><p>{escape(score)}</p>{approval_line(file.approval, show('people'))}"


def _sources(file: File) -> str:
    f, show = file.facility, file.choice.shows
    listed = f.sources if show("incidents") else held(f.sources)
    if not listed:
        return f"<p>{t('no_sources')}</p>"
    gone = len(listed) - len(held(listed))
    note = f"<p>{t('missing', n=counted(gone, 'source'))}</p>" if gone else ""
    return sources_table(listed, show("serials")) + note


def _visits(file: File) -> str:
    those, show = file.visits, file.choice.shows
    if not those:
        return f"<p>{t('no_visits')}</p>"
    asked = {v["id"]: [a for a in file.actions if a["inspection_id"] == v["id"]] for v in those}
    return table([
        (tr("insp_date"), 13, True, [v["date"] for v in those]),
        (tr("insp_inspector"), 19, show("people"), [typed(v["inspector"]) for v in those]),
        (tr("insp_security"), 15, show("security"),
         [escape(enum(v["security_found"])) if v["security_found"] else "" for v in those]),
        (tr("insp_findings"), 33, show("notes"), [typed(v["findings"]) for v in those]),
        (tr("insp_actions"), 20, True, [escape(actions_dialogs.summary(asked[v["id"]])) for v in those]),
    ])


def action_status(a: Row, people: bool) -> str:
    out = [f"<b>{escape(status_text(a['status']))}</b>"]
    late = days_late(a)
    if late:
        out.append(f"<span style='color:{paper.MARK}'>{escape(t('days', n=counted(late, 'day')))}</span>")
    when = a["verified_date"] if a["status"] == "verified" else a["done_date"] if a["status"] == "done" else ""
    if when:
        out.append(t("since", d=when))
    if people and a["status"] == "verified" and a["verified_by"]:
        out.append(escape(t("by", who=isolated(a["verified_by"]))))
    return "<br>".join(out)


def _actions(file: File) -> str:
    """What still has to be done comes first, the earliest date on top."""
    order = {"open": 0, "in_progress": 0, "done": 1, "verified": 2}
    those = sorted(file.actions, key=lambda a: (order[a["status"]], a["due"] or "9999", a["id"]))
    show = file.choice.shows
    if not those:
        return f"<p>{t('no_actions')}</p>"
    notes = show("notes") and any(a["note"].strip() for a in those)
    word = actions_dialogs.t
    pending = sum(a["status"] in PENDING_ACTION for a in those)
    line = f"<p>{escape(actions_dialogs.summary(those))}</p>" if pending else ""
    return line + table([
        (word("a_desc"), 34, True, [typed(a["description"]) for a in those]),
        (word("a_resp"), 20, show("people"), [typed(a["responsible"]) for a in those]),
        (t("c_visit"), 12, True, [a["inspection_date"] for a in those]),
        (word("a_due"), 12, True, [a["due"] for a in those]),
        (word("a_status"), 18, True, [action_status(a, show("people")) for a in those]),
        (word("a_note"), 22, notes, [typed(a["note"]) for a in those]),
    ])


def _incident_details(x: Row, choice: Choice) -> str:
    show, out = choice.shows, []
    if show("notes"):
        out += [("circ", x["circumstances"]), ("where", x["location_note"] if show("location") else ""),
                ("to", x["reported_to"])]
    if show("people"):
        out.append(("who", x["user"]))
    lines = [escape(t(key, x=isolated(" ".join(text.split())))) for key, text in out if text.strip()]
    if x["closed"]:
        by = show("people") and x["closed_by"]
        lines.append(escape(t("closed_by", d=x["closed"][:10], who=isolated(by)) if by else t("closed", d=x["closed"][:10])))
        if show("notes") and x["outcome_note"].strip():
            lines.append(escape(t("end", x=isolated(" ".join(x["outcome_note"].split())))))
    return "<br>".join(lines)


def _incidents(file: File) -> str:
    those, word = file.incidents, incident_dialogs.t
    if not those:
        return f"<p>{t('no_incidents')}</p>"
    serials = file.choice.shows("serials")
    details = [_incident_details(x, file.choice) for x in those]
    return table([
        (word("c_ref"), 11, True, [incident_dialogs.ref(x) for x in those]),
        (word("c_kind"), 10, True, [escape(enum(x["kind"])) for x in those]),
        (t("c_source"), 17, True,
         [escape(x["nuclide"]) + (f"<br>{escape(isolated(x['serial']))}" if serials and x["serial"] else "") for x in those]),
        (word("c_discovered"), 13, True, [x["discovered"][:16].replace("T", " ") for x in those]),
        (word("c_state"), 12, True, [f"<b>{escape(word('st_' + x['state']))}</b>" for x in those]),
        (t("c_details"), 37, any(details), details),
    ])


def told(events: Sequence[Row], sources: Sequence[Source], choice: Choice) -> list[tuple[Row, str, str]]:
    """The changes recorded at a facility (the newest first) that may be told, each with what was before
    and after it.  ``sources``: those it has now."""
    show, n, out = choice.shows, choice.decimals, []
    # when incidents are not mentioned, nothing is told of a source that is gone: that it was added once
    # and is not in the list any more would give it away
    gone = {(s.label.lower(), s.nuclide) for s in sources if s.status in MISSING_STATUS}
    for e in events:
        old, new, source = e["old"], e["new"], (e["serial"].lower(), e["nuclide"])
        if not show("incidents"):
            if e["event"] == "removed" and old in MISSING_STATUS:
                gone.add(source)
            if source in gone:
                if e["event"] == "serial":
                    gone.add((old.lower(), e["nuclide"]))  # its number before
                continue
            if old in MISSING_STATUS or new in MISSING_STATUS:
                continue
        if e["event"] == "location":
            if not show("location"):
                continue
            if n is not None and e["lat"] is not None:
                new = f"{e['lat']:.{n}f}, {e['lon']:.{n}f}"
        elif e["event"] == "serial" and not show("serials"):
            old = new = ""
        elif e["event"] in ("status", "removed"):
            old, new = enum(old), enum(new)
        out.append((e, old, new))
    return out


def _history(file: File) -> str:
    those, show = told(file.events, file.facility.sources, file.choice), file.choice.shows
    if not those:
        return f"<p>{t('no_history')}</p>"
    notes = show("notes") and any(e["note"].strip() for e, _, _ in those)
    return table([
        (tr("insp_date"), 12, True, [e["ts"][:10] for e, _, _ in those]),
        (tr("hist_col_event"), 13, True, [escape(tr("ev_" + e["event"])) for e, _, _ in those]),
        (tr("s_nuclide"), 13, True, [escape(e["nuclide"]) for e, _, _ in those]),
        (_name("s_serial"), 13, show("serials"), [escape(isolated(e["serial"])) for e, _, _ in those]),
        (tr("hist_col_from"), 17, True, [escape(isolated(old)) for _, old, _ in those]),
        (tr("hist_col_to"), 17, True, [escape(isolated(new)) for _, _, new in those]),
        (t("c_user"), 11, show("people"), [escape(isolated(e["user"])) for e, _, _ in those]),
        (_name("f_notes"), 22, notes, [typed(e["note"]) for e, _, _ in those]),
    ])


def _around(file: File) -> str:
    note = t("map_note" if file.choice.decimals is None else "map_rounded")
    return (f"<p align='center'><img src='around' width='{PICTURE}'><br><span class='small'>{note}</span></p>"
            f"{surroundings(file.facility)}<p class='small'>{escape(tr('sites_osm_note'))}</p>")


def body(file: File) -> str:
    """The file as HTML; its pictures: :func:`pictures`."""
    show = file.choice.shows
    sections = [("facts", _facts, True), ("risk", _risk, show("risk")), ("sources", _sources, True),
                ("visits", _visits, True), ("actions", _actions, True), ("incidents", _incidents, show("incidents")),
                ("history", _history, True), ("around", _around, show("location"))]
    out = [masthead(file), f"<p>{t('asof', date=date.today())}</p>"]
    shown = [(key, make) for key, make, wanted in sections if wanted]
    for n, (key, make) in enumerate(shown, 1):
        out.append(f"<h2>{n}. {t(key)}</h2>{make(file)}")
    return "".join(out) + left_out(file.choice)


def pictures(file: File) -> dict[str, QImage]:
    out = {"logo": QImage(str(ASSETS / "icon.png"))}
    if not file.choice.shows("location"):
        return out
    f = file.facility
    if not file.choice.shows("risk"):
        f = replace(f, sources=[])  # the colour of the marker is the risk level
    radius = max(NEAR, 1.2 * nearest_place(f.lat, f.lon)[1])
    if file.choice.decimals is not None:
        radius = max(radius, 111_000 * 10.0 ** -file.choice.decimals)
    with theme.forced("light"):
        view = RiskMapView()
        view.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        view.resize(780, 380)
        view.legend = False
        for name in ("population", "sites", "mobile"):
            view.set_layer(name, False)
        view.set_facilities([(f, file.risk)])
        view.zoom_to(f, min(radius, 150_000))
        for b in (view.home_button, view.zoom_in_button, view.zoom_out_button):
            b.hide()  # they do nothing on paper
        out["around"] = paper.picture(view)
    return out


# ------------------------------------------------------------------ on paper and on screen
def document(file: File) -> QTextDocument:
    return paper.document(body(file), images=pictures(file))


def documents(files: Files, step: Step | None = None) -> list[QTextDocument]:
    out = []
    for i in range(len(files.items)):
        out.append(document(files.file(i)))
        if step:
            step(i + 1, len(files.items))
    return out


def save_one(path: Path, files: Files, i: int, step: Step | None = None) -> None:
    """The file of one of the facilities."""
    file = files.file(i)
    paper.write_pdf(path, document(file), file.title, marking=tr("rep_marking"), step=step)


def save_pdf(path: Path, files: Files, step: Step | None = None) -> None:
    save_one(path, files, 0, step)


def fill_preview(doc: QTextDocument, files: Files, width: int) -> None:
    """The file of the first facility on screen."""
    if not files.items:
        on_screen(doc, f"<p>{t('nothing')}</p>", {})
        return
    file, note = files.file(0), ""
    if len(files.items) > 1:
        note = f"<p><b>{t('each', n=counted(len(files.items), 'facility'))}</b></p>"
    html = body(file).replace(f"width='{PICTURE}'", f"width='{min(PICTURE, width)}'")
    on_screen(doc, note + html, pictures(file))


chosen = Files.chosen
