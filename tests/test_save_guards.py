from types import SimpleNamespace

import pytest

from radriskmap.gui.app import MainWindow
from radriskmap import secure


@pytest.mark.parametrize("error,retry", [(OSError("offline"), True),
                                        (secure.ConcurrentModificationError("changed"), False)])
def test_guarded_save_offers_correct_recovery(error, retry, monkeypatch):
    from radriskmap.gui import session_commands as app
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
    window = SimpleNamespace(_closing_for=None, _leave_pages=lambda: True, _allow_leave=lambda discard=False: False)
    event = SimpleNamespace(ignore=lambda: seen.append("ignored"))
    MainWindow.closeEvent(window, event)
    assert seen == ["ignored"]


def test_leave_requires_recovery_to_complete():
    store = SimpleNamespace(dirty=True)
    window = SimpleNamespace(session=SimpleNamespace(store=store, read_only=True),
                             _recover_save=lambda retry, leaving=False: None)
    assert not MainWindow._allow_leave(window)
    def recover(retry, leaving=False):
        assert retry is False and leaving is False
        store.dirty = False
    window._recover_save = recover
    assert MainWindow._allow_leave(window)


def test_discard_is_offered_only_when_the_session_ends(monkeypatch):
    """Leaving (close / log out) offers Discard; it drops the edits and stops further writes."""
    from radriskmap.gui import session_commands as app
    offered = []

    class Box:
        Warning, AcceptRole, ActionRole, DestructiveRole, RejectRole = range(5)

        def __init__(self, *a, **k):
            self.buttons = {}

        def addButton(self, text, role):  # noqa: N802
            self.buttons[text] = object()
            return self.buttons[text]

        def setDefaultButton(self, b):  # noqa: N802
            pass

        def exec(self):
            offered.append(sorted(self.buttons))

        def clickedButton(self):  # noqa: N802
            return self.buttons.get(app.tr("discard_changes"))

    monkeypatch.setattr(app, "QMessageBox", Box)
    store = SimpleNamespace(dirty=True)
    db = SimpleNamespace(on_change=print, con=None)
    window = SimpleNamespace(session=SimpleNamespace(store=store, read_only=False), db=db,
                             _update_title=lambda: None, _ask=lambda *a: True,
                             _guarded_save=lambda con: None, _save_copy=lambda: None)
    window._recover_save = lambda retry, leaving=False: MainWindow._recover_save(window, retry, leaving)
    MainWindow._recover_save(window, True)                 # a failed save: no Discard
    assert app.tr("discard_changes") not in offered[-1] and store.dirty
    assert MainWindow._allow_leave(window, discard=True)   # leaving: Discard, confirmed
    assert app.tr("discard_changes") in offered[-1]
    assert store.dirty is False and db.on_change is None
