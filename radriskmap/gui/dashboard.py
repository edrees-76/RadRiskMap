"""Home page: facilities by risk level, what needs follow-up, a small map and the register figures."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFrame, QHBoxLayout, QHeaderView, QLabel, QSizePolicy,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import geo
from ..core.model import is_ranked
from ..core.risk import LEVEL_COLORS, LEVELS
from ..data_quality import summarize
from . import risk_gauge, theme
from .i18n import enum, is_rtl, language, level, ltr_dates, tr
from .widgets import bulk_fill

APPROX_MARK = "Approximate location"
INSPECTION_DUE_DAYS = 365
LOCATION_DUE_DAYS = 30


class _ClickFrame(QFrame):
    """Frame that works as a button (mouse, Enter and Space) when it has an action."""

    def __init__(self, on_click=None, name: str = "StatRow"):
        super().__init__()
        self._on_click = on_click
        self.setObjectName(name)
        self.setAttribute(Qt.WA_StyledBackground, True)
        if on_click:
            self.setCursor(Qt.PointingHandCursor)
            self.setFocusPolicy(Qt.TabFocus)
            self.setToolTip(tr("card_click_tip"))

    def mouseReleaseEvent(self, ev) -> None:
        if self._on_click and ev.button() == Qt.LeftButton and self.rect().contains(ev.position().toPoint()):
            self._on_click()
        super().mouseReleaseEvent(ev)

    def keyPressEvent(self, ev) -> None:
        if self._on_click and ev.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self._on_click()
        else:
            super().keyPressEvent(ev)


@dataclass
class FollowUp:
    """One thing that needs attention; ``facility_id`` is None for the program itself."""

    key: str
    facility_id: int | None
    text: str
    name: str = ""
    n: int = 1
    due: str = ""   # ISO date it was due on
    last: str = ""  # ISO date of the last inspection


def follow_ups(window) -> list[FollowUp]:
    """Everything that needs attention."""
    db = window.db
    today = date.today()
    out: list[FollowUp] = []
    last_insp = db.last_inspection_dates()
    from .actions_dialogs import is_overdue
    open_due: dict[int, list] = {}
    waiting: dict[int, int] = {}
    for a in db.actions():
        if is_overdue(a, today):
            open_due.setdefault(a["facility_id"], []).append(a)
        elif a["status"] == "done":
            waiting[a["facility_id"]] = waiting.get(a["facility_id"], 0) + 1
    last_loc = {}
    for r in db.last_locations():
        last_loc[(r["serial"], r["nuclide"])] = r["ts"]
    from .plan_dialog import current_plan
    plan_due = {p.facility_id: p.due for p in current_plan(window, today)}
    for inc in db.incidents(open_only=True):
        out.append(FollowUp("al_emergency", inc["facility_id"],
                            f"{enum(inc['kind'])}: {inc['nuclide']} {inc['serial'] or '—'} — {inc['facility']}"
                            f" ({inc['discovered'].replace('T', ' ')})", inc["facility"]))
    for f, r in window.items:
        if is_ranked(f) and r.level == "very_high":
            out.append(FollowUp("al_very_high", f.id, f.name, f.name))
        disused = [s for s in f.sources if s.status == "disused"]
        if disused:
            out.append(FollowUp("al_disused", f.id, tr("al_disused_n", name=f.name, n=len(disused)), f.name, len(disused)))
        if APPROX_MARK in (f.notes or ""):
            out.append(FollowUp("al_approx", f.id, f.name, f.name))
        d = last_insp.get(f.id)
        if d is None:
            out.append(FollowUp("al_never_inspected", f.id, f.name, f.name))
        elif f.id in plan_due and plan_due[f.id] <= today:
            out.append(FollowUp("al_old_inspection", f.id, tr("al_plan_due", name=f.name, d=d, due=plan_due[f.id]),
                                f.name, due=str(plan_due[f.id]), last=str(d)))
        if f.id in open_due:
            late = open_due[f.id]
            since = min(a["due"] for a in late)
            out.append(FollowUp("al_overdue", f.id, tr("al_due_n", name=f.name, n=len(late), d=since), f.name,
                                len(late), due=since))
        if f.id in waiting:
            out.append(FollowUp("al_unverified", f.id, tr("al_unverified_n", name=f.name, n=waiting[f.id]), f.name,
                                waiting[f.id]))
        for s in f.sources:
            if s.mobile and s.status == "in_use":
                ts = last_loc.get((s.serial.strip(), s.nuclide))
                if ts is None or datetime.fromisoformat(ts).date() < today - timedelta(days=LOCATION_DUE_DAYS):
                    out.append(FollowUp("al_mobile", f.id, tr("al_mobile_src", name=f.name, nuc=s.nuclide,
                                                              sn=s.serial or "—", d=(ts or "")[:10] or tr("al_none")),
                                        f.name))
    from .settings_dialog import load_approval
    if not load_approval(db).get("ref"):
        out.append(FollowUp("al_method", None, tr("rep_not_approved")))
    return out


def alerts(window) -> list[tuple[str, int | None, str]]:
    """(group key, facility id or None, text) for everything that needs attention."""
    return [(a.key, a.facility_id, a.text) for a in follow_ups(window)]


class LevelBar(QWidget):
    """Share of the facilities at each risk level, very high first on the reading side."""

    def __init__(self):
        super().__init__()
        self.counts: dict[str, int] = {}
        self.setFixedHeight(12)

    def set_counts(self, counts: dict[str, int]) -> None:
        self.counts = counts
        self.update()

    def paintEvent(self, ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        shown = [(lv, n) for lv, n in self.counts.items() if n]
        if not shown:
            p.setBrush(theme.color("gauge_off"))
            p.drawRoundedRect(QRectF(self.rect()), 3, 3)
            return
        gap = 3
        unit = (self.width() - gap * (len(shown) - 1)) / sum(n for _, n in shown)
        x = 0.0
        for lv, n in shown:
            w = unit * n
            left = self.width() - x - w if self.layoutDirection() == Qt.RightToLeft else x
            p.setBrush(QColor(LEVEL_COLORS[lv]))
            p.drawRoundedRect(QRectF(left, 0, w, self.height()), 3, 3)
            x += w + gap


class MiniMap(_ClickFrame):
    """The country with its facilities coloured by level; a click opens the map page."""

    def __init__(self, on_click):
        super().__init__(on_click, "MiniMap")
        self.setToolTip(tr("home_map_tip"))
        self.setAccessibleName(tr("nav_map"))
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.items: list = []

    def set_items(self, items) -> None:
        self.items = items
        self.update()

    def paintEvent(self, ev) -> None:
        from .map_view import project
        super().paintEvent(ev)
        rings = [QPolygonF([project(lat, lon) for lon, lat in ring]) for ring in geo.outline()]
        bounds = QRectF()
        for ring in rings:
            bounds = bounds.united(ring.boundingRect())
        area = QRectF(self.rect()).adjusted(14, 14, -14, -14)
        k = min(area.width() / bounds.width(), area.height() / bounds.height())
        shift = area.center() - bounds.center() * k

        def at(lat: float, lon: float) -> QPointF:
            return project(lat, lon) * k + shift

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(theme.color("border"), 1))
        p.setBrush(theme.color("land"))
        for ring in rings:
            p.drawPolygon(QPolygonF([q * k + shift for q in ring]))
        points = [(at(f.lat, f.lon), r.level if is_ranked(f) else "") for f, r in self.items]
        font = QFont(self.font())
        font.setPointSizeF(font.pointSizeF() * 0.8)
        p.setFont(font)
        fm = QFontMetricsF(font)
        taken = [QRectF(q.x() - 7, q.y() - 7, 14, 14) for q, _ in points]
        cities = [(place, at(place.lat, place.lon)) for place in geo.places() if place.rank == 1]
        taken += [QRectF(q.x() - 2, q.y() - 2, 4, 4) for _, q in cities]
        for place, q in cities:
            text = place.name(language())
            w, h = fm.horizontalAdvance(text), fm.height()
            for x in (q.x() + 7, q.x() - 7 - w):
                box = QRectF(x, q.y() - h / 2, w, h)
                if QRectF(self.rect()).contains(box) and not any(box.intersects(t) for t in taken):
                    p.setPen(Qt.NoPen)
                    p.setBrush(theme.color("city_dot"))
                    p.drawEllipse(q, 2, 2)
                    p.setPen(theme.color("text2"))
                    p.drawText(box, Qt.AlignCenter, text)
                    taken.append(box)
                    break
        for q, lv in reversed(points):  # the highest risk on top
            p.setPen(QPen(theme.color("surface"), 1.5))
            p.setBrush(QColor(LEVEL_COLORS[lv] if lv else "#868e96"))
            p.drawEllipse(q, 5.5, 5.5)


def _heading(text: str) -> QLabel:
    h = QLabel(text)
    h.setObjectName("Heading")
    return h


class Dashboard(QWidget):
    facilityClicked = Signal(int)
    filterRequested = Signal(str)  # a figure was clicked: show those facilities in the list
    mapRequested = Signal()
    # most urgent first; the very-high level comes last, its own column already shows it
    GROUPS = ("al_emergency", "al_overdue", "al_old_inspection", "al_never_inspected", "al_disused", "al_mobile",
              "al_unverified", "al_approx", "al_very_high")
    COLS = ("col_name", "home_reason", "home_due", "home_risk")

    def __init__(self, window):
        super().__init__()
        self.window = window
        self.setObjectName("Page")
        self.setAttribute(Qt.WA_StyledBackground, True)
        page = QHBoxLayout(self)
        page.setContentsMargins(16, 16, 16, 16)
        page.setSpacing(16)
        main, side = QVBoxLayout(), QVBoxLayout()
        for lay in (main, side):
            lay.setSpacing(16)
        page.addLayout(main, 2)
        page.addLayout(side, 1)

        card, lay = self._section()
        top = QHBoxLayout()
        top.addWidget(_heading(tr("home_levels")))
        top.addStretch(1)
        self.total = QLabel()
        self.total.setObjectName("CardTitle")
        top.addWidget(self.total)
        lay.addLayout(top)
        self.bar = LevelBar()
        lay.addWidget(self.bar)
        cells = QHBoxLayout()
        cells.setSpacing(4)
        self.level_values: dict[str, QLabel] = {}
        for lv in reversed(LEVELS):
            cell = _ClickFrame(lambda k=lv: self.filterRequested.emit(k))
            cl = QVBoxLayout(cell)
            cl.setContentsMargins(8, 4, 8, 6)
            cl.setSpacing(0)
            value = QLabel("0")
            value.setObjectName("CardValue")
            # a label aligns a bare number by the number itself (left), not by the window
            value.setAlignment(Qt.AlignVCenter | Qt.AlignAbsolute | (Qt.AlignRight if is_rtl() else Qt.AlignLeft))
            cl.addWidget(value)
            cl.addWidget(QLabel(risk_gauge.gauge_html(lv)))
            cells.addWidget(cell, 1)
            self.level_values[lv] = value
        lay.addLayout(cells)
        main.addWidget(card)

        card, lay = self._section()
        top = QHBoxLayout()
        top.addWidget(_heading(tr("dash_alerts")))
        top.addStretch(1)
        self.reason = QComboBox()
        self.reason.setAccessibleName(tr("home_reason_name"))
        self.reason.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.reason.currentIndexChanged.connect(lambda _: self._fill())
        top.addWidget(self.reason)
        lay.addLayout(top)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setObjectName("Plain")
        self.table.setHorizontalHeaderLabels([tr(c) for c in self.COLS])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignLeading | Qt.AlignVCenter)
        header.setHighlightSections(False)
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.table.verticalHeader().setDefaultSectionSize(round(40 * theme.scale() / 100))
        risk_gauge.install(self.table)
        self.table.itemClicked.connect(self._activated)
        self.table.itemActivated.connect(self._activated)
        lay.addWidget(self.table, 1)
        self.clear_label = QLabel(tr("dash_all_clear"))
        self.clear_label.setObjectName("CardTitle")
        self.clear_label.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.clear_label, 1)
        main.addWidget(card, 1)

        self.mini_map = MiniMap(self.mapRequested.emit)
        side.addWidget(self.mini_map, 1)
        self.quality_card, lay = self._section()
        self.quality_heading = _heading(tr("home_register"))
        lay.addWidget(self.quality_heading)
        lay.setSpacing(0)
        self.values: dict[str, QLabel] = {}
        for key, text, filt in (("facilities", "dash_facilities", "all"), ("sources", "dash_sources", ""),
                                ("cat12", "dash_cat12", "cat12"), ("disused", "dash_disused", "disused"),
                                ("mobile", "dash_mobile", "mobile")):
            self.values[key] = self._row(lay, tr(text), filt)
        self.quality_values: dict[str, QLabel] = {}
        for key in ("dq_approximate", "dq_assumed", "dq_inspections", "dq_old_sources"):
            value = self._row(lay, tr(key.replace("dq_", "dqs_")), tip=tr(key))
            value.setAccessibleName(tr(key))
            self.quality_values[key] = value
        self.values["weights"] = self._row(lay, tr("home_weights"))
        side.addWidget(self.quality_card)
        self._rows: list[tuple[int | None, str, list[FollowUp]]] = []

    @staticmethod
    def _section() -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("Card")
        card.setAttribute(Qt.WA_StyledBackground, True)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(10)
        return card, lay

    def _row(self, lay: QVBoxLayout, text: str, filt: str = "", tip: str = "") -> QLabel:
        row = _ClickFrame((lambda: self.filterRequested.emit(filt)) if filt else None)
        if tip:
            row.setToolTip(tip)
        rl = QHBoxLayout(row)
        rl.setContentsMargins(6, 4, 6, 4)
        label = QLabel(text)
        label.setObjectName("CardTitle")
        value = QLabel("0")
        bold = value.font()
        bold.setWeight(QFont.DemiBold)
        value.setFont(bold)
        rl.addWidget(label, 1)
        rl.addWidget(value)
        row.setAccessibleName(text)
        lay.addWidget(row)
        return value

    # ------------------------------------------------------------ data
    def refresh(self) -> None:
        from ..core.risk import category_for, source_ad
        items = self.window.items
        quality = summarize((f for f, _ in items), self.window.db.last_inspection_dates())
        for key, n in (("dq_approximate", quality.approximate_facilities), ("dq_assumed", quality.assumed_facilities),
                       ("dq_inspections", quality.stale_inspection_facilities), ("dq_old_sources", quality.old_sources)):
            self.quality_values[key].setText(str(n))
        late = self.quality_values["dq_inspections"]
        late.setStyleSheet(f"color:{theme.css('tone_danger')};" if quality.stale_inspection_facilities else "")
        counts = {lv: sum(1 for f, r in items if is_ranked(f) and r.level == lv) for lv in reversed(LEVELS)}
        self.bar.set_counts(counts)
        self.bar.setAccessibleName(", ".join(f"{level(lv)} {n}" for lv, n in counts.items()))
        for lv, n in counts.items():
            self.level_values[lv].setText(str(n))
        self.total.setText(tr("home_total", n=len(items)))
        srcs = [s for f, _ in items for s in f.sources]
        for key, n in (("facilities", len(items)), ("sources", len(srcs)),
                       ("cat12", sum(1 for s in srcs if category_for(source_ad(s)) <= 2)),
                       ("disused", sum(1 for s in srcs if s.status == "disused")),
                       ("mobile", sum(1 for s in srcs if s.mobile))):
            self.values[key].setText(str(n))
        self.mini_map.set_items(items)

        found = follow_ups(self.window)
        approved = all(a.key != "al_method" for a in found)
        self.values["weights"].setText(tr("home_weights_yes" if approved else "home_weights_no"))
        grouped: dict[object, list[FollowUp]] = {}
        for a in found:
            if a.key in self.GROUPS:
                grouped.setdefault(a.facility_id if a.facility_id is not None else a.name, []).append(a)
        rank = {f.id: n for n, (f, _) in enumerate(items)}
        self._rows = []
        for group in grouped.values():
            group.sort(key=lambda a: self.GROUPS.index(a.key))
            self._rows.append((group[0].facility_id, group[0].name, group))
        # emergencies, then late actions, then by risk
        self._rows.sort(key=lambda r: (min(self.GROUPS.index(r[2][0].key), 2), rank.get(r[0], -1)))
        self._fill_reasons()
        self._fill()

    def _fill_reasons(self) -> None:
        keep = self.reason.currentData()
        self.reason.blockSignals(True)
        self.reason.clear()
        self.reason.addItem(f"{tr('home_all_reasons')} ({len(self._rows)})", None)
        for key in self.GROUPS:
            n = sum(1 for _, _, group in self._rows if any(a.key == key for a in group))
            if n:
                self.reason.addItem(f"{tr(key)} ({n})", key)
        self.reason.setCurrentIndex(max(0, self.reason.findData(keep) if keep else 0))
        self.reason.blockSignals(False)

    @staticmethod
    def _reasons(group: list[FollowUp]) -> str:
        """Short reasons, one per kind, most urgent first."""
        parts = {}
        for a in group:
            n, _ = parts.get(a.key, (0, a))
            parts[a.key] = (n + a.n, a)
        if len(parts) > 1:
            parts.pop("al_very_high", None)  # the risk column says it
        return " · ".join(tr(k.replace("al_", "rs_"), n=n, d=a.last) for k, (n, a) in parts.items())

    @staticmethod
    def _due(group: list[FollowUp]) -> tuple[str, str]:
        """(text, tone) of the most urgent date."""
        for a in group:
            if a.key == "al_emergency":
                return tr("home_now"), "danger"
            if a.due:
                return tr("home_since", d=a.due), "danger" if a.key == "al_overdue" else "warn"
            if a.key in ("al_never_inspected", "al_mobile"):
                return tr("home_due_now"), "neutral"
        return "—", ""

    def _fill(self) -> None:
        key = self.reason.currentData()
        rows = [r for r in self._rows if key is None or any(a.key == key for a in r[2])]
        with bulk_fill(self.table):
            self.table.setRowCount(len(rows))
            for r, (fid, name, group) in enumerate(rows):
                found = self.window._find(fid)
                ranked = bool(found) and is_ranked(found[0])
                due, tone = self._due(group)
                cells = (name, self._reasons(group), due, level(found[1].level) if ranked else "—")
                tip = "\n".join([*(ltr_dates(f"{tr(a.key)}: {a.text}") for a in group), "", tr("home_row_tip")])
                for c, text in enumerate(cells):
                    it = QTableWidgetItem(ltr_dates(text))
                    it.setData(Qt.UserRole, fid)
                    it.setToolTip(tip)
                    if c == 0:
                        bold = QFont(self.table.font())
                        bold.setWeight(QFont.DemiBold)
                        it.setFont(bold)
                    elif c == 2 and tone:
                        risk_gauge.set_tone(it, tone)
                    elif c == 3 and ranked:
                        risk_gauge.set_level(it, found[1].level)
                    self.table.setItem(r, c, it)
        self.table.setVisible(bool(self._rows))
        self.clear_label.setVisible(not self._rows)

    def _activated(self, item) -> None:
        fid = item.data(Qt.UserRole)
        if fid is not None:
            self.facilityClicked.emit(fid)
