"""Corrective actions from inspections (the Act step of OODA): the per-inspection action list and
the tracker across all facilities.

Life of an action: open -> in progress -> done (by the facility) -> verified (an inspector saw it
done, normally at the next visit).  Open or in-progress actions past their due date are overdue."""
from __future__ import annotations

import json
from datetime import date
from html import escape
from pathlib import Path

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QTextDocument
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QHeaderView, QLineEdit, QMessageBox, QPushButton, QTableWidgetItem, QVBoxLayout, QWidget)

from ..core.model import ACTION_STATUS, PENDING_ACTION
from . import facility_panel, paper, risk_gauge, theme
from .i18n import language, rtl_html, tr
from .forms import entry_table, fit_columns
from .pages import Page, Segments, SidePanel, heading_label, muted_label, plain_table, scaled, strong
from .widgets import DateField, allow, bulk_fill

STATUS_TONES = {"open": "warn", "in_progress": "info", "done": "neutral", "verified": "ok"}

_T = {
    "en": {
        "st_open": "Open", "st_in_progress": "In progress", "st_done": "Done — awaiting verification",
        "st_verified": "Verified",
        "a_title": "Required actions", "a_desc": "Action", "a_resp": "Responsible", "a_due": "Due",
        "a_status": "Status", "a_note": "Note / evidence", "a_add": "Add Action", "a_remove": "Remove Action",
        "a_hint": "The facility does the action (Done); an inspector confirms it on the next visit (Verified).",
        "a_pick": "Click inside the action's row first, then press “Remove Action”.",
        "a_ask": "Remove this action?\n\n{text}",
        "a_ask_saved": "Remove this action?\n\n{text}\n\nIt is deleted when the inspection is saved. Its text "
                       "stays in the audit log.",
        "a_no_text": "Action {n} has no text. Write what has to be done, or remove the row with “Remove Action”.",
        "verify_denied": "Only an administrator can record “Verified”, or change or remove a verified action.",
        "sum_none": "—", "sum_n": "{n} ({open} open, {late} overdue)", "sum_all_verified": "all verified",
        "sum_waiting": "{n} awaiting verification",
        "t_title": "Actions Tracker", "t_show": "Show:", "t_pending": "Open and in progress",
        "t_overdue": "Overdue only", "t_waiting": "Done, awaiting verification", "t_all": "All actions",
        "t_filter": "Facility or city...", "t_facility": "Facility", "t_city": "City", "t_insp": "Inspection",
        "t_late": "Days late", "t_count": "Shown: {n} · {late} overdue · {waiting} awaiting verification",
        "t_open": "Open Inspection", "t_progress": "Mark In Progress", "t_done": "Mark Done",
        "t_verify": "Mark Verified", "t_print": "Print List", "t_pdf": "Save List as PDF",
        "t_pending_short": "Open", "t_overdue_short": "Overdue", "t_waiting_short": "To verify",
        "t_all_short": "All", "t_print_short": "Print", "t_pdf_short": "Save PDF", "t_mark": "Change the status:",
        "t_empty": "No corrective action in this view.",
        "t_now": "The action has this status now.",
        "p_title": "Corrective actions — {what}", "p_date": "Situation on {d}",
    },
    "ar": {
        "st_open": "مفتوح", "st_in_progress": "قيد التنفيذ", "st_done": "أُنجز — بانتظار التحقق",
        "st_verified": "تحقّق منه المفتش",
        "a_title": "الإجراءات المطلوبة", "a_desc": "الإجراء", "a_resp": "الجهة المسؤولة", "a_due": "الموعد",
        "a_status": "الحالة", "a_note": "ملاحظة / دليل", "a_add": "إضافة إجراء", "a_remove": "حذف الإجراء",
        "a_hint": "تنفّذ المنشأة الإجراء (أُنجز)، ثم يتحقق منه المفتش في الزيارة التالية (تحقّق منه المفتش).",
        "a_pick": "انقر أولاً داخل صف الإجراء، ثم اضغط «حذف الإجراء».",
        "a_ask": "حذف هذا الإجراء؟\n\n{text}",
        "a_ask_saved": "حذف هذا الإجراء؟\n\n{text}\n\nيُحذف عند حفظ التفتيش، ويبقى نصه في سجل التدقيق.",
        "a_no_text": "الإجراء رقم {n} بلا نص. اكتب المطلوب تنفيذه، أو احذف الصف بزر «حذف الإجراء».",
        "verify_denied": "تسجيل «تحقّق منه المفتش»، وتعديل إجراء متحقَّق منه أو حذفه، من صلاحية المدير فقط.",
        "sum_none": "—", "sum_n": "{n} ({open} مفتوح، {late} متأخر)", "sum_all_verified": "كلها متحقَّق منها",
        "sum_waiting": "{n} بانتظار التحقق",
        "t_title": "متابعة الإجراءات", "t_show": "عرض:", "t_pending": "المفتوحة وقيد التنفيذ",
        "t_overdue": "المتأخرة فقط", "t_waiting": "المنجزة بانتظار التحقق", "t_all": "كل الإجراءات",
        "t_filter": "المنشأة أو المدينة...", "t_facility": "المنشأة", "t_city": "المدينة", "t_insp": "التفتيش",
        "t_late": "أيام التأخير", "t_count": "المعروض: {n} · متأخر: {late} · بانتظار التحقق: {waiting}",
        "t_open": "فتح التفتيش", "t_progress": "قيد التنفيذ", "t_done": "أُنجز",
        "t_verify": "تحقّق منه المفتش", "t_print": "طباعة القائمة", "t_pdf": "حفظ القائمة PDF",
        "t_pending_short": "المفتوحة", "t_overdue_short": "المتأخرة", "t_waiting_short": "بانتظار التحقق",
        "t_all_short": "الكل", "t_print_short": "طباعة", "t_pdf_short": "حفظ PDF", "t_mark": "تغيير الحالة إلى:",
        "t_empty": "لا توجد إجراءات تصحيحية في هذا العرض.",
        "t_now": "هذه حالة الإجراء الآن.",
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

    def __init__(self, editable: bool = True, may_verify: bool = True):
        super().__init__()
        self.editable, self.may_verify = editable, may_verify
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
            row.addWidget(b)
            b.setVisible(editable)
        lay.addLayout(row)
        self.table = entry_table([t(c) for c in self.COLS], stretch=0)
        fit_columns(self.table, {2: ["2026-12-30"], 3: [status_text(s) for s in ACTION_STATUS]}, (2, 3))
        header = self.table.horizontalHeader()
        for c, width in ((1, 190), (4, 170)):
            header.setSectionResizeMode(c, QHeaderView.Interactive)
            self.table.setColumnWidth(c, scaled(width))
        self.table.setMinimumHeight(scaled(116))
        lay.addWidget(self.table, 1)

    def _closed(self, a: dict) -> bool:
        """Verified by the inspector: only who may verify changes it again."""
        return a.get("status") == "verified" and not self.may_verify

    def add_row(self, a: dict | None = None) -> None:
        a = a or {}
        r = self.table.rowCount()
        self.table.insertRow(r)
        desc = QLineEdit(a.get("description", ""))
        desc.setProperty("action_id", a.get("id"))
        resp = QLineEdit(a.get("responsible", ""))
        due = DateField(QDate.fromString(a["due"], "yyyy-MM-dd") if a.get("due") else self.default_due)
        status = QComboBox()
        for s in ACTION_STATUS:
            status.addItem(status_text(s), s)
        status.setCurrentIndex(max(0, status.findData(a.get("status", "open"))))
        if not self.may_verify:
            status.model().item(status.findData("verified")).setEnabled(False)
            status.setToolTip(t("verify_denied"))
        note = QLineEdit(a.get("note", ""))
        for edit in (desc, resp, note):
            edit.setCursorPosition(0)  # a long text shows its beginning
        for c, w in enumerate((desc, resp, due, status, note)):
            w.setEnabled(self.editable and not self._closed(a))
            if self._closed(a):
                w.setToolTip(t("verify_denied"))
            w.setAccessibleName(t(self.COLS[c]))
            self.table.setCellWidget(r, c, w)
        desc.setProperty("saved_text", desc.text())
        due.setProperty("start", due.text())
        if not a:
            desc.setFocus()

    def remove_row(self) -> None:
        """Remove the row the user works in; anything written in it is shown and asked about."""
        rows = {i.row() for i in self.table.selectedIndexes()}
        if not rows and self.table.rowCount() == 1:
            rows = {0}
        if not rows:
            QMessageBox.information(self, t("a_remove"), t("a_pick"))
            return
        r = min(rows)
        a = self._row(r)
        if self._closed(a):
            QMessageBox.information(self, t("a_remove"), t("verify_denied"))
            return
        if self._written(r):
            text = a["description"] or self.table.cellWidget(r, 0).property("saved_text") or a["note"] or a["responsible"]
            ask = t("a_ask_saved" if a["id"] else "a_ask", text=text)
            if QMessageBox.question(self, t("a_remove"), ask, QMessageBox.Yes | QMessageBox.No,
                                    QMessageBox.No) != QMessageBox.Yes:
                return
        self.table.removeRow(r)

    def set_actions(self, actions) -> None:
        self.table.setRowCount(0)
        for a in actions:
            self.add_row(dict(a))

    def _row(self, r: int) -> dict:
        w = [self.table.cellWidget(r, c) for c in range(len(self.COLS))]
        return {"id": w[0].property("action_id"), "description": w[0].text().strip(),
                "responsible": w[1].text().strip(), "due": w[2].date().toString("yyyy-MM-dd"),
                "status": w[3].currentData(), "note": w[4].text().strip()}

    def _values(self, r: int) -> list[str]:
        """The row as typed (also a date that cannot be read), to see whether it changed."""
        w = [self.table.cellWidget(r, c) for c in range(len(self.COLS))]
        return [w[0].text(), w[1].text(), w[2].text(), w[3].currentData(), w[4].text()]

    def _written(self, r: int) -> bool:
        """The row holds a saved action, or something was entered in it."""
        a, due = self._row(r), self.table.cellWidget(r, 2)
        return bool(a["id"] or a["description"] or a["responsible"] or a["note"] or a["status"] != "open"
                    or due.text() != due.property("start"))

    def state(self) -> list:
        """What the list holds, to see later whether the user changed it."""
        return [(self._row(r)["id"], self._values(r)) for r in range(self.table.rowCount()) if self._written(r)]

    def problem(self) -> str:
        """Why the list cannot be saved (the cursor goes there), or an empty string.

        An action whose text was emptied used to be deleted without a word."""
        for r in range(self.table.rowCount()):
            if self._written(r) and not self._row(r)["description"]:
                self.table.cellWidget(r, 0).setFocus()
                return t("a_no_text", n=r + 1)
        return ""

    def actions(self) -> list[dict]:
        """The actions to save; new rows left empty are not counted."""
        return [self._row(r) for r in range(self.table.rowCount()) if self._row(r)["description"]]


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
        self.shares = {0: 0.3, 1: 0.14, 4: 0.18}  # the action's own text needs the room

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
                        a["responsible"] or "—", a["due"] or "—", status_text(a["status"]),
                        str(late) if late else "")
                for c, v in enumerate(vals):
                    it = QTableWidgetItem(v)
                    it.setData(Qt.UserRole, a["id"])
                    if c == 0:
                        strong(it, self.table)
                    if c == 6:
                        risk_gauge.set_tone(it, "danger" if late else STATUS_TONES[a["status"]])
                    self.table.setItem(r, c, it)
        self.count.setText(t("t_count", n=len(rows), late=sum(is_overdue(a, today) for a in rows),
                             waiting=sum(a["status"] == "done" for a in rows)))
        self.fit_columns()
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
        allow(self.b_open, "" if a is not None else tr("why_row"))
        for status, b in self.b_status.items():
            allow(b, self._why_not(a, status))
        for b in (self.b_print, self.b_pdf):
            allow(b, self.win.why_not("export"))
        self.side.text.setText(rtl_html(self._side_html(a)) if a is not None else "")

    def _why_not(self, a, status: str) -> str:
        """Why this user cannot give the action that status, or an empty string."""
        if not self.win.can("edit"):
            return self.win.why_not("edit")
        if a is None:
            return tr("why_row")
        if a["status"] == status:
            return t("t_now")
        return t("verify_denied") if "verified" in (status, a["status"]) and not self.win.can("verify") else ""

    def _side_html(self, a) -> str:
        """The whole action: the table shortens long texts."""
        late = days_late(a)
        tone = "danger" if late else STATUS_TONES[a["status"]]
        status = status_text(a["status"])
        pairs = [(t("a_status"), f"<b style='color:{theme.css('tone_' + tone)}'>{escape(status)}</b>"),
                 (t("a_resp"), escape(a["responsible"] or "—")), (t("a_due"), f"<b>{escape(a['due'] or '—')}</b>")]
        if late:
            pairs.append((t("t_late"), f"<b style='color:{theme.css('tone_danger')}'>{late}</b>"))
        pairs.append((t("t_insp"), escape(a["inspection_date"])))
        city = self.cities.get(a["id"], "")
        note = (facility_panel.heading(t("a_note")) + f"<p style='margin:2px 0'>{escape(a['note'])}</p>"
                if a["note"] else "")
        return (facility_panel.heading(a["facility"], 13) + facility_panel.muted(escape(city or "—"))
                + f"<p style='margin-bottom:8px'>{escape(a['description'])}</p>" + facility_panel.rows(pairs) + note)

    def set_status(self, status: str) -> None:
        a = self.current()
        if a is None or self._why_not(a, status):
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
        today = date.today()
        body = []
        for a in self.rows:
            late = days_late(a, today)
            vals = (a["facility"], self.cities[a["id"]], a["inspection_date"], a["description"],
                    a["responsible"] or "—", a["due"] or "—", status_text(a["status"]), str(late) if late else "")
            body.append("<tr>" + "".join(
                f"<td{' nowrap' if c in (2, 5) else ''}>{escape(v)}</td>" for c, v in enumerate(vals)) + "</tr>")
        return paper.document(
            paper.head(self.win) + f"<h2>{t('p_title', what=escape(self.view.currentText()))}</h2>"
            f"<p>{t('p_date', d=today.isoformat())}<br>{escape(self.count.text())}</p>"
            + paper.grid([t(c) for c in self.COLS], body))

    def _log(self, action: str, target: str) -> None:
        self.win.db.log(action, target, json.dumps({"view": self.view.currentData(), "rows": len(self.rows)}))

    def print_list(self) -> None:
        if self.win.can("export"):
            printer = paper.preview(self, t("t_print"), t("t_title"), self.document(), landscape=True)
            if printer:
                self._log("actions_print", printer)

    def save_pdf(self, path: Path | None = None) -> None:
        if self.win.can("export"):
            paper.save(self, t("t_pdf"), t("t_title"), self.win.db.path.with_name("actions.pdf"), self.document,
                       lambda p: self._log("actions_pdf", p.name), landscape=True, path=path)
