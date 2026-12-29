"""Main-window import, export and report commands."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QMessageBox

from .. import excel_io, export
from ..demo import demo_facilities
from ..rais.reader import is_rais_file
from .i18n import counted, isolated, language, shown_path, speaking, tr
from .progress import Cancelled, Step, progress
from .reasons import reason
from .report_choice import Choice


def _in_language(step: Step) -> Step:
    """The progress bar lets the window live on: that happens in the language of the program, not in
    the one of the report."""
    lang = language()

    def own(done: int, of: int) -> None:
        with speaking(lang):
            step(done, of)

    return own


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

    def _write(self, title: str, name: str, filters: str, write: Callable[[Path, Step], None]) -> Path | None:
        """Ask where, write with a progress bar, and say so when it fails or is cancelled."""
        p, _ = QFileDialog.getSaveFileName(self, title, str(self.db.path.with_name(name)), filters)
        if not p:
            return None
        path = Path(p)
        try:
            with progress(self, title, tr("export_writing")) as step:
                write(path, step)
        except Cancelled:
            QMessageBox.information(self, title, tr("export_cancelled"))
            return None
        except OSError as e:
            QMessageBox.critical(self, title, tr("export_failed", err=reason(e)))
            return None
        return path

    def _log_export(self, action: str, path: Path, facilities: int, decimals: int | None, **more) -> None:
        self.db.log(action, path.name, json.dumps({
            "facilities": facilities,
            "coordinates": "exact" if decimals is None else "rounded",
            "decimal_places": decimals,
            **more,
        }, sort_keys=True))

    def make_report(self) -> None:
        """The national report: it leaves the program, so it needs the export permission."""
        if not self.can("export"):
            return
        from .export_dialog import ReportOptionsDialog
        from .report import Report, save_pdf

        options = ReportOptionsDialog(self)
        if not options.exec():
            return
        full, decimals = options.full, options.coordinate_decimals
        path = self._write(
            options.windowTitle(),
            f"radriskmap_{'report' if full else 'summary'}_{language()}.pdf",
            "PDF (*.pdf)",
            lambda p, step: save_pdf(p, Report.of(self, full, decimals if full else None), step),
        )
        if path is None:
            return
        if full:
            self._log_export("report_pdf", path, len(self.items), decimals, part="full")
        else:
            self.db.log("report_pdf", path.name, json.dumps({"facilities": len(self.items), "part": "summary"}))
        QMessageBox.information(self, options.windowTitle(), tr("file_saved", path=shown_path(path)))

    def save_chosen_report(self, kind: str, choice: Choice) -> None:
        """A report as it was put together on the reports page, as PDF."""
        if not self.can("export"):
            return
        from .report_page import kind_name, report_module

        title, module, made = kind_name(kind), report_module(kind), []

        def write(path: Path, step: Step) -> None:
            step = _in_language(step)
            with speaking(choice.lang):
                made.append(module.chosen(self, choice))
                module.save_pdf(path, made[0], step)

        path = self._write(title, f"radriskmap_{self._report_name(kind, choice)}_{choice.lang}.pdf", "PDF (*.pdf)", write)
        if path is None:
            return
        self._log_report("report_pdf", path.name, kind, choice, len(made[0].items))
        QMessageBox.information(self, title, tr("file_saved", path=shown_path(path)))

    def print_chosen_report(self, kind: str, choice: Choice) -> None:
        if not self.can("export"):
            return
        from . import paper
        from .report_page import kind_name, report_module

        title, module = kind_name(kind), report_module(kind)
        try:
            with progress(self, title, tr("report_making")) as bar:
                step = _in_language(bar)
                with speaking(choice.lang):
                    rep = module.chosen(self, choice)
                    docs = module.documents(rep, step)
                    heading, marking = rep.title, tr("rep_marking")
        except Cancelled:
            return
        printer = paper.preview(self, title, heading, docs, marking=marking, lang=choice.lang)
        if printer:
            self._log_report("report_print", printer, kind, choice, len(rep.items))

    @staticmethod
    def _report_name(kind: str, choice: Choice) -> str:
        return kind if kind != "national" else "report" if choice.full else "summary"

    def _log_report(self, action: str, target: str, kind: str, choice: Choice, facilities: int) -> None:
        from .report_page import report_module

        details = {
            "report": kind,
            "language": choice.lang,
            "facilities": facilities,
            "selection": {k: sorted(getattr(choice.selection, k)) for k in choice.selection.used},
            "hidden": sorted(choice.hidden),
        }
        if kind == "national":
            details["part"] = "full" if choice.full else "summary"
        if "location" in report_module(kind).boxes(choice.full):
            details["coordinates"] = (
                "hidden" if not choice.shows("location") else "exact" if choice.decimals is None else "rounded"
            )
            details["decimal_places"] = choice.decimals
        self.db.log(action, target, json.dumps(details, sort_keys=True, ensure_ascii=False))

    def save_template(self) -> None:
        title = tr("act_template_xlsx").replace("&", "").rstrip(".")
        path = self._write(title, tr("xlsx_template_name"), "Excel (*.xlsx)",
                           lambda p, step: excel_io.write_workbook(p, [], language(), template=True))
        if path is not None:
            QMessageBox.information(self, title, tr("xlsx_template_saved", path=shown_path(path)))

    def export_excel(self) -> None:
        facs = [f for f, _ in self.items]
        path = self._write(tr("tb_export"), "radriskmap_register.xlsx", "Excel (*.xlsx)",
                           lambda p, step: excel_io.write_workbook(p, facs, language()))
        if path is not None:
            self.db.log("export_xlsx", path.name, str(len(facs)))
            self._say_exported(len(facs), path)

    def _say_exported(self, facilities: int, path: Path) -> None:
        QMessageBox.information(self, tr("tb_export"),
                                tr("exported", n=counted(facilities, "facility"), path=shown_path(path)))

    def import_excel(self) -> None:
        title = tr("act_import_xlsx").replace("&", "").rstrip(".")
        chosen, _ = QFileDialog.getOpenFileName(self, title, str(self.db.path.parent), "Excel (*.xlsx *.xlsm)")
        if not chosen:
            return
        p = Path(chosen)
        if is_rais_file(p):
            QMessageBox.information(self, title, tr("reg_is_rais", name=isolated(p.name)))
            self.import_rais([p])
            return
        try:
            res = excel_io.read_workbook(p)
        except Exception as e:  # unreadable / not an Excel file
            QMessageBox.critical(self, title, tr("xlsx_unreadable", err=reason(e)))
            return
        self._confirm_import(res, title, "import_excel", p.name)

    def import_register(self) -> None:
        """External register (any Excel / CSV) through the column-mapping dialog."""
        from .register_dialog import RegisterImportDialog

        dlg = RegisterImportDialog(self, str(self.db.path.parent))
        if dlg.exec() and dlg.result is not None:
            self._confirm_import(dlg.result, dlg.windowTitle(), "import_register", dlg.path.name)
        elif dlg.rais_path is not None:
            self.import_rais([dlg.rais_path])

    def _confirm_import(self, res, title: str, action: str, filename: str) -> None:
        """What the file holds, the user's choices, then one audited save."""
        from ..import_plan import make_plan
        from .import_dialog import ImportReviewDialog, error_text

        if not res.rows:  # an empty sheet, or columns that are missing
            why = [error_text(e) for _, e in res.errors] or [tr("xlsx_nothing")]
            QMessageBox.warning(self, title, "\n".join(why))
            return
        dlg = ImportReviewDialog(self, title, make_plan(res, [f for f, _ in self.items]), filename)
        if not dlg.exec():
            return
        rows = dlg.approved_rows()
        notes = [("import_repeats", filename, ", ".join(map(str, rows)))] if rows else []
        self.db.save_many(dlg.facilities(), action, filename, notes)
        self.refresh()
        self.map.fit_country()
        QMessageBox.information(self, title, dlg.outcome())

    def export(self, kind: str) -> None:
        if not self.can("export"):
            return
        from .export_dialog import ExportOptionsDialog
        options = ExportOptionsDialog(self)
        if not options.exec():
            return
        filters = {"csv": "CSV (*.csv)", "geojson": "GeoJSON (*.geojson)", "kml": "KML (*.kml)"}
        decimals = options.coordinate_decimals
        path = self._write(
            tr("tb_export"),
            f"radriskmap.{kind}",
            filters[kind],
            lambda p, step: getattr(export, f"to_{kind}")(self.items, p, coordinate_decimals=decimals, step=step),
        )
        if path is None:
            return
        n = len(export.ranked(self.items))
        self._log_export(f"export_{kind}", path, n, decimals)
        self._say_exported(n, path)
