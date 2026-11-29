"""Login brute-force protection and email cleaning. Pure Python, no database."""
import re
import time

_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")


def norm_email(s: str) -> str:
    """Trim and lowercase, so 'Sahil@X.com' and 'sahil@x.com' are the same person. Raises ValueError if it is not an email."""
    e = (s or "").strip().lower()
    if len(e) > 255 or not _EMAIL.match(e):
        raise ValueError("Enter a valid email address")
    return e


class Throttle:
    """Locks a key (for example an email) for `lock_s` seconds after `max_fails` failures within `window_s` seconds."""

    def __init__(self, max_fails=5, window_s=900, lock_s=300, now=time.time):
        self.max_fails, self.window_s, self.lock_s, self.now = max_fails, window_s, lock_s, now
        self._fails: dict = {}
        self._locked: dict = {}

    def wait(self, key: str) -> int:
        """Seconds still locked (0 = free to try)."""
        until = self._locked.get(key, 0)
        left = int(until - self.now())
        if left <= 0:
            self._locked.pop(key, None)
            return 0
        return left

    def fail(self, key: str) -> None:
        t = self.now()
        recent = [x for x in self._fails.get(key, []) if t - x < self.window_s] + [t]
        self._fails[key] = recent
        if len(recent) >= self.max_fails:
            self._locked[key] = t + self.lock_s
            self._fails.pop(key, None)
        if len(self._fails) > 5000:                      # never grow without limit
            self._fails = {k: v for k, v in self._fails.items() if t - v[-1] < self.window_s}

    def ok(self, key: str) -> None:
        self._fails.pop(key, None)
        self._locked.pop(key, None)
