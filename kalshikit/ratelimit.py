"""A small thread-safe rate limiter: at most one request per `min_interval` seconds."""
from __future__ import annotations

import threading
import time
from typing import Callable


class RateLimiter:
    """Spaces calls at least `min_interval` seconds apart, across threads.

    Each caller reserves the next free slot under the lock and then sleeps outside it, so a
    slow sleeper never blocks other threads from reserving their own slots.
    """

    def __init__(self, min_interval: float, *, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        if min_interval < 0:
            raise ValueError("min_interval must be >= 0")
        self.min_interval = min_interval
        self._clock = clock
        self._sleep = sleep
        self._next_slot = 0.0
        self._lock = threading.Lock()

    def wait(self) -> float:
        """Block until this caller may proceed. Returns the seconds slept."""
        with self._lock:
            now = self._clock()
            slot = max(now, self._next_slot)
            self._next_slot = slot + self.min_interval
        delay = slot - now
        if delay > 0:
            self._sleep(delay)
        return delay
