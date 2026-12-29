"""Inspections and corrective actions of a period: what was inspected and found, what was done about it,
what is overdue, and which facilities were not inspected."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from html import escape
from pathlib import Path
from sqlite3 import Row

from PySide6.QtGui import QImage, QTextDocument

from ..core.model import PENDING_ACTION, SECURITY_STATUS, Facility, is_ranked
from ..core.period import Period, period
from ..core.risk import LEVEL_COLORS, FacilityRisk
from . import actions_dialogs, paper
from .actions_dialogs import days_late, is_overdue
from .facility_report import table, typed
from .i18n import counted, enum, isolated, language, level, tr
from .progress import Step, part
from .report import ASSETS, _cell, _row, _side, masthead, on_screen
from .report_choice import Choice, left_out, part_text, period_text

DECIMALS = None  # no coordinates in it
PERIOD = "year"  # until another one is chosen
SAMPLE = 25  # rows of every table in the preview
TOGETHER = 200  # rows laid out at a time

_T = {
    "en": {
        "title": "Inspections and corrective actions",
        "nothing": "No facility meets the conditions.",
        "numbers": "Key numbers", "in_period": "In the period", "today": "Today, {date}", "number": "Number",
        "n_facilities": "Facilities in the report", "n_visits": "Inspections", "n_visited": "Facilities inspected",
        "n_not": "Facilities not inspected", "n_asked": "Actions required by these inspections",
        "n_done": "Actions reported done", "n_verified": "Actions verified by an inspector",
        "n_due": "Inspections due now or overdue", "n_never": "Facilities never inspected",
        "n_pending": "Actions still to be done", "n_late": "of these, overdue", "n_waiting": "Actions done, waiting to be verified",
        "security": "Security measures found by the inspections", "no_level": "Not recorded",
        "cities": "By city", "c_city": "City", "c_all": "Facilities", "c_visited": "Inspected", "c_late": "Actions overdue",
        "c_never": "Never inspected", "no_city": "City not recorded",
        "visits": "Inspections in the period", "no_visits": "No inspection is recorded in this period.",
        "finished": "Actions done or verified in the period", "no_finished": "No action was done or verified in this period.",
        "late": "Overdue actions today", "no_late": "No action is overdue.",
        "missed": "Facilities not inspected in the period", "no_missed": "Every facility was inspected in this period.",
        "c_facility": "Facility", "c_level": "Risk level", "c_last": "Last inspection", "c_next": "Next inspection",
        "c_required": "Required actions", "c_done": "Done", "c_verified": "Verified", "never": "never", "unranked": "without sources", "late_by": "{n} late",
        "gone": "Not in the report: {n} of facilities that are no longer in the register.",
        "sample": "The preview shows the first {n} of {m}. The PDF holds all of them.",
    },
    "ar": {
        "title": "التفتيش والإجراءات التصحيحية",
        "nothing": "لا توجد منشأة تحقق الشروط.",
        "numbers": "الأرقام الرئيسية", "in_period": "في الفترة", "today": "اليوم، {date}", "number": "العدد",
        "n_facilities": "المنشآت في التقرير", "n_visits": "عمليات التفتيش", "n_visited": "منشآت فُتّشت",
        "n_not": "منشآت لم تُفتَّش", "n_asked": "إجراءات طُلبت في هذه العمليات",
        "n_done": "إجراءات أُبلغ عن إنجازها", "n_verified": "إجراءات تحقّق منها المفتش",
        "n_due": "تفتيش مستحق الآن أو متأخر", "n_never": "منشآت لم تُفتَّش أبداً",
        "n_pending": "إجراءات لم تُنجز بعد", "n_late": "المتأخر منها", "n_waiting": "إجراءات أُنجزت وتنتظر التحقق",
        "security": "إجراءات الأمن كما وُجدت في التفتيش", "no_level": "غير مسجّل",
        "cities": "حسب المدينة", "c_city": "المدينة", "c_all": "المنشآت", "c_visited": "فُتّشت", "c_late": "إجراءات متأخرة",
        "c_never": "لم تُفتَّش أبداً", "no_city": "المدينة غير مسجلة",
        "visits": "عمليات التفتيش في الفترة", "no_visits": "لا يوجد تفتيش مسجّل في هذه الفترة.",
        "finished": "إجراءات أُنجزت أو تحقّق منها المفتش في الفترة", "no_finished": "لم يُنجز إجراء ولم يُتحقَّق منه في هذه الفترة.",
        "late": "الإجراءات المتأخرة اليوم", "no_late": "لا يوجد إجراء متأخر.",
        "missed": "منشآت لم تُفتَّش في الفترة", "no_missed": "فُتّشت كل المنشآت في هذه الفترة.",
        "c_facility": "المنشأة", "c_level": "مستوى الخطر", "c_last": "آخر تفتيش", "c_next": "التفتيش القادم",
        "c_required": "الإجراءات المطلوبة", "c_done": "أُنجز في", "c_verified": "تحقّق منه المفتش", "never": "أبداً", "unranked": "بلا مصادر", "late_by": "متأخر {n}",
        "gone": "لا يشمل التقرير {n} لمنشآت لم تعد في السجل.",
        "sample": "تعرض المعاينة أول {n} من {m}. أما ملف PDF ففيه الكل.",
    },
}


def t(key: str, **kw) -> str:
    text = _T.get(language(), _T["en"])[key]
    return text.format(**kw) if kw else text


def boxes(full: bool) -> tuple[str, ...]:
    """What this report may leave out; it holds no serial numbers, no coordinates and no incidents."""
    return ("risk", "security", "people", "notes")


@dataclass
class Inspections:
    """What the report is made from, as it was when it was asked for."""

    items: list[tuple[Facility, FacilityRisk]]
    choice: Choice
    period: Period
    visits: list[Row]  # of the period, the oldest first
    actions: list[Row]  # of these facilities, whenever they were required
    last: dict[int, str] = field(default_factory=dict)  # the last inspection of every facility
    due: dict[int, date] = field(default_factory=dict)  # the next one in the plan
    gone: int = 0  # inspections of the period at facilities that were deleted
    head: str = ""  # who prints it, when and from which database
    names: dict[int, str] = field(default_factory=dict)  # of the facilities chosen by name
    today: date = field(default_factory=date.today)

    @classmethod
    def chosen(cls, window, choice: Choice) -> Inspections:
        from .plan_dialog import current_plan

        today = date.today()
        when = choice.period or period(PERIOD, today)
        items = choice.selection.of(window.items)
        known, ids = {f.id for f, _ in window.items}, {f.id for f, _ in items}
        everything = [v for v in window.db.inspections() if v["date"] <= today.isoformat()]  # the newest first
        last: dict[int, str] = {}
        for v in everything:
            last.setdefault(v["facility_id"], v["date"])
        made = [v for v in reversed(everything) if when.holds(v["date"])]
        gone = 0 if choice.selection.used else sum(v["facility_id"] not in known for v in made)
        return cls(items, choice, when, [v for v in made if v["facility_id"] in ids],
                   [a for a in window.db.actions() if a["facility_id"] in ids], last,
                   {p.facility_id: p.due for p in current_plan(window, today)}, gone,
                   paper.head(window, person=choice.shows("people")),
                   {f.id: f.name for f, _ in items if f.id in choice.selection.facilities}, today)

    @property
    def name(self) -> str:
        return t("title")

    title = name

    @property
    def about(self) -> str:
        return f"{period_text(self.period)} · {part_text(self.choice.selection, self.names)}"

    # what the sections list
    @property
    def finished(self) -> list[Row]:
        """The date of the later step decides the order."""
        holds = self.period.holds
        those = [a for a in self.actions if holds(a["done_date"]) or holds(a["verified_date"])]
        return sorted(those, key=lambda a: (a["verified_date"] or a["done_date"], a["id"]))

    @property
    def overdue(self) -> list[Row]:
        return sorted((a for a in self.actions if is_overdue(a, self.today)), key=lambda a: (a["due"], a["id"]))

    @property
    def missed(self) -> list[tuple[Facility, FacilityRisk]]:
        """Those never inspected, then the longest ago: an order that does not tell the risk."""
        seen = {v["facility_id"] for v in self.visits}
        return sorted((i for i in self.items if i[0].id not in seen),
                      key=lambda i: (self.last.get(i[0].id, ""), i[0].city, i[0].name))


# ------------------------------------------------------------------ section 1
def _numbers(rep: Inspections) -> str:
    asked = {v["id"] for v in rep.visits}
    seen = {v["facility_id"] for v in rep.visits}
    holds, acts = rep.period.holds, rep.actions
    past = [
        ("n_facilities", len(rep.items)), ("n_visits", len(rep.visits)), ("n_visited", len(seen)),
        ("n_not", len(rep.items) - len(seen)), ("n_asked", sum(a["inspection_id"] in asked for a in acts)),
        ("n_done", sum(holds(a["done_date"]) for a in acts)), ("n_verified", sum(holds(a["verified_date"]) for a in acts)),
    ]
    now = [
        ("n_due", sum(rep.due.get(f.id, date.max) <= rep.today for f, _ in rep.items)),
        ("n_never", sum(f.id not in rep.last for f, _ in rep.items)),
        ("n_pending", sum(a["status"] in PENDING_ACTION for a in acts)), ("n_late", len(rep.overdue)),
        ("n_waiting", sum(a["status"] == "done" for a in acts)),
    ]
    empty = _cell("") * 2
    rows = []
    for i in range(max(len(past), len(now))):
        rows.append(_row(*(_cell(t(those[i][0]), _side()) + _cell(f"<b>{those[i][1]:,}</b>") if i < len(those) else empty
                           for those in (past, now))))
    number = t("number")
    return paper.grid([t("in_period"), number, t("today", date=rep.today), number], rows, widths=(38, 12, 38, 12))


def _security(rep: Inspections) -> str:
    """How many inspections found which level."""
    found = [v["security_found"] for v in rep.visits]
    counts = [(enum(k), found.count(k)) for k in SECURITY_STATUS] + [(t("no_level"), found.count(""))]
    return paper.GRID + _row(*(_cell(f"{escape(name)}<br><b>{n:,}</b>") for name, n in counts if n)) + "</table>"


def _cities(rep: Inspections) -> str:
    seen, late = {v["facility_id"] for v in rep.visits}, [a["facility_id"] for a in rep.overdue]
    cities: dict[str, list[int]] = {}
    for f, _ in rep.items:
        cities.setdefault(f.city, []).append(f.id)
    rows = []
    for name, ids in sorted(cities.items(), key=lambda c: (not c[0], c[0])):
        numbers = (len(ids), sum(i in seen for i in ids), sum(i not in rep.last for i in ids), sum(late.count(i) for i in ids))
        rows.append(_row(_cell(escape(isolated(name) or t("no_city")), _side()), *(_cell(n or "—") for n in numbers)))
    headings = [t(k) for k in ("c_city", "c_all", "c_visited", "c_never", "c_late")]
    return paper.grid(headings, rows, widths=(32, 17, 17, 17, 17))


def front(rep: Inspections) -> str:
    out = [masthead(rep)]
    if not rep.items:
        return f"{out[0]}<p>{t('nothing')}</p>"
    out.append(f"<h2>1. {t('numbers')}</h2>{_numbers(rep)}")
    if rep.gone:
        out.append(f"<p class='small'>{t('gone', n=counted(rep.gone, 'inspection'))}</p>")
    if rep.visits and rep.choice.shows("security"):
        out.append(f"<h4>{t('security')}</h4>{_security(rep)}")
    return "".join(out) + f"<h4>{t('cities')}</h4>{_cities(rep)}"


# ------------------------------------------------------------------ the lists
def _places(rep: Inspections) -> dict[int, str]:
    """The cell that names a facility and its city."""
    return {f.id: f"<b>{escape(isolated(f.name))}</b>" + (f"<br>{escape(isolated(f.city))}" if f.city else "")
            for f, _ in rep.items}


def _visits(rep: Inspections, those: Sequence[Row]) -> str:
    show, places = rep.choice.shows, _places(rep)
    asked: dict[int, list[Row]] = {}
    for a in rep.actions:
        asked.setdefault(a["inspection_id"], []).append(a)
    return table([
        (tr("insp_date"), 11, True, [v["date"] for v in those]),
        (t("c_facility"), 28, True, [places[v["facility_id"]] for v in those]),
        (tr("insp_inspector"), 14, show("people"), [typed(v["inspector"]) for v in those]),
        (tr("insp_security"), 12, show("security"), [escape(enum(v["security_found"])) for v in those]),
        (tr("insp_findings"), 25, show("notes"), [typed(v["findings"]) for v in those]),
        (t("c_required"), 16, True, [escape(actions_dialogs.summary(asked.get(v["id"], []), rep.today)) for v in those]),
    ])


def _finished(rep: Inspections, those: Sequence[Row]) -> str:
    show, places, word = rep.choice.shows, _places(rep), actions_dialogs.t

    def verified(a: Row) -> str:
        by = a["verified_by"] if show("people") else ""
        return a["verified_date"] + (f"<br>{escape(isolated(by))}" if by else "")

    return table([
        (t("c_facility"), 26, True, [places[a["facility_id"]] for a in those]),
        (word("a_desc"), 28, True, [typed(a["description"]) for a in those]),
        (word("a_resp"), 14, show("people"), [typed(a["responsible"]) for a in those]),
        (word("a_due"), 11, True, [a["due"] for a in those]),
        (t("c_done"), 11, True, [a["done_date"] for a in those]),
        (t("c_verified"), 13, True, [verified(a) if a["verified_date"] else "" for a in those]),
        (word("a_note"), 20, show("notes") and any(a["note"].strip() for a in rep.finished), [typed(a["note"]) for a in those]),
    ])


def _late(rep: Inspections, those: Sequence[Row]) -> str:
    show, places, word = rep.choice.shows, _places(rep), actions_dialogs.t
    return table([
        (t("c_facility"), 26, True, [places[a["facility_id"]] for a in those]),
        (word("a_desc"), 28, True, [typed(a["description"]) for a in those]),
        (word("a_resp"), 14, show("people"), [typed(a["responsible"]) for a in those]),
        (word("t_insp"), 11, True, [a["inspection_date"] for a in those]),
        (word("a_due"), 11, True, [a["due"] for a in those]),
        (word("t_late"), 9, True, [f"<b>{days_late(a, rep.today):,}</b>" for a in those]),
        (word("a_note"), 20, show("notes") and any(a["note"].strip() for a in rep.overdue), [typed(a["note"]) for a in those]),
    ])


def _missed(rep: Inspections, those: Sequence[tuple[Facility, FacilityRisk]]) -> str:
    show, places = rep.choice.shows, _places(rep)

    def risk(f: Facility, r: FacilityRisk) -> str:
        if not is_ranked(f):
            return t("unranked")
        return (f"<span style='background:{LEVEL_COLORS[r.level]};color:#111111'>&nbsp;{escape(level(r.level))}"
                "&nbsp;</span>")

    def due(f: Facility) -> str:
        day = rep.due.get(f.id)
        if day is None:
            return ""
        late = (rep.today - day).days
        return f"{day}<br>{t('late_by', n=counted(late, 'day'))}" if late > 0 else str(day)

    return table([
        (t("c_facility"), 40, True, [places[f.id] for f, _ in those]),
        (tr("f_type").rstrip(":"), 15, True, [escape(enum(f.type)) for f, _ in those]),
        (t("c_level"), 14, show("risk"), [risk(f, r) for f, r in those]),
        (t("c_last"), 14, True, [rep.last.get(f.id) or t("never") for f, _ in those]),
        # the time between the two follows from the risk and the security measures
        (t("c_next"), 17, show("risk") and show("security"), [due(f) for f, _ in those]),
    ])


Section = tuple[str, Callable[[Inspections, Sequence], str], Sequence]


def _sections(rep: Inspections) -> list[Section]:
    return [("visits", _visits, rep.visits), ("finished", _finished, rep.finished), ("late", _late, rep.overdue),
            ("missed", _missed, rep.missed)] if rep.items else []


def _title(number: int, key: str, rows: Sequence) -> str:
    title = f"<h2>{number}. {t(key)}{f' ({len(rows):,})' if rows else ''}</h2>"
    return title if rows else f"{title}<p>{t(f'no_{key}')}</p>"


def parts(rep: Inspections, step: Step | None = None) -> list[str]:
    """The report in pieces of HTML, one after the other."""
    out = [front(rep)]
    sections = _sections(rep)
    for number, (key, make, rows) in enumerate(sections, 2):
        out.append(_title(number, key, rows) + (make(rep, rows[:TOGETHER]) if rows else ""))
        out += [make(rep, rows[i : i + TOGETHER]) for i in range(TOGETHER, len(rows), TOGETHER)]
        if step:
            step(number - 1, len(sections))
    out[-1] += left_out(rep.choice)
    return out


# ------------------------------------------------------------------ on paper and on screen
def _logo() -> dict[str, QImage]:
    return {"logo": QImage(str(ASSETS / "icon.png"))}


def documents(rep: Inspections, step: Step | None = None) -> list[QTextDocument]:
    return [paper.document(html, images=_logo() if i == 0 else None) for i, html in enumerate(parts(rep, step))]


def save_pdf(path: Path, rep: Inspections, step: Step | None = None) -> None:
    docs = documents(rep, part(step, 0, 0.3))
    paper.write_pdf(path, docs, rep.title, marking=tr("rep_marking"), step=part(step, 0.3, 1))


def fill_preview(doc: QTextDocument, rep: Inspections, width: int) -> None:
    """The figures and the first rows of every list on screen."""
    html = front(rep)
    for number, (key, make, rows) in enumerate(_sections(rep), 2):
        html += _title(number, key, rows)
        if len(rows) > SAMPLE:
            html += f"<p>{t('sample', n=SAMPLE, m=f'{len(rows):,}')}</p>"
        if rows:
            html += make(rep, rows[:SAMPLE])
    on_screen(doc, html + left_out(rep.choice), _logo())


chosen = Inspections.chosen
