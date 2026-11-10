import pytest

from radriskmap import secure
from radriskmap.db import Database
from radriskmap.secure import AuthError, SecureStore


def test_default_database_is_in_memory():
    db = Database()
    db.log("memory")
    assert db.audit()[0]["action"] == "memory"
    db.close()


@pytest.mark.parametrize("operation", ["set_password", "update_user", "remove_user"])
def test_unknown_account_changes_fail_without_mutation(tmp_path, monkeypatch, operation):
    monkeypatch.setattr(secure, "SCRYPT_N", 1024)
    path = tmp_path / "users.rrm"
    store, con, _ = SecureStore.create(path, "admin", "", "strong pass 2026")
    old_key = store._key
    with pytest.raises(ValueError, match="username"):
        if operation == "set_password":
            store.set_password("missing", "strong new password")
        else:
            getattr(store, operation)("missing")
    assert [u.username for u in store.users] == ["admin"] and store._key == old_key
    con.close()


def test_new_account_requires_authenticated_data_key(tmp_path, monkeypatch):
    monkeypatch.setattr(secure, "SCRYPT_N", 1024)
    path = tmp_path / "users.rrm"
    store, con, _ = SecureStore.create(path, "admin", "", "strong pass 2026")
    unopened = SecureStore.read(path)
    with pytest.raises(AuthError):
        unopened.add_user("sara", "", "analyst", "strong pass 2026")
    assert len(unopened.users) == 1
    con.close()
