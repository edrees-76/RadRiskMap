"""Suggested inspection plan window: which facility to inspect, by when and why."""
from __future__ import annotations

import json
from datetime import date, datetime
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QTextDocument
from PySide6.QtPrintSupport import QPrinter, QPrintPreviewDialog
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

from .. import __version__
from ..core.plan import PlanConfig, PlanItem, plan
from ..core.risk import LEVEL_COLORS
from . import theme
from .facility_details import PRINT_CSS, _a4, write_pdf
from .i18n import is_rtl, language, level, tr
from .widgets import ResizableDialog

PLAN_KEY = "inspection_plan"
LATE_COLOR = "#e03131"
SOON_COLOR = "#f59f00"

_T = {
    "en": {
        "title": "Suggested Inspection Plan", "show": "Show:", "p_late": "Due now and overdue",
        "p_30": "Due within 30 days", "p_90": "Due within 90 days", "p_365": "Due within a year", "p_all": "All facilities",
        "city": "City:", "all_cities": "All cities", "group": "Group by city (for planning trips)",
        "c_n": "#", "c_fac": "Facility", "c_city": "City", "c_level": "Level", "c_last": "Last inspection",
        "c_every": "Every", "c_due": "Due", "c_when": "When", "c_why": "Why",
        "months": "{n} months", "never": "never", "unranked": "no sources",
        "late": "{n} days late", "today": "due today", "left": "in {n} days",
        "r_incident": "open lost / stolen source incident", "r_never": "never inspected",
        "r_overdue_actions": "corrective actions overdue", "r_inadequate": "inadequate security",
        "r_partial": "partial security", "r_disused": "disused sources", "r_mobile": "mobile sources in use",
        "count": "{n} facilities · {late} due now or overdue · {soon} within 30 days",
        "b_map": "Show on Map", "b_insp": "Open Inspections", "b_print": "Print Plan", "b_pdf": "Save Plan as PDF",
        "denied": "You need the export permission to print or save the plan.",
        "note": "Intervals: very high {vh}, high {h}, medium {m}, low {l} months — proposed, to be approved by "
                "the technical committee with the weights (Administration › Settings).",
        "p_title": "Suggested inspection plan — {what}", "p_date": "Situation on {d}",
    },
    "ar": {
        "title": "خطة التفتيش المقترحة", "show": "عرض:", "p_late": "المستحقة الآن والمتأخرة",
        "p_30": "المستحقة خلال 30 يوماً", "p_90": "المستحقة خلال 90 يوماً", "p_365": "المستحقة خلال سنة",
        "p_all": "كل المنشآت",
        "city": "المدينة:", "all_cities": "كل المدن", "group": "تجميع حسب المدينة (لتخطيط الرحلات)",
        "c_n": "#", "c_fac": "المنشأة", "c_city": "المدينة", "c_level": "المستوى", "c_last": "آخر تفتيش",
        "c_every": "كل", "c_due": "الموعد", "c_when": "متى", "c_why": "السبب",
        "months": "{n} شهراً", "never": "أبداً", "unranked": "بلا مصادر",
        "late": "متأخر {n} يوماً", "today": "مستحق اليوم", "left": "بعد {n} يوماً",
        "r_incident": "حادثة مصدر مفقود / مسروق مفتوحة", "r_never": "لم تُفتَّش أبداً",
        "r_overdue_actions": "إجراءات تصحيحية متأخرة", "r_inadequate": "تأمين غير كافٍ",
        "r_partial": "تأمين جزئي", "r_disused": "مصادر مهملة", "r_mobile": "مصادر متنقلة قيد الاستخدام",
        "count": "{n} منشأة · {late} مستحقة الآن أو متأخرة · {soon} خلال 30 يوماً",
        "b_map": "عرض على الخريطة", "b_insp": "فتح سجل التفتيش", "b_print": "طباعة الخطة",
        "b_pdf": "حفظ الخطة PDF",
        "denied": "تحتاج صلاحية التصدير لطباعة الخطة أو حفظها.",
        "note": "المدد: مرتفع جداً {vh}، مرتفع {h}، متوسط {m}، منخفض {l} شهراً — مقترحة، تعتمدها اللجنة الفنية مع "
                "الأوزان (الإدارة ← الإعدادات).",
        "p_title": "خطة التفتيش المقترحة — {what}", "p_date": "الوضع في {d}",
    },
}


def t(key: str, **kw) -> str:
    v = _T.get(language(), _T["en"]).get(key, _T["en"][key])
    return v.format(**kw) if kw else v


def load_plan_config(db) -> PlanConfig:
    return PlanConfig.from_json(db.get_setting(PLAN_KEY))


def current_plan(window, today: date | None = None) -> list[PlanItem]:
    """The plan for the register as it is now."""
    from .actions_dialogs import is_overdue
    today = today or date.today()
    db = window.db
    late = {a["facility_id"] for a in db.actions() if is_overdue(a, today)}
    incidents = {i["facility_id"] for i in db.incidents(open_only=True)}
    return plan(window.items, db.last_inspection_dates(), load_plan_config(db), today,
                overdue_action_facilities=late, incident_facilities=incidents)


def when_text(p: PlanItem, today: date) -> str:
    d = p.days_late(today)
    return t("late", n=d) if d > 0 else t("today") if d == 0 else t("left", n=-d)


def reasons_text(p: PlanItem) -> str:
    return "، ".join(t(f"r_{r}") for r in p.reasons) if is_rtl() else ", ".join(t(f"r_{r}") for r in p.reasons)


class PlanDialog(ResizableDialog):
    COLS = ("c_n", "c_fac", "c_city", "c_level", "c_last", "c_every", "c_due", "c_when", "c_why")
    PERIODS = (("p_late", 0), ("p_30", 30), ("p_90", 90), ("p_365", 365), ("p_all", None))

    def __init__(self, window):
        super().__init__(window)
        self.win = window
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(t("title"))
        self.resize(1250, 650)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel(t("show")))
        self.period = QComboBox()
        for key, days in self.PERIODS:
            self.period.addItem(t(key), days)
        self.period.setCurrentIndex(2)  # within 90 days
        top.addWidget(self.period)
        top.addWidget(QLabel(t("city")))
        self.city = QComboBox()
        self.city.addItem(t("all_cities"), "")
        for c in sorted({f.city for f, _ in window.items if f.city}):
            self.city.addItem(c, c)
        top.addWidget(self.city)
        self.group = QCheckBox(t("group"))
        top.addWidget(self.group)
        top.addStretch()
        lay.addLayout(top)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels([t(c) for c in self.COLS])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.doubleClicked.connect(lambda _: self.open_inspections())
        lay.addWidget(self.table, 1)
        self.count = QLabel()
        lay.addWidget(self.count)
        cfg = load_plan_config(window.db)
        note = QLabel(t("note", vh=cfg.months["very_high"], h=cfg.months["high"], m=cfg.months["medium"],
                        l=cfg.months["low"]))
        note.setWordWrap(True)
        note.setStyleSheet(f"color:{theme.css('muted')};")
        lay.addWidget(note)
        row = QHBoxLayout()
        self.b_map = QPushButton(t("b_map"))
        self.b_map.clicked.connect(self.show_on_map)
        self.b_insp = QPushButton(t("b_insp"))
        self.b_insp.clicked.connect(self.open_inspections)
        row.addWidget(self.b_map)
        row.addWidget(self.b_insp)
        row.addStretch()
        self.b_print = QPushButton(t("b_print"))
        self.b_pdf = QPushButton(t("b_pdf"))
        self.b_print.clicked.connect(self.print_plan)
        self.b_pdf.clicked.connect(lambda: self.save_pdf())
        for b in (self.b_print, self.b_pdf):
            b.setEnabled(window.can("export"))
            b.setToolTip("" if window.can("export") else t("denied"))
            row.addWidget(b)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.button(QDialogButtonBox.Close).setText(tr("btn_close"))
        bb.rejected.connect(self.close)
        row.addWidget(bb)
        lay.addLayout(row)
        for w in (self.period, self.city):
            w.currentIndexChanged.connect(lambda _: self.fill())
        self.group.toggled.connect(lambda _: self.fill())
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.fill()

    def fill(self, keep: int | None = None) -> None:
        self.today = date.today()
        everything = current_plan(self.win, self.today)
        days = self.period.currentData()
        city = self.city.currentData()
        rows = [p for p in everything
                if (days is None or p.days_late(self.today) >= -days) and (not city or p.city == city)]
        if self.group.isChecked():
            rows.sort(key=lambda p: (p.city or "~", p.due))
        self.rows = rows
        self.table.setRowCount(len(rows))
        for r, p in enumerate(rows):
            late = p.days_late(self.today)
            vals = (str(r + 1), p.name, p.city or "—", level(p.level) if p.level else t("unranked"),
                    p.last.isoformat() if p.last else t("never"), t("months", n=p.months), p.due.isoformat(),
                    when_text(p, self.today), reasons_text(p) or "—")
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                it.setData(Qt.UserRole, p.facility_id)
                if c == 3 and p.level:
                    it.setBackground(QBrush(QColor(LEVEL_COLORS[p.level])))
                    it.setForeground(QBrush(QColor("#111111")))
                if c == 7 and late >= -30:
                    it.setBackground(QBrush(QColor(LATE_COLOR if late >= 0 else SOON_COLOR)))
                    it.setForeground(QBrush(QColor("#ffffff" if late >= 0 else "#111111")))
                self.table.setItem(r, c, it)
        self.count.setText(t("count", n=len(rows), late=sum(p.days_late(self.today) >= 0 for p in rows),
                             soon=sum(-30 <= p.days_late(self.today) < 0 for p in rows)))
        target = next((i for i, p in enumerate(rows) if p.facility_id == keep), 0 if rows else -1)
        if target >= 0:
            self.table.setCurrentCell(target, 0)
        self._update_buttons()

    def current(self) -> PlanItem | None:
        r = self.table.currentRow()
        return self.rows[r] if 0 <= r < len(self.rows) else None

    def _update_buttons(self) -> None:
        self.b_insp.setEnabled(self.current() is not None)
        self.b_map.setEnabled(bool(self.rows))

    def show_on_map(self) -> None:
        """Ring the listed facilities on the map (cleared when the plan window closes)."""
        self.win.map.set_due([p.facility_id for p in self.rows])
        self.win.tabs.setCurrentWidget(self.win.map)
        p = self.current()
        if p is not None:
            self.win.select_facility(p.facility_id, center=True)

    def open_inspections(self) -> None:
        p = self.current()
        if p is None:
            return
        from .history_dialogs import InspectionDialog
        InspectionDialog(self.win, p.facility_id).exec()
        self.win.refresh(select_id=p.facility_id)
        self.fill(keep=p.facility_id)

    def closeEvent(self, ev):  # noqa: N802
        self.win.map.set_due([])
        super().closeEvent(ev)

    # ---- printing (no coordinates; export permission and audit)
    def document(self) -> QTextDocument:
        user = self.win.session.user
        by = tr("print_by", name=escape(user.display or user.username), when=datetime.now().strftime("%Y-%m-%d %H:%M"))
        # Qt lays table columns out left to right even in an RTL block: reverse them for Arabic
        order = (lambda cells: cells[::-1]) if is_rtl() else list
        head = "".join(order([f"<th>{t(c)}</th>" for c in self.COLS]))
        body = []
        last_city = None
        for r, p in enumerate(self.rows):
            if self.group.isChecked() and p.city != last_city:
                last_city = p.city
                body.append(f"<tr><td colspan='{len(self.COLS)}'><b>{escape(p.city or '—')}</b></td></tr>")
            vals = (str(r + 1), p.name, p.city or "—", level(p.level) if p.level else t("unranked"),
                    p.last.isoformat() if p.last else t("never"), t("months", n=p.months), p.due.isoformat(),
                    when_text(p, self.today), reasons_text(p) or "—")
            body.append("<tr>" + "".join(order([f"<td{' nowrap' if c in (4, 6) else ''}>{escape(v)}</td>"
                                                for c, v in enumerate(vals)])) + "</tr>")
        html = (f"<p class='mark'>{tr('print_marking')}</p>"
                f"<p class='small'>{by} · {escape(self.win.db.path.name)} · RadRiskMap {__version__}</p><hr>"
                f"<h2>{t('p_title', what=escape(self.period.currentText()))}</h2>"
                f"<p>{t('p_date', d=self.today.isoformat())}<br>{escape(self.count.text())}</p>"
                f"<table width='100%' border='1' cellspacing='0' cellpadding='3'><tr>{head}</tr>{''.join(body)}"
                "</table>")
        if is_rtl():
            html = f"<div dir='rtl'>{html}</div>"
        doc = QTextDocument()
        doc.setDefaultStyleSheet(PRINT_CSS)
        with theme.forced("light"):
            doc.setHtml(f"<html><body>{html}</body></html>")
        return doc

    def _log(self, action: str, target: str) -> None:
        self.win.db.log(action, target, json.dumps({"period": self.period.currentData(),
                                                    "city": self.city.currentData(), "rows": len(self.rows)},
                                                   ensure_ascii=False))

    def print_plan(self) -> None:
        if not self.win.can("export"):
            return
        doc = self.document()
        printer = QPrinter(QPrinter.HighResolution)
        printer.setPageLayout(_a4(landscape=True))
        preview = QPrintPreviewDialog(printer, self)
        preview.setWindowTitle(t("b_print"))
        preview.paintRequested.connect(doc.print_)
        if preview.exec() == QDialog.Accepted:
            self._log("plan_print", printer.printerName() or "printer")

    def save_pdf(self, path: Path | None = None) -> None:
        if not self.win.can("export"):
            return
        if path is None:
            p, _ = QFileDialog.getSaveFileName(self, t("b_pdf"), str(self.win.db.path.with_name("inspection_plan.pdf")),
                                               "PDF (*.pdf)")
            if not p:
                return
            path = Path(p)
        try:
            write_pdf(self.document(), path, t("title"), landscape=True)
        except OSError as e:
            QMessageBox.critical(self, t("b_pdf"), tr("export_failed", err=e))
            return
        self._log("plan_pdf", path.name)
