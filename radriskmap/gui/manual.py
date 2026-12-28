"""Help › User Manual: opens the PDF manuals with the system viewer (F1 = interface language).

The PDFs live in ``<project>/docs`` from source, in ``<bundle>/docs`` inside the one-file exe,
and in ``{app}/docs`` next to the installed exe.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox

from .i18n import language, shown_path, tr

MANUAL_FILES = {"ar": "RadRiskMap_User_Manual_AR.pdf", "en": "RadRiskMap_User_Manual_EN.pdf"}


def docs_dir() -> Path:
    base = getattr(sys, "_MEIPASS", None)
    if base:
        inside = Path(base) / "docs"
        beside = Path(sys.executable).resolve().parent / "docs"
        return inside if (inside / MANUAL_FILES["en"]).is_file() else beside
    return Path(__file__).resolve().parents[2] / "docs"


def manual_path(lang: str | None = None) -> Path:
    return docs_dir() / MANUAL_FILES[lang if lang in MANUAL_FILES else language()]


def open_manual(lang: str | None = None, parent=None) -> bool:
    path = manual_path(lang)
    if not path.is_file():
        QMessageBox.warning(parent, tr("act_manual"), tr("err_manual_missing", path=shown_path(path)))
        return False
    if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
        QMessageBox.warning(parent, tr("act_manual"), tr("err_manual_open", path=shown_path(path)))
        return False
    return True
