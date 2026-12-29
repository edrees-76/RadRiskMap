"""The national report as PDF.

Sections 1 to 4 are the summary for the leadership: key numbers, the facilities with the highest
risk, the Farmer chart and the map, without coordinates or serial numbers.  The full report goes on
with the whole ranking, a section for every facility, the imported layers and the method.  It can be
about a part of the register, and the full report can leave out what the reader is not to know."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date
from html import escape
from itertools import zip_longest
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QTextDocument

from ..core.model import Facility, Source, held, is_ranked
from ..core.nuclides import get_nuclide
from ..core.risk import (
    CORDONS,
    LEVEL_COLORS,
    LEVELS,
    FacilityRisk,
    RiskConfig,
    category_for,
    source_activity_tbq,
    source_ad,
)
from ..export import ranked
from ..geo.population import population_within
from . import paper, theme
from .farmer_chart import FarmerChart
from .help_dialogs import method_steps
from .i18n import (
    POP_RADII,
    counted,
    enum,
    fmt_ad,
    fmt_pop,
    is_rtl,
    isolated,
    language,
    level,
    pop_label,
    rtl_html,
    sites_summary,
    tr,
)
from .map_view import RiskMapView
from .progress import Step, part
from .report_choice import Choice, left_out, part_text

ASSETS = Path(__file__).with_name("assets")
Items = list[tuple[Facility, FacilityRisk]]
TOP = 25  # facilities in the summary
CITIES = 15
TOGETHER = 20  # facilities laid out at a time
SAMPLE = 5  # facilities with their section in the preview of the full report
WIDTH = 688  # of the text on an A4 page, in pixels of a screen
PICTURE = 620
DECIMALS = 2  # of the coordinates, until another choice is made


def boxes(full: bool) -> tuple[str, ...]:
    """What this report may leave out; the summary holds no serial numbers and no places anyway, and
    the risk is what the report is about."""
    return ("serials", "location", "threat", "security", "incidents") if full else ("incidents",)


_T = {
    "en": {
        "full": "Full report", "short": "Summary for the leadership",
        "intro": "The register holds {f} with {s}, as on {date}.",
        "intro_part": "This part of the register holds {f} with {s}, as on {date}.",
        "sample": "The preview shows the first {n}. The PDF holds all of them.",
        "levels": "Facilities by risk level", "numbers": "Key numbers", "cities": "By city",
        "item": "Item", "number": "Number", "c_facilities": "Facilities",
        "facilities": "Facilities in the register", "facilities_part": "Facilities in this part", "sources": "Sources held",
        "unranked": "Facilities without sources", "incidents_open": "Open incidents of lost or stolen sources",
        "due_now": "Inspections due now or overdue", "never": "Facilities never inspected",
        "actions_pending": "Corrective actions pending", "actions_overdue": "Corrective actions overdue",
        "actions_waiting": "Actions done, waiting to be verified",
        "more": "… and {n} more",
        "top": "Facilities with the highest risk", "ranked": "All facilities in order of risk",
        "top_note": "The first {n} out of {m}.",
        "in_section": "The whole list is in section {n}.", "in_full": "The whole list is in the full report.",
        "farmer_note": "The number in a circle is the number of facilities with that likelihood and consequence.",
        "rounded": "Coordinates are rounded to {n}; people and distances are calculated for the rounded place.",
        "notes": "Notes",
        "nothing_secret": "This summary holds no coordinates and no serial numbers. They are in the full report.",
    },
    "ar": {
        "full": "التقرير الكامل", "short": "ملخص للقيادة",
        "intro": "في السجل {f} فيها {s}، حسب البيانات في {date}.",
        "intro_part": "في هذا الجزء من السجل {f} فيها {s}، حسب البيانات في {date}.",
        "sample": "تعرض المعاينة أول {n}. أما ملف PDF ففيه كل المنشآت.",
        "levels": "المنشآت حسب مستوى الخطر", "numbers": "الأرقام الرئيسية", "cities": "حسب المدينة",
        "item": "البند", "number": "العدد", "c_facilities": "المنشآت",
        "facilities": "المنشآت في السجل", "facilities_part": "المنشآت في هذا الجزء", "sources": "المصادر الموجودة",
        "unranked": "منشآت بلا مصادر", "incidents_open": "حوادث مفتوحة لمصادر مفقودة أو مسروقة",
        "due_now": "تفتيش مستحق الآن أو متأخر", "never": "منشآت لم تُفتَّش أبداً",
        "actions_pending": "إجراءات تصحيحية قائمة", "actions_overdue": "إجراءات تصحيحية متأخرة",
        "actions_waiting": "إجراءات أُنجزت وتنتظر التحقق",
        "more": "… و{n} أخرى",
        "top": "المنشآت الأعلى خطراً", "ranked": "ترتيب كل المنشآت حسب الخطر",
        "top_note": "أعلى {n} من أصل {m}.",
        "in_section": "القائمة كاملة في القسم {n}.", "in_full": "القائمة كاملة في التقرير الكامل.",
        "farmer_note": "الرقم داخل الدائرة هو عدد المنشآت التي لها هذه الاحتمالية وهذه العواقب.",
        "rounded": "الإحداثيات مقربة إلى {n}، وحُسب السكان والمسافات للموقع المقرب.",
        "notes": "ملاحظات",
        "nothing_secret": "هذا الملخص بلا إحداثيات وبلا أرقام تسلسلية، وهي في التقرير الكامل.",
    },
}
# side by side in the summary: the register, and what has to be followed up
NUMBERS = (
    ("facilities", "sources", "unranked", "incidents_open"),
    ("due_now", "never", "actions_pending", "actions_overdue", "actions_waiting"),
)


def t(key: str, **kw) -> str:
    text = _T.get(language(), _T["en"]).get(key, _T["en"][key])
    return text.format(**kw) if kw else text


@dataclass
class Report:
    """What a report is made from, as it was when it was asked for."""

    items: Items
    cfg: RiskConfig
    overlays: list = field(default_factory=list)  # the layers shown on the map
    approval: dict = field(default_factory=dict)
    now: dict = field(default_factory=dict)  # figures of the follow-up: review_dialog.register_now
    head: str = ""  # who prints it, when and from which database
    full: bool = True
    decimals: int | None = None  # of the coordinates; None: as registered
    choice: Choice = field(default_factory=lambda: Choice(language()))  # the part and what is left out
    names: dict[int, str] = field(default_factory=dict)  # of the facilities chosen by name

    @classmethod
    def chosen(cls, window, choice: Choice) -> Report:
        return cls.of(window, choice.full, choice.decimals if choice.full else None, choice)

    @classmethod
    def of(cls, window, full: bool = True, decimals: int | None = None, choice: Choice | None = None) -> Report:
        """The register of the main window; everything is calculated at the rounded coordinates."""
        from .review_dialog import register_now
        from .settings_dialog import load_approval

        items = window.items
        now = None
        choice = choice or Choice(language())
        if choice.selection.used:
            items = choice.selection.of(items)
            now = register_now(window, items=items)
        if decimals is not None:
            items = [(replace(f, lat=round(f.lat, decimals), lon=round(f.lon, decimals)), r) for f, r in items]
        overlays = [ov for ov in window.overlays if ov.visible]
        return cls(items, window.cfg, overlays, load_approval(window.db),
                   register_now(window) if now is None else now, paper.head(window), full, decimals, choice,
                   {f.id: f.name for f, _ in items if f.id in choice.selection.facilities})

    @property
    def name(self) -> str:
        return tr("rep_title")

    @property
    def about(self) -> str:
        """The version, and the part of the register if it is not the whole of it."""
        version = t("full" if self.full else "short")
        used = self.choice.selection.used
        return f"{version} · {part_text(self.choice.selection, self.names)}" if used else version

    @property
    def title(self) -> str:
        return f"{self.name} — {t('full' if self.full else 'short')}"

    @property
    def has_map(self) -> bool:
        return not self.full or self.choice.shows("location")

    @property
    def details(self) -> int:
        """The number of the first section after the summary."""
        return 5 if self.has_map else 4


# ------------------------------------------------------------------ pictures
def pictures(rep: Report) -> dict[str, QImage]:
    """The map of the whole country and the Farmer chart, in the light colours of the paper."""
    # of the report, not of the program: it decides where the unit of the scale stands
    way = Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
    with theme.forced("light"):
        view = RiskMapView()
        view.setLayoutDirection(way)
        view.resize(780, 650)
        for name in ("population", "sites"):  # nothing of them is seen at this size, only their long legend
            view.set_layer(name, False)
        view.set_facilities(rep.items)
        view.set_overlays(rep.overlays)
        view.fit_country()
        for b in (view.home_button, view.zoom_in_button, view.zoom_out_button):
            b.hide()  # they do nothing on paper
        chart = FarmerChart(numbers=True)
        chart.setLayoutDirection(way)
        chart.resize(780, 420)
        chart.set_data(rep.items, rep.cfg)
        return {"logo": QImage(str(ASSETS / "icon.png")), "map": paper.picture(view),
                "farmer": paper.picture(chart)}


# ------------------------------------------------------------------ building blocks
def _cell(text, align: str = "center", bg: str = "") -> str:
    color = f" bgcolor='{bg}'" if bg else ""  # not a style: Qt would forget the lines around the cell
    return f"<td align='{align}'{color}>{text}</td>"


def _row(*cells: str) -> str:
    return f"<tr>{''.join(cells)}</tr>"


def _side() -> str:
    return "right" if is_rtl() else "left"


def _level_cell(name: str) -> str:
    return _cell(f"<b>{escape(level(name))}</b>", bg=LEVEL_COLORS[name])


RANKING = ("col_rank", "col_name", "col_city", "col_type", "col_sources", "col_ad", "col_cat", "col_l", "col_c",
           "col_level")


def _widths(headings: list[str], columns: Iterable[tuple[str, ...]], name: int = 1) -> list[float]:
    """Percent of the table for every column: each text on one line, the ``name`` gets the rest.  The
    headings take two lines if the names would not fit beside them otherwise."""
    font = QFont(paper.FONT, weight=QFont.Weight.DemiBold)
    font.setPointSizeF(7.5)
    measure = QFontMetricsF(font).horizontalAdvance
    texts = [max(map(measure, set(column))) for column in columns]
    for words in (lambda heading: [heading], str.split):
        need = [min(110.0, max(text, *map(measure, words(h))) + 8) for h, text in zip(headings, texts, strict=True)]
        need[name] = WIDTH - sum(need) + need[name]
        if need[name] > texts[name] + 8:
            break
    return [100 * n / WIDTH for n in need]


def _ranking(order: Items) -> str:
    texts = [(str(i), f.name, f.city or "—", enum(f.type), str(len(held(f.sources))), fmt_ad(r.aggregate_ad),
              str(r.category or "—"), str(r.likelihood), str(r.consequence), level(r.level))
             for i, (f, r) in enumerate(order, 1)]
    headings = [tr(k) for k in RANKING]
    rows = [_row(*(_cell(escape(x), _side() if n in (1, 2) else "center") for n, x in enumerate(row[:-1])),
                 _level_cell(r.level)) for row, (_, r) in zip(texts, order, strict=True)]
    return paper.grid([escape(h) for h in headings], rows, fine=True, widths=_widths(headings, zip(*texts, strict=True)))


# ------------------------------------------------------------------ sections 1 to 4
def _levels(order: Items) -> str:
    counts = [(lv, sum(r.level == lv for _, r in order)) for lv in reversed(LEVELS)]
    return (paper.GRID + _row(*(_cell(f"{escape(level(lv))}<br><b>{n:,}</b>", bg=LEVEL_COLORS[lv]) for lv, n in counts))
            + "</table>")


def _numbers(rep: Report) -> str:
    known = {
        "facilities": len(rep.items),
        "sources": sum(len(held(f.sources)) for f, _ in rep.items),
        "unranked": sum(not is_ranked(f) for f, _ in rep.items),
        **rep.now,
    }
    if not rep.choice.shows("incidents"):
        known.pop("incidents_open", None)
    names = {"facilities": "facilities_part"} if rep.choice.selection.used else {}
    columns = [[(t(names.get(k, k)), known[k]) for k in keys if k in known] for keys in NUMBERS]
    columns = [c for c in columns if c]
    rows = []
    for line in zip_longest(*columns):
        rows.append(_row(*(_cell(x[0], _side()) + _cell(f"<b>{x[1]:,}</b>") if x else _cell("") * 2 for x in line)))
    return paper.grid([t("item"), t("number")] * len(columns), rows)


def _cities(rep: Report) -> str:
    cities: dict[str, Items] = {}
    for item in rep.items:
        cities.setdefault(item[0].city or "—", []).append(item)

    def numbers(items: Items) -> list[int]:
        return [sum(is_ranked(f) and r.level == lv for f, r in items) for lv in reversed(LEVELS)]

    order = sorted(cities.items(), key=lambda c: ([-n for n in numbers(c[1])], c[0]))
    rows = [
        _row(_cell(escape(name), _side()), _cell(len(items)), _cell(sum(len(held(f.sources)) for f, _ in items)),
             *(_cell(n or "—") for n in numbers(items)))
        for name, items in order[:CITIES]
    ]
    left = len(order) - CITIES
    more = f"<p class='small'>{t('more', n=counted(left, 'city'))}</p>" if left > 0 else ""
    names = [tr("col_city"), t("c_facilities"), tr("col_sources"), *(level(lv) for lv in reversed(LEVELS))]
    return paper.grid([escape(n) for n in names], rows) + more


def masthead(rep) -> str:
    """The head of the first page: the title, what kind of report it is, and which part of the register
    it is about."""
    return (f"{rep.head}<table width='100%'><tr><td width='76'><img src='logo' width='64'></td>"
            f"<td align='{_side()}'><h1>{escape(rep.name)}</h1><div>{escape(tr('app_subtitle'))}</div>"
            f"<div><b>{escape(rep.about)}</b></div></td></tr></table>")


def front(rep: Report) -> str:
    """Sections 1 to 4: the summary for the leadership; also the preview on the report page."""
    order = ranked(rep.items)
    sources = sum(len(held(f.sources)) for f, _ in rep.items)
    intro = "intro_part" if rep.choice.selection.used else "intro"
    out = [
        masthead(rep),
        f"<h2>1. {escape(tr('rep_summary'))}</h2>",
        f"<p>{t(intro, f=counted(len(rep.items), 'facility'), s=counted(sources, 'source'), date=date.today())}</p>",
        f"<h4>{t('levels')}</h4>{_levels(order)}",
        f"<h4>{t('numbers')}</h4>{_numbers(rep)}",
        f"<h4>{t('cities')}</h4>{_cities(rep)}" if rep.items else "",
        f"<h2 style='page-break-before:always'>2. {t('top')}</h2>",
    ]
    if len(order) > TOP:
        where = t("in_section", n=rep.details) if rep.full else t("in_full")
        note = t("top_note", n=counted(TOP, "facility"), m=counted(len(order), "facility"))
        out.append(f"<p>{note} {where}</p>")
    out += [
        _ranking(order[:TOP]) if order else f"<p>{escape(tr('farmer_empty'))}</p>",
        f"<h2>3. {escape(tr('tab_farmer'))}</h2><p align='center'><img src='farmer' width='{PICTURE}'><br>"
        f"<span class='small'>{t('farmer_note')}</span></p>",
    ]
    if rep.has_map:
        out.append(f"<h2>4. {escape(tr('tab_map'))}</h2><p align='center'><img src='map' width='{PICTURE}'></p>")
    return "".join(out)


# ------------------------------------------------------------------ the rest of the full report
SOURCE_COLUMNS = ("s_nuclide", "rep_act_ref", "s_ref_date", "rep_act_now", "rep_d", "s_now", "col_cat", "s_form",
                  "s_mobile", "s_status", "s_serial")


def _facility(rep: Report, number: int, f: Facility, r: FacilityRisk) -> str:
    color, name = (LEVEL_COLORS[r.level], level(r.level)) if is_ranked(f) else ("#ced4da", tr("no_sources"))
    digits = 5 if rep.decimals is None else rep.decimals
    show = rep.choice.shows
    gone = [key for box, key in (("location", "{lat}"), ("security", "{security}"), ("threat", "{threat}"),
                                 ("incidents", "{incidents}")) if not show(box)]
    line = " · ".join(p for p in tr("rep_fac_line").split(" · ") if not any(key in p for key in gone))
    place = line.format(city=isolated(f.city) or "—", type=enum(f.type), lat=f"{f.lat:.{digits}f}",
               lon=f"{f.lon:.{digits}f}", setting=enum(f.setting), security=enum(f.security), threat=enum(f.threat),
               incidents=tr("yes") if f.incidents else tr("no"))
    score = tr("rep_fac_scores", ad=fmt_ad(r.aggregate_ad), cat=r.category or "—", c=r.consequence, l=r.likelihood,
               s=r.score) if is_ranked(f) else tr("empty_unranked")
    out = [f"<h3>{number}. {escape(isolated(f.name))} &nbsp;<span style='background:{color};color:#111111'>&nbsp;{escape(name)}"
           f"&nbsp;</span></h3><p style='font-size:8pt'>{escape(place)}<br>{escape(score)}</p>"]
    sources = f.sources if show("incidents") else held(f.sources)
    if sources:
        out.append(sources_table(sources, show("serials")))
    if show("location"):  # who and what lies around it would give the place away
        out.append(surroundings(f))
    return "".join(out)


def sources_table(sources: list[Source], serials: bool) -> str:
    rows = []
    last = None if serials else -1  # the serial number is the last column
    for s in sources:
        ad = source_ad(s)
        rows.append(_row(*(
            _cell(s.nuclide), _cell(f"\u2066{s.activity:g} {s.unit}\u2069"), _cell(s.ref_date.isoformat()),
            _cell(f"{source_activity_tbq(s):.4g}"), _cell(f"{get_nuclide(s.nuclide).d_value_tbq:g}"),
            _cell(fmt_ad(ad)), _cell(category_for(ad)), _cell(escape(enum(s.form))),
            _cell(tr("yes") if s.mobile else tr("no")), _cell(escape(enum(s.status))),
            _cell(escape(s.serial or "—")))[:last]))
    return paper.grid([escape(tr(k)) for k in SOURCE_COLUMNS[:last]], rows, fine=True)


def surroundings(f: Facility) -> str:
    """The people, the sensitive sites and the nearest responders around a facility."""
    people = " · ".join(f"{escape(pop_label(m))}: {escape(fmt_pop(population_within(f.lat, f.lon, m)))}"
                        for m in POP_RADII)
    sites, near = sites_summary(f.lat, f.lon)
    return (f"<p class='small'>{escape(tr('rep_pop'))} {people}<br>"
            f"{escape(tr('rep_sites'))} {escape(' · '.join(sites))}<br>"
            f"{escape(tr('rep_responders'))} {escape(' · '.join(near))}</p>")


def _layers(rep: Report) -> str:
    from .overlay_dialog import shape_rows

    facilities = [f for f, _ in rep.items]
    out = []
    for ov in rep.overlays:
        rows = [_row(_cell(f"<b style='color:{QColor(r[5]).darker(150).name()}'>{escape(r[0])}</b>", _side()),
                     *(_cell(escape(str(v))) for v in r[1:3]), *(_cell(escape(str(v)), _side()) for v in r[3:5]))
                for r in shape_rows(ov, facilities)]
        keys = ("ov_col_area", "ov_col_kind", "ov_col_pop", "ov_col_sites", "ov_col_facilities")
        out.append(f"<h3>{escape(ov.name)} ({escape(tr('ov_src_' + ov.source))})</h3>"
                   + paper.grid([escape(tr(k)) for k in keys], rows))
    return "".join(out)


def approval_line(a: dict, person: bool = True) -> str:
    """Whether the weights of the calculation are approved, and by whom."""
    if a.get("ref"):
        text = tr("rep_approved", ref=a["ref"], date=a.get("date", ""), by=a.get("by", "") if person else "\0")
        return f"<p><b>{escape(text.replace(' — \0', ''))}</b></p>"
    return f"<p class='mark'>{escape(tr('rep_not_approved'))}</p>"


def _method(rep: Report) -> str:
    cordons = " · ".join(escape(tr(f"cordon_{k}")) for k in CORDONS)
    return (f"{approval_line(rep.approval)}{method_steps(rep.cfg, paper.GRID)}<p>{escape(tr('rep_cordons'))} {cordons}</p>"
            f"<p class='small'>{escape(tr('rep_disclaimer'))} {escape(tr('sites_osm_note'))}</p>")


def parts(rep: Report, step: Step | None = None) -> list[str]:
    """The report in pieces of HTML, one after the other."""
    out = [front(rep)]
    if not rep.full:
        out.append(_notes(rep))
        return out
    order = ranked(rep.items)
    number = rep.details
    if len(order) > TOP:
        out.append(f"<h2>{number}. {t('ranked')}</h2>{_ranking(order)}")
        number += 1
    everything = _in_order(rep)
    texts = []
    for i, (f, r) in enumerate(everything, 1):
        texts.append(_facility(rep, i, f, r))
        if step:
            step(i, len(everything))
    title = _details_title(rep, number)
    for i in range(0, len(texts), TOGETHER):
        out.append((title if i == 0 else "") + "".join(texts[i : i + TOGETHER]))
    number += 1
    if rep.overlays and rep.choice.shows("location"):  # they name the facilities inside them
        out.append(f"<h2>{number}. {escape(tr('rep_overlays'))}</h2>{_layers(rep)}")
        number += 1
    out.append(f"<h2>{number}. {escape(tr('act_method').replace('&', ''))}</h2>{_method(rep)}{left_out(rep.choice)}")
    return out


def _notes(rep: Report) -> str:
    """The last section of the summary."""
    return (f"<h2>5. {t('notes')}</h2>{approval_line(rep.approval)}<p>{t('nothing_secret')}</p>{left_out(rep.choice)}"
            f"<p class='small'>{escape(tr('rep_disclaimer'))}</p>")


def _in_order(rep: Report) -> Items:
    """With the same numbers as in the ranking; those without sources come last."""
    return ranked(rep.items) + [item for item in rep.items if not is_ranked(item[0])]


def _details_title(rep: Report, number: int) -> str:
    rounded = rep.decimals is not None and rep.choice.shows("location")
    note = f"<p>{t('rounded', n=counted(rep.decimals, 'place'))}</p>" if rounded else ""
    return f"<h2>{number}. {escape(tr('rep_details'))}</h2>{note}"


def _sample(rep: Report) -> str:
    """What the preview shows after the summary."""
    if not rep.full:
        return _notes(rep)
    order = _in_order(rep)
    note = t("sample", n=counted(SAMPLE, "facility")) if len(order) > SAMPLE else ""
    number = rep.details + (len(ranked(rep.items)) > TOP)
    return (_details_title(rep, number) + f"<p>{note}</p>"
            + "".join(_facility(rep, i, f, r) for i, (f, r) in enumerate(order[:SAMPLE], 1)) + left_out(rep.choice))


# ------------------------------------------------------------------ on paper and on screen
def documents(rep: Report, step: Step | None = None) -> list[QTextDocument]:
    images = pictures(rep)
    return [paper.document(html, images=images if i == 0 else None) for i, html in enumerate(parts(rep, step))]


def save_pdf(path: Path, rep: Report, step: Step | None = None) -> None:
    docs = documents(rep, part(step, 0, 0.5))
    paper.write_pdf(path, docs, rep.title, marking=tr("rep_marking"), step=part(step, 0.5, 1))


def fill_preview(doc: QTextDocument, rep: Report, width: int) -> None:
    """Sections 1 to 4 on screen and a sample of what follows, with pictures at most ``width`` wide."""
    html = (front(rep) + _sample(rep)).replace(f"width='{PICTURE}'", f"width='{min(PICTURE, width)}'")
    on_screen(doc, html, pictures(rep))


def on_screen(doc: QTextDocument, html: str, images: dict[str, QImage]) -> None:
    """The first pages of a report as they will be printed, with the marking on top."""
    doc.setDefaultStyleSheet(paper.CSS)
    for name, image in images.items():
        doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(name), image)
    with theme.forced("light"):
        doc.setHtml(f"<html><body><p class='mark' align='center'>{escape(tr('rep_marking'))}</p>{rtl_html(html)}</body></html>")


chosen = Report.chosen
