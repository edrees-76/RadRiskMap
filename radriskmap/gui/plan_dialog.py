"""Suggested inspection plan page: which facility to inspect, by when and why."""
from __future__ import annotations

import json
from datetime import date, datetime
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextDocument
from PySide6.QtPrintSupport import QPrinter, QPrintPreviewDialog
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog,
                               QMessageBox, QPushButton, QTableWidgetItem)

from .. import __version__
from ..core.plan import PlanConfig, PlanItem, plan
from ..core.model import PENDING_ACTION
from . import facility_panel, risk_gauge, theme
from .facility_details import PRINT_CSS, _a4, write_pdf
from .i18n import enum, is_rtl, language, level, rtl_html, tr
from .pages import Page, Segments, SidePanel, muted_label, plain_table, strong
from .widgets import bulk_fill

PLAN_KEY = "inspection_plan"

_T = {
    "en": {
        "title": "Suggested Inspection Plan", "show": "Show:", "p_late": "Due now and overdue",
        "p_30": "Due within 30 days", "p_90": "Due within 90 days", "p_365": "Due within a year", "p_all": "All facilities",
        "city": "City:", "all_cities": "All cities", "group": "Group by city (for planning trips)",
        "c_n": "#", "c_fac": "Facility", "c_city": "City", "c_level": "Level", "c_last": "Last inspection",
        "c_every": "Every", "c_due": "Due", "c_when": "When", "c_why": "Why",
        "months": "{n} months", "days": "{n} days", "never": "never", "unranked": "no sources",
        "late": "{n} late", "today": "due today", "left": "in {n}",
        "p_late_short": "Due", "p_30_short": "30 days", "p_90_short": "90 days", "p_365_short": "1 year",
        "p_all_short": "All", "group_short": "By city", "b_print_short": "Print", "b_pdf_short": "Save PDF",
        "b_map_tip": "Ring the listed facilities on the map", "empty": "No facility is due in this period.",
        "side_why": "Why it is on the list", "side_routine": "Its regular inspection interval",
        "side_actions": "Open corrective actions",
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
        "months": "{n} شهراً", "months_1": "شهر", "months_2": "شهرين", "months_few": "{n} أشهر",
        "months_hundred": "{n} شهر", "days": "{n} يوماً", "days_1": "يوم", "days_2": "يومين", "days_few": "{n} أيام",
        "days_hundred": "{n} يوم", "never": "أبداً", "unranked": "بلا مصادر",
        "late": "متأخر {n}", "today": "مستحق اليوم", "left": "بعد {n}",
        "p_late_short": "المستحقة", "p_30_short": "30 يوماً", "p_90_short": "90 يوماً", "p_365_short": "سنة",
        "p_all_short": "الكل", "group_short": "حسب المدينة", "b_print_short": "طباعة",
        "b_pdf_short": "حفظ PDF", "b_map_tip": "إحاطة المنشآت المعروضة بدوائر على الخريطة",
        "empty": "لا توجد منشأة مستحقة في هذه المدة.",
        "side_why": "سبب إدراجها", "side_routine": "مدة التفتيش الدورية", "side_actions": "إجراءات تصحيحية مفتوحة",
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
    return t("late", n=days_text(d)) if d > 0 else t("today") if d == 0 else t("left", n=days_text(-d))


def _counted(n: int, unit: str) -> str:
    """A number with its unit; Arabic has its own forms for 1, 2, 3-10, 11-99 and the round hundreds."""
    if not is_rtl():
        return t(unit, n=n)
    form = (f"_{n}" if n in (1, 2) else "_few" if 3 <= n % 100 <= 10 else "" if n % 100 > 10 else "_hundred")
    return _T["ar"][unit + form].format(n=n)


def days_text(n: int) -> str:
    return _counted(n, "days")


def months_text(n: int) -> str:
    return _counted(n, "months")


def reasons_text(p: PlanItem) -> str:
    return "، ".join(t(f"r_{r}") for r in p.reasons) if is_rtl() else ", ".join(t(f"r_{r}") for r in p.reasons)


class PlanPage(Page):
    COLS = ("c_n", "c_fac", "c_city", "c_level", "c_last", "c_every", "c_due", "c_when", "c_why")
    PERIODS = (("p_late", 0), ("p_30", 30), ("p_90", 90), ("p_365", 365), ("p_all", None))

    def __init__(self, window):
        super().__init__(window)
        self.period = Segments(t("show").rstrip(":"))
        for key, days in self.PERIODS:
            self.period.add(t(f"{key}_short"), t(key), days)
        self.period.setCurrentIndex(2)  # within 90 days
        self.head.addWidget(self.period)
        self.city = QComboBox()
        self.city.setAccessibleName(t("city").rstrip(":"))
        self.city.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.city.setMinimumContentsLength(7)
        self._fill_cities()
        self.head.addWidget(self.city)
        self.group = QCheckBox(t("group_short"))
        self.group.setToolTip(t("group"))
        self.head.addWidget(self.group)
        self.head.addStretch(1)
        self.b_print = QPushButton(t("b_print_short"))
        self.b_pdf = QPushButton(t("b_pdf_short"))
        self.b_print.clicked.connect(self.print_plan)
        self.b_pdf.clicked.connect(lambda: self.save_pdf())
        self.b_map = QPushButton(t("b_map"))
        self.b_map.setObjectName("PrimaryCommand")
        self.b_map.setToolTip(t("b_map_tip"))
        self.b_map.clicked.connect(self.show_on_map)
        for b in (self.b_print, self.b_pdf, self.b_map):
            self.head.addWidget(b)

        table = plain_table([t(c) for c in self.COLS], stretch=1)
        table.setColumnHidden(0, True)  # the number is for the printed list, the reasons are in the side card
        table.setColumnHidden(8, True)
        table.setAccessibleName(t("title"))
        table.doubleClicked.connect(lambda _: self.open_inspections())
        self.add_table(table, t("empty"))
        self.optional = (2, 5)
        self.note = muted_label()
        self.table_layout.addWidget(self.note)

        self.side = SidePanel()
        self.b_insp = QPushButton(t("b_insp"))
        self.b_insp.setObjectName("PrimaryCommand")
        self.b_insp.clicked.connect(self.open_inspections)
        self.b_details = QPushButton(tr("act_details").replace("&", "").rstrip("."))
        self.b_details.clicked.connect(self.open_details)
        self.side.add_commands(self.b_insp)
        self.side.add_commands(self.b_details)
        self.body.addWidget(self.side, 1)
        self.period.currentIndexChanged.connect(lambda _: self.fill())
        self.city.currentIndexChanged.connect(lambda _: self.fill())
        self.group.toggled.connect(lambda _: self.fill())
        self.table.itemSelectionChanged.connect(self._update_side)
        self.fill()

    def _fill_cities(self) -> None:
        keep = self.city.currentData()
        self.city.blockSignals(True)
        self.city.clear()
        self.city.addItem(t("all_cities"), "")
        for c in sorted({f.city for f, _ in self.win.items if f.city}):
            self.city.addItem(c, c)
        self.city.setCurrentIndex(max(0, self.city.findData(keep)))
        self.city.blockSignals(False)

    def refresh(self) -> None:
        self._fill_cities()
        self.fill()

    def fill(self, keep: int | None = None) -> None:
        if keep is None and self.current() is not None:
            keep = self.current().facility_id
        self.today = date.today()
        everything = current_plan(self.win, self.today)
        days = self.period.currentData()
        city = self.city.currentData()
        in_city = [p for p in everything if not city or p.city == city]
        for i in range(self.period.count()):
            limit = self.period.itemData(i)
            self.period.set_count(i, sum(limit is None or p.days_late(self.today) >= -limit for p in in_city))
        rows = [p for p in in_city if days is None or p.days_late(self.today) >= -days]
        if self.group.isChecked():
            rows.sort(key=lambda p: (p.city or "~", p.due))
        self.rows = rows
        with bulk_fill(self.table):
            self.table.setRowCount(len(rows))
            for r, p in enumerate(rows):
                late = p.days_late(self.today)
                vals = (str(r + 1), p.name, p.city or "—", level(p.level) if p.level else t("unranked"),
                        p.last.isoformat() if p.last else t("never"), months_text(p.months), p.due.isoformat(),
                        when_text(p, self.today), reasons_text(p) or "—")
                for c, v in enumerate(vals):
                    it = QTableWidgetItem(v)
                    it.setData(Qt.UserRole, p.facility_id)
                    if c == 1:
                        strong(it, self.table)
                    if c == 3 and p.level:
                        risk_gauge.set_level(it, p.level)
                    if c == 7 and late >= -30:
                        # red only for what is really late, so it stands out from what is due today
                        risk_gauge.set_tone(it, "danger" if late > 0 else "warn" if late == 0 else "neutral")
                    self.table.setItem(r, c, it)
        self.count.setText(t("count", n=len(rows), late=sum(p.days_late(self.today) >= 0 for p in rows),
                             soon=sum(-30 <= p.days_late(self.today) < 0 for p in rows)))
        target = next((i for i, p in enumerate(rows) if p.facility_id == keep), 0 if rows else -1)
        if target >= 0:
            self.table.setCurrentCell(target, 1)
        self.show_empty()
        cfg = load_plan_config(self.win.db)
        self.note.setText(t("note", vh=cfg.months["very_high"], h=cfg.months["high"], m=cfg.months["medium"],
                            l=cfg.months["low"]))
        self._update_side()

    def current(self) -> PlanItem | None:
        r = self.table.currentRow()
        rows = getattr(self, "rows", [])
        return rows[r] if 0 <= r < len(rows) else None

    def _update_side(self) -> None:
        p = self.current()
        for b in (self.b_insp, self.b_details):
            b.setEnabled(p is not None)
        self.b_map.setEnabled(bool(self.rows))
        for b in (self.b_print, self.b_pdf):
            b.setEnabled(self.win.can("export"))
            b.setToolTip("" if self.win.can("export") else t("denied"))
        self.side.text.setText(rtl_html(self._side_html(p)) if p is not None else "")

    def _side_html(self, p: PlanItem) -> str:
        """Why this facility is on the list, and its open corrective actions."""
        from .actions_dialogs import days_late
        found = self.win._find(p.facility_id)
        where = " · ".join(x for x in (p.city, enum(found[0].type) if found else "") if x)
        out = [facility_panel.heading(p.name, 13), facility_panel.muted(escape(where or "—"))]
        if p.level:
            out.append(f"<p style='margin-bottom:8px'>{risk_gauge.gauge_html(p.level)}</p>")
        out.append(facility_panel.rows((
            (t("c_due"), f"<b>{p.due.isoformat()}</b>"), (t("c_when"), escape(when_text(p, self.today))),
            (t("c_last"), p.last.isoformat() if p.last else t("never")), (t("c_every"), months_text(p.months)))))
        out.append(facility_panel.heading(t("side_why")))
        out += [f"<p style='margin:2px 0'>{escape(t(f'r_{r}'))}</p>" for r in p.reasons] or [
            f"<p style='margin:2px 0'>{escape(t('side_routine'))}</p>"]
        pending = [a for a in self.win.db.actions(facility_id=p.facility_id) if a["status"] in PENDING_ACTION]
        if pending:
            out.append(facility_panel.heading(t("side_actions")))
        for a in sorted(pending, key=lambda a: a["due"] or "9999"):
            late = days_late(a, self.today)
            due = f"<span style='color:{theme.css('tone_danger')}'>{a['due']}</span>" if late else escape(a["due"] or "—")
            who = escape(a["responsible"] or "—")
            out.append(f"<p style='margin:2px 0 8px 0'>{escape(a['description'])}<br>"
                       + facility_panel.muted(f"{who} · {due}") + "</p>")
        return "".join(out)

    def show_on_map(self) -> None:
        """Ring the listed facilities on the map (the strip above the map removes the rings)."""
        self.win.mark_due([p.facility_id for p in self.rows])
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

    def open_details(self) -> None:
        p = self.current()
        if p is not None:
            self.win.select_facility(p.facility_id, center=False)
            self.win.show_facility_details()

    # ---- printing (no coordinates; export permission and audit)
    def document(self) -> QTextDocument:
        user = self.win.session.user
        by = tr("print_by", name=escape(user.display or user.username), when=datetime.now().strftime("%Y-%m-%d %H:%M"))
        head = "".join(f"<th>{t(c)}</th>" for c in self.COLS)
        body = []
        last_city = None
        for r, p in enumerate(self.rows):
            if self.group.isChecked() and p.city != last_city:
                last_city = p.city
                body.append(f"<tr><td colspan='{len(self.COLS)}'><b>{escape(p.city or '—')}</b></td></tr>")
            vals = (str(r + 1), p.name, p.city or "—", level(p.level) if p.level else t("unranked"),
                    p.last.isoformat() if p.last else t("never"), months_text(p.months), p.due.isoformat(),
                    when_text(p, self.today), reasons_text(p) or "—")
            body.append("<tr>" + "".join(f"<td{' nowrap' if c in (4, 6) else ''}>{escape(v)}</td>"
                                         for c, v in enumerate(vals)) + "</tr>")
        html = (f"<p class='mark'>{tr('print_marking')}</p>"
                f"<p class='small'>{by} · {escape(self.win.db.path.name)} · RadRiskMap {__version__}</p><hr>"
                f"<h2>{t('p_title', what=escape(self.period.currentText()))}</h2>"
                f"<p>{t('p_date', d=self.today.isoformat())}<br>{escape(self.count.text())}</p>"
                f"<table width='100%' border='1' cellspacing='0' cellpadding='3'><tr>{head}</tr>{''.join(body)}"
                "</table>")
        html = rtl_html(html)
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
