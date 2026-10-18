import threading

import pytest

from kalshikit import RateLimiter


class FakeClock:
    def __init__(self):
        self.t = 100.0
        self.slept = []

    def clock(self):
        return self.t

    def sleep(self, s):
        self.slept.append(round(s, 6))
        self.t += s


def test_spaces_back_to_back_calls():
    fc = FakeClock()
    rl = RateLimiter(0.5, clock=fc.clock, sleep=fc.sleep)
    rl.wait(); rl.wait(); rl.wait()
    assert fc.slept == [0.5, 0.5]


def test_no_wait_after_idle_gap():
    fc = FakeClock()
    rl = RateLimiter(0.5, clock=fc.clock, sleep=fc.sleep)
    rl.wait()
    fc.t += 2
    assert rl.wait() == 0 and fc.slept == []


def test_threads_get_distinct_slots():
    fc = FakeClock()  # clock never advances on its own, so each caller reserves the next slot
    delays = []
    lock = threading.Lock()
    rl = RateLimiter(1.0, clock=fc.clock, sleep=lambda s: None)

    def worker():
        d = rl.wait()
        with lock:
            delays.append(d)

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for t in threads: t.start()
    for t in threads: t.join()
    assert sorted(delays) == [0.0, 1.0, 2.0, 3.0, 4.0]


def test_rejects_negative_interval():
    with pytest.raises(ValueError):
        RateLimiter(-1)
