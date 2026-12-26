"""Report page: the first sections as they will be printed, what the report holds, and the exports."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication, QPushButton, QTextBrowser

from . import facility_panel
from .i18n import language, rtl_html
from .pages import Page, SidePanel, heading_label, muted_label, section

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
        "s1": "Summary by risk level",
        "s2": "Ranked facilities",
        "s3": "Risk map",
        "s4": "Farmer chart",
        "s5": "One section per facility with its sources, population and response facilities",
        "s6": "Method and weights",
        "warning": "The PDF holds exact locations and serial numbers: keep it for official use only.",
        "save": "Save Report as PDF",
        "data": "Export the data",
        "xlsx": "Excel",
        "denied": "You need the export permission to export the data.",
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
        "s1": "الملخص حسب مستوى الخطر",
        "s2": "المنشآت مرتبة حسب الخطر",
        "s3": "خريطة المخاطر",
        "s4": "منحنى Farmer",
        "s5": "قسم لكل منشأة بمصادرها والسكان وجهات الاستجابة",
        "s6": "المنهجية والأوزان",
        "warning": "يتضمن الملف المواقع الدقيقة والأرقام التسلسلية: للاستخدام الرسمي فقط.",
        "save": "حفظ التقرير PDF",
        "data": "تصدير البيانات",
        "xlsx": "Excel",
        "denied": "تحتاج صلاحية التصدير لتصدير البيانات.",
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
        self.b_save.setEnabled(win.can("report"))
        for b in self.exports:
            b.setEnabled(win.can("export"))
            b.setToolTip("" if win.can("export") else t("denied"))
        self.approval = load_approval(win.db)
        ref = self.approval.get("ref", "")
        rows = (
            (t("facilities"), str(len(win.items))),
            (t("sources"), str(sum(len(f.sources) for f, _ in win.items))),
            (t("layers"), str(sum(ov.visible for ov in win.overlays))),
            (t("method"), t("approved", ref=ref) if ref else t("not_approved")),
        )
        parts = "".join(f"<li style='margin-bottom:3px'>{t(f's{n}')}</li>" for n in range(1, 7))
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
        from .report import fill_preview

        win = self.win
        self._shown = (win.items, self._extras())
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            width = self.view.viewport().width() - 40
            fill_preview(
                self.view.document(),
                win.items,
                win.cfg,
                win.db.path.name,
                win.overlays,
                self.approval,
                width,
            )
        finally:
            QApplication.restoreOverrideCursor()
