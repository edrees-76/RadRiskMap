"""What changed in a period: facilities, sources, inspections and incidents, beside another period.

What happened is counted from the records.  How the register was at the end of a period is known only
from the figures kept every month (:mod:`radriskmap.core.months`) or, for the whole country, from a saved
quarterly review; without them the report says that it is not known."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from html import escape
from pathlib import Path
from sqlite3 import Row

from PySide6.QtGui import QImage, QTextDocument

from ..core.model import SECURITY_STATUS, Facility
from ..core.months import MonthFigure, month_figures
from ..core.period import Period, compared, period
from ..core.risk import LEVELS, FacilityRisk
from ..core.selection import Selection
from . import incident_dialogs, paper
from .facility_report import table, told
from .i18n import counted, enum, isolated, language, level, tr
from .inspections_report import level_mark
from .progress import Step, part
from .report import ASSETS, _cell, _row, _side, masthead, on_screen
from .report_choice import Choice, left_out, part_text, period_text

DECIMALS = None  # no coordinates in it
PERIOD = "quarter"  # until another one is chosen
COMPARES = True  # with a second period
SAMPLE = 25  # rows of every table in the preview
TOGETHER = 200  # rows laid out at a time
NEAR_REVIEW = 45  # days between the end of a period and the review that tells its figures
AS_THEN = {"cities", "types"}  # conditions that the monthly figures can answer for that time
GROUP = "#e9eef3"

_T = {
    "en": {
        "title": "Period report", "nothing": "No facility meets the conditions.",
        "against": "Compared with: {a} to {b}",
        "numbers": "Key numbers", "item": "Item", "this": "This period", "other": "Compared period", "change": "Change",
        "unknown": "unknown", "at_end": "At the end of the period", "during": "During the period",
        "month": "month {m}", "review": "quarterly review, {d}",
        "facilities": "Facilities", "sources": "Sources held", "unranked": "Facilities without sources",
        "fac_created": "Facilities added", "fac_deleted": "Facilities deleted", "fac_updated": "Changes to facility records",
        "added": "Sources added", "removed": "Sources removed", "moved": "Sources moved to another facility",
        "status": "Changes of source status", "edited": "Corrections of source data",
        "visits": "Inspections", "visited": "Facilities inspected", "found": "Security found: {x}",
        "asked": "Corrective actions required", "done": "Actions reported done", "verified": "Actions verified by an inspector",
        "opened": "Lost or stolen sources", "closed": "Incidents closed",
        "lengths": "The two periods are not equally long: {a} and {b}.",
        "why_unknown": "“Unknown”: the figures of every month are kept since the version of the program that has this "
                       "report, and only for months in which the program was opened.",
        "log_from": "Changes to facilities and sources are recorded since {d}. What was before is not in the numbers.",
        "weights": "The risk weights were changed between the two dates, so a level may differ although the facility "
                   "did not change.",
        "today_part": "The comparison follows the facilities that meet the conditions today.",
        "undecided": "Not counted: {n} at deleted facilities, because it is not known whether they were in this part of "
                     "the register.",
        "imported_part": "{n} came from an import; how many of them are in this part of the register is not recorded.",
        "deleted_too": "The numbers include {n} at facilities that were deleted later.",
        "s_facilities": "Facilities", "h_created": "Added", "h_deleted": "Deleted", "h_levels": "Changed risk level",
        "imported": "Added by an import: {n}.",
        "no_created": "No facility was added.", "no_deleted": "No facility was deleted.",
        "no_levels": "No facility changed its risk level.",
        "levels_unknown": "Unknown: there are no figures for the beginning or the end of the period.",
        "s_sources": "Sources", "no_sources": "No change to a source is recorded in this period.",
        "s_cities": "Inspections and corrective actions by city", "no_cities": "None in either period.",
        "more": "The details are in the report “Inspections and actions”.",
        "s_incidents": "Incidents", "no_incidents": "No incident was opened or closed in this period.",
        "c_facility": "Facility", "c_type": "Type", "c_date": "Date", "c_level": "Risk level", "c_before": "At the beginning",
        "c_after": "At the end", "c_sources": "Sources", "c_change": "Change", "c_number": "Number", "c_which": "Which",
        "c_city": "City", "c_visits": "Inspections", "c_visits2": "Compared period", "c_done": "Actions done",
        "c_done2": "Compared period", "c_source": "Source", "c_details": "Details", "c_today": "State today",
        "k_added": "added", "k_removed": "removed", "k_from": "moved here from {x}", "k_to": "moved to {x}",
        "k_status": "status: from “{a}” to “{b}”", "k_activity": "activity corrected", "k_serial": "serial number corrected",
        "from_to": "from {a} to {b}", "no_level": "without sources", "no_city": "City not recorded",
        "opened_on": "Discovered {d}", "closed_on": "Closed {d}",
        "sample": "The preview shows the first {n} of {m}. The PDF holds all of them.",
    },
    "ar": {
        "title": "تقرير الفترة", "nothing": "لا توجد منشأة تحقق الشروط.",
        "against": "بالمقارنة مع: من {a} إلى {b}",
        "numbers": "الأرقام الرئيسية", "item": "البند", "this": "هذه الفترة", "other": "فترة المقارنة", "change": "الفرق",
        "unknown": "غير معروف", "at_end": "الوضع في نهاية الفترة", "during": "ما حدث خلال الفترة",
        "month": "شهر {m}", "review": "المراجعة الربعية، {d}",
        "facilities": "المنشآت", "sources": "المصادر الموجودة", "unranked": "منشآت بلا مصادر",
        "fac_created": "منشآت أُضيفت", "fac_deleted": "منشآت حُذفت", "fac_updated": "تعديلات على بيانات المنشآت",
        "added": "مصادر أُضيفت", "removed": "مصادر أُزيلت", "moved": "مصادر نُقلت إلى منشأة أخرى",
        "status": "تغييرات في حالة المصادر", "edited": "تصحيحات في بيانات المصادر",
        "visits": "عمليات التفتيش", "visited": "منشآت فُتّشت", "found": "مستوى الأمن الموجود: {x}",
        "asked": "إجراءات تصحيحية طُلبت", "done": "إجراءات أُبلغ عن إنجازها", "verified": "إجراءات تحقّق منها المفتش",
        "opened": "مصادر فُقدت أو سُرقت", "closed": "حوادث أُغلقت",
        "lengths": "الفترتان ليستا بالطول نفسه: {a} و{b}.",
        "why_unknown": "«غير معروف»: يحفظ البرنامج أرقام كل شهر بدءاً من الإصدار الذي فيه هذا التقرير، وللأشهر التي فُتح "
                       "فيها البرنامج فقط.",
        "log_from": "التغييرات على المنشآت والمصادر مسجّلة منذ {d}. وما كان قبل ذلك لا يدخل في الأرقام.",
        "weights": "تغيّرت أوزان الخطر بين التاريخين، فقد يختلف المستوى مع أن المنشأة لم تتغير.",
        "today_part": "تتابع المقارنة المنشآت التي تحقق الشروط اليوم.",
        "undecided": "لم يُحسب {n} في منشآت محذوفة، لأنه لا يُعرف هل كانت في هذا الجزء من السجل.",
        "imported_part": "أضاف الاستيراد {n}، ولم يُسجَّل كم منها في هذا الجزء من السجل.",
        "deleted_too": "تشمل الأرقام {n} في منشآت حُذفت بعد ذلك.",
        "s_facilities": "المنشآت", "h_created": "أُضيفت", "h_deleted": "حُذفت", "h_levels": "تغيّر مستوى خطرها",
        "imported": "أُضيفت بالاستيراد: {n}.",
        "no_created": "لم تُضف منشأة.", "no_deleted": "لم تُحذف منشأة.",
        "no_levels": "لم يتغير مستوى خطر أي منشأة.",
        "levels_unknown": "غير معروف: لا توجد أرقام محفوظة لبداية الفترة أو نهايتها.",
        "s_sources": "المصادر", "no_sources": "لا يوجد تغيير مسجّل على المصادر في هذه الفترة.",
        "s_cities": "التفتيش والإجراءات التصحيحية حسب المدينة", "no_cities": "لا يوجد شيء في الفترتين.",
        "more": "التفاصيل في تقرير «التفتيش والإجراءات».",
        "s_incidents": "الحوادث", "no_incidents": "لم تُفتح حادثة ولم تُغلق في هذه الفترة.",
        "c_facility": "المنشأة", "c_type": "النوع", "c_date": "التاريخ", "c_level": "مستوى الخطر", "c_before": "في البداية",
        "c_after": "في النهاية", "c_sources": "المصادر", "c_change": "التغيير", "c_number": "العدد", "c_which": "أيها",
        "c_city": "المدينة", "c_visits": "عمليات التفتيش", "c_visits2": "فترة المقارنة", "c_done": "إجراءات أُنجزت",
        "c_done2": "فترة المقارنة", "c_source": "المصدر", "c_details": "التفاصيل", "c_today": "الحالة اليوم",
        "k_added": "أُضيف", "k_removed": "أُزيل", "k_from": "نُقل إليها من {x}", "k_to": "نُقل إلى {x}",
        "k_status": "الحالة: من «{a}» إلى «{b}»", "k_activity": "صُحّح النشاط", "k_serial": "صُحّح الرقم التسلسلي",
        "from_to": "من {a} إلى {b}", "no_level": "بلا مصادر", "no_city": "المدينة غير مسجلة",
        "opened_on": "اكتُشفت في {d}", "closed_on": "أُغلقت في {d}",
        "sample": "تعرض المعاينة أول {n} من {m}. أما ملف PDF ففيه الكل.",
    },
}


def t(key: str, **kw) -> str:
    text = _T.get(language(), _T["en"])[key]
    return text.format(**kw) if kw else text


def boxes(full: bool) -> tuple[str, ...]:
    """What this report may leave out; it names no persons and no places."""
    return ("serials", "risk", "security", "notes", "incidents")


# ------------------------------------------------------------------ how the register was
@dataclass
class Standing:
    """The register at the end of a day, as far as it is known."""

    source: tuple[str, str]  # today / month / review, and which one
    numbers: dict[str, int]  # facilities, sources, unranked and every risk level
    figures: dict[int, MonthFigure] = field(default_factory=dict)  # empty from a review
    weights: str = ""

    @property
    def label(self) -> str:
        kind, which = self.source
        return which if kind == "today" else t("month", m=f"\u2066{which}\u2069") if kind == "month" else t("review", d=which)


def _count(figures: Sequence[MonthFigure]) -> dict[str, int]:
    levels = Counter(m.level for m in figures)
    return {"facilities": len(figures), "sources": sum(m.sources for m in figures), "unranked": levels[""],
            **{lv: levels[lv] for lv in LEVELS}}


def standing(window, day: date, selection: Selection, ids: set[int], today: date) -> Standing | None:
    """The part of the register at the end of ``day``; None when nothing tells it.  ``ids``: the
    facilities that meet the conditions today."""
    db = window.db

    def of(source: tuple[str, str], figures: list[MonthFigure], weights: str) -> Standing:
        if set(selection.used) <= AS_THEN:  # a facility deleted since is still counted
            figures = [m for m in figures if (not selection.cities or m.city in selection.cities)
                       and (not selection.types or m.type in selection.types)]
        else:
            figures = [m for m in figures if m.facility_id in ids]
        return Standing(source, _count(figures), {m.facility_id: m for m in figures}, weights)

    if day >= today:
        return of(("today", today.isoformat()), month_figures(window.items), json.dumps(asdict(window.cfg), sort_keys=True))
    month = f"{day:%Y-%m}"
    kept = db.month_kept(month)
    if kept and kept["taken"] > day.isoformat():  # taken later in that month: the ones before it
        month = f"{day.replace(day=1) - timedelta(days=1):%Y-%m}"
        kept = db.month_kept(month)
    if kept:
        return of(("month", month), db.month_figures(month) or [], kept["weights"])
    if selection.used:
        return None
    best: tuple[int, Standing] | None = None
    for r in db.reviews():
        try:
            saved = json.loads(r["snapshot"])
            computed, now = date.fromisoformat(saved["computed"]), saved["now"]
            numbers = {**{k: int(now[k]) for k in ("facilities", "sources", "unranked")},
                       **{lv: int(now["levels"][lv]) for lv in LEVELS}}
        except (KeyError, TypeError, ValueError):
            continue  # a review of an older version without these figures
        away = abs((computed - day).days)
        if away <= NEAR_REVIEW and (best is None or away < best[0]):
            best = away, Standing(("review", computed.isoformat()), numbers)
    return best[1] if best else None


# ------------------------------------------------------------------ what happened
@dataclass
class Change:
    """One recorded change of a source."""

    day: str
    facility_id: int | None
    facility: str
    kind: str  # added / removed / from / to / status / activity / serial
    nuclide: str
    serial: str
    old: str
    new: str


@dataclass
class Changes:
    """What the report is made from, as it was when it was asked for."""

    items: list[tuple[Facility, FacilityRisk]]
    choice: Choice
    period: Period
    against: Period
    now: Standing | None  # at the end of the period
    then: Standing | None  # at the end of the other one
    before: Standing | None  # at the beginning of the period
    log: list[Row]  # facilities added, changed and deleted, in both periods
    changes: list[Change]  # of the sources, in both periods, the oldest first
    visits: list[Row]
    actions: list[Row]
    incidents: list[Row]
    since: str = ""  # the first day with a record
    lost: dict[int, MonthFigure] = field(default_factory=dict)  # deleted facilities as they were last
    undecided: int = 0  # records at deleted facilities that may have been in the part
    head: str = ""
    names: dict[int, str] = field(default_factory=dict)  # of the facilities chosen by name
    today: date = field(default_factory=date.today)

    @classmethod
    def chosen(cls, window, choice: Choice) -> Changes:
        today, db = date.today(), window.db
        when = choice.period or period(PERIOD, today)
        against = choice.compare or compared("previous", when)
        selection = choice.selection
        items = selection.of(window.items)
        ids, known = {f.id for f, _ in items}, {f.id: f for f, _ in window.items}
        lost = {k: v for k, v in db.last_month_figures().items() if k not in known}
        undecided = set()

        def mine(facility_id: int | None, record: object) -> bool:
            """Whether a record belongs to the part of the register."""
            if not selection.used or facility_id in ids:
                return True
            if facility_id in known or not set(selection.used) <= AS_THEN:
                return False
            m = lost.get(facility_id) if facility_id is not None else None
            if m is None:
                undecided.add(record)
                return False
            return (not selection.cities or m.city in selection.cities) and (
                not selection.types or m.type in selection.types)

        def inside(*days: str) -> bool:
            return any(when.holds(d) or against.holds(d) for d in days)

        log = [r for r in db.register_log() if inside(r["ts"])
               and (r["action"] not in _OF_ONE or mine(_number(r["target"]), ("log", r["id"])))]
        visits = [v for v in db.inspections() if inside(v["date"]) and mine(v["facility_id"], ("visit", v["id"]))]
        actions = [a for a in db.actions() if inside(a["inspection_date"], a["done_date"], a["verified_date"])
                   and mine(a["facility_id"], ("action", a["id"]))]
        incidents = [x for x in db.incidents() if inside(x["discovered"], x["closed"])
                     and choice.shows("incidents") and mine(x["facility_id"], ("incident", x["id"]))]
        changes = _source_changes(db.source_events(), known, choice, mine, inside)
        return cls(items, choice, when, against, standing(window, when.end, selection, ids, today),
                   standing(window, against.end, selection, ids, today),
                   standing(window, when.start - timedelta(days=1), selection, ids, today), log, changes, visits, actions,
                   incidents, db.first_entry()[:10], lost, len(undecided), paper.head(window),
                   {f.id: f.name for f, _ in items if f.id in selection.facilities}, today)

    @property
    def name(self) -> str:
        return t("title")

    title = name

    @property
    def about(self) -> str:
        other = t("against", a=self.against.start, b=self.against.end)
        return f"{period_text(self.period)} · {other} · {part_text(self.choice.selection, self.names)}"

    @property
    def empty(self) -> bool:
        """No facility meets the conditions now, and none did in the two periods."""
        return not (self.items or self.log or self.visits or self.changes or self.undecided)

    def known(self, p: Period) -> bool:
        """Whether changes of the register were recorded in that period."""
        return bool(self.since) and p.end.isoformat() >= self.since

    def listed(self, action: str) -> list[Row]:
        return [r for r in self.log if r["action"] == action and self.period.holds(r["ts"])]


_OF_ONE = ("facility_create", "facility_update", "facility_delete")  # the others are imports


def _number(target: str) -> int | None:
    """The facility of an entry: "12: Name"."""
    head = target.partition(":")[0]
    return int(head) if head.isdigit() else None


def _imported(rows: Sequence[Row], p: Period) -> int:
    return sum(int(r["target"]) for r in rows if r["action"] not in _OF_ONE and r["target"].isdigit() and p.holds(r["ts"]))


def _source_changes(events: Sequence[Row], known: dict[int, Facility], choice: Choice, mine: Callable, inside: Callable,
                    ) -> list[Change]:
    """The changes that may be told; a source that went from one facility to another is one change."""
    of_facility: dict[int | None, list[Row]] = {}
    for e in events:  # the newest first
        of_facility.setdefault(e["facility_id"], []).append(e)
    shown = []
    for fid, those in of_facility.items():
        f = known.get(fid) if fid is not None else None
        shown += told(those, f.sources if f else [], choice)
    shown.sort(key=lambda x: x[0]["id"])
    left: dict[tuple[str, str, str], Row] = {}  # where a source was removed last
    moved: dict[int, Row] = {}  # the removal that belongs to an arrival
    for e, _, _ in shown:
        if e["event"] == "removed":
            left[e["serial"].lower(), e["nuclide"], e["facility"]] = e
        elif e["event"] == "moved":
            gone = left.pop((e["serial"].lower(), e["nuclide"], e["old"]), None)
            if gone is not None:
                moved[e["id"]] = gone
    pairs = {gone["id"] for gone in moved.values()}
    out = []
    for e, old, new in shown:
        kind, fid, name = e["event"], e["facility_id"], e["facility"]
        if not inside(e["ts"]) or kind == "location" or e["id"] in pairs:
            continue
        if kind == "serial" and not choice.shows("serials"):
            continue
        here = mine(fid, ("event", e["id"]))
        if kind == "moved":
            kind, gone = "from", moved.get(e["id"])
            if not here and gone is not None and mine(gone["facility_id"], ("event", gone["id"])):
                here, kind, fid, name, old = True, "to", gone["facility_id"], gone["facility"], e["facility"]
        if here:
            out.append(Change(e["ts"][:10], fid, name, kind, e["nuclide"], e["serial"], old, new))
    return out


# ------------------------------------------------------------------ section 1
def _difference(a: int | None, b: int | None) -> str:
    if a is None or b is None:
        return "—"
    return f"\u2066{a - b:+,}\u2069".replace("-", "−") if a != b else "0"


def _numbers(rep: Changes) -> str:
    show = rep.choice.shows

    def line(name: str, a: int | None, b: int | None) -> str:
        cells = (t("unknown") if x is None else f"<b>{x:,}</b>" for x in (a, b))
        return _row(_cell(escape(name), _side()), *map(_cell, cells), _cell(_difference(a, b)))

    def group(name: str, a: str, b: str) -> str:
        return _row(_cell(f"<b>{t(name)}</b>", _side(), GROUP), *(_cell(x, bg=GROUP) for x in (a, b, "")))

    def both(name: str, count: Callable[[Period], int | None]) -> str:
        return line(name, count(rep.period), count(rep.against))

    state = ["facilities", "sources", "unranked", *(reversed(LEVELS) if show("risk") else ())]
    rows = [group("at_end", *(escape(s.label) if s else t("unknown") for s in (rep.now, rep.then)))]
    for key in state:
        name = t(key) if key not in LEVELS else f"{t('c_level')}: {level(key)}"
        rows.append(line(name, *(s.numbers[key] if s else None for s in (rep.now, rep.then))))
    rows.append(group("during", *(f"{p.start}<br>{p.end}" for p in (rep.period, rep.against))))

    def logged(action: str) -> Callable[[Period], int | None]:
        def count(p: Period) -> int | None:
            new = _imported(rep.log, p) if action == "facility_create" else 0
            if not rep.known(p) or (new and rep.choice.selection.used):
                return None
            return new + sum(r["action"] == action and p.holds(r["ts"]) for r in rep.log)
        return count

    def changed(*kinds: str) -> Callable[[Period], int | None]:
        return lambda p: sum(c.kind in kinds and p.holds(c.day) for c in rep.changes) if rep.known(p) else None

    rows += [both(t(f"fac_{a}d"), logged(f"facility_{a}")) for a in ("create", "delete", "update")]
    rows += [both(t(k), changed(*kinds)) for k, kinds in (
        ("added", ("added",)), ("removed", ("removed",)), ("moved", ("from", "to")), ("status", ("status",)),
        ("edited", ("activity", "serial")))]
    rows.append(both(t("visits"), lambda p: sum(p.holds(v["date"]) for v in rep.visits)))
    rows.append(both(t("visited"), lambda p: len({v["facility_id"] for v in rep.visits if p.holds(v["date"])})))
    if show("security"):
        rows += [both(t("found", x=enum(k)), lambda p, k=k: sum(
            v["security_found"] == k and p.holds(v["date"]) for v in rep.visits)) for k in SECURITY_STATUS]
    rows += [both(t(k), lambda p, c=c: sum(p.holds(a[c]) for a in rep.actions)) for k, c in (
        ("asked", "inspection_date"), ("done", "done_date"), ("verified", "verified_date"))]
    if show("incidents"):
        rows += [both(t(k), lambda p, c=c: sum(p.holds(x[c]) for x in rep.incidents)) for k, c in (
            ("opened", "discovered"), ("closed", "closed"))]
    return paper.grid([t(k) for k in ("item", "this", "other", "change")], rows, widths=(43, 21, 21, 15))


def _notes(rep: Changes) -> str:
    """What has to be known to read the numbers rightly."""
    out = []
    days = [(p.end - p.start).days + 1 for p in (rep.period, rep.against)]
    if abs(days[0] - days[1]) > 3:  # not only because months differ
        out.append(t("lengths", a=counted(days[0], "day"), b=counted(days[1], "day")))
    if rep.now is None or rep.then is None:
        out.append(t("why_unknown"))
    if any(p.start.isoformat() < rep.since for p in (rep.period, rep.against)):
        out.append(t("log_from", d=rep.since))
    if rep.choice.shows("risk") and _reweighted(rep.now, rep.then):
        out.append(t("weights"))
    selection = rep.choice.selection
    if not set(selection.used) <= AS_THEN:
        out.append(t("today_part"))
    if rep.undecided:
        out.append(t("undecided", n=counted(rep.undecided, "record")))
    new = _imported(rep.log, rep.period) + _imported(rep.log, rep.against)
    if selection.used and new:
        out.append(t("imported_part", n=counted(new, "facility")))
    ids = {f.id for f, _ in rep.items}
    gone = sum(v["facility_id"] not in ids for v in rep.visits)
    if gone:
        out.append(t("deleted_too", n=counted(gone, "inspection")))
    return "".join(f"<p class='small'>{escape(x)}</p>" for x in out)


def _reweighted(a: Standing | None, b: Standing | None) -> bool:
    return bool(a and b and a.weights and b.weights and a.weights != b.weights)


# ------------------------------------------------------------------ the lists
@dataclass
class Block:
    """A heading with the table under it."""

    head: str
    make: Callable[[Sequence], str]
    rows: Sequence


def _place(name: str, city: str = "") -> str:
    return f"<b>{escape(isolated(name))}</b>" + (f"<br>{escape(isolated(city))}" if city else "")


def _heading(rep: Changes, key: str, rows: Sequence) -> str:
    return f"<h4>{t(f'h_{key}')}{f' ({len(rows):,})' if rows else ''}</h4>" + ("" if rows else f"<p>{t(f'no_{key}')}</p>")


def _facility_blocks(rep: Changes) -> list[Block]:
    facs, show = {f.id: (f, r) for f, r in rep.items}, rep.choice.shows
    figures = {m.facility_id: m for m in month_figures(rep.items)}

    def those(rows: Sequence[Row]) -> str:
        cells = []
        for r in rows:
            fid = _number(r["target"])
            m = figures.get(fid) or rep.lost.get(fid)
            name = facs[fid][0].name if fid in facs else r["target"].partition(":")[2].strip()
            cells.append((_place(name, m.city if m else ""), escape(enum(m.type)) if m else "",
                          level_mark(m.level) if m and m.level else t("no_level") if m else "", r["ts"][:10]))
        place, kind, risk, day = map(list, zip(*cells, strict=True))
        return table([(t("c_facility"), 45, True, place), (t("c_type"), 19, True, kind),
                      (t("c_level"), 18, show("risk"), risk), (t("c_date"), 18, True, day)])

    created, deleted = rep.listed("facility_create"), rep.listed("facility_delete")
    new = _imported(rep.log, rep.period)
    if new and not created:
        first = f"<h4>{t('h_created')}</h4>"
    else:
        first = _heading(rep, "created", created)
    if new and not rep.choice.selection.used:
        first += f"<p>{t('imported', n=counted(new, 'facility'))}</p>"
    out = [Block(first, those, created), Block(_heading(rep, "deleted", deleted), those, deleted)]
    if show("risk"):
        out.append(_level_block(rep))
    return out


def _level_block(rep: Changes) -> Block:
    a, b = rep.before, rep.now
    if not (a and b and a.figures and b.figures):
        return Block(f"<h4>{t('h_levels')}</h4><p>{t('levels_unknown')}</p>", str, ())
    order = {"": -1, **{lv: i for i, lv in enumerate(LEVELS)}}
    rows = [(a.figures[k], m) for k, m in b.figures.items() if k in a.figures and a.figures[k].level != m.level]
    # those whose level rose most come first
    rows.sort(key=lambda x: (order[x[0].level] - order[x[1].level], x[1].city, x[1].facility))

    def make(those: Sequence[tuple[MonthFigure, MonthFigure]]) -> str:
        def cell(m: MonthFigure) -> str:
            return level_mark(m.level) if m.level else t("no_level")

        number = [f"{x.sources:,}" if x.sources == y.sources else t("from_to", a=f"{x.sources:,}", b=f"{y.sources:,}")
                  for x, y in those]
        return table([(t("c_facility"), 42, True, [_place(y.facility, y.city) for _, y in those]),
                      (t("c_before"), 19, True, [cell(x) for x, _ in those]),
                      (t("c_after"), 19, True, [cell(y) for _, y in those]), (t("c_sources"), 19, True, number)])

    head = _heading(rep, "levels", rows)
    if _reweighted(a, b):
        head += f"<p class='small'>{t('weights')}</p>"
    return Block(head, make, rows)


def _source_block(rep: Changes) -> Block:
    """The changes of a facility of the same kind share a row."""
    facs = {f.id: f for f, _ in rep.items}
    groups: dict[tuple, list[Change]] = {}
    for c in rep.changes:
        if rep.period.holds(c.day):
            detail = (c.old, c.new) if c.kind == "status" else (c.old,) if c.kind in ("from", "to") else ()
            groups.setdefault((c.facility_id, c.facility, c.kind, detail), []).append(c)

    def place(key: tuple) -> tuple[str, str]:
        f = facs.get(key[0])
        m = rep.lost.get(key[0])
        return (f.name, f.city) if f else (key[1], m.city if m else "")

    rows = sorted(groups.items(), key=lambda g: (not place(g[0])[1], *place(g[0])[::-1], g[1][0].day))
    serials = rep.choice.shows("serials")

    def words(key: tuple) -> str:
        _, _, kind, detail = key
        if kind == "status":
            return t("k_status", a=detail[0], b=detail[1])
        return t(f"k_{kind}", x=isolated(detail[0])) if detail else t(f"k_{kind}")

    def which(those: list[Change]) -> str:
        if those[0].kind in ("activity", "serial"):
            return "<br>".join(escape(" ".join(x for x in (
                isolated(f"{c.nuclide} {c.serial}".strip() if serials and c.kind == "activity" else c.nuclide) + ":",
                t("from_to", a=isolated(c.old) or "—", b=isolated(c.new) or "—")) if x)) for c in those)
        nuclides: dict[str, list[str]] = {}
        for c in those:
            nuclides.setdefault(c.nuclide, []).append(c.serial if serials else "")
        out = []
        for nuclide, numbers in sorted(nuclides.items()):
            named = ", ".join(isolated(n) for n in numbers if n)
            # those without a serial number are still counted
            many = f"\u2066{nuclide} ×{len(numbers)}\u2069" if len(numbers) > 1 else isolated(nuclide)
            out.append(escape(f"{many}: {named}" if named else many))
        return "<br>".join(out)

    def days(those: list[Change]) -> str:
        return "<br>".join(dict.fromkeys((those[0].day, those[-1].day)))

    def make(those: Sequence[tuple[tuple, list[Change]]]) -> str:
        return table([(t("c_facility"), 32, True, [_place(*place(k)) for k, _ in those]),
                      (t("c_change"), 20, True, [escape(words(k)) for k, _ in those]),
                      (t("c_number"), 8, True, [f"{len(v):,}" for _, v in those]),
                      (t("c_which"), 28, True, [which(v) for _, v in those]),
                      (t("c_date"), 12, True, [days(v) for _, v in those])])

    return Block("" if rows else f"<p>{t('no_sources')}</p>", make, rows)


def _city_block(rep: Changes) -> Block:
    cities = {f.id: f.city for f, _ in rep.items} | {k: m.city for k, m in rep.lost.items()}
    count: dict[str, list[int]] = {}
    for i, p in enumerate((rep.period, rep.against)):
        for at, rows, column in ((0, rep.visits, "date"), (2, rep.actions, "done_date")):
            for r in rows:
                if p.holds(r[column]):
                    count.setdefault(cities.get(r["facility_id"], ""), [0] * 4)[at + i] += 1
    rows = sorted(count.items(), key=lambda c: (not c[0], c[0]))

    def make(those: Sequence[tuple[str, list[int]]]) -> str:
        lines = [_row(_cell(escape(isolated(name) or t("no_city")), _side()), *(_cell(f"{n:,}" if n else "—") for n in numbers))
                 for name, numbers in those]
        headings = [t(k) for k in ("c_city", "c_visits", "c_visits2", "c_done", "c_done2")]
        return paper.grid(headings, lines, widths=(32, 17, 17, 17, 17))

    return Block(f"<p>{t('more')}</p>" if rows else f"<p>{t('no_cities')}</p>", make, rows)


def _incident_block(rep: Changes) -> Block:
    show, word = rep.choice.shows, incident_dialogs.t
    rows = sorted((x for x in rep.incidents if rep.period.holds(x["discovered"]) or rep.period.holds(x["closed"])),
                  key=lambda x: x["discovered"])

    def source(x: Row) -> str:
        return escape(x["nuclide"]) + (f"<br>{escape(isolated(x['serial']))}" if show("serials") and x["serial"] else "")

    def days(x: Row) -> str:
        return t("opened_on", d=x["discovered"][:10]) + (f"<br>{t('closed_on', d=x['closed'][:10])}" if x["closed"] else "")

    def notes(x: Row) -> str:
        texts = (x["circumstances"], x["outcome_note"] if x["closed"] else "")
        return "<br>".join(escape(isolated(" ".join(text.split()))) for text in texts if text.strip())

    def make(those: Sequence[Row]) -> str:
        return table([(word("c_ref"), 11, True, [incident_dialogs.ref(x) for x in those]),
                      (word("c_kind"), 9, True, [escape(enum(x["kind"])) for x in those]),
                      (t("c_source"), 13, True, [source(x) for x in those]),
                      (t("c_facility"), 24, True, [_place(x["facility"]) for x in those]),
                      (t("c_date"), 17, True, [days(x) for x in those]),
                      (t("c_today"), 11, True, [f"<b>{escape(word('st_' + x['state']))}</b>" for x in those]),
                      (t("c_details"), 25, show("notes") and any(map(notes, rows)), [notes(x) for x in those])])

    return Block("" if rows else f"<p>{t('no_incidents')}</p>", make, rows)


# ------------------------------------------------------------------ the whole report
def front(rep: Changes) -> str:
    if rep.empty:
        return f"{masthead(rep)}<p>{t('nothing')}</p>"
    return f"{masthead(rep)}<h2>1. {t('numbers')}</h2>{_numbers(rep)}{_notes(rep)}"


def blocks(rep: Changes) -> list[Block]:
    if rep.empty:
        return []
    sections = [("facilities", _facility_blocks(rep)), ("sources", [_source_block(rep)]), ("cities", [_city_block(rep)])]
    if rep.choice.shows("incidents"):
        sections.append(("incidents", [_incident_block(rep)]))
    out = []
    for number, (key, those) in enumerate(sections, 2):
        those[0].head = f"<h2>{number}. {t(f's_{key}')}</h2>{those[0].head}"
        out += those
    return out


def parts(rep: Changes, step: Step | None = None) -> list[str]:
    """The report in pieces of HTML, one after the other: what belongs together stays in one piece
    unless it is long."""
    out = [front(rep)]
    all_blocks = blocks(rep)
    for n, b in enumerate(all_blocks, 1):
        first = b.head + (b.make(b.rows[:TOGETHER]) if b.rows else "")
        out.append(first)
        out += [b.make(b.rows[i : i + TOGETHER]) for i in range(TOGETHER, len(b.rows), TOGETHER)]
        if step:
            step(n, len(all_blocks))
    out[-1] += left_out(rep.choice)
    return out


def _logo() -> dict[str, QImage]:
    return {"logo": QImage(str(ASSETS / "icon.png"))}


def documents(rep: Changes, step: Step | None = None) -> list[QTextDocument]:
    return [paper.document(html, images=_logo() if i == 0 else None) for i, html in enumerate(parts(rep, step))]


def save_pdf(path: Path, rep: Changes, step: Step | None = None) -> None:
    docs = documents(rep, part(step, 0, 0.3))
    paper.write_pdf(path, docs, rep.title, marking=tr("rep_marking"), step=part(step, 0.3, 1))


def fill_preview(doc: QTextDocument, rep: Changes, width: int) -> None:
    """The figures and the first rows of every list on screen."""
    html = front(rep)
    for b in blocks(rep):
        html += b.head
        if len(b.rows) > SAMPLE:
            html += f"<p>{t('sample', n=SAMPLE, m=f'{len(b.rows):,}')}</p>"
        if b.rows:
            html += b.make(b.rows[:SAMPLE])
    on_screen(doc, html + left_out(rep.choice), _logo())


chosen = Changes.chosen
