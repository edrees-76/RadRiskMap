"""Report page: the first sections as they will be printed, what the report holds, and the exports."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication, QPushButton, QTextBrowser

from ..core.model import held
from . import facility_panel
from .i18n import language, rtl_html
from .pages import Page, SidePanel, heading_label, muted_label, section
from .widgets import allow

_T = {
    "en": {
        "title": "Register report",
        "preview": "Preview of the first sections",
        "preview_name": "Report preview",
        "holds": "In the PDF",
        "facilities": "Facilities",
        "sources": "Sources",
        "layers": "Imported map layers shown",
        "method": "Weights",
        "approved": "approved ({ref})",
        "not_approved": "not yet approved",
        "sections": "Sections",
        "s1": "Summary: key numbers, risk levels and cities",
        "s2": "Facilities with the highest risk",
        "s3": "Farmer chart",
        "s4": "Risk map",
        "s5": "Full report only: all facilities in order, a section for each with its sources, and the method",
        "warning": "You choose when saving: the summary for the leadership, without coordinates or serial numbers, "
                   "or the full report. Both are for official use only.",
        "save": "Save Report as PDF...",
        "data": "Export the data",
        "xlsx": "Excel",
    },
    "ar": {
        "title": "تقرير السجل",
        "preview": "معاينة الأقسام الأولى",
        "preview_name": "معاينة التقرير",
        "holds": "محتوى ملف PDF",
        "facilities": "المنشآت",
        "sources": "المصادر",
        "layers": "طبقات مستوردة ظاهرة",
        "method": "أوزان التقييم",
        "approved": "معتمدة ({ref})",
        "not_approved": "لم تُعتمد بعد",
        "sections": "الأقسام",
        "s1": "الملخص: الأرقام الرئيسية ومستويات الخطر والمدن",
        "s2": "المنشآت الأعلى خطراً",
        "s3": "منحنى Farmer",
        "s4": "خريطة المخاطر",
        "s5": "في التقرير الكامل فقط: ترتيب كل المنشآت، وقسم لكل منشأة بمصادرها، والمنهجية",
        "warning": "تختار عند الحفظ: ملخصاً للقيادة بلا إحداثيات وبلا أرقام تسلسلية، أو التقرير الكامل. "
                   "وكلاهما للاستخدام الرسمي فقط.",
        "save": "حفظ التقرير PDF...",
        "data": "تصدير البيانات",
        "xlsx": "Excel",
    },
}


def t(key: str, **kw) -> str:
    v = _T.get(language(), _T["en"]).get(key, _T["en"][key])
    return v.format(**kw) if kw else v


class ReportPage(Page):
    def __init__(self, window):
        super().__init__(window)
        self.head.addWidget(heading_label(t("title")))
        self.head.addWidget(muted_label(t("preview")), 1)
        card, lay = section()
        self.view = QTextBrowser()
        self.view.setObjectName("Paper")  # white in both themes, like the printed sheet
        self.view.setAccessibleName(t("preview_name"))
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        paper = self.view.palette()
        paper.setColor(QPalette.ColorRole.Text, Qt.GlobalColor.black)
        self.view.setPalette(paper)
        lay.addWidget(self.view)
        self.body.addWidget(card, 3)

        self.side = SidePanel()
        self.b_save = QPushButton(t("save"))
        self.b_save.setObjectName("PrimaryCommand")
        self.b_save.clicked.connect(window.make_report)
        self.side.add_commands(self.b_save)
        self.side.commands.addSpacing(6)
        self.side.commands.addWidget(muted_label(t("data")))
        self.exports = [QPushButton(text) for text in (t("xlsx"), "CSV", "GeoJSON", "KML")]
        self.exports[0].clicked.connect(window.export_excel)
        for b, kind in zip(self.exports[1:], ("csv", "geojson", "kml"), strict=True):
            b.clicked.connect(lambda _=False, k=kind: window.export(k))
        self.side.add_commands(*self.exports[:2])
        self.side.add_commands(*self.exports[2:])
        self.body.addWidget(self.side, 1)
        self._shown: tuple | None = None  # the register list and layers the preview was made from
        self._timer = QTimer(self)  # draws after the page itself is on screen
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._preview)
        self.refresh()

    def refresh(self) -> None:
        from .settings_dialog import load_approval

        win = self.win
        for b in (self.b_save, *self.exports):  # what leaves the program needs the same permission
            allow(b, win.why_not("export"))
        self.approval = load_approval(win.db)
        ref = self.approval.get("ref", "")
        rows = (
            (t("facilities"), str(len(win.items))),
            (t("sources"), str(sum(len(held(f.sources)) for f, _ in win.items))),
            (t("layers"), str(sum(ov.visible for ov in win.overlays))),
            (t("method"), t("approved", ref=ref) if ref else t("not_approved")),
        )
        parts = "".join(f"<li style='margin-bottom:3px'>{t(f's{n}')}</li>" for n in range(1, 6))
        self.side.text.setText(
            rtl_html(
                facility_panel.heading(t("holds"), 13)
                + facility_panel.rows(rows, 60)
                + facility_panel.heading(t("sections"))
                + f"<ol style='margin-top:0'>{parts}</ol><p>{facility_panel.muted(t('warning'))}</p>"
            )
        )
        if (
            self._shown is None
            or self._shown[0] is not win.items
            or self._shown[1] != self._extras()
        ):
            self._timer.start(0)

    def _extras(self) -> tuple:
        """What the preview shows besides the register."""
        return tuple(ov.name for ov in self.win.overlays if ov.visible), self.approval.get(
            "ref", ""
        )

    def _preview(self) -> None:
        from .report import Report, fill_preview

        win = self.win
        self._shown = (win.items, self._extras())
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            width = self.view.viewport().width() - 40
            fill_preview(self.view.document(), Report.of(win, full=False), width)
        finally:
            QApplication.restoreOverrideCursor()
