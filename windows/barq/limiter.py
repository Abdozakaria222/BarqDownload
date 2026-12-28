"""Speed limits: a token bucket per download and one for everything, and the 'no more than X MB every Y hours' limit;
and the speed meter of a download."""
import collections
import threading
import time


class SpeedMeter:
    """The speed of a download over the last seconds, and its time left. The time left follows a slower average,
    so it stays steady and still shows when the speed drops for a moment."""

    def __init__(self, window=3.0):
        self.window = window
        self.samples = collections.deque()
        self.avg = 0.0

    def add(self, now, total):
        s = self.samples
        if s and total < s[-1][1]:  # it started again from the beginning
            s.clear()
            self.avg = 0.0
        s.append((now, total))
        while len(s) > 2 and now - s[0][0] > self.window:
            s.popleft()
        t0, b0 = s[0]
        speed = (total - b0) / (now - t0) if now > t0 else 0.0
        self.avg = speed if self.avg <= 0 else self.avg + (speed - self.avg) * 0.15
        return speed

    def eta(self, remaining):
        return int(remaining / self.avg) if self.avg > 1 and remaining > 0 else -1


class RateLimiter:
    def __init__(self, bytes_per_second=0):
        self._rate = bytes_per_second
        self._lock = threading.Lock()
        self._tokens = 0.0
        self._last = time.monotonic()

    @property
    def rate(self):
        return self._rate

    @rate.setter
    def rate(self, v):
        with self._lock:
            self._rate = max(0, int(v or 0))
            self._tokens = 0.0
            self._last = time.monotonic()

    def acquire(self, n, cancelled=lambda: False):
        """Blocks until n bytes may pass. A new limit applies right away."""
        need = float(n)
        while True:
            rate = self._rate
            if rate <= 0:
                return
            with self._lock:
                now = time.monotonic()
                self._tokens = min(float(rate), self._tokens + (now - self._last) * rate)
                self._last = now
                if self._tokens >= need:
                    self._tokens -= need
                    return
                need -= self._tokens
                self._tokens = 0.0
                wait = min(0.25, max(0.001, need / rate))
            if cancelled():
                return
            time.sleep(wait)


class Quota:
    """Download no more than limit bytes every period seconds (0 = off)."""

    def __init__(self):
        self.limit = 0
        self.period = 0
        self._start = time.time()
        self._used = 0
        self._lock = threading.Lock()
        self._told = False
        self.on_reached = lambda: None

    def _add(self, n):
        if self.limit <= 0 or self.period <= 0:
            return 0
        with self._lock:
            now = time.time()
            if now - self._start >= self.period:
                self._start = now
                self._used = 0
                self._told = False
            self._used += n
            if self._used >= self.limit:
                if not self._told:
                    self._told = True
                    try:
                        self.on_reached()
                    except Exception:
                        pass
                return self._start + self.period - now
            return 0

    def wait_if_needed(self, n, cancelled=lambda: False):
        wait = self._add(n)
        while wait > 0 and not cancelled():
            time.sleep(min(wait, 1.0))
            wait = self._add(0)

    @property
    def blocked(self):
        return self.limit > 0 and self.period > 0 and self._used >= self.limit and time.time() - self._start < self.period

    @property
    def used(self):
        if self.period > 0 and time.time() - self._start >= self.period:
            return 0
        return self._used
