from types import SimpleNamespace

import pytest

from radriskmap import login_state, secure
from radriskmap.db import Database
from radriskmap.login_state import LoginDelayedError, LoginLedger, LoginStateError, flush_login_failures
from radriskmap.secure import AuthError, SecureStore

PW = "strong pass 2026"


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(secure, "SCRYPT_N", 1024)
    clock = [1000.0]
    monkeypatch.setattr(login_state.time, "time", lambda: clock[0])
    path = tmp_path / "register.rrm"
    store, con, _ = SecureStore.create(path, "admin", "", PW)
    db = Database(con=con, on_change=store.save)
    db.log("created")
    return path, store, db, clock


def fail(path, count=1, name="admin"):
    for _ in range(count):
        with pytest.raises(AuthError):
            SecureStore.read(path).login(name, "incorrect")


def test_restart_aliases_growing_delay_and_pending_audit(setup, monkeypatch):
    path, _, _, clock = setup
    original = path.read_bytes()
    fail(path, 5)
    assert path.read_bytes() == original
    with monkeypatch.context() as patch:
        patch.setattr(secure, "_kek", lambda *a: pytest.fail("blocked attempts must not derive keys"))
        with pytest.raises(LoginDelayedError) as error:
            SecureStore.read(path).login(" ADMIN ", PW)
    assert error.value.seconds == 2
    clock[0] += 2.01
    fail(path, name="aDmIn")
    with pytest.raises(LoginDelayedError) as error:
        LoginLedger(path).check("admin")
    assert error.value.seconds == 4
    clock[0] += 4.01
    store = SecureStore.read(path)
    con, _ = store.login("admin", PW)
    ledger = LoginLedger(path)
    assert len(ledger.pending()) == 6
    ledger.check("admin")
    db = Database(con=con, on_change=store.save)
    flush_login_failures(store, db)
    assert not ledger.pending()
    events = [r for r in db.audit() if r["action"] == "login_failed"]
    assert len(events) == 6 and all(r["user"] == "admin" for r in events)
    assert db.verify_audit() is None
    reopened, _ = SecureStore.read(path).login("admin", PW)
    assert len([r for r in Database(con=reopened).audit() if r["action"] == "login_failed"]) == 6


def test_read_only_login_defers_pending_events(setup):
    path, _, _, _ = setup
    fail(path)
    store = SecureStore.read(path)
    con, _ = store.login("admin", PW)
    db = Database(con=con)
    flush_login_failures(store, db)
    assert len(LoginLedger(path).pending()) == 1
    assert all(r["action"] != "login_failed" for r in db.audit())


def test_transfer_retry_is_idempotent_after_save_and_ack_failures(setup, monkeypatch):
    path, store, db, _ = setup
    fail(path)
    original = path.read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(secure.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("offline")))
        with pytest.raises(OSError):
            flush_login_failures(store, db)
    assert path.read_bytes() == original and len(LoginLedger(path).pending()) == 1
    with monkeypatch.context() as patch:
        patch.setattr(LoginLedger, "acknowledge", lambda *a: (_ for _ in ()).throw(LoginStateError("ack failed")))
        with pytest.raises(LoginStateError):
            flush_login_failures(store, db)
    # Save succeeded but acknowledgement failed; a new process can replay safely.
    reread = SecureStore.read(path)
    con, _ = reread.login("admin", PW)
    again = Database(con=con, on_change=reread.save)
    flush_login_failures(reread, again)
    assert not LoginLedger(path).pending()
    assert len([r for r in again.audit() if r["action"] == "login_failed"]) == 1
    assert again.verify_audit() is None


def test_recovery_copy_does_not_ack_original_register_events(setup, tmp_path):
    path, store, db, _ = setup
    fail(path)
    def recover(con):
        store.save_copy(con, tmp_path / "recovered.rrm")
    db.on_change = recover
    flush_login_failures(store, db)
    assert len(LoginLedger(path).pending()) == 1


def test_throttle_survives_save_reset_and_is_per_user(setup):
    path, store, db, _ = setup
    store.add_user("sara", "", "viewer", PW)
    fail(path, 5)
    store.set_password("admin", "new strong pass 2026")
    store.save(db.con)
    with pytest.raises(LoginDelayedError):
        SecureStore.read(path).login("admin", "new strong pass 2026")
    assert SecureStore.read(path).login("sara", PW)[1].username == "sara"


def test_corrupt_ledger_fails_closed_before_kdf(setup, monkeypatch):
    path, _, _, _ = setup
    ledger = LoginLedger(path)
    ledger.failed("admin")
    (login_state.state_root() / "login-state.sqlite3").write_bytes(b"not sqlite")
    monkeypatch.setattr(secure, "_kek", lambda *a: pytest.fail("must fail before KDF"))
    with pytest.raises(LoginStateError):
        SecureStore.read(path).login("admin", PW)


def test_delay_caps_at_five_minutes_and_unknown_names_share_bucket(setup):
    path, _, _, clock = setup
    ledger = LoginLedger(path)
    for _ in range(30):
        ledger.failed("admin")
    with pytest.raises(LoginDelayedError) as error:
        ledger.check("admin")
    assert error.value.seconds == 300
    fail(path, 5, name="unknown one")
    with pytest.raises(LoginDelayedError):
        SecureStore.read(path).login("unknown two", PW)


def test_gui_reauthentication_uses_live_database_and_closes_snapshot(setup):
    from radriskmap.gui.auth_dialogs import reauthenticate
    path, store, db, _ = setup
    fail(path)
    session = SimpleNamespace(store=store, db=db, user=store.user("admin"), read_only=False)
    reauthenticate(session, PW)
    assert not LoginLedger(path).pending()
    assert db.audit()[0]["action"] == "login_failed"


@pytest.mark.parametrize("error", [LoginDelayedError(4), LoginStateError("unavailable")])
def test_unlock_handles_protection_errors_without_unlocking(error, monkeypatch):
    from radriskmap.gui import idle_lock
    messages, accepted = [], []
    monkeypatch.setattr(idle_lock, "reauthenticate", lambda *a: (_ for _ in ()).throw(error))
    window = SimpleNamespace(session=object(), password=SimpleNamespace(text=lambda: PW, clear=lambda: None),
                             error=SimpleNamespace(setText=messages.append), accept=lambda: accepted.append(True))
    idle_lock.UnlockDialog._unlock(window)
    assert messages and not accepted
