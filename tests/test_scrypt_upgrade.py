import pytest

from radriskmap import secure
from radriskmap.db import Database
from radriskmap.secure import AuthError, SecureStore


def test_new_accounts_use_requested_production_cost():
    assert secure.SCRYPT_N == 2 ** 17


def test_low_cost_rewrap_preserves_keys_other_users_and_waits_for_save(tmp_path, monkeypatch):
    p = tmp_path / "old.rrm"
    monkeypatch.setattr(secure, "SCRYPT_N", 1024)
    store, con, _ = SecureStore.create(p, "admin", "", "admin pass 1")
    store.add_user("sara", "", "analyst", "analyst pass 1")
    db = Database(con=con, on_change=store.save)
    db.log("before upgrade")
    original = p.read_bytes()
    public, sealed, key = store.users[0].pub, store.users[0].sealed, store._key
    monkeypatch.setattr(secure, "SCRYPT_N", 2048)
    newer = SecureStore.read(p)
    with pytest.raises(AuthError):
        newer.login("admin", "incorrect")
    assert newer.user("admin").n == 1024 and p.read_bytes() == original
    updated, admin = newer.login("admin", "admin pass 1")
    assert admin.n == 2048 and newer.upgraded and newer.dirty
    assert (admin.pub, admin.sealed, newer._key) == (public, sealed, key)
    assert p.read_bytes() == original
    newer.save(updated)
    assert SecureStore.read(p).login("admin", "admin pass 1")[1].n == 2048
    assert SecureStore.read(p).login("sara", "analyst pass 1")[1].n == 2048


def test_stronger_stored_cost_is_not_downgraded(tmp_path, monkeypatch):
    monkeypatch.setattr(secure, "SCRYPT_N", 2048)
    p = tmp_path / "strong.rrm"
    store, con, _ = SecureStore.create(p, "admin", "", "admin pass 1")
    monkeypatch.setattr(secure, "SCRYPT_N", 1024)
    loaded = SecureStore.read(p)
    assert loaded.login("admin", "admin pass 1")[1].n == 2048
    assert not loaded.upgraded


def test_pre_p2_v02_fixture_opens_migrates_and_reopens(tmp_path, monkeypatch):
    import base64
    import json
    from pathlib import Path
    fixture = json.loads((Path(__file__).parent / "fixtures/v02_secure.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(secure, "SCRYPT_N", 2048)
    p = tmp_path / "v02.rrm"
    p.write_bytes(base64.b64decode(fixture["base64"]))
    store = SecureStore.read(p)
    con, user = store.login(fixture["username"], fixture["password"])
    db = Database(con=con, on_change=store.save)
    assert db.facilities()[0].sources[0].id == 42
    assert db.verify_audit() is None and user.n == 2048
    db.log("upgraded")
    opened, _ = SecureStore.read(p).login(fixture["username"], fixture["password"])
    assert Database(con=opened).audit()[0]["action"] == "upgraded"


def test_read_only_session_defers_upgrade_without_dirty_badge(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from radriskmap.gui.auth_dialogs import reauthenticate
    monkeypatch.setattr(secure, "SCRYPT_N", 1024)
    p = tmp_path / "readonly.rrm"
    SecureStore.create(p, "admin", "", "admin pass 1")
    original = p.read_bytes()
    monkeypatch.setattr(secure, "SCRYPT_N", 2048)
    store = SecureStore.read(p)
    con, user = store.login("admin", "admin pass 1")
    assert store.dirty
    store.defer_login_upgrade()
    session = SimpleNamespace(store=store, user=store.user(user.username), read_only=True)
    reauthenticate(session, "admin pass 1")
    assert not store.dirty and not store.upgraded and store.user("admin").n == 1024
    assert p.read_bytes() == original
