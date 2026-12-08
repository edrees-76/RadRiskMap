"""Dashboard tab: summary cards and the list of follow-up alerts (click one to select the facility)."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (QFrame, QGridLayout, QGroupBox, QLabel, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from ..core.model import is_ranked
from ..core.risk import LEVEL_COLORS, LEVELS
from ..data_quality import summarize
from . import theme
from .i18n import enum, is_rtl, level, tr

APPROX_MARK = "Approximate location"
INSPECTION_DUE_DAYS = 365
LOCATION_DUE_DAYS = 30


class _ClickCard(QFrame):
    def __init__(self, on_click=None):
        super().__init__()
        self._on_click = on_click
        if on_click:
            self.setCursor(Qt.PointingHandCursor)
            self.setToolTip(tr("card_click_tip"))

    def mouseReleaseEvent(self, ev) -> None:
        if self._on_click and ev.button() == Qt.LeftButton:
            self._on_click()
        super().mouseReleaseEvent(ev)


def _card(title: str, value: str, color: str | None = None, on_click=None) -> QFrame:
    """Rounded figure card; ``color`` (a risk level) marks the top edge and the figure."""
    f = _ClickCard(on_click)
    f.setObjectName("Card")
    f.setAttribute(Qt.WA_StyledBackground, True)
    if color:
        figure = QColor(color).lighter(115) if theme.is_dark() else QColor(color).darker(135)
        f.setStyleSheet(f"#Card{{border-top:4px solid {color};}}")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(12, 10, 12, 10)
    v = QLabel(value)
    v.setObjectName("CardValue")
    font = v.font()
    font.setPointSize(font.pointSize() + 9)
    font.setBold(True)
    v.setFont(font)
    v.setAlignment(Qt.AlignCenter)
    if color:
        v.setStyleSheet(f"color:{figure.name()};")
    t = QLabel(title)
    t.setObjectName("CardTitle")
    t.setAlignment(Qt.AlignCenter)
    t.setWordWrap(True)
    lay.addWidget(v)
    lay.addWidget(t)
    return f


def alerts(window) -> list[tuple[str, int | None, str]]:
    """(group key, facility id or None, text) for everything that needs attention."""
    db = window.db
    today = date.today()
    out = []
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
        out.append(("al_emergency", inc["facility_id"],
                    f"{enum(inc['kind'])}: {inc['nuclide']} {inc['serial'] or '—'} — {inc['facility']}"
                    f" ({inc['discovered'].replace('T', ' ')})"))
    for f, r in window.items:
        if is_ranked(f) and r.level == "very_high":
            out.append(("al_very_high", f.id, f.name))
        disused = [s for s in f.sources if s.status == "disused"]
        if disused:
            out.append(("al_disused", f.id, tr("al_disused_n", name=f.name, n=len(disused))))
        if APPROX_MARK in (f.notes or ""):
            out.append(("al_approx", f.id, f.name))
        d = last_insp.get(f.id)
        if d is None:
            out.append(("al_never_inspected", f.id, f.name))
        elif f.id in plan_due and plan_due[f.id] <= today:
            out.append(("al_old_inspection", f.id, tr("al_plan_due", name=f.name, d=d, due=plan_due[f.id])))
        if f.id in open_due:
            late = open_due[f.id]
            out.append(("al_overdue", f.id, tr("al_due_n", name=f.name, n=len(late), d=min(a["due"] for a in late))))
        if f.id in waiting:
            out.append(("al_unverified", f.id, tr("al_unverified_n", name=f.name, n=waiting[f.id])))
        for s in f.sources:
            if s.mobile and s.status == "in_use":
                ts = last_loc.get((s.serial.strip(), s.nuclide))
                if ts is None or datetime.fromisoformat(ts).date() < today - timedelta(days=LOCATION_DUE_DAYS):
                    out.append(("al_mobile", f.id, tr("al_mobile_src", name=f.name, nuc=s.nuclide,
                                                       sn=s.serial or "—", d=(ts or "")[:10] or tr("al_none"))))
    from .settings_dialog import load_approval
    if not load_approval(db).get("ref"):
        out.append(("al_method", None, tr("rep_not_approved")))
    return out


class Dashboard(QWidget):
    facilityClicked = Signal(int)
    filterRequested = Signal(str)  # a card was clicked: show those facilities in the list
    GROUPS = ("al_emergency", "al_very_high", "al_overdue", "al_disused", "al_mobile", "al_never_inspected", "al_old_inspection",
              "al_unverified", "al_approx", "al_method")

    def __init__(self, window):
        super().__init__()
        self.window = window
        lay = QVBoxLayout(self)
        self.cards = QGridLayout()
        lay.addLayout(self.cards)
        self.quality_card = QGroupBox(tr("dq_title"))
        self.quality_card.setObjectName("data_quality_card")
        quality_layout = QGridLayout(self.quality_card)
        self.quality_values = {}
        for row, key in enumerate(("dq_approximate", "dq_assumed", "dq_inspections", "dq_old_sources")):
            label = QLabel(tr(key))
            label.setWordWrap(True)
            value = QLabel("0")
            value.setObjectName(key)
            value.setAccessibleName(tr(key))
            bold = value.font()
            bold.setBold(True)
            value.setFont(bold)
            value.setMinimumWidth(36)
            value.setAlignment(Qt.AlignCenter)
            # count first, then its description, both from the reading start (right in Arabic)
            quality_layout.addWidget(value, row, 0)
            quality_layout.addWidget(label, row, 1)
            self.quality_values[key] = value
        quality_layout.setColumnStretch(1, 1)
        if is_rtl():
            self.quality_card.setLayoutDirection(Qt.RightToLeft)
        lay.addWidget(self.quality_card)
        title = QLabel(tr("dash_alerts"))
        f = title.font()
        f.setBold(True)
        f.setPointSize(f.pointSize() + 2)
        title.setFont(f)
        lay.addWidget(title)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.itemActivated.connect(self._activated)
        self.tree.itemClicked.connect(self._activated)
        lay.addWidget(self.tree, 1)

    def refresh(self) -> None:
        while self.cards.count():
            w = self.cards.takeAt(0).widget()
            if w:
                w.hide()            # deleteLater only runs once control is back in the event loop
                w.setParent(None)
                w.deleteLater()
        items = self.window.items
        quality = summarize((f for f, _ in items), self.window.db.last_inspection_dates())
        for key, value in (("dq_approximate", quality.approximate_facilities),
                           ("dq_assumed", quality.assumed_facilities),
                           ("dq_inspections", quality.stale_inspection_facilities),
                           ("dq_old_sources", quality.old_sources)):
            self.quality_values[key].setText(str(value))
        for col, lv in enumerate(reversed(LEVELS)):
            n = sum(1 for f, r in items if is_ranked(f) and r.level == lv)
            self.cards.addWidget(_card(level(lv), str(n), LEVEL_COLORS[lv],
                                       lambda k=lv: self.filterRequested.emit(k)), 0, col)
        srcs = [s for f, _ in items for s in f.sources]
        from ..core.risk import category_for, source_ad
        cats = [category_for(source_ad(s)) for s in srcs]
        stats = [(tr("dash_facilities"), len(items), "all"), (tr("dash_sources"), len(srcs), "all"),
                 (tr("dash_cat12"), sum(1 for c in cats if c <= 2), "cat12"),
                 (tr("dash_disused"), sum(1 for s in srcs if s.status == "disused"), "disused"),
                 (tr("dash_mobile"), sum(1 for s in srcs if s.mobile), "mobile")]
        for col, (t, v, key) in enumerate(stats):
            self.cards.addWidget(_card(t, str(v), on_click=lambda k=key: self.filterRequested.emit(k)), 1, col)
        self.tree.clear()
        groups = {}
        for key, fid, text in alerts(self.window):
            groups.setdefault(key, []).append((fid, text))
        for key in self.GROUPS:
            rows = groups.get(key)
            if not rows:
                continue
            g = QTreeWidgetItem([f"{tr(key)}  ({len(rows)})"])
            font = QFont(g.font(0))
            font.setBold(True)
            g.setFont(0, font)
            if key in ("al_emergency", "al_very_high", "al_overdue"):
                g.setForeground(0, QBrush(QColor(theme.css("error"))))
            for fid, text in rows:
                it = QTreeWidgetItem([text])
                it.setData(0, Qt.UserRole, fid)
                g.addChild(it)
            self.tree.addTopLevelItem(g)
            g.setExpanded(key in ("al_very_high", "al_overdue", "al_method"))
        if not groups:
            self.tree.addTopLevelItem(QTreeWidgetItem([tr("dash_all_clear")]))

    def _activated(self, item, _col=0) -> None:
        fid = item.data(0, Qt.UserRole)
        if fid is not None:
            self.facilityClicked.emit(fid)
