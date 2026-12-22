"""Unit tests for password-change rate limiter atomicity (no DB)."""

from __future__ import annotations

import threading

from app.core.rate_limit import LoginRateLimiter


def test_check_and_record_failure_is_atomic_under_concurrency():
    limiter = LoginRateLimiter(max_attempts=5, window_seconds=900)
    key = "change-password:user:test"
    results: list[bool] = []
    lock = threading.Lock()
    barrier = threading.Barrier(20)

    def worker():
        barrier.wait()
        decision = limiter.check_and_record_failure(key)
        with lock:
            results.append(decision.allowed)

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sum(1 for r in results if r is True) == 5
    assert sum(1 for r in results if r is False) == 15
    # After limit reached, check() also reports blocked.
    assert limiter.check(key).allowed is False


def test_check_and_record_failure_window_resets():
    limiter = LoginRateLimiter(max_attempts=2, window_seconds=10)
    key = "k"
    t = 1000.0
    assert limiter.check_and_record_failure(key, now=t).allowed is True
    assert limiter.check_and_record_failure(key, now=t + 1).allowed is True
    blocked = limiter.check_and_record_failure(key, now=t + 2)
    assert blocked.allowed is False
    assert blocked.retry_after_seconds >= 1
    # after window
    assert limiter.check_and_record_failure(key, now=t + 11).allowed is True
