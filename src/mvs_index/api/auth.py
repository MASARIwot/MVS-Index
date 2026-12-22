from __future__ import annotations

import hmac
import secrets
import time
from collections import defaultdict, deque
from dataclasses import dataclass

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

SESSION_COOKIE = "mvs_admin_session"
CSRF_COOKIE = "mvs_csrf"
SESSION_MAX_AGE = 60 * 60 * 8
_hasher = PasswordHasher()


@dataclass(frozen=True)
class SessionData:
    subject: str
    issued_at: int


class PasswordVerifier:
    def __init__(self, password_hash: str) -> None:
        self._password_hash = password_hash

    def verify(self, password: str) -> bool:
        try:
            return _hasher.verify(self._password_hash, password)
        except (VerifyMismatchError, InvalidHashError):
            return False


class SessionSigner:
    def __init__(self, secret: str) -> None:
        self._serializer = URLSafeTimedSerializer(secret, salt="mvs-admin-session")

    def issue(self, subject: str = "admin") -> str:
        return self._serializer.dumps({"sub": subject, "iat": int(time.time())})

    def read(self, token: str) -> SessionData | None:
        try:
            payload = self._serializer.loads(token, max_age=SESSION_MAX_AGE)
        except (BadSignature, SignatureExpired):
            return None
        subject = payload.get("sub")
        issued_at = payload.get("iat")
        if subject != "admin" or not isinstance(issued_at, int):
            return None
        return SessionData(subject=subject, issued_at=issued_at)


class LoginRateLimiter:
    def __init__(self, max_failures: int, window_seconds: int) -> None:
        self._max_failures = max_failures
        self._window_seconds = window_seconds
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def too_many(self, key: str, now: float | None = None) -> bool:
        stamp = time.monotonic() if now is None else now
        self._trim(key, stamp)
        return len(self._failures[key]) >= self._max_failures

    def record_failure(self, key: str, now: float | None = None) -> None:
        stamp = time.monotonic() if now is None else now
        self._trim(key, stamp)
        self._failures[key].append(stamp)

    def reset(self, key: str) -> None:
        self._failures.pop(key, None)

    def _trim(self, key: str, now: float) -> None:
        bucket = self._failures[key]
        cutoff = now - self._window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def csrf_matches(cookie_token: str | None, header_token: str | None) -> bool:
    if not cookie_token or not header_token:
        return False
    return hmac.compare_digest(cookie_token, header_token)
