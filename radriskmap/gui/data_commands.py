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
from .widgets import may_save
from .report_choice import Choice

MANY = 20  # files: more than that are written only after a question


def _in_language(step: Step) -> Step:
    """The progress bar lets the window live on: that happens in the language of the program, not in
    the one of the report."""
    lang = language()

    def own(done: int, of: int) -> None:
        with speaking(lang):
            step(done, of)

    return own


def file_stem(name: str) -> str:
    """The name of a facility as the name of a file."""
    return "".join(c if c.isalnum() or c in "-_ " else "_" for c in name).strip()[:80].strip() or "facility"


def file_names(names: list[str], lang: str) -> list[str]:
    """A file name for each, all different: Windows does not tell "A" from "a"."""
    out: list[str] = []
    used: set[str] = set()
    for name in names:
        stem = file_stem(name)
        n, own = 1, stem
        while own.casefold() in used:
            n += 1
            own = f"{stem} ({n})"
        used.add(own.casefold())
        out.append(f"{own}_{lang}.pdf")
    return out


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
        if not may_save(self.session, self):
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
        if not may_save(self.session, self):
            return
        self.db.save_many(demo_facilities(tr("demo_suffix"), language() == "ar"), "demo_load")
        self.refresh()
        self.map.fit_country()

    def _write(self, title: str, name: str, filters: str, write: Callable[[Path, Step], None]) -> Path | None:
        """Ask where, write with a progress bar, and say so when it fails or is cancelled."""
        p, _ = QFileDialog.getSaveFileName(self, title, str(self.db.path.with_name(name)), filters)
        if not p or not may_save(self.session, self):  # the export belongs in the audit log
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
        from .report_page import kind_name, one_each, report_module

        title, module, made = kind_name(kind), report_module(kind), []
        name = f"radriskmap_{self._report_name(kind, choice)}_{choice.lang}.pdf"
        if one_each(kind):
            with speaking(choice.lang):
                rep = module.chosen(self, choice)
            if len(rep.items) != 1:
                self._save_each(title, kind, choice, rep)
                return
            name = f"{file_stem(rep.items[0][0].name)}_{choice.lang}.pdf"

        def write(path: Path, step: Step) -> None:
            step = _in_language(step)
            with speaking(choice.lang):
                made.append(module.chosen(self, choice))
                module.save_pdf(path, made[0], step)

        path = self._write(title, name, "PDF (*.pdf)", write)
        if path is None:
            return
        self._log_report("report_pdf", path.name, kind, choice, made[0].items)
        QMessageBox.information(self, title, tr("file_saved", path=shown_path(path)))

    def _save_each(self, title: str, kind: str, choice: Choice, rep) -> None:
        """A PDF for every facility, in a folder.  What was written before a stop stays there and is
        in the audit log, too."""
        from .report_page import report_module

        def sure(text: str) -> bool:
            yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
            return QMessageBox.question(self, title, text, yes | no, no) == yes

        items = rep.items
        if not items or (len(items) > MANY and not sure(tr("each_many", n=counted(len(items), "file")))):
            return
        chosen = QFileDialog.getExistingDirectory(self, tr("each_folder"), str(self.db.path.parent))
        if not chosen:
            return
        folder, names = Path(chosen), file_names([f.name for f, _ in items], choice.lang)
        there = sum((folder / name).exists() for name in names)
        if there and not sure(tr("each_replace", n=counted(there, "file"))):
            return
        done, problem = 0, None
        try:
            with progress(self, title, tr("report_making")) as bar:
                step = _in_language(bar)
                for i, name in enumerate(names):
                    with speaking(choice.lang):
                        report_module(kind).save_one(folder / name, rep, i)
                    done += 1
                    step(done, len(names))
        except Cancelled:
            pass
        except OSError as e:
            problem = tr("export_failed", err=reason(e))
        if done:
            self._log_report("report_pdf", folder.name, kind, choice, items[:done])
        n, where = counted(done, "file"), shown_path(folder)
        if problem:
            QMessageBox.critical(self, title, f"{problem}\n\n{tr('each_stopped', n=n, path=where)}" if done else problem)
        elif done < len(items):
            QMessageBox.information(self, title, tr("each_stopped", n=n, path=where) if done else tr("export_cancelled"))
        else:
            QMessageBox.information(self, title, tr("each_saved", n=n, path=where))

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
            self._log_report("report_print", printer, kind, choice, rep.items)

    @staticmethod
    def _report_name(kind: str, choice: Choice) -> str:
        if choice.period:
            return f"{kind}_{choice.period.start}_{choice.period.end}"
        return kind if kind != "national" else "report" if choice.full else "summary"

    def _log_report(self, action: str, target: str, kind: str, choice: Choice, items: list) -> None:
        from .report_page import one_each, report_module

        details = {
            "report": kind,
            "language": choice.lang,
            "facilities": len(items),
            "selection": {k: sorted(getattr(choice.selection, k)) for k in choice.selection.used},
            "hidden": sorted(choice.hidden),
        }
        if one_each(kind) and len(items) == 1:
            details["facility"] = items[0][0].name
        if choice.period:
            details["period"] = [choice.period.start.isoformat(), choice.period.end.isoformat()]
        if choice.compare:
            details["compared"] = [choice.compare.start.isoformat(), choice.compare.end.isoformat()]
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
        if not dlg.exec() or not may_save(self.session, self):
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
