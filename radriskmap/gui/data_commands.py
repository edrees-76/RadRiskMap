"""Main-window import, export and report commands."""

from __future__ import annotations

import json
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
from .. import excel_io, export
from ..demo import demo_facilities
from .i18n import is_rtl, language, tr


class DataCommands:
    def import_overlay(self):
        """Read a HotSpot / KML / KMZ / GeoJSON file into a new layer; returns it or None."""
        p, _ = QFileDialog.getOpenFileName(
            self,
            tr("act_import_overlay").replace("&", "").rstrip("."),
            str(self.db.path.parent),
            tr("ov_filter") + " (*.kml *.kmz *.geojson *.json)",
        )
        if not p:
            return None
        from ..geo.overlay import read_file

        try:
            ov = read_file(Path(p))
        except Exception as e:  # malformed XML / JSON, empty file ...
            QMessageBox.critical(
                self,
                tr("act_import_overlay").replace("&", "").rstrip("."),
                tr("ov_unreadable", err=e),
            )
            return None
        self.db.save_overlay(ov, f"{Path(p).name} · {len(ov.shapes)}")
        self.overlays.append(ov)
        self.map.set_overlays(self.overlays)
        self.map.fit_overlay(ov)
        self.tabs.setCurrentWidget(self.map)
        return ov

    def import_overlay_and_show(self) -> None:
        if self.import_overlay() is not None:
            self.show_overlays()

    def load_demo(self) -> None:
        if self.items:  # fictional facilities must never mix with the real register
            QMessageBox.information(self, tr("act_demo").replace("&", ""), tr("demo_only_empty"))
            return
        demo_names = {f.name for ar in (True, False) for f in demo_facilities("", ar)}
        if any(f.name.startswith(n) for f, _ in self.items for n in demo_names):
            QMessageBox.information(self, tr("act_demo").replace("&", ""), tr("demo_exists"))
            return
        if (
            QMessageBox.question(self, tr("act_demo").replace("&", ""), tr("confirm_demo"))
            != QMessageBox.Yes
        ):
            return
        self.db.save_many(demo_facilities(tr("demo_suffix"), language() == "ar"), "demo_load")
        self.refresh()
        self.map.fit_country()

    def make_report(self) -> None:
        p, _ = QFileDialog.getSaveFileName(
            self,
            tr("act_report").replace("&", "").rstrip("."),
            str(self.db.path.with_name(f"radriskmap_report_{language()}.pdf")),
            "PDF (*.pdf)",
        )
        if not p:
            return
        from .report import save_pdf

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            from .settings_dialog import load_approval

            save_pdf(
                Path(p),
                self.items,
                self.cfg,
                self.db.path.name,
                self.overlays,
                load_approval(self.db),
            )
            self.db.log("report_pdf", Path(p).name, str(len(self.items)))
        finally:
            QApplication.restoreOverrideCursor()
        QMessageBox.information(
            self, tr("act_report").replace("&", "").rstrip("."), tr("rep_saved", path=p)
        )

    def _xlsx_path(self, save: bool, name: str) -> Path | None:
        if save:
            p, _ = QFileDialog.getSaveFileName(
                self, tr("tb_export"), str(self.db.path.with_name(name)), "Excel (*.xlsx)"
            )
        else:
            p, _ = QFileDialog.getOpenFileName(
                self,
                tr("act_import_xlsx").replace("&", ""),
                str(self.db.path.parent),
                "Excel (*.xlsx *.xlsm)",
            )
        return Path(p) if p else None

    def save_template(self) -> None:
        p = self._xlsx_path(True, tr("xlsx_template_name"))
        if p:
            excel_io.write_workbook(p, [], language(), template=True)
            QMessageBox.information(
                self, tr("act_template_xlsx").replace("&", ""), tr("xlsx_template_saved", path=p)
            )

    def export_excel(self) -> None:
        p = self._xlsx_path(True, "radriskmap_register.xlsx")
        if p:
            facs = [f for f, _ in self.items]
            excel_io.write_workbook(p, facs, language())
            self.db.log("export_xlsx", p.name, str(len(facs)))
            QMessageBox.information(self, tr("tb_export"), tr("exported", n=len(facs), path=p))

    def import_excel(self) -> None:
        p = self._xlsx_path(False, "")
        if not p:
            return
        title = tr("act_import_xlsx").replace("&", "").rstrip(".")
        try:
            res = excel_io.read_workbook(p)
        except Exception as e:  # unreadable / not an Excel file
            QMessageBox.critical(self, title, tr("xlsx_unreadable", err=e))
            return
        self._confirm_import(res, title, "import_excel", p.name)

    def import_register(self) -> None:
        """External register (RAIS+ export, any Excel / CSV) through the column-mapping dialog."""
        from .register_dialog import RegisterImportDialog

        dlg = RegisterImportDialog(self, str(self.db.path.parent))
        if dlg.exec() and dlg.result is not None:
            self._confirm_import(dlg.result, dlg.windowTitle(), "import_register", dlg.path.name)

    def _confirm_import(self, res, title: str, action: str, filename: str) -> None:
        """Summary (new / skipped / rows with errors), confirmation, then one audited save."""
        existing = {f.name.strip().lower() for f, _ in self.items}
        new = [f for f in res.facilities if f.name.strip().lower() not in existing]
        dup = [f.name for f in res.facilities if f.name.strip().lower() in existing]
        lines = [
            tr("xlsx_summary", rows=res.rows, facs=len(new), srcs=sum(len(f.sources) for f in new))
        ]
        lines.extend(res.review_lines())
        if res.approximate:
            lines.append(tr("reg_approx_note", n=res.approximate))
        if dup:
            lines.append(
                tr(
                    "xlsx_dups",
                    n=len(dup),
                    names="، ".join(dup[:10]) if is_rtl() else ", ".join(dup[:10]),
                )
            )
        if res.errors:
            lines.append(tr("xlsx_errors", n=len(res.errors)))
            lines += [
                f"  • {tr('xlsx_row', row=r)}: {self._xlsx_error(e)}" for r, e in res.errors[:25]
            ]
            if len(res.errors) > 25:
                lines.append("  …")
        if not new:
            QMessageBox.warning(self, title, "\n".join(lines + ["", tr("xlsx_nothing")]))
            return
        box = QMessageBox(
            QMessageBox.Question,
            title,
            "\n".join(lines + ["", tr("xlsx_confirm")]),
            QMessageBox.Yes | QMessageBox.No,
            self,
        )
        if box.exec() != QMessageBox.Yes:
            return
        self.db.save_many(new, action, filename)
        self.refresh()
        self.map.fit_country()

    @staticmethod
    def _xlsx_error(e: str) -> str:
        key, _, detail = e.partition(":")
        return tr(f"xlsx_err_{key}", detail=detail)

    def export(self, kind: str) -> None:
        if not self.can("export"):
            return
        from .export_dialog import ExportOptionsDialog
        options = ExportOptionsDialog(self)
        if not options.exec():
            return
        filters = {"csv": "CSV (*.csv)", "geojson": "GeoJSON (*.geojson)", "kml": "KML (*.kml)"}
        p, _ = QFileDialog.getSaveFileName(
            self, tr("tb_export"), str(self.db.path.with_name(f"radriskmap.{kind}")), filters[kind]
        )
        if not p:
            return
        try:
            getattr(export, f"to_{kind}")(
                self.items, Path(p), coordinate_decimals=options.coordinate_decimals
            )
        except OSError as e:
            QMessageBox.critical(self, tr("tb_export"), tr("export_failed", err=e))
            return
        self.db.log(f"export_{kind}", Path(p).name, json.dumps({
            "facilities": len(export.ranked(self.items)),
            "coordinates": "exact" if options.coordinate_decimals is None else "rounded",
            "decimal_places": options.coordinate_decimals,
        }, sort_keys=True))
        QMessageBox.information(self, tr("tb_export"), tr("exported", n=len(export.ranked(self.items)), path=p))
