"""Sliding-window rate limit for sign-in attempts.

Counts are held in this process's memory, so each backend replica enforces the limit
separately. That is enough to slow down password guessing; the per-account lockout in the
workflow is the hard limit.
"""

import time
from collections import deque
from collections.abc import Callable

# Forget idle keys once this many are tracked, so memory stays bounded.
_SWEEP_THRESHOLD = 10_000


class RateLimiter:
    def __init__(self, attempts: int, window_seconds: float, clock: Callable[[], float] = time.monotonic) -> None:
        self.attempts = attempts
        self.window_seconds = window_seconds
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}

    def hit(self, key: str) -> float | None:
        """Records an attempt; returns the seconds to wait if the limit is reached (not recorded)."""
        if self.attempts <= 0:
            return None
        now = self._clock()
        if len(self._hits) > _SWEEP_THRESHOLD:
            self._sweep(now)
        hits = self._hits.setdefault(key, deque())
        self._expire(hits, now)
        if len(hits) >= self.attempts:
            return hits[0] + self.window_seconds - now
        hits.append(now)
        return None

    def _expire(self, hits: deque[float], now: float) -> None:
        while hits and hits[0] <= now - self.window_seconds:
            hits.popleft()

    def _sweep(self, now: float) -> None:
        for key in list(self._hits):
            self._expire(self._hits[key], now)
            if not self._hits[key]:
                del self._hits[key]
