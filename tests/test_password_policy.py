import pytest

from radriskmap import secure
from radriskmap.secure import SecureStore, check_password


@pytest.mark.parametrize("password,username,error", [
    ("short", "admin", "short_password"),
    ("Administrator", "administrator", "password_username"),
    (" ADMINISTRATOR ", " Administrator ", "password_username"),
    ("password", "admin", "common_password"),
    ("Password123", "admin", "common_password"),
    (" 12345678 ", "admin", "common_password"),
])
def test_policy_rejects_equivalent_common_or_username_passwords(password, username, error):
    with pytest.raises(ValueError, match=error):
        check_password(password, username)


def test_policy_covers_create_add_reset_and_keeps_old_password_login(tmp_path, monkeypatch):
    monkeypatch.setattr(secure, "SCRYPT_N", 1024)
    p = tmp_path / "policy.rrm"
    with pytest.raises(ValueError, match="common_password"):
        SecureStore.create(p, "admin", "", "password")
    assert not p.exists()
    store, con, _ = SecureStore.create(p, "admin", "", "strong pass 2026")
    with pytest.raises(ValueError, match="password_username"):
        store.add_user("administrator", "", "viewer", "Administrator")
    with pytest.raises(ValueError, match="common_password"):
        store.set_password("admin", "12345678")
    assert store.user("admin").active
    SecureStore.read(p).login("admin", "strong pass 2026")
    # Existing accounts are authenticated, not retroactively subjected to policy.
    with monkeypatch.context() as patch:
        patch.setattr(secure, "check_password", lambda *args: None)
        old, oldcon, _ = SecureStore.create(tmp_path / "old.rrm", "legacy", "", "password")
    assert old.login("legacy", "password")[1].username == "legacy"


@pytest.mark.parametrize("password", [
    "admin1234", "Admin@1234", "libya2026", "radriskmap", "P@ssw0rd!", "12121980", "0912345678", "abababab",
    "\u0644\u064a\u0628\u064a\u0627 2026", "\u0623\u062d\u0645\u062f1234"])
def test_a_common_word_with_a_year_or_signs_is_common(password):
    with pytest.raises(ValueError, match="common_password"):
        check_password(password, "someone")


@pytest.mark.parametrize("password", ["strong pass 2026", "nuclear 83719264", "Zliten7x9q", "libya-desert-road"])
def test_a_longer_phrase_or_number_is_accepted(password):
    check_password(password, "someone")
