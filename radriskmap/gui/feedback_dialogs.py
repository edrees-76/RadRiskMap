"""Users' notes and suggestions: send one from anywhere, follow its answer, and (admin) answer them.

Notes stay in the database (no network); the register prints or saves them as PDF for the
development team."""
from __future__ import annotations

import json
from datetime import datetime
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QTextDocument
from PySide6.QtPrintSupport import QPrinter, QPrintPreviewDialog
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QHBoxLayout, QLabel, QMessageBox,
                               QPlainTextEdit, QPushButton, QSplitter, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from .. import __version__
from ..db import FEEDBACK_KIND, FEEDBACK_STATUS
from . import risk_gauge, theme
from .facility_details import PRINT_CSS, _a4, write_pdf
from .forms import Field, close_button, field_grid, form_card, form_layout
from .i18n import language, rtl_html, tr
from .pages import heading_label, muted_label, plain_table, scaled, strong
from .widgets import ResizableDialog

AREAS = ("map", "list", "entry", "import", "inspections", "actions", "plan", "emergency", "reports",
         "users", "help", "other")
STATUS_TONES = {"new": "info", "review": "warn", "done": "ok", "declined": "neutral"}

_T = {
    "en": {
        "send_title": "Note or Suggestion",
        "intro": "Tell us what went wrong, what is missing or what could be easier. Every note is kept with "
                 "your name and answered by the administrator; you can follow it in Help › My Notes.",
        "kind": "Type:", "k_problem": "Problem / error", "k_suggestion": "Suggestion / improvement",
        "k_data": "Data correction", "k_question": "Question",
        "area": "Where:", "a_map": "Map", "a_list": "Facility list", "a_entry": "Facility and source entry",
        "a_import": "Import", "a_inspections": "Inspections", "a_actions": "Corrective actions",
        "a_plan": "Inspection plan", "a_emergency": "Emergency / incidents", "a_reports": "Reports and printing",
        "a_users": "Log-in and users", "a_help": "Help and manual", "a_other": "Other",
        "text": "Your note:", "placeholder": "What happened, what you expected, and the steps to see it again.",
        "high": "Important: it stops my work", "attach": "Attach the selected facility's name ({name})",
        "send": "Send", "empty": "Please write your note.",
        "sent": "Thank you. Your note was saved as {ref}. You can follow its answer in Help › My Notes.",
        "read_only": "The database is open read-only: notes cannot be saved now.",
        "reg_title": "Notes and Suggestions", "my_title": "My Notes",
        "show": "Show:", "s_all": "All", "s_open": "New and under review",
        "st_new": "New", "st_review": "Under review", "st_done": "Done", "st_declined": "Not adopted",
        "c_ref": "No.", "c_date": "Date", "c_user": "From", "c_kind": "Type", "c_area": "Where", "c_text": "Note",
        "c_status": "Status", "c_response": "Answer",
        "p_high": "important",
        "answer": "Answer", "status": "Status:", "response": "Answer to the user:", "b_save": "Save Answer",
        "saved": "Answer saved.", "context": "Context: {c}", "none": "No notes.",
        "count": "{n} notes · {new} new · {review} under review",
        "b_print": "Print", "b_pdf": "Save as PDF",
        "denied": "You need the export permission to print or save the notes.",
        "p_title": "Notes and suggestions — {what}", "p_date": "Printed on {d}",
    },
    "ar": {
        "send_title": "ملاحظة أو اقتراح",
        "intro": "أخبرنا بما لم يعمل، أو بما ينقص، أو بما يمكن أن يكون أسهل. تُحفظ كل ملاحظة باسمك ويرد عليها "
                 "مدير المنظومة، ويمكنك متابعتها من مساعدة ← ملاحظاتي.",
        "kind": "النوع:", "k_problem": "مشكلة / خطأ", "k_suggestion": "اقتراح / تحسين",
        "k_data": "تصحيح بيانات", "k_question": "سؤال",
        "area": "المكان:", "a_map": "الخريطة", "a_list": "قائمة المنشآت", "a_entry": "إدخال المنشأة والمصادر",
        "a_import": "الاستيراد", "a_inspections": "التفتيش", "a_actions": "الإجراءات التصحيحية",
        "a_plan": "خطة التفتيش", "a_emergency": "الطوارئ / الحوادث", "a_reports": "التقارير والطباعة",
        "a_users": "الدخول والمستخدمون", "a_help": "المساعدة والدليل", "a_other": "أخرى",
        "text": "ملاحظتك:", "placeholder": "ماذا حدث، وماذا كنت تتوقع، وخطوات تكرار ما حدث.",
        "high": "مهمة: تعطّل عملي", "attach": "إرفاق اسم المنشأة المحددة ({name})",
        "send": "إرسال", "empty": "يرجى كتابة ملاحظتك.",
        "sent": "شكراً لك. حُفظت ملاحظتك برقم {ref}، ويمكنك متابعة الرد عليها من مساعدة ← ملاحظاتي.",
        "read_only": "قاعدة البيانات مفتوحة للقراءة فقط: لا يمكن حفظ الملاحظات الآن.",
        "reg_title": "الملاحظات والاقتراحات", "my_title": "ملاحظاتي",
        "show": "عرض:", "s_all": "الكل", "s_open": "الجديدة وقيد الدراسة",
        "st_new": "جديدة", "st_review": "قيد الدراسة", "st_done": "نُفّذت", "st_declined": "لم تُعتمد",
        "c_ref": "الرقم", "c_date": "التاريخ", "c_user": "من", "c_kind": "النوع", "c_area": "المكان",
        "c_text": "الملاحظة", "c_status": "الحالة", "c_response": "الرد",
        "p_high": "مهمة",
        "answer": "الرد", "status": "الحالة:", "response": "الرد على المستخدم:", "b_save": "حفظ الرد",
        "saved": "حُفظ الرد.", "context": "السياق: {c}", "none": "لا توجد ملاحظات.",
        "count": "{n} ملاحظة · {new} جديدة · {review} قيد الدراسة",
        "b_print": "طباعة", "b_pdf": "حفظ PDF",
        "denied": "تحتاج صلاحية التصدير لطباعة الملاحظات أو حفظها.",
        "p_title": "الملاحظات والاقتراحات — {what}", "p_date": "طُبعت في {d}",
    },
}


def t(key: str, **kw) -> str:
    v = _T.get(language(), _T["en"]).get(key, _T["en"][key])
    return v.format(**kw) if kw else v


def ref(fid: int) -> str:
    return f"FB-{fid:04d}"


def kind_text(row) -> str:
    text = t(f"k_{row['kind']}")
    return f"{text} · {t('p_high')}" if row["priority"] == "high" else text


def area_text(area: str) -> str:
    return t(f"a_{area}") if area in AREAS else area


class FeedbackDialog(QDialog):
    """Write a note; ``area`` preselects where it is about."""

    def __init__(self, window, area: str = "other"):
        super().__init__(window)
        self.win = window
        self.setWindowTitle(t("send_title"))
        self.resize(scaled(600), scaled(520))
        lay = form_layout(self, self.windowTitle(), t("intro"))
        card, box = form_card()
        lay.addWidget(card, 1)
        self.kind = QComboBox()
        for k in FEEDBACK_KIND:
            self.kind.addItem(t(f"k_{k}"), k)
        self.kind.setCurrentIndex(1)  # suggestion
        self.area = QComboBox()
        for a in AREAS:
            self.area.addItem(t(f"a_{a}"), a)
        self.area.setCurrentIndex(max(0, AREAS.index(area) if area in AREAS else len(AREAS) - 1))
        box.addLayout(field_grid([[(Field(t("kind"), self.kind), 1), (Field(t("area"), self.area), 1)]], 2))
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText(t("placeholder"))
        box.addWidget(Field(t("text"), self.text), 1)
        self.high = QCheckBox(t("high"))
        box.addWidget(self.high)
        found = window._find(window.selected_id())
        self.facility = found[0].name if found else ""
        self.attach = QCheckBox(t("attach", name=self.facility))
        self.attach.setVisible(bool(self.facility))
        box.addWidget(self.attach)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(t("send"))
        bb.button(QDialogButtonBox.Cancel).setText(tr("btn_cancel"))
        bb.accepted.connect(self.send)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.saved_id: int | None = None

    def context(self) -> str:
        parts = [f"RadRiskMap {__version__}", language()]
        if self.attach.isChecked() and self.facility:
            parts.append(self.facility)
        return " · ".join(parts)

    def send(self) -> None:
        text = self.text.toPlainText().strip()
        if not text:
            QMessageBox.warning(self, t("send_title"), t("empty"))
            return
        self.saved_id = self.win.db.add_feedback(self.kind.currentData(), self.area.currentData(),
                                                 "high" if self.high.isChecked() else "normal", text,
                                                 self.context())
        QMessageBox.information(self, t("send_title"), t("sent", ref=ref(self.saved_id)))
        self.accept()


def send_feedback(window, area: str = "other") -> None:
    if window.session.read_only:
        QMessageBox.information(window, t("send_title"), t("read_only"))
        return
    FeedbackDialog(window, area).exec()


class FeedbackRegister(ResizableDialog):
    """Every note (administrator, who answers them) or the user's own notes and their answers."""
    COLS = ("c_ref", "c_date", "c_user", "c_kind", "c_area", "c_text", "c_status", "c_response")

    def __init__(self, window, mine: bool = False):
        super().__init__(window)
        self.win = window
        self.admin = window.can("users") and not mine
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(t("reg_title") if self.admin else t("my_title"))
        self.resize(scaled(1200), scaled(680))
        lay = form_layout(self, self.windowTitle())
        list_card, box = form_card()
        top = QHBoxLayout()
        top.addWidget(QLabel(t("show")))
        self.view = QComboBox()
        self.view.addItem(t("s_open"), "open")
        self.view.addItem(t("s_all"), "")
        for s in FEEDBACK_STATUS:
            self.view.addItem(t(f"st_{s}"), s)
        if not self.admin:
            self.view.setCurrentIndex(1)
        top.addWidget(self.view)
        top.addStretch()
        self.count = muted_label()
        self.count.setWordWrap(False)
        top.addWidget(self.count)
        box.addLayout(top)
        split = QSplitter(Qt.Vertical)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(12)
        self.table = plain_table([t(c) for c in self.COLS], stretch=5)
        self.table.setMinimumHeight(scaled(116))
        if not self.admin:
            self.table.setColumnHidden(2, True)
        box.addWidget(self.table, 1)
        split.addWidget(list_card)
        detail, dl = form_card()
        self.full = QLabel()
        self.full.setWordWrap(True)
        self.full.setTextInteractionFlags(Qt.TextSelectableByMouse)
        dl.addWidget(self.full)
        self.box = QWidget()
        bl = QVBoxLayout(self.box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(12)
        bl.addWidget(heading_label(t("answer")))
        self.status = QComboBox()
        for s in FEEDBACK_STATUS:
            self.status.addItem(t(f"st_{s}"), s)
        self.response = QPlainTextEdit()
        self.response.setFixedHeight(scaled(72))
        status = QVBoxLayout()
        status.addWidget(Field(t("status"), self.status))
        status.addStretch()
        fields = QHBoxLayout()
        fields.setSpacing(12)
        fields.addLayout(status, 1)
        fields.addWidget(Field(t("response"), self.response), 3)
        bl.addLayout(fields)
        self.b_save = QPushButton(t("b_save"))
        self.b_save.clicked.connect(self.save_answer)
        self.b_save.setObjectName("PrimaryCommand")
        self.b_save.setAutoDefault(False)
        save = QHBoxLayout()
        save.addWidget(self.b_save)
        save.addStretch()
        bl.addLayout(save)
        self.box.setVisible(self.admin)
        dl.addWidget(self.box)
        split.addWidget(detail)
        split.setStretchFactor(0, 3)
        lay.addWidget(split, 1)
        row = QHBoxLayout()
        self.b_print = QPushButton(t("b_print"))
        self.b_pdf = QPushButton(t("b_pdf"))
        self.b_print.clicked.connect(self.print_notes)
        self.b_pdf.clicked.connect(lambda: self.save_pdf())
        for b in (self.b_print, self.b_pdf):
            b.setEnabled(window.can("export"))
            b.setToolTip("" if window.can("export") else t("denied"))
            b.setVisible(self.admin)
            b.setAutoDefault(False)
            row.addWidget(b)
        row.addStretch()
        row.addWidget(close_button(self))
        lay.addLayout(row)
        self.view.currentIndexChanged.connect(lambda _: self.fill())
        self.table.itemSelectionChanged.connect(self._show_current)
        self.fill()

    def fill(self, keep: int | None = None) -> None:
        db = self.win.db
        everything = db.feedback() if self.admin else db.feedback(user=self.win.session.user.username)
        view = self.view.currentData()
        self.rows = [f for f in everything
                     if not view or (view == "open" and f["status"] in ("new", "review")) or f["status"] == view]
        self.table.setRowCount(len(self.rows))
        for r, f in enumerate(self.rows):
            vals = (ref(f["id"]), f["ts"][:10], f["user"], kind_text(f), area_text(f["area"]),
                    f["text"].replace("\n", " "), t(f"st_{f['status']}"), f["response"].replace("\n", " "))
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                it.setData(Qt.UserRole, f["id"])
                if c == 0:
                    strong(it, self.table)
                if c == 6:
                    risk_gauge.set_tone(it, STATUS_TONES[f["status"]])
                if c == 3 and f["priority"] == "high":
                    it.setForeground(QBrush(theme.color("error")))
                self.table.setItem(r, c, it)
        self.count.setText(t("count", n=len(everything), new=sum(f["status"] == "new" for f in everything),
                             review=sum(f["status"] == "review" for f in everything)))
        target = next((i for i, f in enumerate(self.rows) if f["id"] == keep), 0 if self.rows else -1)
        if target >= 0:
            self.table.setCurrentCell(target, 0)
        self._show_current()

    def current(self):
        r = self.table.currentRow()
        return self.rows[r] if 0 <= r < len(self.rows) else None

    def _show_current(self) -> None:
        f = self.current()
        self.box.setEnabled(f is not None and self.admin and not self.win.session.read_only)
        if f is None:
            self.full.setText(t("none"))
            self.response.clear()
            return
        head = f"<b>{ref(f['id'])}</b> · {escape(f['ts'].replace('T', ' ')[:16])} · {escape(f['user'])}"
        body = escape(f["text"]).replace("\n", "<br>")
        extra = f"<br><span style='color:{theme.css('muted')}'>{escape(t('context', c=f['context']))}</span>" \
            if f["context"] else ""
        answer = (f"<br><br><b>{t('c_response')}:</b> {escape(f['response']).replace(chr(10), '<br>')}"
                  f" <span style='color:{theme.css('muted')}'>({escape(f['responded_by'])} · "
                  f"{escape(f['responded'][:10])})</span>") if f["response"] else ""
        self.full.setText(rtl_html(f"{head}<br>{body}{extra}{answer}"))
        self.status.setCurrentIndex(FEEDBACK_STATUS.index(f["status"]))
        self.response.setPlainText(f["response"])

    def save_answer(self) -> None:
        f = self.current()
        if f is None or not self.admin:
            return
        self.win.db.respond_feedback(f["id"], self.status.currentData(), self.response.toPlainText())
        self.win.flash(t("saved"))
        self.fill(keep=f["id"])

    # ---- printing (export permission and audit)
    def document(self) -> QTextDocument:
        user = self.win.session.user
        by = tr("print_by", name=escape(user.display or user.username), when=datetime.now().strftime("%Y-%m-%d %H:%M"))
        head = "".join(f"<th>{t(c)}</th>" for c in self.COLS)
        body = []
        for f in self.rows:
            vals = (ref(f["id"]), f["ts"][:10], escape(f["user"]), escape(kind_text(f)), escape(area_text(f["area"])),
                    escape(f["text"]).replace("\n", "<br>") + (f"<br><small>{escape(f['context'])}</small>"
                                                               if f["context"] else ""),
                    t(f"st_{f['status']}"), escape(f["response"]).replace("\n", "<br>"))
            body.append("<tr>" + "".join(f"<td{' nowrap' if c in (0, 1) else ''}>{v}</td>"
                                         for c, v in enumerate(vals)) + "</tr>")
        html = (f"<p class='mark'>{tr('print_marking')}</p>"
                f"<p class='small'>{by} · {escape(self.win.db.path.name)} · RadRiskMap {__version__}</p><hr>"
                f"<h2>{t('p_title', what=escape(self.view.currentText()))}</h2>"
                f"<p>{t('p_date', d=datetime.now().date().isoformat())}<br>{escape(self.count.text())}</p>"
                f"<table width='100%' border='1' cellspacing='0' cellpadding='3'><tr>{head}</tr>{''.join(body)}"
                "</table>")
        doc = QTextDocument()
        doc.setDefaultStyleSheet(PRINT_CSS)
        with theme.forced("light"):
            doc.setHtml(f"<html><body>{rtl_html(html)}</body></html>")
        return doc

    def _log(self, action: str, target: str) -> None:
        self.win.db.log(action, target, json.dumps({"view": self.view.currentData(), "rows": len(self.rows)}))

    def print_notes(self) -> None:
        if not self.win.can("export"):
            return
        doc = self.document()
        printer = QPrinter(QPrinter.HighResolution)
        printer.setPageLayout(_a4(landscape=True))
        preview = QPrintPreviewDialog(printer, self)
        preview.setWindowTitle(t("b_print"))
        preview.paintRequested.connect(doc.print_)
        if preview.exec() == QDialog.Accepted:
            self._log("feedback_print", printer.printerName() or "printer")

    def save_pdf(self, path: Path | None = None) -> None:
        if not self.win.can("export"):
            return
        if path is None:
            p, _ = QFileDialog.getSaveFileName(self, t("b_pdf"), str(self.win.db.path.with_name("notes.pdf")),
                                               "PDF (*.pdf)")
            if not p:
                return
            path = Path(p)
        try:
            write_pdf(self.document(), path, t("reg_title"), landscape=True)
        except OSError as e:
            QMessageBox.critical(self, t("b_pdf"), tr("export_failed", err=e))
            return
        self._log("feedback_pdf", path.name)
