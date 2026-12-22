"""Centralized in-memory login rate limiter (Phase B).

This is a process-local protection layer (not distributed). It resets on process
restart and is intended as baseline abuse protection for the local/private app.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass

from app.core.security_settings import AUTH_SECURITY_SETTINGS


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    retry_after_seconds: int = 0


class LoginRateLimiter:
    def __init__(self, *, max_attempts: int, window_seconds: int) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, bucket: deque[float], now: float) -> None:
        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

    def check(self, key: str, *, now: float | None = None) -> RateLimitDecision:
        ts = time.monotonic() if now is None else now
        with self._lock:
            bucket = self._events.setdefault(key, deque())
            self._prune(bucket, ts)
            if len(bucket) >= self.max_attempts:
                oldest = bucket[0]
                retry_after = max(1, int(self.window_seconds - (ts - oldest) + 0.999))
                return RateLimitDecision(allowed=False, retry_after_seconds=retry_after)
            return RateLimitDecision(allowed=True, retry_after_seconds=0)

    def record_failure(self, key: str, *, now: float | None = None) -> None:
        ts = time.monotonic() if now is None else now
        with self._lock:
            bucket = self._events.setdefault(key, deque())
            self._prune(bucket, ts)
            bucket.append(ts)

    def check_and_record_failure(self, key: str, *, now: float | None = None) -> RateLimitDecision:
        """Atomically consume one failed-attempt slot if still allowed.

        Used for password-change wrong-current-password handling to avoid
        check/record races under concurrent requests.
        - If already at limit: returns allowed=False + retry_after_seconds.
        - If under limit: records the failure and returns allowed=True.
        """
        ts = time.monotonic() if now is None else now
        with self._lock:
            bucket = self._events.setdefault(key, deque())
            self._prune(bucket, ts)
            if len(bucket) >= self.max_attempts:
                oldest = bucket[0]
                retry_after = max(1, int(self.window_seconds - (ts - oldest) + 0.999))
                return RateLimitDecision(allowed=False, retry_after_seconds=retry_after)
            bucket.append(ts)
            return RateLimitDecision(allowed=True, retry_after_seconds=0)

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


login_rate_limiter = LoginRateLimiter(
    max_attempts=AUTH_SECURITY_SETTINGS.login_rate_limit_max_attempts,
    window_seconds=AUTH_SECURITY_SETTINGS.login_rate_limit_window_seconds,
)

# Owner self-service password change: 5 wrong current-password attempts / 15 minutes per account.
password_change_rate_limiter = LoginRateLimiter(
    max_attempts=5,
    window_seconds=15 * 60,
)
