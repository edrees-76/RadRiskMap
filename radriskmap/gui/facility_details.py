"""Read-only window with everything about one facility, with print and PDF.

A printed card leaves the encrypted database, so it is guarded like an export: only
users allowed to export may print, the coordinate precision is chosen first (rounded
by default, the surroundings are then recalculated at the printed position), and
every print or PDF is written to the audit log."""
from __future__ import annotations

import dataclasses
import json

from PySide6.QtGui import QTextDocument
from PySide6.QtWidgets import (QDialogButtonBox, QPushButton,
                               QTabWidget, QTextBrowser, QVBoxLayout)

from . import paper, theme
from .export_dialog import ExportOptionsDialog
from .help_dialogs import breakdown_html
from .i18n import tr
from .widgets import ResizableDialog, allow


class FacilityDetailsDialog(ResizableDialog):
    def __init__(self, window, facility_id: int):
        super().__init__(window)
        self.win = window
        self.facility_id = facility_id
        found = window._find(facility_id)
        self.facility = found[0]
        self.setWindowTitle(tr("details_win_title", name=self.facility.name))
        self.resize(1000, 720)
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
        for b in (self.print_button, self.pdf_button):
            allow(b, window.why_not("export"))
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
        """Printable card: who printed it and when, then the card."""
        fac = self.facility
        if decimals is not None:  # rounded: the surroundings follow the printed position
            fac = dataclasses.replace(fac, lat=round(fac.lat, decimals), lon=round(fac.lon, decimals))
        with theme.forced("light"):  # paper keeps the light colours
            card = self.win._full_card_html(fac, width=None, decimals=decimals)
            return paper.document(paper.head(self.win), f"{card}<hr>{breakdown_html(fac, self.win.cfg)}")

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
        printer = paper.preview(self, tr("details_print"), self.facility.name, self.document(decimals))
        if printer:
            self._log("facility_print", printer, decimals)

    def save_pdf(self) -> None:
        decimals = self._ask_precision()
        if decimals is False:
            return
        safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in self.facility.name).strip() or "facility"
        paper.save(self, tr("details_pdf"), self.facility.name, self.win.db.path.with_name(f"{safe}.pdf"),
                   lambda: self.document(decimals), lambda p: self._log("facility_pdf", p.name, decimals))
