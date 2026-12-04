"""In-memory fixed-window rate limiter.

State is per process and bounded: at most ``max_keys`` windows are retained, and
expired windows are pruned on every call, so a flood of distinct client IPs
cannot grow memory without limit.
"""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable


class RateLimiter:
    def __init__(
        self,
        limit: int,
        *,
        window_seconds: float = 60.0,
        max_keys: int = 4096,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._limit = limit
        self._window = window_seconds
        self._max_keys = max_keys
        self._clock = clock
        self._windows: OrderedDict[str, tuple[float, int]] = OrderedDict()

    def allow(self, key: str) -> bool:
        """Return ``True`` when the request fits inside the current window."""

        now = self._clock()
        self._prune(now)

        entry = self._windows.get(key)
        if entry is None or now - entry[0] >= self._window:
            self._windows[key] = (now, 1)
            self._windows.move_to_end(key)
            self._evict_overflow()
            return True

        started, count = entry
        if count >= self._limit:
            return False
        self._windows[key] = (started, count + 1)
        self._windows.move_to_end(key)
        return True

    def _prune(self, now: float) -> None:
        expired = [
            key for key, (started, _count) in self._windows.items() if now - started >= self._window
        ]
        for key in expired:
            del self._windows[key]

    def _evict_overflow(self) -> None:
        while len(self._windows) > self._max_keys:
            self._windows.popitem(last=False)
