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

    def can(self, permission: str) -> bool:
        return permission in PERMISSIONS[self.role]


PERMISSIONS = {
    "admin": {"view", "report", "edit", "import", "export", "users", "audit", "close_incident"},
    "analyst": {"view", "report", "edit", "import", "export"},
    "viewer": {"view", "report"},
}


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
            users = [User(**u) for u in header["users"]]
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
        ledger = LoginLedger(self.path)
        account = self.user(username)
        identity = account.username if account is not None else "<unknown>"
        ledger.check(identity)
        try:
            result = self._authenticate(username, password, upgrade=upgrade)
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
        try:
            plain = AESGCM(key).decrypt(self._nonce, self._ciphertext, self._header_bytes)
        except InvalidTag:
            raise FileFormatError("the file was altered or is damaged") from None
        con = sqlite3.connect(":memory:")
        if plain:
            con.deserialize(plain)
        self._key = key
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

    def defer_login_upgrade(self) -> None:
        """Initial read-only opening: defer credential changes until a writable login.

        Call only before exposing a newly authenticated session to editing.
        The authenticated on-disk header is the original credential snapshot.
        """
        if self.upgraded:
            self.users = [User(**u) for u in json.loads(self._header_bytes)["users"]]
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

    def save(self, con: sqlite3.Connection) -> None:
        """Encrypt the in-memory database and replace the file atomically.

        Refuses (ConcurrentModificationError) when the file on disk is no longer the version
        this store read or last wrote: someone else saved it in the meantime.
        """
        self.dirty = True
        if self._key is None:
            raise AuthError("not logged in")
        if self._nonce:
            on_disk = self._disk_nonce()
            if on_disk is not None and on_disk != self._nonce:
                raise ConcurrentModificationError(str(self.path))
        nonce = os.urandom(12)
        header = {
            "version": 2,
            "kdf": "scrypt",
            "cipher": "AES-256-GCM",
            "seal": "X25519-HKDF-SHA256",
            "users": [asdict(u) for u in self.users],
            "nonce": _b64(nonce),
        }
        header_bytes = json.dumps(header, ensure_ascii=False).encode("utf-8")
        ct = AESGCM(self._key).encrypt(nonce, con.serialize(), header_bytes)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".rrm-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(MAGIC + struct.pack(">I", len(header_bytes)) + header_bytes + ct)
                fh.flush()
                os.fsync(fh.fileno())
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
            if u.active and u.pub:
                u.sealed = _seal(self._key, u.pub, u.username)
            else:
                u.sealed = ""
                if u.active:
                    lost.append(u.username)
        return lost

    def add_user(self, username: str, display: str, role: str, password: str) -> User:
        if self.user(username):
            raise ValueError("exists")
        u = self._new_user(username, display, role, password)
        self.users.append(u)
        return u

    def set_password(self, username: str, password: str) -> None:
        old = self.user(username)
        if old is None:
            raise ValueError("username")
        new = self._new_user(old.username, old.display, old.role, password)
        if not old.active:
            new.active, new.sealed = False, ""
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


def check_password(password: str, username: str = "") -> None:
    if len(password) < MIN_PASSWORD:
        raise ValueError("short_password")
    normalized = password.strip().casefold()
    if username and normalized == username.strip().casefold():
        raise ValueError("password_username")
    if normalized in COMMON_PASSWORDS:
        raise ValueError("common_password")


def import_plain(path: Path) -> sqlite3.Connection:
    """Copy an unencrypted RadRiskMap .db into memory (for conversion to .rrm)."""
    src = sqlite3.connect(path)
    con = sqlite3.connect(":memory:")
    src.backup(con)
    src.close()
    return con
