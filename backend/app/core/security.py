import hashlib
import secrets
import time
import uuid
from collections import OrderedDict, deque
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Request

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


def client_ip(request: Request) -> str:
    """Return client IP from request.client.host (uvicorn --proxy-headers rewrites it)."""
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class _BoundedSlidingLimiter:
    """Bounded-memory sliding-window rate limiter keyed by arbitrary hashable keys."""

    def __init__(
        self, *, max_attempts: int, window_seconds: int, max_keys: int = 10_000
    ) -> None:
        self._max_attempts = max_attempts
        self._window_seconds = window_seconds
        self._max_keys = max_keys
        self._entries: OrderedDict[object, deque[float]] = OrderedDict()

    @property
    def size(self) -> int:
        return len(self._entries)

    def _purge_expired(self, now: float) -> None:
        cutoff = now - self._window_seconds
        stale_keys: list[object] = []
        for k, dq in self._entries.items():
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if not dq:
                stale_keys.append(k)
        for k in stale_keys:
            self._entries.pop(k, None)

    def _get_dq(self, key: object, now: float, create: bool) -> deque[float] | None:
        dq = self._entries.get(key)
        if dq is not None:
            cutoff = now - self._window_seconds
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if not dq and not create:
                self._entries.pop(key, None)
                return None
            self._entries.move_to_end(key)
            return dq
        if not create:
            return None
        if len(self._entries) >= self._max_keys:
            self._purge_expired(now)
            while len(self._entries) >= self._max_keys:
                self._entries.popitem(last=False)
        dq = deque()
        self._entries[key] = dq
        return dq

    def is_blocked_key(self, key: object) -> bool:
        now = time.monotonic()
        dq = self._get_dq(key, now, create=False)
        return dq is not None and len(dq) >= self._max_attempts

    def retry_after_key(self, key: object) -> int:
        now = time.monotonic()
        dq = self._get_dq(key, now, create=False)
        if dq is None or len(dq) < self._max_attempts:
            return 1
        remaining = int(dq[0] + self._window_seconds - now) + 1
        return max(1, remaining)

    def record_key(self, key: object) -> None:
        now = time.monotonic()
        dq = self._get_dq(key, now, create=True)
        assert dq is not None
        dq.append(now)

    def allow_key(self, key: object) -> bool:
        now = time.monotonic()
        dq = self._get_dq(key, now, create=True)
        assert dq is not None
        if len(dq) >= self._max_attempts:
            return False
        dq.append(now)
        return True

    def reset_key(self, key: object) -> None:
        self._entries.pop(key, None)

    def clear(self) -> None:
        self._entries.clear()


class LoginRateLimiter(_BoundedSlidingLimiter):
    """In-memory sliding-window rate limiter for failed logins keyed by (email, ip).

    Note: In-memory state resets when the free-tier web service restarts or sleeps.
    """

    def __init__(
        self, max_attempts: int = 5, window_seconds: int = 900, max_keys: int = 10_000
    ) -> None:
        super().__init__(
            max_attempts=max_attempts, window_seconds=window_seconds, max_keys=max_keys
        )

    def is_blocked(self, email: str, ip: str) -> bool:
        return self.is_blocked_key((email.lower(), ip))

    def retry_after_seconds(self, email: str, ip: str) -> int:
        return self.retry_after_key((email.lower(), ip))

    def record_failure(self, email: str, ip: str) -> None:
        self.record_key((email.lower(), ip))

    def reset(self, email: str, ip: str) -> None:
        self.reset_key((email.lower(), ip))


class PerEmailRateLimiter(_BoundedSlidingLimiter):
    """In-memory sliding-window rate limiter keyed by email regardless of IP."""

    def __init__(
        self, max_attempts: int = 10, window_seconds: int = 900, max_keys: int = 10_000
    ) -> None:
        super().__init__(
            max_attempts=max_attempts, window_seconds=window_seconds, max_keys=max_keys
        )

    def is_blocked(self, email: str) -> bool:
        return self.is_blocked_key(email.lower())

    def retry_after_seconds(self, email: str) -> int:
        return self.retry_after_key(email.lower())

    def record_failure(self, email: str) -> None:
        self.record_key(email.lower())

    def reset(self, email: str) -> None:
        self.reset_key(email.lower())


class GlobalRateLimiter(_BoundedSlidingLimiter):
    """In-memory global flood-guard rate limiter across the process."""

    def __init__(self, max_attempts: int = 300, window_seconds: int = 60) -> None:
        super().__init__(max_attempts=max_attempts, window_seconds=window_seconds, max_keys=1)

    def is_blocked(self) -> bool:
        return self.is_blocked_key("global")

    def retry_after_seconds(self) -> int:
        return self.retry_after_key("global")

    def record_failure(self) -> None:
        self.record_key("global")


login_rate_limiter = LoginRateLimiter(max_attempts=5, window_seconds=15 * 60)
per_email_login_limiter = PerEmailRateLimiter(max_attempts=10, window_seconds=15 * 60)
global_login_limiter = GlobalRateLimiter(max_attempts=300, window_seconds=60)


class PublicIpRateLimiter(_BoundedSlidingLimiter):
    """In-memory sliding-window rate limiter keyed by client IP.

    Note: In-memory state resets when the free-tier web service restarts or sleeps.
    """

    def __init__(
        self, max_requests: int = 20, window_seconds: int = 900, max_keys: int = 10_000
    ) -> None:
        super().__init__(
            max_attempts=max_requests, window_seconds=window_seconds, max_keys=max_keys
        )

    def allow(self, ip: str) -> bool:
        return self.allow_key(ip)


public_rate_limiter = PublicIpRateLimiter(max_requests=20, window_seconds=15 * 60)
