"""PDF report: summary, ranked list, risk map, Farmer chart and one section per facility."""
from __future__ import annotations

from datetime import date
from html import escape
from pathlib import Path

from PySide6.QtCore import QMarginsF, QSizeF, QUrl
from PySide6.QtGui import QColor, QImage, QPageLayout, QPageSize, QPdfWriter, QTextDocument

from .. import __version__
from ..export import ranked
from ..core.model import Facility, is_ranked
from ..core.nuclides import get_nuclide
from ..core.risk import CORDONS, LEVEL_COLORS, LEVELS, FacilityRisk, RiskConfig, category_for, \
    source_activity_tbq, source_ad
from . import theme
from .farmer_chart import FarmerChart
from ..geo.population import population_within
from .i18n import POP_RADII, enum, fmt_ad, fmt_pop, is_rtl, level, ltr_dates, pop_label, rtl_tables, sites_summary, tr
from .map_view import RiskMapView

ASSETS = Path(__file__).with_name("assets")
CSS = """
body { font-family: 'Segoe UI', 'Tahoma', sans-serif; font-size: 9pt; color: #222; }
h1 { font-size: 17pt; color: #0B3D63; margin: 0; }
h2 { font-size: 12pt; color: #0B3D63; margin-top: 14px; border-bottom: 1px solid #0B3D63; }
h3 { font-size: 10pt; margin: 10px 0 4px 0; }

table.grid th { background: #0B3D63; color: white; padding: 3px; font-weight: bold; }
table.grid td { border: 1px solid #bbb; padding: 3px; }
.mark { color: #c92a2a; font-weight: bold; }
.small { color: #666; font-size: 8pt; }
"""


def _render_images(items, cfg: RiskConfig, overlays=None):
    """Off-screen renders of the whole-country map and the Farmer chart."""
    m = RiskMapView()
    m.resize(1100, 900)
    m.set_facilities(items)
    m.set_overlays(overlays or [])
    m.fit_country()
    for b in (m.home_button, m.zoom_in_button, m.zoom_out_button):
        b.hide()  # they do nothing on paper
    map_img = m.grab().toImage()
    f = FarmerChart()
    f.resize(1000, 650)
    f.set_data(items, cfg)
    farmer_img = f.grab().toImage()
    return map_img, farmer_img


def _prepare(doc: QTextDocument, map_img: QImage, farmer_img: QImage) -> None:
    """Style sheet and pictures of the report."""
    doc.setDefaultStyleSheet(CSS)
    doc.addResource(QTextDocument.ImageResource, QUrl("logo"), QImage(str(ASSETS / "icon.png")))
    doc.addResource(QTextDocument.ImageResource, QUrl("map"), map_img)
    doc.addResource(QTextDocument.ImageResource, QUrl("farmer"), farmer_img)


def fill_preview(doc: QTextDocument, items, cfg: RiskConfig, db_name: str, overlays, approval, width: int) -> None:
    """Sections 1-4 on screen, with pictures at most ``width`` wide, in the light colours of the paper."""
    with theme.forced("light"):
        _prepare(doc, *_render_images(items, cfg, overlays))
        html = build_html(items, cfg, db_name, overlays, approval, details=False)
        doc.setHtml(html.replace("width='880'", f"width='{min(880, width)}'"))


def _cell(text, align="center", bg=None) -> str:
    style = f" style='background:{bg}'" if bg else ""
    return f"<td align='{align}'{style}>{text}</td>"


def build_html(items: list[tuple[Facility, FacilityRisk]], cfg: RiskConfig, db_name: str,
               overlays=None, approval: dict | None = None, details: bool = True) -> str:
    """The report; without ``details`` only its first four sections (the preview on the report page)."""
    rtl = is_rtl()
    side = "right" if rtl else "left"
    ranked_items = ranked(items)
    counts = {lv: sum(1 for _, r in ranked_items if r.level == lv) for lv in LEVELS}
    out = [f"<html><body dir='{'rtl' if rtl else 'ltr'}'>"]
    out.append(
        "<table width='100%'><tr>"
        f"<td width='130'><img src='logo' width='110'></td>"
        f"<td align='{side}'><h1>{escape(tr('rep_title'))}</h1>"
        f"<div>{escape(tr('app_subtitle'))}</div>"
        f"<div class='small'>{escape(tr('rep_meta', date=date.today().isoformat(), db=db_name, version=__version__))}</div>"
        f"<div class='mark'>{escape(tr('rep_marking'))}</div></td></tr></table>")

    # summary
    out.append(f"<h2>1. {escape(tr('rep_summary'))}</h2>")
    out.append(f"<p>{escape(tr('rep_summary_text', n=len(ranked_items), s=sum(len(f.sources) for f, _ in items)))}</p>")
    empty_count = sum(not is_ranked(f) for f, _ in items)
    if empty_count:
        out.append(f"<p>{escape(tr('empty_facilities_note', n=empty_count))}</p>")
    out.append("<table class='grid' width='100%' cellspacing='0' cellpadding='3'><tr>" + "".join(f"<th>{escape(level(lv))}</th>" for lv in reversed(LEVELS))
               + "</tr><tr>" + "".join(_cell(f"<b>{counts[lv]}</b>", bg=LEVEL_COLORS[lv]) for lv in reversed(LEVELS))
               + "</tr></table>")

    # ranked table
    out.append(f"<h2>2. {escape(tr('rep_ranked'))}</h2><table class='grid' width='100%' cellspacing='0' cellpadding='3'><tr>")
    for k in ("col_rank", "col_name", "col_city", "col_type", "col_sources", "col_ad", "col_cat",
              "col_l", "col_c", "col_level"):
        out.append(f"<th>{escape(tr(k))}</th>")
    out.append("</tr>")
    for i, (f, r) in enumerate(ranked_items, 1):
        out.append("<tr>" + _cell(i) + _cell(escape(f.name), side) + _cell(escape(f.city or "—"), side)
                   + _cell(escape(enum(f.type))) + _cell(len(f.sources)) + _cell(fmt_ad(r.aggregate_ad))
                   + _cell(r.category or "—") + _cell(r.likelihood) + _cell(r.consequence)
                   + _cell(f"<b>{escape(level(r.level))}</b>", bg=LEVEL_COLORS[r.level]) + "</tr>")
    out.append("</table>")

    # figures
    out.append(f"<h2>3. {escape(tr('tab_map'))}</h2><p align='center'><img src='map' width='880'></p>")
    out.append(f"<h2 style='page-break-before: always'>4. {escape(tr('tab_farmer'))}</h2><p align='center'><img src='farmer' width='880'></p>")

    if not details:
        out.append("</body></html>")
        return ltr_dates(rtl_tables("".join(out))) if rtl else "".join(out)

    # per facility
    out.append(f"<h2>5. {escape(tr('rep_details'))}</h2>")
    for i, (f, r) in enumerate(items, 1):
        out.append(f"<h3>{i}. {escape(f.name)} — "
                   f"<span style='background:{LEVEL_COLORS[r.level] if is_ranked(f) else '#868e96'}'>&nbsp;{escape(level(r.level) if is_ranked(f) else tr('no_sources'))}&nbsp;</span></h3>")
        out.append("<p>" + escape(tr(
            "rep_fac_line", city=f.city or "—", type=enum(f.type), lat=f"{f.lat:.5f}", lon=f"{f.lon:.5f}",
            setting=enum(f.setting), security=enum(f.security), threat=enum(f.threat),
            incidents=tr("yes") if f.incidents else tr("no"))) + "<br>"
            + escape(tr("rep_fac_scores", ad=fmt_ad(r.aggregate_ad), cat=r.category or "—",
                        c=r.consequence, l=r.likelihood, s=r.score) if is_ranked(f) else tr("empty_unranked")) + "</p>")
        if f.sources:
            out.append("<table class='grid' width='100%' cellspacing='0' cellpadding='3'><tr>" + "".join(
                f"<th>{escape(tr(k))}</th>" for k in ("s_nuclide", "rep_act_ref", "s_ref_date", "rep_act_now",
                                                     "rep_d", "s_now", "col_cat", "s_form", "s_mobile",
                                                     "s_status", "s_serial")) + "</tr>")
            for s in f.sources:
                ad = source_ad(s)
                out.append("<tr>" + _cell(s.nuclide) + _cell(f"⁦{s.activity:g} {s.unit}⁩")
                           + _cell(s.ref_date.isoformat()) + _cell(f"{source_activity_tbq(s):.4g}")
                           + _cell(f"{get_nuclide(s.nuclide).d_value_tbq:g}") + _cell(fmt_ad(ad))
                           + _cell(category_for(ad)) + _cell(escape(enum(s.form)))
                           + _cell(tr("yes") if s.mobile else tr("no")) + _cell(escape(enum(s.status)))
                           + _cell(escape(s.serial or "—")) + "</tr>")
            out.append("</table>")
        pops = [f"{escape(pop_label(rad))}: {escape(fmt_pop(population_within(f.lat, f.lon, rad)))}"
                for rad in POP_RADII]
        out.append("<p class='small'>" + escape(tr("rep_pop")) + " " + " · ".join(pops) + "</p>")
        site_lines, near = sites_summary(f.lat, f.lon)
        out.append("<p class='small'>" + escape(tr("rep_sites")) + " " + escape(" · ".join(site_lines))
                   + "<br>" + escape(tr("rep_responders")) + " " + escape(" · ".join(near)) + "</p>")
        out.append("<p class='small'>" + escape(tr("rep_cordons")) + " " + " · ".join(
            escape(tr(f"cordon_{k}")) for k in CORDONS) + "</p>")

    visible = [ov for ov in (overlays or []) if ov.visible]
    if visible:
        from .overlay_dialog import shape_rows
        out.append(f"<h2>6. {escape(tr('rep_overlays'))}</h2>")
        facs = [f for f, _ in items]
        for ov in visible:
            out.append(f"<h3>{escape(ov.name)} ({escape(tr('ov_src_' + ov.source))})</h3>")
            out.append("<table class='grid' width='100%' cellspacing='0' cellpadding='3'><tr>"
                       + "".join(f"<th>{escape(tr(c))}</th>" for c in
                                 ("ov_col_area", "ov_col_kind", "ov_col_pop", "ov_col_sites", "ov_col_facilities"))
                       + "</tr>")
            for row in shape_rows(ov, facs):
                out.append("<tr>" + _cell(f"<b style='color:{QColor(row[5]).darker(150).name()}'>{escape(row[0])}</b>", side)
                           + "".join(_cell(escape(str(v))) for v in row[1:3])
                           + "".join(_cell(escape(str(v)), side) for v in row[3:5]) + "</tr>")
            out.append("</table>")
    n_method = 7 if visible else 6
    out.append(f"<h2>{n_method}. {escape(tr('act_method').replace('&', ''))}</h2>")
    if approval and approval.get("ref"):
        out.append("<p><b>" + escape(tr("rep_approved", ref=approval["ref"], date=approval.get("date", ""),
                                         by=approval.get("by", ""))) + "</b></p>")
    else:
        out.append(f"<p class='mark'>{escape(tr('rep_not_approved'))}</p>")
    out.append("<p>" + escape(tr("rep_weights", w=_weights_text(cfg))) + "</p>")
    method = tr("method_text")
    out.append(method[method.find("</h3>") + 5:] if "</h3>" in method else method)
    out.append(f"<p class='small'>{escape(tr('rep_disclaimer'))} {escape(tr('sites_osm_note'))}</p>")
    out.append(f"<p class='small' align='center'>{escape(tr('credit_status'))}</p>")
    out.append(f"<p class='mark' align='center'>{escape(tr('rep_marking'))}</p></body></html>")
    return ltr_dates(rtl_tables("".join(out))) if rtl else "".join(out)


def _weights_text(cfg: RiskConfig) -> str:
    return (f"C: cat {cfg.category_consequence} · setting {cfg.setting_modifier} · dispersible +{cfg.dispersible_modifier}"
            f" | L: security {cfg.security_base} · threat {cfg.threat_modifier} · mobile +{cfg.mobile_modifier}"
            f" · incidents +{cfg.incident_modifier} | thresholds {cfg.thresholds}")


def save_pdf(path: Path, items, cfg: RiskConfig, db_name: str, overlays=None, approval: dict | None = None) -> None:
    with theme.forced("light"):  # printed documents keep the light colours
        map_img, farmer_img = _render_images(items, cfg, overlays)
    writer = QPdfWriter(str(path))
    writer.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait,
                                     QMarginsF(14, 14, 14, 14), QPageLayout.Millimeter))
    writer.setResolution(150)
    writer.setTitle(tr("rep_title"))
    writer.setCreator(f"RadRiskMap {__version__}")
    doc = QTextDocument()
    _prepare(doc, map_img, farmer_img)
    doc.setHtml(build_html(items, cfg, db_name, overlays, approval))
    rect = writer.pageLayout().paintRectPixels(writer.resolution())
    doc.setPageSize(QSizeF(rect.width(), rect.height()))
    doc.print_(writer)
