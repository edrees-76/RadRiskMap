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
from PySide6.QtGui import QBrush, QColor, QTextDocument
from PySide6.QtPrintSupport import QPrinter, QPrintPreviewDialog
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFileDialog,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .. import __version__
from ..core.model import ACTION_STATUS, PENDING_ACTION
from . import theme
from .facility_details import PRINT_CSS, _a4, write_pdf
from .i18n import is_rtl, language, tr
from .widgets import ResizableDialog

OVERDUE_COLOR = "#e03131"
STATUS_COLORS = {"open": "#f59f00", "in_progress": "#1c7ed6", "done": "#7048e8", "verified": "#2f9e44"}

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
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels([t(c) for c in self.COLS])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 300)
        self.table.setColumnWidth(1, 150)
        self.table.setColumnWidth(2, 110)
        self.table.setColumnWidth(3, 190)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setMinimumHeight(130)
        lay.addWidget(self.table)
        row = QHBoxLayout()
        self.add = QPushButton(t("a_add"))
        self.remove = QPushButton(t("a_remove"))
        self.add.clicked.connect(lambda: self.add_row())
        self.remove.clicked.connect(self.remove_row)
        for b in (self.add, self.remove):
            b.setEnabled(editable)
            row.addWidget(b)
        hint = QLabel(t("a_hint"))
        hint.setStyleSheet(f"color:{theme.css('muted')};")
        row.addWidget(hint, 1)
        lay.addLayout(row)

    def add_row(self, a: dict | None = None) -> None:
        a = a or {}
        r = self.table.rowCount()
        self.table.insertRow(r)
        desc = QLineEdit(a.get("description", ""))
        desc.setProperty("action_id", a.get("id"))
        resp = QLineEdit(a.get("responsible", ""))
        due = QDateEdit(QDate.fromString(a["due"], "yyyy-MM-dd") if a.get("due") else self.default_due)
        due.setCalendarPopup(True)
        due.setDisplayFormat("yyyy-MM-dd")
        due.setLayoutDirection(Qt.LeftToRight)
        status = QComboBox()
        for s in ACTION_STATUS:
            status.addItem(status_text(s), s)
        status.setCurrentIndex(max(0, status.findData(a.get("status", "open"))))
        note = QLineEdit(a.get("note", ""))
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
class ActionsTracker(ResizableDialog):
    COLS = ("t_facility", "t_city", "t_insp", "a_desc", "a_resp", "a_due", "a_status", "t_late")
    VIEWS = ("t_pending", "t_overdue", "t_waiting", "t_all")

    def __init__(self, window):
        super().__init__(window)
        self.win = window
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(t("t_title"))
        self.resize(1200, 620)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel(t("t_show")))
        self.view = QComboBox()
        for v in self.VIEWS:
            self.view.addItem(t(v), v)
        top.addWidget(self.view)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(t("t_filter"))
        self.filter.setClearButtonEnabled(True)
        top.addWidget(self.filter, 1)
        lay.addLayout(top)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels([t(c) for c in self.COLS])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.doubleClicked.connect(lambda _: self.open_inspection())
        lay.addWidget(self.table, 1)
        self.count = QLabel()
        lay.addWidget(self.count)
        row = QHBoxLayout()
        self.b_open = QPushButton(t("t_open"))
        self.b_open.clicked.connect(self.open_inspection)
        row.addWidget(self.b_open)
        self.b_status = {}
        for key, status in (("t_progress", "in_progress"), ("t_done", "done"), ("t_verify", "verified")):
            b = QPushButton(t(key))
            b.clicked.connect(lambda _=False, s=status: self.set_status(s))
            self.b_status[status] = b
            row.addWidget(b)
        row.addStretch()
        self.b_print = QPushButton(t("t_print"))
        self.b_pdf = QPushButton(t("t_pdf"))
        self.b_print.clicked.connect(self.print_list)
        self.b_pdf.clicked.connect(lambda: self.save_pdf())
        for b in (self.b_print, self.b_pdf):
            b.setEnabled(window.can("export"))
            b.setToolTip("" if window.can("export") else t("t_print_denied"))
            row.addWidget(b)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.button(QDialogButtonBox.Close).setText(tr("btn_close"))
        bb.rejected.connect(self.close)
        row.addWidget(bb)
        lay.addLayout(row)
        self.view.currentIndexChanged.connect(lambda _: self.fill())
        self.filter.textChanged.connect(lambda _: self.fill())
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.fill()

    def all_rows(self) -> list:
        """Actions of facilities still in the register (a deleted facility's actions are history)."""
        facs = {f.id: f for f, _ in self.win.items}
        return [a for a in self.win.db.actions() if a["facility_id"] in facs]

    def fill(self, keep: int | None = None) -> None:
        today = date.today()
        facs = {f.id: f for f, _ in self.win.items}
        view = self.view.currentData()
        text = self.filter.text().strip().lower()
        everything = self.all_rows()
        rows = []
        for a in everything:
            if view == "t_pending" and a["status"] not in PENDING_ACTION:
                continue
            if view == "t_overdue" and not is_overdue(a, today):
                continue
            if view == "t_waiting" and a["status"] != "done":
                continue
            city = facs[a["facility_id"]].city
            if text and text not in a["facility"].lower() and text not in city.lower():
                continue
            rows.append(a)
        rows.sort(key=lambda a: (-days_late(a, today), a["due"] or "9999", a["facility"]))
        self.rows = rows
        self.cities = {a["id"]: facs[a["facility_id"]].city for a in rows}
        self.table.setRowCount(len(rows))
        for r, a in enumerate(rows):
            late = days_late(a, today)
            vals = (a["facility"], facs[a["facility_id"]].city, a["inspection_date"], a["description"],
                    a["responsible"] or "—", a["due"] or "—",
                    t("overdue") if late else status_text(a["status"]), str(late) if late else "")
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                it.setData(Qt.UserRole, a["id"])
                if c == 6:
                    it.setForeground(QBrush(QColor("#ffffff")))
                    it.setBackground(QBrush(QColor(OVERDUE_COLOR if late else STATUS_COLORS[a["status"]])))
                self.table.setItem(r, c, it)
        self.count.setText(t("t_count", n=len(rows), late=sum(is_overdue(a, today) for a in everything),
                             waiting=sum(a["status"] == "done" for a in everything)))
        target = next((i for i, a in enumerate(rows) if a["id"] == keep), 0 if rows else -1)
        if target >= 0:
            self.table.setCurrentCell(target, 0)
        self._update_buttons()

    def current(self):
        r = self.table.currentRow()
        return self.rows[r] if 0 <= r < len(self.rows) else None

    def _update_buttons(self) -> None:
        a = self.current()
        self.b_open.setEnabled(a is not None)
        can = self.win.can("edit")
        for status, b in self.b_status.items():
            b.setEnabled(a is not None and can and a["status"] != status)
            b.setToolTip("" if can else t("t_denied"))

    def set_status(self, status: str) -> None:
        a = self.current()
        if a is None or not self.win.can("edit"):
            return
        self.win.db.set_action_status(a["id"], status)
        self.fill(keep=a["id"])
        self.win.dashboard.refresh()

    def open_inspection(self) -> None:
        a = self.current()
        if a is None:
            return
        from .history_dialogs import InspectionDialog
        dlg = InspectionDialog(self.win, a["facility_id"], select=a["inspection_id"])
        dlg.exec()
        self.win.refresh(select_id=a["facility_id"])
        self.fill(keep=a["id"])

    # ---- printing (no coordinates; still export permission and audit)
    def document(self) -> QTextDocument:
        user = self.win.session.user
        by = tr("print_by", name=escape(user.display or user.username), when=datetime.now().strftime("%Y-%m-%d %H:%M"))
        today = date.today()
        # Qt lays table columns out left to right even in an RTL block: reverse them for Arabic
        order = (lambda cells: cells[::-1]) if is_rtl() else list
        cells = "".join(order([f"<th>{t(c)}</th>" for c in self.COLS]))
        body = []
        for a in self.rows:
            late = days_late(a, today)
            status = t("overdue") if late else status_text(a["status"])
            vals = (a["facility"], self.cities[a["id"]], a["inspection_date"],
                    a["description"], a["responsible"] or "—", a["due"] or "—", status, str(late) if late else "")
            body.append("<tr>" + "".join(order(
                [f"<td{' nowrap' if c in (2, 5) else ''}>{escape(v)}</td>" for c, v in enumerate(vals)])) + "</tr>")
        html = (f"<p class='mark'>{tr('print_marking')}</p>"
                f"<p class='small'>{by} · {escape(self.win.db.path.name)} · RadRiskMap {__version__}</p><hr>"
                f"<h2>{t('p_title', what=escape(self.view.currentText()))}</h2>"
                f"<p>{t('p_date', d=today.isoformat())}<br>{escape(self.count.text())}</p>"
                f"<table width='100%' border='1' cellspacing='0' cellpadding='3'><tr>{cells}</tr>{''.join(body)}"
                "</table>")
        if is_rtl():
            html = f"<div dir='rtl'>{html}</div>"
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
