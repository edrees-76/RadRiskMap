"""Read-only window with everything about one facility, with print and PDF.

A printed card leaves the encrypted database, so it is guarded like an export: only
users allowed to export may print, the coordinate precision is chosen first (rounded
by default, the surroundings are then recalculated at the printed position), and
every print or PDF is written to the audit log."""
from __future__ import annotations

import dataclasses
import json
from datetime import datetime
from html import escape
from pathlib import Path

from PySide6.QtCore import QMarginsF
from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument
from PySide6.QtPrintSupport import QPrinter, QPrintPreviewDialog
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QMessageBox, QPushButton,
                               QTabWidget, QTextBrowser, QVBoxLayout)

from .. import __version__
from . import theme
from .export_dialog import ExportOptionsDialog
from .help_dialogs import breakdown_html
from .i18n import is_rtl, tr
from .widgets import ResizableDialog

PRINT_CSS = """
body { font-family: 'Segoe UI', 'Tahoma', sans-serif; font-size: 9pt; color: #222; }
.mark { color: #c92a2a; font-weight: bold; font-size: 11pt; }
.small { color: #555; font-size: 8pt; }
"""


class FacilityDetailsDialog(ResizableDialog):
    def __init__(self, window, facility_id: int):
        super().__init__(window)
        self.win = window
        self.facility_id = facility_id
        found = window._find(facility_id)
        self.facility = found[0]
        self.setWindowTitle(tr("details_win_title", name=self.facility.name))
        self.resize(1000, 640)
        lay = QVBoxLayout(self)
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        self.view.setHtml(window._full_card_html(self.facility))
        self.why = QTextBrowser()
        self.why.setOpenLinks(False)
        self.why.setHtml(breakdown_html(self.facility, window.cfg))
        self.tabs = QTabWidget()
        self.tabs.addTab(self.view, tr("details_tab"))
        self.tabs.addTab(self.why, tr("act_why").replace("&", ""))
        lay.addWidget(self.tabs, 1)
        box = QDialogButtonBox()
        self.print_button = QPushButton(tr("details_print"))
        self.pdf_button = QPushButton(tr("details_pdf"))
        allowed = window.can("export")
        for b in (self.print_button, self.pdf_button):
            b.setEnabled(allowed)
            b.setToolTip("" if allowed else tr("details_print_denied"))
            box.addButton(b, QDialogButtonBox.ActionRole)
        close = box.addButton(QDialogButtonBox.Close)
        close.setText(tr("btn_close"))
        box.rejected.connect(self.reject)
        self.print_button.clicked.connect(self.print_card)
        self.pdf_button.clicked.connect(self.save_pdf)
        lay.addWidget(box)

    # ------------------------------------------------------------ printing
    def _ask_precision(self) -> int | None | bool:
        """Decimal places for the coordinates, None for exact, False when cancelled."""
        options = ExportOptionsDialog(self, hint=tr("details_print_hint"), ok_text=tr("details_continue"))
        if not options.exec():
            return False
        return options.coordinate_decimals

    def document(self, decimals: int | None) -> QTextDocument:
        """Printable card: official-use marking, who printed it and when, then the card."""
        fac = self.facility
        if decimals is not None:  # rounded: the surroundings follow the printed position
            fac = dataclasses.replace(fac, lat=round(fac.lat, decimals), lon=round(fac.lon, decimals))
        user = self.win.session.user
        by = tr("print_by", name=escape(user.display or user.username),
                when=datetime.now().strftime("%Y-%m-%d %H:%M"))
        head = (f"<p class='mark'>{tr('print_marking')}</p>"
                f"<p class='small'>{by} · {escape(self.win.db.path.name)} · RadRiskMap {__version__}</p><hr>")
        if is_rtl():
            head = f"<div dir='rtl'>{head}</div>"
        doc = QTextDocument()
        doc.setDefaultStyleSheet(PRINT_CSS)
        with theme.forced("light"):  # paper keeps the light colours
            card = self.win._full_card_html(fac, width=None, decimals=decimals)
            why = breakdown_html(fac, self.win.cfg)
            doc.setHtml(f"<html><body>{head}{card}<hr>{why}</body></html>")
        return doc

    def _log(self, action: str, target: str, decimals: int | None) -> None:
        self.win.db.log(action, target, json.dumps({
            "facility": self.facility.name,
            "coordinates": "exact" if decimals is None else "rounded",
            "decimal_places": decimals,
        }, sort_keys=True, ensure_ascii=False))

    def print_card(self) -> None:
        decimals = self._ask_precision()
        if decimals is False:
            return
        doc = self.document(decimals)
        printer = QPrinter(QPrinter.HighResolution)
        printer.setPageLayout(_a4())
        preview = QPrintPreviewDialog(printer, self)
        preview.setWindowTitle(tr("details_print"))
        preview.paintRequested.connect(doc.print_)
        if preview.exec() == QDialog.Accepted:
            self._log("facility_print", printer.printerName() or "printer", decimals)

    def save_pdf(self) -> None:
        decimals = self._ask_precision()
        if decimals is False:
            return
        safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in self.facility.name).strip() or "facility"
        p, _ = QFileDialog.getSaveFileName(self, tr("details_pdf"),
                                           str(self.win.db.path.with_name(f"{safe}.pdf")), "PDF (*.pdf)")
        if not p:
            return
        try:
            write_pdf(self.document(decimals), Path(p), self.facility.name)
        except OSError as e:
            QMessageBox.critical(self, tr("details_pdf"), tr("export_failed", err=e))
            return
        self._log("facility_pdf", Path(p).name, decimals)
        QMessageBox.information(self, tr("details_pdf"), tr("rep_saved", path=p))


def _a4(landscape: bool = False) -> QPageLayout:
    return QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Landscape if landscape else QPageLayout.Portrait,
                       QMarginsF(14, 14, 14, 14), QPageLayout.Millimeter)


def write_pdf(doc: QTextDocument, path: Path, title: str, landscape: bool = False) -> None:
    writer = QPdfWriter(str(path))
    writer.setPageLayout(_a4(landscape))
    writer.setResolution(150)
    writer.setTitle(title)
    writer.setCreator(f"RadRiskMap {__version__}")
    doc.print_(writer)  # QTextDocument adds the page numbers
    if not path.exists():
        raise OSError(tr("details_pdf_failed"))
