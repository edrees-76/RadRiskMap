import pytest


@pytest.fixture(autouse=True)
def isolated_login_state(tmp_path, monkeypatch):
    from radriskmap import login_state
    monkeypatch.setattr(login_state, "state_root", lambda: tmp_path / "auth-state")
