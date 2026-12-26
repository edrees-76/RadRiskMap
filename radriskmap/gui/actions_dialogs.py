"""Corrective actions from inspections (the Act step of OODA): the per-inspection action list and
the tracker across all facilities.

Life of an action: open -> in progress -> done (by the facility) -> verified (an inspector saw it
done, normally at the next visit).  Open or in-progress actions past their due date are overdue."""
from __future__ import annotations

import json
from datetime import date, datetime
from html import escape
from pathlib import Path

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QTextDocument
from PySide6.QtPrintSupport import QPrinter, QPrintPreviewDialog
from PySide6.QtWidgets import (QComboBox, QDateEdit, QDialog, QFileDialog,
                               QHBoxLayout, QHeaderView, QLineEdit, QMessageBox, QPushButton, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import __version__
from ..core.model import ACTION_STATUS, PENDING_ACTION
from . import facility_panel, risk_gauge, theme
from .facility_details import PRINT_CSS, _a4, write_pdf
from .i18n import language, rtl_html, tr
from .forms import entry_table, fit_columns
from .pages import Page, Segments, SidePanel, heading_label, muted_label, plain_table, scaled, strong
from .widgets import bulk_fill, set_date_format

STATUS_TONES = {"open": "warn", "in_progress": "info", "done": "neutral", "verified": "ok"}

_T = {
    "en": {
        "st_open": "Open", "st_in_progress": "In progress", "st_done": "Done — awaiting verification",
        "st_verified": "Verified", "overdue": "OVERDUE",
        "a_title": "Required actions", "a_desc": "Action", "a_resp": "Responsible", "a_due": "Due",
        "a_status": "Status", "a_note": "Note / evidence", "a_add": "Add Action", "a_remove": "Remove Action",
        "a_hint": "The facility does the action (Done); an inspector confirms it on the next visit (Verified).",
        "sum_none": "—", "sum_n": "{n} ({open} open, {late} overdue)", "sum_all_verified": "all verified",
        "sum_waiting": "{n} awaiting verification",
        "t_title": "Actions Tracker", "t_show": "Show:", "t_pending": "Open and in progress",
        "t_overdue": "Overdue only", "t_waiting": "Done, awaiting verification", "t_all": "All actions",
        "t_filter": "Facility or city...", "t_facility": "Facility", "t_city": "City", "t_insp": "Inspection",
        "t_late": "Days late", "t_count": "{n} actions · {late} overdue · {waiting} awaiting verification",
        "t_open": "Open Inspection", "t_progress": "Mark In Progress", "t_done": "Mark Done",
        "t_verify": "Mark Verified", "t_print": "Print List", "t_pdf": "Save List as PDF",
        "t_pending_short": "Open", "t_overdue_short": "Overdue", "t_waiting_short": "To verify",
        "t_all_short": "All", "t_print_short": "Print", "t_pdf_short": "Save PDF", "t_mark": "Change the status:",
        "t_empty": "No corrective action in this view.",
        "t_denied": "You need the edit permission to change actions.",
        "t_print_denied": "You need the export permission to print or save the list.",
        "p_title": "Corrective actions — {what}", "p_date": "Situation on {d}",
    },
    "ar": {
        "st_open": "مفتوح", "st_in_progress": "قيد التنفيذ", "st_done": "أُنجز — بانتظار التحقق",
        "st_verified": "تحقّق منه المفتش", "overdue": "متأخر",
        "a_title": "الإجراءات المطلوبة", "a_desc": "الإجراء", "a_resp": "الجهة المسؤولة", "a_due": "الموعد",
        "a_status": "الحالة", "a_note": "ملاحظة / دليل", "a_add": "إضافة إجراء", "a_remove": "حذف الإجراء",
        "a_hint": "تنفّذ المنشأة الإجراء (أُنجز)، ثم يتحقق منه المفتش في الزيارة التالية (تحقّق منه المفتش).",
        "sum_none": "—", "sum_n": "{n} ({open} مفتوح، {late} متأخر)", "sum_all_verified": "كلها متحقَّق منها",
        "sum_waiting": "{n} بانتظار التحقق",
        "t_title": "متابعة الإجراءات", "t_show": "عرض:", "t_pending": "المفتوحة وقيد التنفيذ",
        "t_overdue": "المتأخرة فقط", "t_waiting": "المنجزة بانتظار التحقق", "t_all": "كل الإجراءات",
        "t_filter": "المنشأة أو المدينة...", "t_facility": "المنشأة", "t_city": "المدينة", "t_insp": "التفتيش",
        "t_late": "أيام التأخير", "t_count": "{n} إجراء · {late} متأخر · {waiting} بانتظار التحقق",
        "t_open": "فتح التفتيش", "t_progress": "قيد التنفيذ", "t_done": "أُنجز",
        "t_verify": "تحقّق منه المفتش", "t_print": "طباعة القائمة", "t_pdf": "حفظ القائمة PDF",
        "t_pending_short": "المفتوحة", "t_overdue_short": "المتأخرة", "t_waiting_short": "بانتظار التحقق",
        "t_all_short": "الكل", "t_print_short": "طباعة", "t_pdf_short": "حفظ PDF", "t_mark": "تغيير الحالة إلى:",
        "t_empty": "لا توجد إجراءات تصحيحية في هذا العرض.",
        "t_denied": "تحتاج صلاحية التعديل لتغيير الإجراءات.",
        "t_print_denied": "تحتاج صلاحية التصدير لطباعة القائمة أو حفظها.",
        "p_title": "الإجراءات التصحيحية — {what}", "p_date": "الوضع في {d}",
    },
}


def t(key: str, **kw) -> str:
    v = _T.get(language(), _T["en"]).get(key, _T["en"][key])
    return v.format(**kw) if kw else v


def status_text(status: str) -> str:
    return t(f"st_{status}")


def is_overdue(a, today: date | None = None) -> bool:
    return a["status"] in PENDING_ACTION and bool(a["due"]) and a["due"] < (today or date.today()).isoformat()


def days_late(a, today: date | None = None) -> int:
    if not is_overdue(a, today):
        return 0
    return ((today or date.today()) - date.fromisoformat(a["due"])).days


def summary(actions, today: date | None = None) -> str:
    """Short text for an inspection's actions (inspection list)."""
    if not actions:
        return t("sum_none")
    pending = [a for a in actions if a["status"] in PENDING_ACTION]
    if not pending:
        waiting = sum(a["status"] == "done" for a in actions)
        return t("sum_waiting", n=waiting) if waiting else t("sum_all_verified")
    return t("sum_n", n=len(actions), open=len(pending), late=sum(is_overdue(a, today) for a in actions))


# ====================================================================== editor
class ActionsEditor(QWidget):
    """The actions of one inspection, edited with it and saved with it."""

    COLS = ("a_desc", "a_resp", "a_due", "a_status", "a_note")

    def __init__(self, editable: bool = True):
        super().__init__()
        self.editable = editable
        self.default_due = QDate.currentDate().addMonths(3)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(heading_label(t("a_title")))
        row.addWidget(muted_label(t("a_hint")), 1)
        self.add = QPushButton(t("a_add"))
        self.remove = QPushButton(t("a_remove"))
        self.add.clicked.connect(lambda: self.add_row())
        self.remove.clicked.connect(self.remove_row)
        for b in (self.add, self.remove):
            b.setAutoDefault(False)
            b.setEnabled(editable)
            row.addWidget(b)
        lay.addLayout(row)
        self.table = entry_table([t(c) for c in self.COLS], stretch=0)
        fit_columns(self.table, {2: ["2026-12-30"], 3: [status_text(s) for s in ACTION_STATUS]}, (2, 3))
        header = self.table.horizontalHeader()
        for c, width in ((1, 190), (4, 170)):
            header.setSectionResizeMode(c, QHeaderView.Interactive)
            self.table.setColumnWidth(c, scaled(width))
        self.table.setMinimumHeight(scaled(116))
        lay.addWidget(self.table, 1)

    def add_row(self, a: dict | None = None) -> None:
        a = a or {}
        r = self.table.rowCount()
        self.table.insertRow(r)
        desc = QLineEdit(a.get("description", ""))
        desc.setProperty("action_id", a.get("id"))
        resp = QLineEdit(a.get("responsible", ""))
        due = QDateEdit(QDate.fromString(a["due"], "yyyy-MM-dd") if a.get("due") else self.default_due)
        due.setCalendarPopup(True)
        set_date_format(due)
        status = QComboBox()
        for s in ACTION_STATUS:
            status.addItem(status_text(s), s)
        status.setCurrentIndex(max(0, status.findData(a.get("status", "open"))))
        note = QLineEdit(a.get("note", ""))
        for edit in (desc, resp, note):
            edit.setCursorPosition(0)  # a long text shows its beginning
        for c, w in enumerate((desc, resp, due, status, note)):
            w.setEnabled(self.editable)
            self.table.setCellWidget(r, c, w)
        if not a:
            desc.setFocus()

    def remove_row(self) -> None:
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        if not rows and self.table.rowCount():
            rows = [self.table.rowCount() - 1]
        for r in rows:
            self.table.removeRow(r)

    def set_actions(self, actions) -> None:
        self.table.setRowCount(0)
        for a in actions:
            self.add_row(dict(a))

    def actions(self) -> list[dict]:
        out = []
        for r in range(self.table.rowCount()):
            w = [self.table.cellWidget(r, c) for c in range(len(self.COLS))]
            out.append({"id": w[0].property("action_id"), "description": w[0].text().strip(),
                        "responsible": w[1].text().strip(), "due": w[2].date().toString("yyyy-MM-dd"),
                        "status": w[3].currentData(), "note": w[4].text().strip()})
        return [a for a in out if a["description"]]


# ====================================================================== tracker
class ActionsPage(Page):
    COLS = ("t_facility", "t_city", "t_insp", "a_desc", "a_resp", "a_due", "a_status", "t_late")
    VIEWS = ("t_pending", "t_overdue", "t_waiting", "t_all")

    def __init__(self, window):
        super().__init__(window)
        self.view = Segments(t("t_show").rstrip(":"))
        for v in self.VIEWS:
            self.view.add(t(f"{v}_short"), t(v), v)
        self.head.addWidget(self.view)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(t("t_filter"))
        self.filter.setClearButtonEnabled(True)
        self.filter.setMinimumWidth(150)
        self.filter.setMaximumWidth(320)
        self.head.addWidget(self.filter, 2)
        self.head.addStretch(1)
        self.b_print = QPushButton(t("t_print_short"))
        self.b_pdf = QPushButton(t("t_pdf_short"))
        self.b_print.clicked.connect(self.print_list)
        self.b_pdf.clicked.connect(lambda: self.save_pdf())
        for b in (self.b_print, self.b_pdf):
            self.head.addWidget(b)

        table = plain_table([t(c) for c in self.COLS], stretch=3)
        table.setColumnHidden(2, True)  # the inspection date is in the side card and on paper
        table.setAccessibleName(t("t_title"))
        table.doubleClicked.connect(lambda _: self.open_inspection())
        self.add_table(table, t("t_empty"))
        self.optional = (1, 4)

        self.side = SidePanel()
        self.b_open = QPushButton(t("t_open"))
        self.b_open.setObjectName("PrimaryCommand")
        self.b_open.clicked.connect(self.open_inspection)
        self.b_status = {}
        for key, status in (("t_progress", "in_progress"), ("t_done", "done"), ("t_verify", "verified")):
            b = QPushButton(t(key))
            b.clicked.connect(lambda _=False, s=status: self.set_status(s))
            self.b_status[status] = b
        self.side.commands.addWidget(muted_label(t("t_mark")))
        self.side.add_commands(self.b_status["in_progress"], self.b_status["done"])
        self.side.add_commands(self.b_status["verified"])
        self.side.add_commands(self.b_open)
        self.body.addWidget(self.side, 1)
        self.view.currentIndexChanged.connect(lambda _: self.fill())
        self.filter.textChanged.connect(lambda _: self.fill())
        self.table.itemSelectionChanged.connect(self._update_side)
        self.fill()

    def refresh(self) -> None:
        self.fill()

    def all_rows(self) -> list:
        """Actions of facilities still in the register (a deleted facility's actions are history)."""
        facs = {f.id: f for f, _ in self.win.items}
        return [a for a in self.win.db.actions() if a["facility_id"] in facs]

    def fill(self, keep: int | None = None) -> None:
        if keep is None and self.current() is not None:
            keep = self.current()["id"]
        today = date.today()
        facs = {f.id: f for f, _ in self.win.items}
        text = self.filter.text().strip().lower()
        everything = self.all_rows()
        in_view = {"t_pending": lambda a: a["status"] in PENDING_ACTION, "t_overdue": lambda a: is_overdue(a, today),
                   "t_waiting": lambda a: a["status"] == "done", "t_all": lambda a: True}
        found = [a for a in everything if not text or text in a["facility"].lower()
                 or text in facs[a["facility_id"]].city.lower()]
        for i, v in enumerate(self.VIEWS):
            self.view.set_count(i, sum(map(in_view[v], found)))
        rows = [a for a in found if in_view[self.view.currentData()](a)]
        rows.sort(key=lambda a: (-days_late(a, today), a["due"] or "9999", a["facility"]))
        self.rows = rows
        self.cities = {a["id"]: facs[a["facility_id"]].city for a in rows}
        with bulk_fill(self.table):
            self.table.setRowCount(len(rows))
            for r, a in enumerate(rows):
                late = days_late(a, today)
                vals = (a["facility"], facs[a["facility_id"]].city, a["inspection_date"], a["description"],
                        a["responsible"] or "—", a["due"] or "—",
                        t("overdue") if late else status_text(a["status"]), str(late) if late else "")
                for c, v in enumerate(vals):
                    it = QTableWidgetItem(v)
                    it.setData(Qt.UserRole, a["id"])
                    if c == 0:
                        strong(it, self.table)
                    if c == 6:
                        risk_gauge.set_tone(it, "danger" if late else STATUS_TONES[a["status"]])
                    self.table.setItem(r, c, it)
        self.count.setText(t("t_count", n=len(rows), late=sum(is_overdue(a, today) for a in everything),
                             waiting=sum(a["status"] == "done" for a in everything)))
        target = next((i for i, a in enumerate(rows) if a["id"] == keep), 0 if rows else -1)
        if target >= 0:
            self.table.setCurrentCell(target, 0)
        self.show_empty()
        self._update_side()

    def current(self):
        r = self.table.currentRow()
        rows = getattr(self, "rows", [])
        return rows[r] if 0 <= r < len(rows) else None

    def _update_side(self) -> None:
        a = self.current()
        self.b_open.setEnabled(a is not None)
        can = self.win.can("edit")
        for status, b in self.b_status.items():
            b.setEnabled(a is not None and can and a["status"] != status)
            b.setToolTip("" if can else t("t_denied"))
        for b in (self.b_print, self.b_pdf):
            b.setEnabled(self.win.can("export"))
            b.setToolTip("" if self.win.can("export") else t("t_print_denied"))
        self.side.text.setText(rtl_html(self._side_html(a)) if a is not None else "")

    def _side_html(self, a) -> str:
        """The whole action: the table shortens long texts."""
        late = days_late(a)
        tone = "danger" if late else STATUS_TONES[a["status"]]
        status = t("overdue") if late else status_text(a["status"])
        pairs = [(t("a_status"), f"<b style='color:{theme.css('tone_' + tone)}'>{escape(status)}</b>"),
                 (t("a_resp"), escape(a["responsible"] or "—")), (t("a_due"), f"<b>{escape(a['due'] or '—')}</b>")]
        if late:
            pairs.append((t("t_late"), str(late)))
        pairs.append((t("t_insp"), escape(a["inspection_date"])))
        city = self.cities.get(a["id"], "")
        note = (facility_panel.heading(t("a_note")) + f"<p style='margin:2px 0'>{escape(a['note'])}</p>"
                if a["note"] else "")
        return (facility_panel.heading(a["facility"], 13) + facility_panel.muted(escape(city or "—"))
                + f"<p style='margin-bottom:8px'>{escape(a['description'])}</p>" + facility_panel.rows(pairs) + note)

    def set_status(self, status: str) -> None:
        a = self.current()
        if a is None or not self.win.can("edit"):
            return
        self.win.db.set_action_status(a["id"], status)
        self.fill(keep=a["id"])
        self.win.dashboard.refresh()
        self.win._update_counts()

    def open_inspection(self) -> None:
        a = self.current()
        if a is None:
            return
        from .history_dialogs import InspectionDialog
        dlg = InspectionDialog(self.win, a["facility_id"], select=a["inspection_id"])
        dlg.exec()
        self.win.refresh(select_id=a["facility_id"])

    # ---- printing (no coordinates; still export permission and audit)
    def document(self) -> QTextDocument:
        user = self.win.session.user
        by = tr("print_by", name=escape(user.display or user.username), when=datetime.now().strftime("%Y-%m-%d %H:%M"))
        today = date.today()
        cells = "".join(f"<th>{t(c)}</th>" for c in self.COLS)
        body = []
        for a in self.rows:
            late = days_late(a, today)
            status = t("overdue") if late else status_text(a["status"])
            vals = (a["facility"], self.cities[a["id"]], a["inspection_date"],
                    a["description"], a["responsible"] or "—", a["due"] or "—", status, str(late) if late else "")
            body.append("<tr>" + "".join(
                f"<td{' nowrap' if c in (2, 5) else ''}>{escape(v)}</td>" for c, v in enumerate(vals)) + "</tr>")
        html = (f"<p class='mark'>{tr('print_marking')}</p>"
                f"<p class='small'>{by} · {escape(self.win.db.path.name)} · RadRiskMap {__version__}</p><hr>"
                f"<h2>{t('p_title', what=escape(self.view.currentText()))}</h2>"
                f"<p>{t('p_date', d=today.isoformat())}<br>{escape(self.count.text())}</p>"
                f"<table width='100%' border='1' cellspacing='0' cellpadding='3'><tr>{cells}</tr>{''.join(body)}"
                "</table>")
        html = rtl_html(html)
        doc = QTextDocument()
        doc.setDefaultStyleSheet(PRINT_CSS)
        with theme.forced("light"):
            doc.setHtml(f"<html><body>{html}</body></html>")
        return doc

    def _log(self, action: str, target: str) -> None:
        self.win.db.log(action, target, json.dumps({"view": self.view.currentData(), "rows": len(self.rows)}))

    def print_list(self) -> None:
        if not self.win.can("export"):
            return
        doc = self.document()
        printer = QPrinter(QPrinter.HighResolution)
        printer.setPageLayout(_a4(landscape=True))
        preview = QPrintPreviewDialog(printer, self)
        preview.setWindowTitle(t("t_print"))
        preview.paintRequested.connect(doc.print_)
        if preview.exec() == QDialog.Accepted:
            self._log("actions_print", printer.printerName() or "printer")

    def save_pdf(self, path: Path | None = None) -> None:
        if not self.win.can("export"):
            return
        if path is None:
            p, _ = QFileDialog.getSaveFileName(self, t("t_pdf"), str(self.win.db.path.with_name("actions.pdf")),
                                               "PDF (*.pdf)")
            if not p:
                return
            path = Path(p)
        try:
            write_pdf(self.document(), path, t("t_title"), landscape=True)
        except OSError as e:
            QMessageBox.critical(self, t("t_pdf"), tr("export_failed", err=e))
            return
        self._log("actions_pdf", path.name)
