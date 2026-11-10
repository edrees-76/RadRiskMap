import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("RADRISKMAP_NO_SPLASH", "1")
os.environ.setdefault("RADRISKMAP_NO_AUTOBACKUP", "1")
os.environ.setdefault("RADRISKMAP_NO_EXIT_CONFIRM", "1")


@pytest.fixture(autouse=True)
def isolated_login_state(tmp_path, monkeypatch):
    from radriskmap import login_state
    monkeypatch.setattr(login_state, "state_root", lambda: tmp_path / "auth-state")
