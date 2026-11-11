"""Small in-memory sliding-window rate limiter.

Good enough for a single uvicorn process (the local XAMPP setup). Used for login
attempts, the chatbot, AI calls and attendance check-ins.
"""
import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, limit: int, window_seconds: float):
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str) -> tuple[bool, int]:
        """Record one attempt. Returns (allowed, seconds until the next attempt is allowed)."""
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] >= self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False, max(1, int(self.window - (now - q[0])) + 1)
            q.append(now)
            return True, 0

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)


# 10 attempts per account per 5 minutes, 50 per IP per 5 minutes.
login_by_account = RateLimiter(limit=10, window_seconds=300)
login_by_ip = RateLimiter(limit=50, window_seconds=300)
