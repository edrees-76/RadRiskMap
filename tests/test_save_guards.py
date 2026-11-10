from types import SimpleNamespace

import pytest

from radriskmap.gui.app import MainWindow
from radriskmap import secure


@pytest.mark.parametrize("error,retry", [(OSError("offline"), True),
                                        (secure.ConcurrentModificationError("changed"), False)])
def test_guarded_save_offers_correct_recovery(error, retry, monkeypatch):
    from radriskmap.gui import app
    monkeypatch.setattr(app.QMessageBox, "critical", lambda *a: None)
    seen = []
    def save(con):
        raise error
    window = SimpleNamespace(session=SimpleNamespace(store=SimpleNamespace(save=save)),
                             _go_read_only=lambda msg: seen.append("readonly"),
                             _recover_save=lambda value: seen.append(value),
                             _update_title=lambda: seen.append("title"))
    MainWindow._guarded_save(window, object())
    assert retry in seen and seen[-1] == "title"
    assert ("readonly" in seen) is (not retry)


def test_dirty_close_cannot_be_bypassed_by_exit_confirmation_environment(monkeypatch):
    monkeypatch.setenv("RADRISKMAP_NO_EXIT_CONFIRM", "1")
    seen = []
    window = SimpleNamespace(_closing_for=None, _allow_leave=lambda: False)
    event = SimpleNamespace(ignore=lambda: seen.append("ignored"))
    MainWindow.closeEvent(window, event)
    assert seen == ["ignored"]


def test_leave_requires_recovery_to_complete():
    store = SimpleNamespace(dirty=True)
    window = SimpleNamespace(session=SimpleNamespace(store=store, read_only=True),
                             _recover_save=lambda retry: None)
    assert not MainWindow._allow_leave(window)
    def recover(retry):
        assert retry is False
        store.dirty = False
    window._recover_save = recover
    assert MainWindow._allow_leave(window)
