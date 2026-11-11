"""Quarterly OODA review: the quarter's figures prepared by the program (Observe, Orient, Decide,
Act) and the committee's own record (attendees, observations, decisions, follow-up, next date).

A saved review keeps the figures as they were when it was saved, so it can be reprinted later."""
from __future__ import annotations

import json
from datetime import date, datetime
from html import escape
from pathlib import Path

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QTextDocument
from PySide6.QtPrintSupport import QPrinter, QPrintPreviewDialog
from PySide6.QtWidgets import (QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
                               QPushButton, QSpinBox, QSplitter, QTextBrowser, QVBoxLayout, QWidget)

from .. import __version__
from ..core.model import PENDING_ACTION, held
from ..core.review import default_quarter, next_quarter, previous_quarter, quarter_bounds
from ..core.risk import LEVEL_COLORS, LEVELS
from . import theme
from .facility_details import PRINT_CSS, _a4, write_pdf
from .i18n import language, level, ltr_dates, rtl_html, tr
from .widgets import ResizableDialog

LIST_MAX = 15  # facilities / actions listed by name in each section

_T = {
    "en": {
        "title": "Quarterly OODA Review", "year": "Year:", "quarter": "Quarter:", "q": "Q{q} ({a} – {b})",
        "b_refresh": "Recalculate Figures", "unsaved": "Not saved yet — figures calculated on {d}.",
        "saved_by": "Saved on {ts} by {user} — figures as of {d}.",
        "committee": "Committee record", "attendees": "Attendees:", "observations": "Key observations:",
        "decisions": "Decisions:", "followup": "Follow-up (who, by when):", "next": "Next review:",
        "b_save": "Save Review", "b_print": "Print", "b_pdf": "Save as PDF",
        "denied": "You need the export permission to print or save the review.",
        "saved": "Review {y}-Q{q} saved.", "discard": "Discard the unsaved changes to this review?",
        "o_title": "1. Observe — what changed this quarter", "or_title": "2. Orient — the situation now",
        "d_title": "3. Decide — what needs a decision", "a_title": "4. Act — what was done",
        "item": "Item", "value": "Number",
        "fac_created": "Facilities added", "fac_updated": "Facility records updated",
        "fac_deleted": "Facilities deleted", "src_added": "Sources added", "src_removed": "Sources removed",
        "src_status": "Source status changes", "inspections": "Inspections carried out",
        "inspected_facilities": "Facilities inspected", "actions_new": "Corrective actions required",
        "actions_done": "Actions done", "actions_verified": "Actions verified",
        "incidents_opened": "Lost / stolen source incidents", "incidents_closed": "Incidents closed",
        "feedback": "Users' notes received", "feedback_done": "Users' notes answered",
        "facilities": "Facilities in the register", "sources": "Sources held",
        "unranked": "Facilities without sources", "levels": "Facilities by risk level",
        "top": "Very high and high risk facilities", "approval": "Method (weights and intervals) approval",
        "approved": "approved — {ref} ({d})", "not_approved": "not yet approved by the technical committee",
        "due_now": "Inspections due now or overdue: {n}", "due_next": "Inspections due by the end of next quarter: {n}",
        "never": "Facilities never inspected: {n}", "open_inc": "Open lost / stolen source incidents: {n}",
        "pending": "Corrective actions pending: {n} ({late} overdue)", "waiting": "Done, awaiting verification: {n}",
        "overdue_list": "Overdue corrective actions", "due_list": "Inspections due now",
        "more": "… and {n} more", "nothing": "None.",
        "proposals": "Proposed for decision",
        "pr_due": "Schedule the {n} inspections due now (Data › Suggested Inspection Plan).",
        "pr_never": "Plan a first inspection of the {n} facilities never inspected.",
        "pr_overdue": "Follow up the {n} overdue corrective actions with those responsible.",
        "pr_waiting": "Verify the {n} actions reported done.",
        "pr_incident": "Review the {n} open lost / stolen source incidents.",
        "pr_approval": "Approve the risk weights and inspection intervals (technical committee).",
        "pr_feedback": "Study the {n} users' notes not yet answered.",
        "pr_none": "No item needs a decision from the figures; record the committee's own decisions below.",
        "prev": "Decisions of the previous review ({y}-Q{q})", "prev_none": "No previous review saved.",
        "c_fac": "Facility", "c_city": "City", "c_level": "Level", "c_due": "Due", "c_why": "Why",
        "c_action": "Action", "c_resp": "Responsible",
        "sign": "Chair of the committee: ______________________   Date: ____________",
        "p_title": "Quarterly OODA review — {y} Q{q}", "p_period": "Period {a} – {b}",
    },
    "ar": {
        "title": "المراجعة الربعية (OODA)", "year": "السنة:", "quarter": "الربع:", "q": "الربع {q} ({a} – {b})",
        "b_refresh": "إعادة حساب الأرقام", "unsaved": "لم تُحفظ بعد — حُسبت الأرقام في {d}.",
        "saved_by": "حُفظت في {ts} بواسطة {user} — الأرقام كما كانت في {d}.",
        "committee": "محضر اللجنة", "attendees": "الحضور:", "observations": "أهم الملاحظات:",
        "decisions": "القرارات:", "followup": "المتابعة (من، ومتى):", "next": "المراجعة القادمة:",
        "b_save": "حفظ المراجعة", "b_print": "طباعة", "b_pdf": "حفظ PDF",
        "denied": "تحتاج صلاحية التصدير لطباعة المراجعة أو حفظها.",
        "saved": "حُفظت مراجعة {y}-الربع {q}.", "discard": "تجاهل التعديلات غير المحفوظة على هذه المراجعة؟",
        "o_title": "1. رصد — ما الذي تغيّر خلال الربع", "or_title": "2. توجيه — الوضع الآن",
        "d_title": "3. قرار — ما يحتاج إلى قرار", "a_title": "4. تنفيذ — ما الذي نُفّذ",
        "item": "البند", "value": "العدد",
        "fac_created": "منشآت أُضيفت", "fac_updated": "تحديثات على بيانات المنشآت",
        "fac_deleted": "منشآت حُذفت", "src_added": "مصادر أُضيفت", "src_removed": "مصادر أُزيلت",
        "src_status": "تغييرات حالة المصادر", "inspections": "زيارات تفتيش نُفّذت",
        "inspected_facilities": "منشآت فُتّشت", "actions_new": "إجراءات تصحيحية مطلوبة",
        "actions_done": "إجراءات أُنجزت", "actions_verified": "إجراءات تُحقّق منها",
        "incidents_opened": "حوادث مصادر مفقودة / مسروقة", "incidents_closed": "حوادث أُغلقت",
        "feedback": "ملاحظات المستخدمين الواردة", "feedback_done": "ملاحظات رُدّ عليها",
        "facilities": "المنشآت في السجل", "sources": "المصادر الموجودة",
        "unranked": "منشآت بلا مصادر", "levels": "المنشآت حسب مستوى الخطر",
        "top": "المنشآت ذات الخطر المرتفع جداً والمرتفع", "approval": "اعتماد المنهجية (الأوزان والمدد)",
        "approved": "معتمدة — {ref} ({d})", "not_approved": "لم تعتمدها اللجنة الفنية بعد",
        "due_now": "تفتيش مستحق الآن أو متأخر: {n}", "due_next": "تفتيش مستحق حتى نهاية الربع القادم: {n}",
        "never": "منشآت لم تُفتَّش أبداً: {n}", "open_inc": "حوادث مصادر مفقودة / مسروقة مفتوحة: {n}",
        "pending": "إجراءات تصحيحية قائمة: {n} (منها {late} متأخرة)", "waiting": "أُنجزت وتنتظر التحقق: {n}",
        "overdue_list": "الإجراءات التصحيحية المتأخرة", "due_list": "التفتيش المستحق الآن",
        "more": "… و{n} أخرى", "nothing": "لا يوجد.",
        "proposals": "مقترحات للقرار",
        "pr_due": "جدولة زيارات التفتيش المستحقة الآن ({n}) (بيانات ← خطة التفتيش المقترحة).",
        "pr_never": "تخطيط أول تفتيش للمنشآت التي لم تُفتَّش أبداً ({n}).",
        "pr_overdue": "متابعة الإجراءات التصحيحية المتأخرة ({n}) مع الجهات المسؤولة.",
        "pr_waiting": "التحقق من الإجراءات المبلَّغ عن إنجازها ({n}).",
        "pr_incident": "مراجعة حوادث المصادر المفقودة / المسروقة المفتوحة ({n}).",
        "pr_approval": "اعتماد أوزان الخطر ومدد التفتيش (اللجنة الفنية).",
        "pr_feedback": "دراسة ملاحظات المستخدمين التي لم يُرد عليها ({n}).",
        "pr_none": "لا يوجد بند يحتاج قراراً من واقع الأرقام؛ سجّل قرارات اللجنة أدناه.",
        "prev": "قرارات المراجعة السابقة ({y}-الربع {q})", "prev_none": "لا توجد مراجعة سابقة محفوظة.",
        "c_fac": "المنشأة", "c_city": "المدينة", "c_level": "المستوى", "c_due": "الموعد", "c_why": "السبب",
        "c_action": "الإجراء", "c_resp": "الجهة المسؤولة",
        "sign": "رئيس اللجنة: ______________________   التاريخ: ____________",
        "p_title": "المراجعة الربعية (OODA) — {y} الربع {q}", "p_period": "الفترة {a} – {b}",
    },
}

COUNT_KEYS = ("fac_created", "fac_updated", "fac_deleted", "src_added", "src_removed", "src_status",
              "inspections", "inspected_facilities", "incidents_opened", "feedback")
ACT_KEYS = ("actions_new", "actions_done", "actions_verified", "incidents_closed", "feedback_done")
TABLE = "<table width='100%' border='1' cellspacing='0' cellpadding='3'>"


def t(key: str, **kw) -> str:
    v = _T.get(language(), _T["en"]).get(key, _T["en"][key])
    return v.format(**kw) if kw else v


def collect(window, year: int, quarter: int, today: date | None = None) -> dict:
    """The figures of a quarter (what happened in it) and of the register now."""
    from .actions_dialogs import is_overdue
    from .plan_dialog import current_plan, reasons_text
    from .settings_dialog import load_approval
    today = today or date.today()
    db = window.db
    start, end = quarter_bounds(year, quarter)
    items = window.items
    ranked = [(f, r) for f, r in items if held(f.sources)]
    plan = current_plan(window, today)
    _, next_end = quarter_bounds(*next_quarter(year, quarter))
    acts = db.actions()
    overdue = [a for a in acts if is_overdue(a, today)]
    due = [p for p in plan if p.due <= today]
    appr = load_approval(db)
    prev = db.review(*previous_quarter(year, quarter))
    feedback_open = sum(f["status"] in ("new", "review") for f in db.feedback())
    order = {lv: i for i, lv in enumerate(reversed(LEVELS))}
    top = sorted((x for x in ranked if x[1].level in ("very_high", "high")),
                 key=lambda x: (order[x[1].level], -(x[1].consequence + x[1].likelihood), x[0].name))
    return {
        "year": year, "quarter": quarter, "start": start.isoformat(), "end": end.isoformat(),
        "computed": today.isoformat(),
        "counts": db.period_counts(start.isoformat(), end.isoformat()),
        "now": {
            "facilities": len(items), "sources": sum(len(held(f.sources)) for f, _ in items),
            "unranked": len(items) - len(ranked),
            "levels": {lv: sum(r.level == lv for _, r in ranked) for lv in LEVELS},
            "due_now": len(due), "due_next": sum(p.due <= next_end for p in plan),
            "never": sum(p.last is None for p in plan),
            "incidents_open": len(db.incidents(open_only=True)),
            "actions_pending": sum(a["status"] in PENDING_ACTION for a in acts), "actions_overdue": len(overdue),
            "actions_waiting": sum(a["status"] == "done" for a in acts),
            "feedback_open": feedback_open,
            "approval": appr.get("ref", ""), "approval_date": appr.get("date", ""),
        },
        "top": [{"name": f.name, "city": f.city, "level": r.level} for f, r in top],
        "due": [{"name": p.name, "city": p.city, "due": p.due.isoformat(), "why": reasons_text(p)} for p in due],
        "overdue": [{"facility": a["facility"], "action": a["description"], "responsible": a["responsible"],
                     "due": a["due"]} for a in sorted(overdue, key=lambda a: a["due"])],
        "previous": ({"year": prev["year"], "quarter": prev["quarter"], "decisions": prev["decisions"],
                      "followup": prev["followup"]} if prev else None),
    }


def proposals(s: dict) -> list[str]:
    n = s["now"]
    out = []
    for key, value in (("pr_due", n["due_now"]), ("pr_never", n["never"]), ("pr_overdue", n["actions_overdue"]),
                       ("pr_waiting", n["actions_waiting"]), ("pr_incident", n["incidents_open"]),
                       ("pr_feedback", n.get("feedback_open", 0))):
        if value:
            out.append(t(key, n=value))
    if not n["approval"]:
        out.append(t("pr_approval"))
    return out


def _pairs(rows) -> str:
    body = "".join(f"<tr><td>{escape(k)}</td><td align='center'><b>{v}</b></td></tr>" for k, v in rows)
    return f"{TABLE}<tr><th>{t('item')}</th><th>{t('value')}</th></tr>{body}</table>"


def _list(rows: list[dict], cols: tuple[tuple[str, str], ...]) -> str:
    if not rows:
        return f"<p>{t('nothing')}</p>"
    head = "".join(f"<th>{t(c)}</th>" for _, c in cols)
    body = "".join("<tr>" + "".join(f"<td>{escape(str(r.get(k) or '—'))}</td>" for k, _ in cols) + "</tr>"
                   for r in rows[:LIST_MAX])
    more = f"<p>{t('more', n=len(rows) - LIST_MAX)}</p>" if len(rows) > LIST_MAX else ""
    return f"{TABLE}<tr>{head}</tr>{body}</table>{more}"


def _text(s: str) -> str:
    return escape(s).replace("\n", "<br>") if s.strip() else "—"


def figures_html(s: dict) -> str:
    """The four OODA sections prepared from the figures (``s`` from :func:`collect`)."""
    c, n = s["counts"], s["now"]
    levels = "".join(f"<td align='center' style='background:{LEVEL_COLORS[lv]};color:#111'>"
                     f"{escape(level(lv))}<br><b>{n['levels'][lv]}</b></td>" for lv in reversed(LEVELS))
    appr = t("approved", ref=escape(n["approval"]), d=escape(n["approval_date"])) if n["approval"] \
        else t("not_approved")
    top = [{"name": x["name"], "city": x["city"], "level": level(x["level"])} for x in s["top"]]
    props = proposals(s)
    prev = s.get("previous")
    prev_html = (f"<h4>{t('prev', y=prev['year'], q=prev['quarter'])}</h4><p>{_text(prev['decisions'])}</p>"
                 + (f"<p>{_text(prev['followup'])}</p>" if prev["followup"].strip() else "")) if prev \
        else f"<p>{t('prev_none')}</p>"
    return (
        f"<h3>{t('o_title')}</h3>" + _pairs((t(k), c.get(k, 0)) for k in COUNT_KEYS)
        + f"<h3>{t('or_title')}</h3>"
        + _pairs(((t("facilities"), n["facilities"]), (t("sources"), n["sources"]), (t("unranked"), n["unranked"])))
        + f"<p><b>{t('levels')}</b></p>{TABLE}<tr>{levels}</tr></table>"
        + f"<p><b>{t('top')}</b></p>" + _list(top, (("name", "c_fac"), ("city", "c_city"), ("level", "c_level")))
        + f"<p><b>{t('approval')}:</b> {appr}</p>"
        + f"<h3>{t('d_title')}</h3><p>"
        + "<br>".join((t("due_now", n=n["due_now"]), t("due_next", n=n["due_next"]), t("never", n=n["never"]),
                       t("open_inc", n=n["incidents_open"]),
                       t("pending", n=n["actions_pending"], late=n["actions_overdue"]),
                       t("waiting", n=n["actions_waiting"])))
        + f"</p><p><b>{t('due_list')}</b></p>"
        + _list(s["due"], (("name", "c_fac"), ("city", "c_city"), ("due", "c_due"), ("why", "c_why")))
        + f"<p><b>{t('overdue_list')}</b></p>"
        + _list(s["overdue"], (("facility", "c_fac"), ("action", "c_action"), ("responsible", "c_resp"),
                               ("due", "c_due")))
        + f"<p><b>{t('proposals')}</b></p>"
        + ("<ol>" + "".join(f"<li>{escape(p)}</li>" for p in props) + "</ol>" if props else f"<p>{t('pr_none')}</p>")
        + f"<h3>{t('a_title')}</h3>" + _pairs((t(k), c.get(k, 0)) for k in ACT_KEYS) + prev_html
    )


class ReviewDialog(ResizableDialog):
    def __init__(self, window, today: date | None = None):
        super().__init__(window)
        self.win = window
        self.today = today or date.today()
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(t("title"))
        self.resize(1300, 780)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        y, q = default_quarter(self.today)
        top.addWidget(QLabel(t("year")))
        self.year = QSpinBox()
        self.year.setRange(2020, self.today.year + 1)
        self.year.setValue(y)
        self.year.setLayoutDirection(Qt.LeftToRight)
        top.addWidget(self.year)
        top.addWidget(QLabel(t("quarter")))
        self.quarter = QComboBox()
        top.addWidget(self.quarter)
        self.state = QLabel()
        self.state.setStyleSheet(f"color:{theme.css('muted')};")
        top.addWidget(self.state, 1)
        self.b_refresh = QPushButton(t("b_refresh"))
        self.b_refresh.clicked.connect(self.recalculate)
        top.addWidget(self.b_refresh)
        lay.addLayout(top)
        split = QSplitter(Qt.Horizontal)
        self.view = QTextBrowser()
        split.addWidget(self.view)
        box = QGroupBox(t("committee"))
        form = QFormLayout(box)
        self.attendees = QLineEdit()
        self.observations = QPlainTextEdit()
        self.decisions = QPlainTextEdit()
        self.followup = QPlainTextEdit()
        self.next_date = QDateEdit()
        self.next_date.setCalendarPopup(True)
        self.next_date.setDisplayFormat("yyyy-MM-dd")
        self.next_date.setLayoutDirection(Qt.LeftToRight)
        form.addRow(t("attendees"), self.attendees)
        form.addRow(t("observations"), self.observations)
        form.addRow(t("decisions"), self.decisions)
        form.addRow(t("followup"), self.followup)
        form.addRow(t("next"), self.next_date)
        holder = QWidget()
        QVBoxLayout(holder).addWidget(box)
        split.addWidget(holder)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        lay.addWidget(split, 1)
        row = QHBoxLayout()
        self.b_save = QPushButton(t("b_save"))
        self.b_save.clicked.connect(self.save)
        self.b_save.setEnabled(window.can("edit"))
        row.addWidget(self.b_save)
        row.addStretch()
        self.b_print = QPushButton(t("b_print"))
        self.b_pdf = QPushButton(t("b_pdf"))
        self.b_print.clicked.connect(self.print_review)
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
        self._loading, self.dirty, self.saved = False, False, None
        for w in (self.attendees, self.observations, self.decisions, self.followup):
            w.textChanged.connect(self._touch)
        self.next_date.dateChanged.connect(lambda _: self._touch())
        self._fill_quarters(q)
        self.year.valueChanged.connect(lambda _: self._period_changed())
        self.quarter.currentIndexChanged.connect(lambda _: self._period_changed())
        self._period = (self.year.value(), self.quarter.currentData())
        self.load()

    def _fill_quarters(self, select: int) -> None:
        self.quarter.blockSignals(True)
        self.quarter.clear()
        for q in (1, 2, 3, 4):
            a, b = quarter_bounds(self.year.value(), q)
            self.quarter.addItem(ltr_dates(t("q", q=q, a=a.isoformat(), b=b.isoformat())), q)
        self.quarter.setCurrentIndex(select - 1)
        self.quarter.blockSignals(False)

    def _touch(self) -> None:
        if not self._loading:
            self.dirty = True

    def _confirm_discard(self) -> bool:
        return not self.dirty or QMessageBox.question(self, t("title"), t("discard")) == QMessageBox.Yes

    def _period_changed(self) -> None:
        wanted = (self.year.value(), self.quarter.currentData() or self._period[1])
        if wanted == self._period:
            return
        if not self._confirm_discard():
            self.year.blockSignals(True)
            self.year.setValue(self._period[0])
            self.year.blockSignals(False)
            self._fill_quarters(self._period[1])
            return
        self._fill_quarters(wanted[1])
        self._period = wanted
        self.load()

    def load(self) -> None:
        """The saved review of the chosen quarter, or fresh figures and an empty record."""
        y, q = self._period
        self._loading = True
        saved = self.win.db.review(y, q)
        if saved is not None:
            self.snapshot = json.loads(saved["snapshot"] or "{}") or collect(self.win, y, q, self.today)
            self.saved = saved
            self.attendees.setText(saved["attendees"])
            self.observations.setPlainText(saved["observations"])
            self.decisions.setPlainText(saved["decisions"])
            self.followup.setPlainText(saved["followup"])
            nd = QDate.fromString(saved["next_date"], "yyyy-MM-dd")
        else:
            self.snapshot = collect(self.win, y, q, self.today)
            self.saved = None
            for w in (self.attendees, self.observations, self.decisions, self.followup):
                w.clear()
            nd = QDate()
        if not nd.isValid():
            nxt = quarter_bounds(*next_quarter(*next_quarter(y, q)))[0]  # early in the quarter after the next
            nd = QDate(nxt.year, nxt.month, 1).addDays(-15)
        self.next_date.setDate(nd)
        self._loading = False
        self.dirty = False
        self._show()

    def recalculate(self) -> None:
        y, q = self._period
        self.snapshot = collect(self.win, y, q, self.today)
        self.dirty = True
        self._show()

    def _show(self) -> None:
        s = self.snapshot
        if self.saved is not None:
            self.state.setText(ltr_dates(t("saved_by", ts=self.saved["ts"].replace("T", " ")[:16], user=self.saved["user"],
                                           d=s.get("computed", ""))))
        else:
            self.state.setText(ltr_dates(t("unsaved", d=s.get("computed", ""))))
        with theme.forced("light"):
            self.view.setHtml(rtl_html(figures_html(s)))

    def record(self) -> dict:
        y, q = self._period
        start, end = quarter_bounds(y, q)
        return {"year": y, "quarter": q, "period_start": start.isoformat(), "period_end": end.isoformat(),
                "snapshot": json.dumps(self.snapshot, ensure_ascii=False),
                "attendees": self.attendees.text().strip(), "observations": self.observations.toPlainText().strip(),
                "decisions": self.decisions.toPlainText().strip(), "followup": self.followup.toPlainText().strip(),
                "next_date": self.next_date.date().toString("yyyy-MM-dd")}

    def save(self) -> None:
        if not self.win.can("edit"):
            return
        y, q = self._period
        self.win.db.save_review(self.record())
        self.saved = self.win.db.review(y, q)
        self.dirty = False
        self._show()
        self.win.flash(t("saved", y=y, q=q))

    def closeEvent(self, ev):  # noqa: N802
        if not self._confirm_discard():
            ev.ignore()
            return
        super().closeEvent(ev)

    # ---- printing (export permission and audit)
    def document(self) -> QTextDocument:
        y, q = self._period
        s = self.snapshot
        user = self.win.session.user
        by = tr("print_by", name=escape(user.display or user.username), when=datetime.now().strftime("%Y-%m-%d %H:%M"))
        rec = self.record()
        committee = (f"<h3>{t('committee')}</h3>"
                     + "".join(f"<p><b>{t(k)}</b><br>{_text(rec[k])}</p>"
                               for k in ("attendees", "observations", "decisions", "followup"))
                     + f"<p><b>{t('next')}</b> {escape(rec['next_date'])}</p><br><p>{t('sign')}</p>")
        html = (f"<p class='mark'>{tr('print_marking')}</p>"
                f"<p class='small'>{by} · {escape(self.win.db.path.name)} · RadRiskMap {__version__}</p><hr>"
                f"<h2>{t('p_title', y=y, q=q)}</h2>"
                f"<p>{t('p_period', a=s['start'], b=s['end'])} · {escape(self.state.text())}</p>"
                + figures_html(s) + committee)
        doc = QTextDocument()
        doc.setDefaultStyleSheet(PRINT_CSS)
        with theme.forced("light"):
            doc.setHtml(f"<html><body>{rtl_html(html)}</body></html>")
        return doc

    def _log(self, action: str, target: str) -> None:
        y, q = self._period
        self.win.db.log(action, target, f"{y}-Q{q}")

    def print_review(self) -> None:
        if not self.win.can("export"):
            return
        doc = self.document()
        printer = QPrinter(QPrinter.HighResolution)
        printer.setPageLayout(_a4())
        preview = QPrintPreviewDialog(printer, self)
        preview.setWindowTitle(t("b_print"))
        preview.paintRequested.connect(doc.print_)
        if preview.exec() == QDialog.Accepted:
            self._log("review_print", printer.printerName() or "printer")

    def save_pdf(self, path: Path | None = None) -> None:
        if not self.win.can("export"):
            return
        y, q = self._period
        if path is None:
            p, _ = QFileDialog.getSaveFileName(self, t("b_pdf"),
                                               str(self.win.db.path.with_name(f"review_{y}_Q{q}.pdf")), "PDF (*.pdf)")
            if not p:
                return
            path = Path(p)
        try:
            write_pdf(self.document(), path, t("title"))
        except OSError as e:
            QMessageBox.critical(self, t("b_pdf"), tr("export_failed", err=e))
            return
        self._log("review_pdf", path.name)
