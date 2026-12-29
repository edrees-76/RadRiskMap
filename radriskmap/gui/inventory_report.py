"""The inventory of the sources: every source with its activity today, city by city, and the totals."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from html import escape
from itertools import groupby
from pathlib import Path

from PySide6.QtGui import QImage, QTextDocument

from ..core.model import ALL_SOURCE_STATUS, MISSING_STATUS, Facility, Source, held, is_ranked
from ..core.risk import LEVEL_COLORS, FacilityRisk, category_for, source_activity_tbq, source_ad
from . import paper
from .i18n import counted, enum, isolated, language, level, tr
from .progress import Step, part
from .report import ASSETS, TOGETHER, _cell, _row, _side, masthead, on_screen
from .report_choice import Choice, left_out, part_text

DECIMALS = None  # the exact places, until another choice is made
SAMPLE = 40  # facilities in the preview
GROUP = "#e9eef3"  # the row that names the facility
CATEGORIES = (1, 2, 3, 4, 5)

_T = {
    "en": {
        "title": "Inventory of radioactive sources",
        "intro": "The inventory lists {s} in {f}, as on {date}. Activity and category are calculated for this date.",
        "missing": "Of these, {n} lost or stolen: no longer at the facility named here.",
        "empty": "Without sources, so not listed: {f}.",
        "nothing": "There are no sources in this part of the register.",
        "totals": "Totals", "by_status": "By status", "by_nuclide": "By radionuclide and category",
        "count": "Sources", "cat": "Category {n}", "all": "Total",
        "list": "Sources by city and facility", "no_city": "City not recorded",
        "today": "Activity today", "place": "Location: {lat} N, {lon} E", "note": "Notes: {text}",
        "risk": "Risk: {level}", "unranked": "not ranked", "security": "Security: {what}",
        "rounded": "Coordinates are rounded to {n}.",
        "sample": "The preview shows the first {n}. The PDF holds all of them.",
    },
    "ar": {
        "title": "جرد المصادر المشعة",
        "intro": "في هذا الجرد {f} فيها {s}، حسب البيانات في {date}. حُسب النشاط والفئة لهذا التاريخ.",
        "missing": "المفقود أو المسروق منها: {n}، ولم يعد في المنشأة المذكورة.",
        "empty": "منشآت بلا مصادر، لذلك لا تظهر في القائمة: {f}.",
        "nothing": "لا توجد مصادر في هذا الجزء من السجل.",
        "totals": "المجاميع", "by_status": "حسب الحالة", "by_nuclide": "حسب النظير والفئة",
        "count": "المصادر", "cat": "الفئة {n}", "all": "المجموع",
        "list": "المصادر حسب المدينة والمنشأة", "no_city": "المدينة غير مسجلة",
        "today": "النشاط اليوم", "place": "الموقع: {lat} شمالاً، {lon} شرقاً", "note": "ملاحظات: {text}",
        "risk": "الخطر: {level}", "unranked": "بلا تصنيف", "security": "الأمن: {what}",
        "rounded": "الإحداثيات مقربة إلى {n}.",
        "sample": "تعرض المعاينة أول {n}. أما ملف PDF ففيه كل المنشآت.",
    },
}


def t(key: str, **kw) -> str:
    text = _T.get(language(), _T["en"])[key]
    return text.format(**kw) if kw else text


def boxes(full: bool) -> tuple[str, ...]:
    """What this report may leave out."""
    return ("serials", "location", "risk", "security", "notes", "incidents")


def activity_text(tbq: float) -> str:
    """An activity in the unit that keeps the number short: "3.2 GBq"."""
    for unit, size in (("TBq", 1.0), ("GBq", 1e-3), ("MBq", 1e-6), ("kBq", 1e-9)):  # noqa: B007 - used below
        if tbq >= size:
            break
    # more than three digits stay as they are: "12000 TBq", not "1.2e+04 TBq"
    value = tbq / size
    return f"\u2066{f'{value:.0f}' if value >= 1000 else f'{value:.3g}'} {unit}\u2069"


@dataclass
class Inventory:
    """What the inventory is made from, as it was when it was asked for."""

    rows: list[tuple[Facility, FacilityRisk, list[Source]]]  # by city and name: no order that tells the risk
    choice: Choice
    empty: int = 0  # facilities of this part without a source to list
    head: str = ""  # who prints it, when and from which database
    names: dict[int, str] = field(default_factory=dict)

    @classmethod
    def chosen(cls, window, choice: Choice) -> Inventory:
        return cls.of(window.items, choice, paper.head(window))

    @classmethod
    def of(cls, items, choice: Choice, head: str = "") -> Inventory:
        rows, empty = [], 0
        part_ = choice.selection
        for f, r in part_.of(items):
            sources = part_.sources(f) if choice.shows("incidents") else held(part_.sources(f))
            if sources:
                rows.append((f, r, sorted(sources, key=source_ad, reverse=True)))
            else:
                empty += 1
        rows.sort(key=lambda row: (not row[0].city, row[0].city, row[0].name))
        names = {f.id: f.name for f, _ in items if f.id in part_.facilities}
        return cls(rows, choice, empty, head, names)

    @property
    def items(self) -> list:
        return self.rows

    @property
    def name(self) -> str:
        return t("title")

    @property
    def about(self) -> str:
        return part_text(self.choice.selection, self.names)

    title = name


# ------------------------------------------------------------------ building blocks
def _totals(sources: list[Source]) -> str:
    found = {k: sum(s.status == k for s in sources) for k in ALL_SOURCE_STATUS}
    states = paper.GRID + _row(*(_cell(f"{escape(enum(k))}<br><b>{n:,}</b>") for k, n in found.items() if n)) + "</table>"
    known: dict[str, list[tuple[float, int]]] = {}
    for s in sources:
        known.setdefault(s.nuclide, []).append((source_activity_tbq(s), category_for(source_ad(s))))
    rows = []
    for nuclide, those in sorted(known.items(), key=lambda k: (-len(k[1]), k[0])):
        rows.append(_row(_cell(nuclide), _cell(f"{len(those):,}"), _cell(activity_text(sum(a for a, _ in those))),
                         *(_cell(sum(c == n for _, c in those) or "—") for n in CATEGORIES)))
    every = [c for those in known.values() for _, c in those]
    rows.append(_row(*(_cell(f"<b>{x}</b>", bg=GROUP) for x in (
        t("all"), f"{len(sources):,}", "—", *(f"{every.count(n):,}" if n in every else "—" for n in CATEGORIES)))))
    names = [tr("s_nuclide"), t("count"), t("today"), *(t("cat", n=n) for n in CATEGORIES)]
    return (f"<h4>{t('by_status')}</h4>{states}<h4>{t('by_nuclide')}</h4>"
            + paper.grid([escape(n) for n in names], rows, widths=[100 / len(names)] * len(names)))


def _group(inv: Inventory, f: Facility, r: FacilityRisk, columns: int) -> list[str]:
    """The rows above the sources of a facility: what is known about it, and its notes."""
    show = inv.choice.shows
    facts = [escape(enum(f.type)), escape(isolated(f.operator))]
    if show("risk"):
        color, name = (LEVEL_COLORS[r.level], level(r.level)) if is_ranked(f) else ("#ced4da", t("unranked"))
        facts.append(f"<span style='background:{color};color:#111111'>&nbsp;{escape(t('risk', level=name))}&nbsp;</span>")
    if show("security"):
        facts.append(escape(t("security", what=enum(f.security))))
    if show("location"):
        digits = 5 if inv.choice.decimals is None else inv.choice.decimals
        facts.append(escape(t("place", lat=f"{f.lat:.{digits}f}", lon=f"{f.lon:.{digits}f}")))
    lines = [f"<b>{escape(isolated(f.name))}</b><br>{' · '.join(x for x in facts if x)}"]
    if show("notes") and f.notes.strip():
        lines.append(escape(t("note", text=isolated(" ".join(f.notes.split())))))
    return [f"<tr><td colspan='{columns}' align='{_side()}' bgcolor='{GROUP}'>{'<br>'.join(lines)}</td></tr>"]


def _city(inv: Inventory, name: str, rows: list, most: int | None = None) -> str:
    """The table of a city; ``most``: only so many of its facilities."""
    serials = inv.choice.shows("serials")
    headings = [tr("s_nuclide"), *([tr("s_serial")] if serials else []), t("today"), tr("col_cat"), tr("s_status")]
    out = []
    for f, r, sources in rows[:most]:
        out += _group(inv, f, r, len(headings))
        for s in sources:
            out.append(_row(_cell(s.nuclide), *([_cell(escape(isolated(s.label)) or "—")] if serials else []),
                            _cell(activity_text(source_activity_tbq(s))), _cell(category_for(source_ad(s))),
                            _cell(escape(enum(s.status)))))
    size = f"{counted(len(rows), 'facility')} · {counted(sum(len(row[2]) for row in rows), 'source')}"
    return (f"<h3>{escape(isolated(name) or t('no_city'))} — {size}</h3>"
            + paper.grid([escape(h) for h in headings], out, fine=True, widths=[100 / len(headings)] * len(headings)))


def _cities(inv: Inventory) -> list[tuple[str, list]]:
    return [(name, list(rows)) for name, rows in groupby(inv.rows, key=lambda row: row[0].city)]


def front(inv: Inventory) -> str:
    out = [masthead(inv)]
    sources = [s for _, _, those in inv.rows for s in those]
    if not sources:
        out.append(f"<p>{t('nothing')}</p>")
    else:
        out.append(f"<p>{t('intro', s=counted(len(sources), 'source'), f=counted(len(inv.rows), 'facility'), date=date.today())}")
        missing = sum(s.status in MISSING_STATUS for s in sources)
        if missing:
            out.append(f" {t('missing', n=counted(missing, 'source'))}")
        out.append("</p>")
    if inv.empty:
        out.append(f"<p>{t('empty', f=counted(inv.empty, 'facility'))}</p>")
    if sources:
        out.append(f"<h2>1. {t('totals')}</h2>{_totals(sources)}<h2>2. {t('list')}</h2>")
    return "".join(out)


def _end(inv: Inventory) -> str:
    rounded = inv.choice.shows("location") and inv.choice.decimals is not None
    note = f"<p class='small'>{t('rounded', n=counted(inv.choice.decimals, 'place'))}</p>" if rounded else ""
    return note + left_out(inv.choice)


def parts(inv: Inventory, step: Step | None = None) -> list[str]:
    """The report in pieces of HTML, one after the other: some cities in each."""
    out, held_back, size = [front(inv)], "", 0
    cities = _cities(inv)
    for i, (name, rows) in enumerate(cities, 1):
        html = _city(inv, name, rows)
        if i == 1:
            out[0] += html  # the title of the list stays with it
        else:
            held_back += html
            size += len(rows)
            if size >= TOGETHER:
                out.append(held_back)
                held_back, size = "", 0
        if step:
            step(i, len(cities))
    end = held_back + _end(inv)
    return [*out, end] if end else out


# ------------------------------------------------------------------ on paper and on screen
def _logo() -> dict[str, QImage]:
    return {"logo": QImage(str(ASSETS / "icon.png"))}


def documents(inv: Inventory, step: Step | None = None) -> list[QTextDocument]:
    return [paper.document(html, images=_logo() if i == 0 else None) for i, html in enumerate(parts(inv, step))]


def save_pdf(path: Path, inv: Inventory, step: Step | None = None) -> None:
    docs = documents(inv, part(step, 0, 0.5))
    paper.write_pdf(path, docs, inv.title, marking=tr("rep_marking"), step=part(step, 0.5, 1))


def fill_preview(doc: QTextDocument, inv: Inventory, width: int) -> None:
    """The totals and the first facilities on screen."""
    html, left = front(inv), SAMPLE
    if len(inv.rows) > SAMPLE:
        html += f"<p>{t('sample', n=counted(SAMPLE, 'facility'))}</p>"
    for name, rows in _cities(inv):
        if left <= 0:
            break
        html += _city(inv, name, rows, left)
        left -= len(rows)
    on_screen(doc, html + _end(inv), _logo())


chosen = Inventory.chosen
