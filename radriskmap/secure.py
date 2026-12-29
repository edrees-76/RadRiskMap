"""Encrypted database file (.rrm) with per-user key wrapping.

File layout::

    b"RRM1\\n" | header length (4 bytes, big endian) | header JSON | AES-256-GCM ciphertext

The SQLite database is held in memory and written out encrypted with a random
256-bit data key.  Each user has an X25519 key pair: the private key is kept
encrypted (AES-GCM) with a key derived from the user's password (scrypt), and
the data key is sealed to the public key.  So any active user opens the file
with their own password, no password is stored, and an administrator can give
the file a NEW data key, sealed to the active users only, without knowing their
passwords: this is done whenever a user is disabled or removed, so that person
cannot open later versions of the file even with a key copied earlier.  (Copies
made before that, such as old backups, still open with the passwords valid then.)

Files of version 0.1 held the data key wrapped directly with the password key
("wrapped"); such a user gets a key pair at their next log-in.

A user may also set a recovery question.  It works like a second credential with
its own X25519 key pair, whose private key is encrypted with a key derived from
the answer, so the answer opens the file exactly as a password does and is held
to a similar minimum strength.  Neither the answer nor anything that reveals it
is stored; the question itself is readable by anyone who has the file.  These
entries are a separate part of the header, so versions that do not know them can
still open the file (and drop them when they save it).

The whole header is authenticated as associated data of the ciphertext:
editing it (for example raising a role) makes the file fail to open.
"""

from __future__ import annotations

import base64
import json
import os
import sqlite3
import struct
import tempfile
import unicodedata
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from .lock import replace_retrying
from .login_state import LoginDelayedError as LoginDelayedError
from .login_state import LoginLedger, LoginStateError

MAGIC = b"RRM1\n"
SQLITE_MAGIC = b"SQLite format 3\x00"
ROLES = ("admin", "analyst", "viewer")
MIN_PASSWORD = 8
MIN_ANSWER = 12  # it can be tried without limit on a copy of the file, like a password
COMMON_PASSWORDS = frozenset(
    {
        "password",
        "password1",
        "password123",
        "12345678",
        "123456789",
        "1234567890",
        "qwerty123",
        "qwertyuiop",
        "abcdefgh",
        "11111111",
        "00000000",
        "admin123",
        "letmein123",
    }
)
# too easy with a year, a few digits or signs around them: Admin@1234, libya2026, P@ssw0rd!
COMMON_WORDS = frozenset(
    "password passwort pass admin administrator administrateur user guest root test demo secret welcome"
    " letmein login changeme qwerty qwertyuiop azerty asdfghjkl zxcvbnm abc abcd abcdef abcdefgh"
    " iloveyou dragon monkey football master hello radriskmap radrisk riskmap radiation nuclear"
    " libya tripoli benghazi misrata sabha tajoura mohamed mohammed muhammad ahmed"
    " ليبيا طرابلس بنغازي مصراته سبها تاجوراء محمد احمد مرحبا الله".split()
)
_LOOKALIKES = str.maketrans({"@": "a", "4": "a", "0": "o", "$": "s", "5": "s", "3": "e", "1": "i"})
LEGACY_SCRYPT_N = 2**15
SCRYPT_N = 2**17


class AuthError(Exception):
    """Wrong user name or password, or an inactive account."""


class FileFormatError(Exception):
    """Not a RadRiskMap secure file, or the file was altered / damaged."""


class ConcurrentModificationError(Exception):
    """The file on disk was saved by someone else since this copy was read: not overwritten."""


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def _unb64(s: str) -> bytes:
    return base64.b64decode(s.encode("ascii"))


def _kek(password: str, salt: bytes, n: int) -> bytes:
    return Scrypt(salt=salt, length=32, n=n, r=8, p=1).derive(password.encode("utf-8"))


def _seal_key(shared: bytes, username: str) -> bytes:
    return HKDF(hashes.SHA256(), 32, None, b"RRM seal " + username.encode()).derive(shared)


def _seal(data_key: bytes, pub_b64: str, username: str) -> str:
    """Data key encrypted for one user's public key (ephemeral X25519 + AES-GCM)."""
    eph = X25519PrivateKey.generate()
    shared = eph.exchange(X25519PublicKey.from_public_bytes(_unb64(pub_b64)))
    nonce = os.urandom(12)
    ct = AESGCM(_seal_key(shared, username)).encrypt(nonce, data_key, username.encode())
    return _b64(eph.public_key().public_bytes_raw() + nonce + ct)


def _unseal(sealed_b64: str, priv: X25519PrivateKey, username: str) -> bytes:
    raw = _unb64(sealed_b64)
    shared = priv.exchange(X25519PublicKey.from_public_bytes(raw[:32]))
    return AESGCM(_seal_key(shared, username)).decrypt(raw[32:44], raw[44:], username.encode())


@dataclass
class Recovery:
    """A recovery question: a second way to the data key, opened by the answer."""

    question: str
    salt: str
    n: int
    pub: str
    priv_nonce: str
    priv: str  # X25519 private key, encrypted with the answer key
    sealed: str = ""  # data key sealed to ``pub``; empty = no access (disabled)


@dataclass
class User:
    username: str
    display: str
    role: str
    active: bool = True
    salt: str = ""
    nonce: str = ""  # version 0.1: data key wrapped with the password key
    wrapped: str = ""
    n: int = LEGACY_SCRYPT_N  # files omitting n used the original cost
    pub: str = ""  # X25519 public key
    priv_nonce: str = ""
    priv: str = ""  # X25519 private key, encrypted with the password key
    sealed: str = ""  # data key sealed to ``pub``; empty = no access (disabled)
    recovery: Recovery | None = None  # stored apart from the user entries, see _header_users

    def can(self, permission: str) -> bool:
        return permission in PERMISSIONS[self.role]


PERMISSIONS = {
    "admin": {
        "view",
        "report",
        "edit",
        "import",
        "export",
        "users",
        "audit",
        "close_incident",
        "verify",  # a corrective action seen done by the inspector
    },
    "analyst": {"view", "report", "edit", "import", "export"},
    "viewer": {"view", "report"},
}


def _recovery_name(username: str) -> str:
    return "recovery " + username


def _header_users(header: dict) -> list[User]:
    """The users of a parsed header, each with their recovery question if one is set."""
    users = [User(**u) for u in header["users"]]
    entries = header.get("recovery", {})
    for u in users:
        if u.username in entries:
            u.recovery = Recovery(**entries[u.username])
    return users


def kind(path: Path) -> str:
    """'secure', 'plain' (unencrypted SQLite), 'missing' or 'unknown'."""
    if not path.exists():
        return "missing"
    with open(path, "rb") as fh:
        head = fh.read(16)
    if head.startswith(MAGIC):
        return "secure"
    if head == SQLITE_MAGIC or path.stat().st_size == 0:
        return "plain"
    return "unknown"


class SecureStore:
    def __init__(
        self,
        path: Path,
        users: list[User],
        data_key: bytes | None = None,
        ciphertext: bytes = b"",
        header_bytes: bytes = b"",
        nonce: bytes = b"",
    ):
        self.path = Path(path)
        self.users = users
        self._key = data_key
        self._ciphertext, self._header_bytes, self._nonce = ciphertext, header_bytes, nonce
        self.upgraded = False  # a 0.1 account got its key pair at log-in: save to keep it
        self.dirty = False

    # ------------------------------------------------------------------ open / create
    @classmethod
    def read(cls, path: Path) -> SecureStore:
        """Parse the header (user list) without decrypting anything."""
        raw = Path(path).read_bytes()
        if not raw.startswith(MAGIC) or len(raw) < len(MAGIC) + 4:
            raise FileFormatError("not a RadRiskMap secure file")
        (hlen,) = struct.unpack(">I", raw[len(MAGIC) : len(MAGIC) + 4])
        start = len(MAGIC) + 4
        header_bytes = raw[start : start + hlen]
        try:
            header = json.loads(header_bytes.decode("utf-8"))
            users = _header_users(header)
            nonce = _unb64(header["nonce"])
        except (ValueError, KeyError, TypeError) as e:
            raise FileFormatError(f"damaged header: {e}") from None
        return cls(path, users, None, raw[start + hlen :], header_bytes, nonce)

    @classmethod
    def create(
        cls,
        path: Path,
        username: str,
        display: str,
        password: str,
        con: sqlite3.Connection | None = None,
    ) -> tuple[SecureStore, sqlite3.Connection, User]:
        """New secure file whose first user is an administrator; ``con`` seeds the content."""
        store = cls(path, [], AESGCM.generate_key(256))
        admin = store._new_user(username, display, "admin", password)
        store.users.append(admin)
        con = con or sqlite3.connect(":memory:")
        store.save(con)
        return store, con, admin

    def login(
        self, username: str, password: str, *, upgrade: bool = True
    ) -> tuple[sqlite3.Connection, User]:
        return self._throttled(
            username, lambda: self._authenticate(username, password, upgrade=upgrade)
        )

    def recover(self, username: str, answer: str) -> tuple[sqlite3.Connection, User]:
        """Open the file with the answer to the user's recovery question.

        Counts against the same failed-attempt limit as the password.  The caller must
        give the user a new password (set_password) as soon as the file can be written."""
        return self._throttled(username, lambda: self._authenticate_answer(username, answer))

    def _throttled(
        self, username: str, authenticate: Callable[[], tuple[sqlite3.Connection, User]]
    ) -> tuple[sqlite3.Connection, User]:
        ledger = LoginLedger(self.path)
        account = self.user(username)
        identity = account.username if account is not None else "<unknown>"
        ledger.check(identity)
        try:
            result = authenticate()
        except AuthError:
            ledger.failed(identity)
            raise
        try:
            ledger.succeeded(identity)
        except LoginStateError:
            result[0].close()
            raise
        return result

    def _authenticate(
        self, username: str, password: str, *, upgrade: bool = True
    ) -> tuple[sqlite3.Connection, User]:
        user = self.user(username)
        if user is None or not user.active:
            raise AuthError(username)
        kek = _kek(password, _unb64(user.salt), user.n)
        try:
            if user.priv:
                raw = AESGCM(kek).decrypt(
                    _unb64(user.priv_nonce), _unb64(user.priv), b"priv " + user.username.encode()
                )
                if not user.sealed:
                    raise AuthError(
                        username
                    )  # access withdrawn: an administrator must set a new password
                key = _unseal(user.sealed, X25519PrivateKey.from_private_bytes(raw), user.username)
            elif user.wrapped:
                key = AESGCM(kek).decrypt(
                    _unb64(user.nonce), _unb64(user.wrapped), user.username.encode()
                )
            else:
                raise AuthError(username)
        except InvalidTag:
            raise AuthError(username) from None
        con = self._open_content(key)
        if upgrade and user.n < SCRYPT_N:
            # Rewrap the existing private key; do not rotate the user's identity
            # or the shared data key. Persist on the next authorized store save.
            salt = os.urandom(16)
            new_kek = _kek(password, salt, SCRYPT_N)
            if user.priv:
                nonce = os.urandom(12)
                private = _b64(
                    AESGCM(new_kek).encrypt(nonce, raw, b"priv " + user.username.encode())
                )
                user.priv_nonce, user.priv = _b64(nonce), private
            else:
                self._set_keys(user, new_kek)
            user.salt, user.n = _b64(salt), SCRYPT_N
            self.upgraded = self.dirty = True
        elif upgrade and not user.priv:  # version 0.1 account: give it a key pair now
            self._set_keys(user, kek)
            self.upgraded = self.dirty = True
        return con, user

    def _authenticate_answer(self, username: str, answer: str) -> tuple[sqlite3.Connection, User]:
        user = self.user(username)
        if user is None or not user.active or user.recovery is None or not user.recovery.sealed:
            raise AuthError(username)
        r, name = user.recovery, _recovery_name(user.username)
        kek = _kek(normalize_answer(answer), _unb64(r.salt), r.n)
        try:
            raw = AESGCM(kek).decrypt(_unb64(r.priv_nonce), _unb64(r.priv), name.encode())
            key = _unseal(r.sealed, X25519PrivateKey.from_private_bytes(raw), name)
        except InvalidTag:
            raise AuthError(username) from None
        return self._open_content(key), user

    def _open_content(self, key: bytes) -> sqlite3.Connection:
        """The decrypted database, in memory; from now on this store holds the data key."""
        try:
            plain = AESGCM(key).decrypt(self._nonce, self._ciphertext, self._header_bytes)
        except InvalidTag:
            raise FileFormatError("the file was altered or is damaged") from None
        con = sqlite3.connect(":memory:")
        if plain:
            con.deserialize(plain)
        self._key = key
        return con

    def defer_login_upgrade(self) -> None:
        """Initial read-only opening: defer credential changes until a writable login.

        Call only before exposing a newly authenticated session to editing.
        The authenticated on-disk header is the original credential snapshot.
        """
        if self.upgraded:
            self.users = _header_users(json.loads(self._header_bytes))
            self.upgraded = self.dirty = False

    # ------------------------------------------------------------------ save
    def _disk_nonce(self) -> bytes | None:
        """Nonce of the version currently on disk (every save writes a new one)."""
        try:
            with open(self.path, "rb") as fh:
                head = fh.read(len(MAGIC) + 4)
                if not head.startswith(MAGIC):
                    return None
                (hlen,) = struct.unpack(">I", head[len(MAGIC) :])
                return _unb64(json.loads(fh.read(hlen).decode("utf-8"))["nonce"])
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError):
            return b"?"

    def is_current(self) -> bool:
        """The file on disk is there and is the version that this store read or last wrote."""
        return bool(self._nonce) and self._disk_nonce() == self._nonce

    def _refuse_newer(self) -> None:
        if self._nonce:
            on_disk = self._disk_nonce()
            if on_disk is not None and on_disk != self._nonce:
                raise ConcurrentModificationError(str(self.path))

    def save(self, con: sqlite3.Connection) -> None:
        """Encrypt the in-memory database and replace the file atomically.

        Refuses (ConcurrentModificationError) when the file on disk is no longer the version
        this store read or last wrote: someone else saved it in the meantime.
        """
        self.dirty = True
        if self._key is None:
            raise AuthError("not logged in")
        self._refuse_newer()
        nonce = os.urandom(12)
        users = [asdict(u) for u in self.users]
        recovery = {u["username"]: r for u in users if (r := u.pop("recovery"))}
        header = {
            "version": 2,
            "kdf": "scrypt",
            "cipher": "AES-256-GCM",
            "seal": "X25519-HKDF-SHA256",
            "users": users,
            "nonce": _b64(nonce),
        }
        if recovery:
            header["recovery"] = recovery
        header_bytes = json.dumps(header, ensure_ascii=False).encode("utf-8")
        ct = AESGCM(self._key).encrypt(nonce, con.serialize(), header_bytes)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".rrm-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(MAGIC + struct.pack(">I", len(header_bytes)) + header_bytes + ct)
                fh.flush()
                os.fsync(fh.fileno())
            self._refuse_newer()  # again: encrypting and writing took a moment
            replace_retrying(tmp, self.path)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
        self._ciphertext, self._header_bytes, self._nonce = ct, header_bytes, nonce
        self.dirty = False

    def save_copy(self, con: sqlite3.Connection, path: Path) -> None:
        """Recover pending edits to a new encrypted file; never overwrite a destination."""
        import copy

        path = Path(path)
        if path.suffix.lower() != ".rrm":
            raise ValueError("expected .rrm")
        clone = copy.copy(self)
        clone.path, clone._nonce = path, b""
        # Reserve exclusively before the atomic encrypted write.
        with path.open("xb"):
            pass
        try:
            clone.save(con)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        self.dirty = False

    # ------------------------------------------------------------------ users
    def user(self, username: str) -> User | None:
        u = username.strip().lower()
        return next((x for x in self.users if x.username.lower() == u), None)

    def _new_user(self, username: str, display: str, role: str, password: str) -> User:
        if role not in ROLES:
            raise ValueError(role)
        username = username.strip()
        if not username:
            raise ValueError("username")
        check_password(password, username)
        salt = os.urandom(16)
        u = User(username, display.strip() or username, role, True, _b64(salt), n=SCRYPT_N)
        self._set_keys(u, _kek(password, salt, SCRYPT_N))
        return u

    def _set_keys(self, u: User, kek: bytes) -> None:
        """New key pair for ``u`` (private key under ``kek``) and the data key sealed to it."""
        if self._key is None:
            raise AuthError("not logged in")
        priv = X25519PrivateKey.generate()
        pn = os.urandom(12)
        u.priv_nonce = _b64(pn)
        u.priv = _b64(
            AESGCM(kek).encrypt(pn, priv.private_bytes_raw(), b"priv " + u.username.encode())
        )
        u.pub = _b64(priv.public_key().public_bytes_raw())
        u.sealed = _seal(self._key, u.pub, u.username) if u.active else ""
        u.nonce = u.wrapped = ""

    def rotate_key(self) -> list[str]:
        """Give the file a new data key, sealed to the active users only.

        Returns the active users who could not be given the new key (0.1 accounts that have not
        logged in since the upgrade): they need a new password from an administrator."""
        self._key = AESGCM.generate_key(256)
        lost = []
        for u in self.users:
            u.nonce = u.wrapped = ""  # 0.1 entries hold the old key
            self._seal_recovery(u)
            if u.active and u.pub:
                u.sealed = _seal(self._key, u.pub, u.username)
            else:
                u.sealed = ""
                if u.active:
                    lost.append(u.username)
        return lost

    def _seal_recovery(self, u: User) -> None:
        """Give (or, for a disabled user, withdraw) the current data key to the recovery entry."""
        if u.recovery is None:
            return
        if self._key is None:
            raise AuthError("not logged in")
        name = _recovery_name(u.username)
        u.recovery.sealed = _seal(self._key, u.recovery.pub, name) if u.active else ""

    def set_recovery(self, username: str, question: str, answer: str) -> None:
        """Set or replace the user's recovery question; its answer then opens the file."""
        u = self.user(username)
        if u is None:
            raise ValueError("username")
        question = " ".join(question.split())
        check_answer(answer, question, u.username)
        salt, nonce = os.urandom(16), os.urandom(12)
        kek = _kek(normalize_answer(answer), salt, SCRYPT_N)
        priv = X25519PrivateKey.generate()
        private = AESGCM(kek).encrypt(
            nonce, priv.private_bytes_raw(), _recovery_name(u.username).encode()
        )
        u.recovery = Recovery(
            question,
            _b64(salt),
            SCRYPT_N,
            _b64(priv.public_key().public_bytes_raw()),
            _b64(nonce),
            _b64(private),
        )
        self._seal_recovery(u)

    def clear_recovery(self, username: str) -> None:
        u = self.user(username)
        if u is None:
            raise ValueError("username")
        u.recovery = None

    def add_user(self, username: str, display: str, role: str, password: str) -> User:
        if self.user(username):
            raise ValueError("exists")
        u = self._new_user(username, display, role, password)
        self.users.append(u)
        return u

    def set_password(self, username: str, password: str, *, keep_recovery: bool = False) -> None:
        """New password and key pair.  The recovery question is kept only on request: when the
        users themselves change the password, not when an administrator resets it."""
        old = self.user(username)
        if old is None:
            raise ValueError("username")
        new = self._new_user(old.username, old.display, old.role, password)
        if not old.active:
            new.active, new.sealed = False, ""
        if keep_recovery:
            new.recovery = old.recovery
        self.users[self.users.index(old)] = new

    def update_user(
        self,
        username: str,
        *,
        display: str | None = None,
        role: str | None = None,
        active: bool | None = None,
    ) -> list[str]:
        """Disabling a user gives the file a new data key (see rotate_key); returns the users who
        need a new password (a re-enabled 0.1 account included)."""
        u = self.user(username)
        if u is None:
            raise ValueError("username")
        if role is not None and role not in ROLES:
            raise ValueError(role)
        new_role = u.role if role is None else role
        new_active = u.active if active is None else active
        # never leave the file without an active administrator
        if not any(
            (new_role == "admin" and new_active) if x is u else (x.role == "admin" and x.active)
            for x in self.users
        ):
            raise ValueError("last_admin")
        was_active = u.active
        u.role, u.active = new_role, new_active
        if display is not None:
            u.display = display.strip() or u.username
        if was_active and not new_active:
            return self.rotate_key()
        if new_active and not was_active:
            self._seal_recovery(u)
            if u.pub:
                if self._key is None:
                    raise AuthError("not logged in")
                u.sealed = _seal(self._key, u.pub, u.username)
            else:
                return [u.username]
        return []

    def remove_user(self, username: str) -> list[str]:
        """Removes the user and gives the file a new data key (see rotate_key)."""
        u = self.user(username)
        if u is None:
            raise ValueError("username")
        rest = [x for x in self.users if x is not u]
        if not any(x.role == "admin" and x.active for x in rest):
            raise ValueError("last_admin")
        self.users = rest
        return self.rotate_key()


def _easily_guessed(text: str) -> bool:
    """Whether a list of common passwords would find it: a common word with a few digits or signs, the
    same few characters again and again, or a short number (a date, a telephone number)."""

    def letters(t: str) -> str:
        return "".join(c for c in t if c.isalpha())

    text = normalize_answer(text)
    if text in COMMON_PASSWORDS or len(set(text)) < 4:
        return True
    digits = sum(c.isdecimal() for c in text)
    if not letters(text):
        return len(text) < 15
    return digits <= 6 and (
        letters(text) in COMMON_WORDS
        or letters(text.translate(_LOOKALIKES)) in COMMON_WORDS
        or letters(text.rstrip("0123456789!.?*#-_ ").translate(_LOOKALIKES)) in COMMON_WORDS
    )


def check_password(password: str, username: str = "") -> None:
    if len(password) < MIN_PASSWORD:
        raise ValueError("short_password")
    normalized = password.strip().casefold()
    if username and normalized == username.strip().casefold():
        raise ValueError("password_username")
    if _easily_guessed(normalized):
        raise ValueError("common_password")


def normalize_answer(answer: str) -> str:
    """One spelling for the ways the same answer gets typed: letter case, extra spaces, Arabic
    vowel marks, hamza / taa marbuta / alif maqsura variants and Arabic-Indic digits."""
    out = []
    for ch in unicodedata.normalize("NFKD", answer):
        if ch == "\u0640" or unicodedata.category(ch) in ("Mn", "Cf"):  # tatweel, marks, bidi
            continue
        digit = unicodedata.decimal(ch, None)
        out.append(ch if digit is None else str(digit))
    text = "".join(out).replace("\u0649", "\u064a").replace("\u0629", "\u0647")
    return " ".join(text.casefold().split())


def check_answer(answer: str, question: str, username: str = "") -> None:
    if not question.strip():
        raise ValueError("question")
    normalized = normalize_answer(answer)
    if len(normalized) < MIN_ANSWER:
        raise ValueError("short_answer")
    if (
        normalized in normalize_answer(question)
        or normalized == normalize_answer(username)
        or _easily_guessed(normalized)
        or not any(c.isalpha() for c in normalized)  # a date or a telephone number
    ):
        raise ValueError("weak_answer")


def import_plain(path: Path) -> sqlite3.Connection:
    """Copy an unencrypted RadRiskMap .db into memory (for conversion to .rrm)."""
    src = sqlite3.connect(path)
    con = sqlite3.connect(":memory:")
    src.backup(con)
    src.close()
    return con
