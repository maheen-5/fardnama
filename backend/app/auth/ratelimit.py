"""Fixed-window rate limiting for sign-up and login.

Keys are ``<action>:<client ip>:<email>`` so one attacker cannot lock out every account from one
address, and one account cannot be brute-forced from one address. The account lockout in
app.auth.service covers attacks spread over many addresses.

Redis (``REDIS_URL``, already in the Compose stack) holds the counters so they are shared by all
workers and survive a restart. Without ``REDIS_URL`` (development, tests) an in-memory counter is
used. If Redis cannot be reached the in-memory counter takes over and a warning is logged, so a
Redis outage never turns into "no rate limit at all".
"""
from __future__ import annotations

import hashlib
import logging
import os
import threading
import time
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Limit:
    attempts: int
    window_seconds: int


LIMITS = {
    "login": Limit(int(os.getenv("FARDNAMA_LOGIN_RATE", "10")), 15 * 60),
    "signup": Limit(int(os.getenv("FARDNAMA_SIGNUP_RATE", "5")), 60 * 60),
}


class MemoryLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, tuple[int, float]] = {}

    def hit(self, key: str, limit: Limit) -> bool:
        now = time.monotonic()
        with self._lock:
            count, start = self._hits.get(key, (0, now))
            if now - start >= limit.window_seconds:
                count, start = 0, now
            count += 1
            self._hits[key] = (count, start)
            if len(self._hits) > 50_000:  # forget old windows; keeps memory bounded
                self._hits = {k: v for k, v in self._hits.items()
                              if now - v[1] < limit.window_seconds}
            return count <= limit.attempts

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


class RedisLimiter:
    def __init__(self, url: str) -> None:
        import redis

        self._redis = redis.Redis.from_url(url, socket_timeout=2, socket_connect_timeout=2)

    def hit(self, key: str, limit: Limit) -> bool:
        name = f"fardnama:rl:{key}"
        pipe = self._redis.pipeline()
        pipe.incr(name)
        pipe.expire(name, limit.window_seconds, nx=True)
        count, _ = pipe.execute()
        return int(count) <= limit.attempts


_memory = MemoryLimiter()
_redis: Optional[RedisLimiter] = None
_redis_retry_at = 0.0  # after a Redis failure, use memory until this monotonic time
REDIS_RETRY_SECONDS = 60


def _key(action: str, ip: str, email: str) -> str:
    # The email is hashed so Redis never holds account names in clear text.
    digest = hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()[:24]
    return f"{action}:{ip}:{digest}"


def allow(action: str, ip: str, email: str) -> bool:
    """Count one attempt; False when the limit for this window is used up."""
    global _redis, _redis_retry_at
    limit = LIMITS[action]
    key = _key(action, ip or "unknown", email)
    url = os.getenv("REDIS_URL")
    if url and time.monotonic() >= _redis_retry_at:
        try:
            if _redis is None:
                _redis = RedisLimiter(url)
            return _redis.hit(key, limit)
        except Exception as exc:  # unreachable Redis: fall back, never fail open
            logger.warning("Redis rate limiter unavailable (%s); using in-memory limits.",
                           type(exc).__name__)
            _redis, _redis_retry_at = None, time.monotonic() + REDIS_RETRY_SECONDS
    return _memory.hit(key, limit)


def reset() -> None:
    """Clear the in-memory counters and retry Redis on the next call (tests)."""
    global _redis, _redis_retry_at
    _memory.reset()
    _redis = None
    _redis_retry_at = 0.0
