import hashlib
import secrets
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.core.config import get_settings

_password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    """Hash a plaintext password with Argon2."""
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2 hash."""
    try:
        return _password_hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def generate_refresh_token() -> str:
    """Generate a high-entropy opaque refresh token."""
    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    """Return the SHA-256 hex digest of a refresh token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_access_token(user_id: uuid.UUID) -> str:
    """Create a signed HS256 JWT access token with sub, iat, exp, jti."""
    settings = get_settings()
    if not settings.JWT_SECRET:
        raise RuntimeError("JWT_SECRET is not configured")
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(minutes=settings.ACCESS_TOKEN_MINUTES),
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm="HS256")


def decode_access_token(token: str) -> dict:
    """Decode and validate an HS256 JWT access token."""
    settings = get_settings()
    if not settings.JWT_SECRET:
        raise RuntimeError("JWT_SECRET is not configured")
    return jwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"])


class LoginRateLimiter:
    """Simple in-memory sliding-window rate limiter for failed logins.

    Note: In-memory state resets when the free-tier web service restarts or sleeps.
    """

    def __init__(self, max_attempts: int = 5, window_seconds: int = 900) -> None:
        self._max_attempts = max_attempts
        self._window_seconds = window_seconds
        self._attempts: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def _prune(self, key: tuple[str, str], now: float) -> deque[float]:
        dq = self._attempts[key]
        cutoff = now - self._window_seconds
        while dq and dq[0] <= cutoff:
            dq.popleft()
        return dq

    def is_blocked(self, email: str, ip: str) -> bool:
        key = (email.lower(), ip)
        dq = self._prune(key, time.monotonic())
        return len(dq) >= self._max_attempts

    def record_failure(self, email: str, ip: str) -> None:
        key = (email.lower(), ip)
        now = time.monotonic()
        dq = self._prune(key, now)
        dq.append(now)

    def reset(self, email: str, ip: str) -> None:
        self._attempts.pop((email.lower(), ip), None)

    def clear(self) -> None:
        self._attempts.clear()


login_rate_limiter = LoginRateLimiter(max_attempts=5, window_seconds=15 * 60)


class PublicIpRateLimiter:
    """In-memory sliding-window rate limiter keyed by client IP.

    Note: In-memory state resets when the free-tier web service restarts or sleeps.
    """

    def __init__(self, max_requests: int = 20, window_seconds: int = 900) -> None:
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, ip: str) -> bool:
        now = time.monotonic()
        cutoff = now - self._window_seconds
        dq = self._hits[ip]
        while dq and dq[0] <= cutoff:
            dq.popleft()
        if len(dq) >= self._max_requests:
            return False
        dq.append(now)
        return True

    def clear(self) -> None:
        self._hits.clear()


public_rate_limiter = PublicIpRateLimiter(max_requests=20, window_seconds=15 * 60)
