"""Per-device limits on the requests that cost YouTube calls (1.0.14, Josh 1 Dec 2026): search, instant-play lookups
and download requests. A phone or TV gone wrong (or a stolen key) can't flood YouTube with the PC's sign-in, which
could get the account flagged. Generous for people: 60 a minute each. The PC window itself isn't limited.
Wrong passwords have their own lockout (auth.LoginLockout)."""

from __future__ import annotations

import threading
import time
from collections import deque

PER_MINUTE = {"search": 60, "stream": 60, "download": 60}
WINDOW_S = 60.0


class TooMany(Exception):
    def __init__(self, what: str, retry_after: int):
        super().__init__(what)
        self.what, self.retry_after = what, retry_after


class Limiter:
    def __init__(self, per_minute: dict[str, int] | None = None, window_s: float = WINDOW_S):
        self.per_minute = per_minute or PER_MINUTE
        self.window_s = window_s
        self._seen: dict[tuple, deque] = {}
        self._lock = threading.Lock()

    def hit(self, device: object, what: str, now: float | None = None) -> None:
        """Count one request; raises TooMany when this device is over its limit for `what`."""
        now = time.monotonic() if now is None else now
        limit = self.per_minute[what]
        with self._lock:
            q = self._seen.setdefault((device, what), deque())
            while q and q[0] <= now - self.window_s:
                q.popleft()
            if len(q) >= limit:
                raise TooMany(what, max(1, int(q[0] + self.window_s - now) + 1))
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._seen.clear()


limiter = Limiter()
