"""Passwords, tokens and the sign-in throttle."""

import hashlib
import hmac
import os
import re
import secrets
import time
from datetime import timedelta
from threading import Lock

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.base import utc_now
from app.doe_engine.errors import DOEError
from app.models import AuthToken, User

TOKEN_HOURS = float(os.getenv("TOKEN_HOURS", "12"))
MIN_PASSWORD = 10
MAX_PASSWORD = 200
# scrypt cost (N, r, p): 16 MB and about 0.1 s per check.
COST = (2**14, 8, 5)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    n, r, p = COST
    digest = hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p)
    return f"scrypt${n}${r}${p}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    _, n, r, p, salt, digest = stored.split("$")
    found = hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p)
    )
    return hmac.compare_digest(found, bytes.fromhex(digest))


def check_new_password(password: str, username: str) -> None:
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise DOEError(
            "DOE_INVALID_INPUT", f"密碼長度必須為 {MIN_PASSWORD} 至 {MAX_PASSWORD} 個字元。"
        )
    if username.lower() in password.lower() or len(set(password)) < 5:
        raise DOEError("DOE_INVALID_INPUT", "密碼太容易猜到，請勿包含帳號或大量重複字元。")


def normalize_username(username: str) -> str:
    username = username.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._@-]{1,59}", username):
        raise DOEError(
            "DOE_INVALID_INPUT", "帳號須為 2 至 60 個英文字母、數字或 . _ @ -，且以字母或數字開頭。"
        )
    return username


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(session: Session, user: User) -> tuple[str, AuthToken]:
    """Add a token; the caller commits. The plain text is only ever returned here."""
    now = utc_now()
    session.execute(
        delete(AuthToken).where(AuthToken.user_id == user.id, AuthToken.expires_at <= now)
    )
    token = secrets.token_urlsafe(32)
    row = AuthToken(
        user_id=user.id,
        token_hash=token_digest(token),
        expires_at=now + timedelta(hours=TOKEN_HOURS),
    )
    session.add(row)
    return token, row


def revoke_tokens(session: Session, user_id: int, keep: int | None = None) -> None:
    query = delete(AuthToken).where(AuthToken.user_id == user_id)
    if keep is not None:
        query = query.where(AuthToken.id != keep)
    session.execute(query)


class Throttle:
    """At most `limit` failed attempts per name within `window` seconds, in this process."""

    def __init__(self, limit: int = 5, window: float = 300):
        self.limit, self.window = limit, window
        self._failures: dict[str, list[float]] = {}
        self._lock = Lock()

    def attempt(self, name: str) -> None:
        """Count an attempt before checking it, so parallel guesses cannot slip through."""
        now = time.monotonic()
        with self._lock:
            for key in [k for k, t in self._failures.items() if t[-1] <= now - self.window]:
                del self._failures[key]
            recent = [t for t in self._failures.get(name, []) if t > now - self.window]
            if len(recent) >= self.limit:
                wait = int(recent[0] + self.window - now) + 1
                raise DOEError(
                    "DOE_RATE_LIMITED", "嘗試次數過多，請稍後再試。", retry_after_seconds=wait
                )
            self._failures[name] = [*recent, now]

    def forgive(self, name: str) -> None:
        """Take back the latest attempt, because it was not a failure."""
        with self._lock:
            attempts = self._failures.get(name, [])[:-1]
            if attempts:
                self._failures[name] = attempts
            else:
                self._failures.pop(name, None)

    def clear(self, name: str) -> None:
        with self._lock:
            self._failures.pop(name, None)


throttle = Throttle()
# Against trying a few common passwords on many accounts. Offices share one address.
address_throttle = Throttle(limit=30)
_dummy_hash = ""


def check_credentials(
    session: Session, username: str, password: str, address: str
) -> User | None:
    """The matching active user, or None. Takes as long for unknown names as for known ones."""
    global _dummy_hash
    name = username.strip().lower()
    address_throttle.attempt(address)
    throttle.attempt(name)
    user = session.scalar(select(User).where(User.username == name))
    if user is None:
        _dummy_hash = _dummy_hash or hash_password(secrets.token_hex(8))
        verify_password(password, _dummy_hash)
        return None
    if not verify_password(password, user.password_hash) or not user.active:
        return None
    throttle.clear(name)
    address_throttle.forgive(address)
    return user
