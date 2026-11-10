import os
import sqlite3

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("RADRISKMAP_NO_SPLASH", "1")
os.environ.setdefault("RADRISKMAP_NO_AUTOBACKUP", "1")
os.environ.setdefault("RADRISKMAP_NO_EXIT_CONFIRM", "1")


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


@pytest.fixture(autouse=True)
def isolated_login_state(tmp_path, monkeypatch):
    from radriskmap import login_state
    monkeypatch.setattr(login_state, "state_root", lambda: tmp_path / "auth-state")
