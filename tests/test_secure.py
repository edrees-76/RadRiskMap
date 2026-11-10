import json
import struct
from datetime import date

import pytest

from radriskmap import secure
from radriskmap.core.model import Facility, Source
from radriskmap.db import Database
from radriskmap.secure import AuthError, FileFormatError, SecureStore

PW = "correct horse 1"


def test_failed_save_can_retry_or_recover_copy(tmp_path, monkeypatch):
    p, store, db = _new(tmp_path)
    original = p.read_bytes()
    replace = secure.os.replace
    monkeypatch.setattr(secure.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        db.log("pending")
    assert store.dirty and p.read_bytes() == original
    monkeypatch.setattr(secure.os, "replace", replace)
    store.save(db.con)
    assert not store.dirty
    other = SecureStore.read(p)
    con, _ = other.login("admin", PW)
    Database(con=con, on_change=other.save).log("other writer")
    newer = p.read_bytes()
    with pytest.raises(secure.ConcurrentModificationError):
        db.log("recover me")
    assert store.dirty
    target = tmp_path / "copy.rrm"
    store.save_copy(db.con, target)
    assert not store.dirty and p.read_bytes() == newer
    restored, _ = SecureStore.read(target).login("admin", PW)
    assert Database(con=restored).audit()[0]["action"] == "recover me"
    assert b"recover me" not in target.read_bytes()
    with pytest.raises(FileExistsError):
        store.save_copy(db.con, target)


def test_copy_failure_keeps_pending_state_and_cleans_destination(tmp_path, monkeypatch):
    p, store, db = _new(tmp_path)
    original = p.read_bytes()
    store.dirty = True
    monkeypatch.setattr(secure.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("offline")))
    target = tmp_path / "failed.rrm"
    with pytest.raises(OSError):
        store.save_copy(db.con, target)
    assert store.dirty and p.read_bytes() == original and not target.exists()


@pytest.fixture(autouse=True)
def fast_kdf(monkeypatch):
    monkeypatch.setattr(secure, "SCRYPT_N", 2 ** 10)


def _new(tmp_path):
    p = tmp_path / "t.rrm"
    store, con, admin = SecureStore.create(p, "admin", "المدير", PW)
    db = Database(con=con, on_change=store.save, user=admin.username, label=p)
    return p, store, db


def test_file_is_encrypted_and_reopens(tmp_path):
    p, store, db = _new(tmp_path)
    db.save(Facility("مستشفى سري", 32.87, 13.17, sources=[Source("Co-60", 200, "TBq", date(2021, 1, 1))]))
    raw = p.read_bytes()
    assert raw.startswith(secure.MAGIC)
    assert "مستشفى سري".encode() not in raw and b"Co-60" not in raw and b"SQLite format" not in raw
    assert secure.kind(p) == "secure"
    con, user = SecureStore.read(p).login("ADMIN", PW)   # user names are case-insensitive
    [f] = Database(con=con).facilities()
    assert f.name == "مستشفى سري" and user.role == "admin"


def test_wrong_password_and_unknown_user(tmp_path):
    p, *_ = _new(tmp_path)
    st = SecureStore.read(p)
    with pytest.raises(AuthError):
        st.login("admin", "wrong password")
    with pytest.raises(AuthError):
        st.login("nobody", PW)


def test_users_roles_and_passwords(tmp_path):
    p, store, db = _new(tmp_path)
    store.add_user("sara", "سارة", "analyst", "analyst pw 1")
    store.add_user("omar", "عمر", "viewer", "viewer pw 1")
    store.save(db.con)
    st = SecureStore.read(p)
    _, u = st.login("sara", "analyst pw 1")
    assert u.can("edit") and not u.can("users")
    _, v = st.login("omar", "viewer pw 1")
    assert v.can("report") and not v.can("edit") and not v.can("export")
    store.set_password("sara", "new password 2")
    store.update_user("omar", active=False)
    store.save(db.con)
    st = SecureStore.read(p)
    with pytest.raises(AuthError):
        st.login("sara", "analyst pw 1")
    st.login("sara", "new password 2")
    with pytest.raises(AuthError):
        st.login("omar", "viewer pw 1")
    with pytest.raises(ValueError):
        store.add_user("x", "x", "viewer", "short")
    with pytest.raises(ValueError):
        store.add_user("SARA", "dup", "viewer", "long enough 1")


def test_last_admin_is_protected(tmp_path):
    _, store, _ = _new(tmp_path)
    with pytest.raises(ValueError):
        store.update_user("admin", role="viewer")
    with pytest.raises(ValueError):
        store.update_user("admin", active=False)
    with pytest.raises(ValueError):
        store.remove_user("admin")
    assert store.user("admin").role == "admin" and store.user("admin").active


def test_tampered_header_is_rejected(tmp_path):
    p, store, db = _new(tmp_path)
    store.add_user("omar", "عمر", "viewer", "viewer pw 1")
    store.save(db.con)
    raw = p.read_bytes()
    n = len(secure.MAGIC)
    (hlen,) = struct.unpack(">I", raw[n:n + 4])
    header = json.loads(raw[n + 4:n + 4 + hlen])
    header["users"][1]["role"] = "admin"                    # try to raise the viewer to admin
    hb = json.dumps(header, ensure_ascii=False).encode()
    p.write_bytes(secure.MAGIC + struct.pack(">I", len(hb)) + hb + raw[n + 4 + hlen:])
    with pytest.raises(FileFormatError):
        SecureStore.read(p).login("omar", "viewer pw 1")


def test_audit_log_and_import_plain(tmp_path):
    plain = tmp_path / "old.db"
    old = Database(plain)
    old.save(Facility("قديم", 30.0, 20.0, sources=[Source("Cs-137", 1, "TBq", date(2020, 1, 1))]))
    old.close()
    assert secure.kind(plain) == "plain"
    con = secure.import_plain(plain)
    p = tmp_path / "new.rrm"
    store, con, admin = SecureStore.create(p, "admin", "", PW, con=con)
    db = Database(con=con, on_change=store.save, user="admin", label=p)
    [f] = db.facilities()
    db.delete(f.id)
    db.log("login")
    actions = [r["action"] for r in Database(con=SecureStore.read(p).login("admin", PW)[0]).audit()]
    assert actions[:2] == ["login", "facility_delete"]


def _raw_key(store, name, pw):
    """What someone holding the file could compute with a password, bypassing the program."""
    u = store.user(name)
    kek = secure._kek(pw, secure._unb64(u.salt), u.n)
    raw = secure.AESGCM(kek).decrypt(secure._unb64(u.priv_nonce), secure._unb64(u.priv), b"priv " + name.encode())
    return secure._unseal(u.sealed, secure.X25519PrivateKey.from_private_bytes(raw), name)


def test_disabled_user_cannot_derive_the_data_key(tmp_path):
    p, store, db = _new(tmp_path)
    store.add_user("omar", "Omar", "viewer", "viewer pw 1")
    db.log("user_add", "omar")
    old_key = _raw_key(store, "omar", "viewer pw 1")
    assert store.update_user("omar", active=False) == []
    db.log("user_disable", "omar")
    reread = SecureStore.read(p)
    u = reread.user("omar")
    assert u.sealed == "" and u.wrapped == ""
    with pytest.raises(AuthError):
        reread.login("omar", "viewer pw 1")
    # the key omar could have copied before no longer opens the file
    with pytest.raises(secure.InvalidTag):
        secure.AESGCM(old_key).decrypt(reread._nonce, reread._ciphertext, reread._header_bytes)
    # the administrator still opens it
    reread.login("admin", PW)


def test_reenabled_user_gets_the_current_key(tmp_path):
    p, store, db = _new(tmp_path)
    store.add_user("omar", "Omar", "viewer", "viewer pw 1")
    store.update_user("omar", active=False)
    assert store.update_user("omar", active=True) == []
    db.log("user_enable", "omar")
    SecureStore.read(p).login("omar", "viewer pw 1")


def test_removed_user_key_is_rotated(tmp_path):
    p, store, db = _new(tmp_path)
    store.add_user("sara", "Sara", "analyst", "analyst pw 1")
    store.add_user("omar", "Omar", "viewer", "viewer pw 1")
    db.log("user_add")
    old_key = _raw_key(store, "omar", "viewer pw 1")
    store.remove_user("omar")
    db.log("user_remove", "omar")
    reread = SecureStore.read(p)
    assert reread.user("omar") is None
    with pytest.raises(secure.InvalidTag):
        secure.AESGCM(old_key).decrypt(reread._nonce, reread._ciphertext, reread._header_bytes)
    reread.login("sara", "analyst pw 1")  # the other users keep their access


def _make_legacy(store, name, pw):
    """Turn an account into a version 0.1 one (data key wrapped with the password key)."""
    u = store.user(name)
    nonce = secure.os.urandom(12)
    kek = secure._kek(pw, secure._unb64(u.salt), u.n)
    u.nonce = secure._b64(nonce)
    u.wrapped = secure._b64(secure.AESGCM(kek).encrypt(nonce, store._key, name.encode()))
    u.pub = u.priv = u.priv_nonce = u.sealed = ""


def test_version_01_account_is_upgraded_at_login(tmp_path):
    p, store, db = _new(tmp_path)
    store.add_user("sara", "Sara", "analyst", "analyst pw 1")
    _make_legacy(store, "sara", "analyst pw 1")
    db.log("x")
    s2 = SecureStore.read(p)
    con, user = s2.login("sara", "analyst pw 1")
    assert s2.upgraded and user.pub and user.sealed and not user.wrapped
    s2.save(con)
    SecureStore.read(p).login("sara", "analyst pw 1")


def test_rotation_reports_unupgraded_accounts(tmp_path):
    p, store, db = _new(tmp_path)
    store.add_user("sara", "Sara", "analyst", "analyst pw 1")
    store.add_user("omar", "Omar", "viewer", "viewer pw 1")
    _make_legacy(store, "sara", "analyst pw 1")
    assert store.remove_user("omar") == ["sara"]
    db.log("user_remove", "omar")
    with pytest.raises(AuthError):
        SecureStore.read(p).login("sara", "analyst pw 1")
    store.set_password("sara", "new sara pw 1")  # an administrator gives a new password
    db.log("user_password_reset", "sara")
    SecureStore.read(p).login("sara", "new sara pw 1")
