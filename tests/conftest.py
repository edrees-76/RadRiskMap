import os
import sqlite3
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("RADRISKMAP_NO_SPLASH", "1")
os.environ.setdefault("RADRISKMAP_NO_AUTOBACKUP", "1")
os.environ.setdefault("RADRISKMAP_NO_EXIT_CONFIRM", "1")


@pytest.fixture(autouse=True)
def no_window_outlives_its_test():
    """With the windows of all earlier tests in memory, a change of the style sheet took minutes."""
    yield
    widgets = sys.modules.get("PySide6.QtWidgets")
    if widgets is None or widgets.QApplication.instance() is None:
        return
    from PySide6.QtCore import QCoreApplication, QEvent
    for w in widgets.QApplication.topLevelWidgets():
        if w.parent() is None:
            w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture(autouse=True)
def close_test_connections(monkeypatch):
    """Keep test-owned connections alive until teardown, then close all of them.

    Many older tests create raw/store connections without context managers.
    Closing them explicitly avoids Python 3.13+ ResourceWarnings during coverage
    collection and releases Windows temporary files before fixture cleanup.
    """
    original = sqlite3.connect
    connections = []

    def connect(*args, **kwargs):
        con = original(*args, **kwargs)
        connections.append(con)
        return con

    monkeypatch.setattr(sqlite3, "connect", connect)
    yield
    for con in connections:
        con.close()


@pytest.fixture
def told(monkeypatch):
    """What the message boxes said, as (kind, text); a question asked with a warning is answered with No."""
    from PySide6.QtWidgets import QMessageBox
    said = []

    def box(kind):
        return lambda parent, title, text, *a: said.append((kind, text)) or QMessageBox.No

    for kind in ("critical", "warning", "information"):
        monkeypatch.setattr(QMessageBox, kind, box(kind))
    return said


@pytest.fixture(autouse=True)
def isolated_login_state(tmp_path, monkeypatch):
    from radriskmap import login_state
    monkeypatch.setattr(login_state, "state_root", lambda: tmp_path / "auth-state")
