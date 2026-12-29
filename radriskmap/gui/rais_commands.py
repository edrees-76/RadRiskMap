"""Main-window commands for RAIS+: its page, the import of its lists, and the files for it."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QMessageBox

from ..rais import writer
from ..rais.compare import pending
from ..rais.reader import read
from .i18n import counted, is_rtl, shown_path, tr
from .progress import Step
from .widgets import may_save

FILES = {"facilities": "RAIS_Facility.xlsx", "sources": "RAIS_SealedSource.xlsx"}


class RaisCommands:
    def show_rais(self) -> None:
        from .rais_page import RaisPage

        self.open_page("rais", RaisPage)

    def import_rais(self, paths: Sequence[Path] | None = None) -> None:
        """Lists that RAIS+ exported: what they hold, the user's choices, then one audited save."""
        from .rais_dialog import (
            RaisImportDialog,
            Register,
            choose_files,
            problem_text,
            t,
            where_text,
        )

        if not self.can("import"):
            return
        title = t("title")
        if paths is None:
            downloads = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
            paths = choose_files(self, str(self.settings.value("rais/folder", downloads)))
        if not paths:
            return
        paths = [Path(p) for p in paths]
        self.settings.setValue("rais/folder", str(paths[0].parent))
        day_first = str(self.settings.value("rais/day_first", "1")) == "1"
        with _waiting():
            data = read(paths)
            if data.order_unclear and data.likely is None:  # else the other files suggest the answer
                data = read(paths, day_first)
        names = ", ".join(p.name for p in paths)
        if not data.facilities and not data.sources:
            if data.lists:  # only lists of values: nothing to choose
                self._keep_lists(data, names, title)
                return
            why = [f"{where_text(p)}: {problem_text(p)}" for p in data.problems] or [tr("xlsx_nothing")]
            QMessageBox.warning(self, title, "\n".join(why))
            return
        register = Register([f for f, _ in self.items], self.db.rais_records(), self.db.found_sources())
        dialog = RaisImportDialog(self, paths, data, register,
                                  data.day_first if data.order_unclear else day_first)
        if not dialog.exec() or not may_save(self.session, self):
            return
        if dialog.data.order_unclear:
            self.settings.setValue("rais/day_first", "1" if dialog.day_first else "0")
        done = dialog.outcome
        names = ", ".join(p.name for p in dialog.paths)
        notes = []
        if done.changes:
            notes.append(("rais_changes", names, json.dumps(done.changes, ensure_ascii=False)))
        self.db.save_many(done.facilities, "import_rais", names, notes, dialog.records())
        self.refresh()
        if done.new_facilities:
            self.map.fit_country()
        QMessageBox.information(self, title, dialog.message() + self._still_to_enter())

    def _keep_lists(self, data, names: str, title: str) -> None:
        """Only lists of values (districts, units ...): their identifiers serve the files for RAIS+."""
        from ..rais.compare import Plan
        from .rais_dialog import t

        if not may_save(self.session, self):
            return
        self.db.save_many([], "import_rais", names, records=Plan(data).records())
        self.refresh()
        lists = "\n".join(f"{t(k)}: {len(v):,}" for k, v in data.lists.items())
        QMessageBox.information(self, title, t("lists_kept", lists=lists))

    def _still_to_enter(self) -> str:
        """What RAIS+ does not have, said after an import."""
        from .rais_dialog import t

        p = pending([f for f, _ in self.items], self.db.rais_records(), found_again=self.db.found_sources())
        return "\n" + t("done_here", n=f"{len(p):,}") if p else ""

    def export_rais(self, kind: str) -> None:
        """``kind``: "facilities" or "sources" (files for the import pages of RAIS+), or "changes" (a list
        to read while they are entered there by hand)."""
        from .rais_page import hand_rows, headings, t

        if not self.can("export"):
            return
        register = [f for f, _ in self.items]
        seen = self.db.rais_records()
        todo = pending(register, seen, found_again=self.db.found_sources())
        rows: Sequence = {"facilities": todo.facilities, "sources": todo.sources}.get(kind) or (
            hand_rows(todo) if kind == "changes" else ()
        )
        title = t(f"b_{kind}").rstrip(".")
        if not rows:
            QMessageBox.information(self, title, t("nothing_to_save"))
            return
        since = self.db.last_status_dates()

        def write(path: Path, _step: Step) -> None:
            if kind == "changes":
                table = [[_plain(x) for x in row] for _, *row in rows]
                writer.write_table(path, t("g_changes"), headings(), table, is_rtl())
                return
            facilities = {f.id for f in rows} if kind == "facilities" else set()
            sources = {s.id for _, s in rows} if kind == "sources" else set()
            numbered = writer.number(register, facilities, sources)
            if numbered:  # RAIS+ and this register will know them by these numbers
                self.db.save_many(numbered, "rais_numbers", path.name)
            new = {f.id: f for f in numbered}
            if kind == "facilities":
                writer.write_facilities(path, [new.get(f.id, f) for f in rows], writer.ids_of(seen))
                return
            fresh = {s.id: s for f in numbered for s in f.sources}
            pairs = [(f, fresh.get(s.id, s)) for f, s in rows]
            writer.write_sources(path, pairs, seen, since)

        name = FILES.get(kind, t("changes_file"))
        path = self._write(title, name, "Excel (*.xlsx)", write)
        self.refresh()
        if path is None:
            return
        self.db.log("export_rais", path.name, json.dumps({"kind": kind, "rows": len(rows)}))
        n = counted(len(rows), {"facilities": "facility", "sources": "source"}.get(kind, "row"))
        QMessageBox.information(self, title, t(f"saved_{kind}", n=n, path=shown_path(path)))


def _plain(text: str) -> str:
    from .audit_text import without_marks

    return without_marks(text).replace("\u200e", "")


class _waiting:
    """The wait cursor, while files are read."""

    def __enter__(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)

    def __exit__(self, *_: object) -> None:
        from PySide6.QtWidgets import QApplication

        QApplication.restoreOverrideCursor()
