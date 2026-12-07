# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Key-value store for the feed cache and rate limits: Upstash Redis (REST) in prod, in-memory otherwise.

Rate limit = sliding-window approximation (Cloudflare-style): count = this window + last window × the share of it
still inside the trailing 60 s. Good to a few percent, two counters per user per route."""
from __future__ import annotations

import json
import threading
import time
from typing import Any, Protocol

from ..config import Settings
from .errors import ApiError


class Store(Protocol):
    def get(self, key: str) -> Any | None: ...
    def set(self, key: str, value: Any, ttl_s: int) -> None: ...
    def delete(self, *keys: str) -> None: ...
    def incr(self, key: str, ttl_s: int) -> int: ...


class MemoryStore:
    def __init__(self):
        self._d: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def _live(self, key: str):
        item = self._d.get(key)
        if item and item[0] < time.time():
            self._d.pop(key, None)
            return None
        return item

    def get(self, key):
        with self._lock:
            item = self._live(key)
            return None if item is None else item[1]

    def set(self, key, value, ttl_s):
        with self._lock:
            self._d[key] = (time.time() + ttl_s, value)

    def delete(self, *keys):
        with self._lock:
            for k in keys:
                self._d.pop(k, None)

    def incr(self, key, ttl_s):
        with self._lock:
            item = self._live(key)
            n = (item[1] if item else 0) + 1
            self._d[key] = (item[0] if item else time.time() + ttl_s, n)
            return n


class UpstashStore:
    def __init__(self, url: str, token: str):
        from upstash_redis import Redis
        self.r = Redis(url=url, token=token)

    def get(self, key):
        v = self.r.get(key)
        return None if v is None else json.loads(v)

    def set(self, key, value, ttl_s):
        self.r.set(key, json.dumps(value), ex=ttl_s)

    def delete(self, *keys):
        if keys:
            self.r.delete(*keys)

    def incr(self, key, ttl_s):
        n = self.r.incr(key)
        if n == 1:
            self.r.expire(key, ttl_s)
        return int(n)


def make_store(s: Settings) -> Store:
    if s.upstash_redis_rest_url and s.upstash_redis_rest_token:
        return UpstashStore(s.upstash_redis_rest_url, s.upstash_redis_rest_token)
    return MemoryStore()


def check_rate(store: Store, user_id: str, route: str, limit: int, now: float | None = None,
               window_s: int = 60) -> None:
    """Raises 429 with Retry-After when the user is over `limit` requests in the trailing window_s seconds.
    Fails open if the store is down: limits protect cost, they shouldn't take the API down with them."""
    now = time.time() if now is None else now
    window = int(now // window_s)
    try:
        cur = store.incr(f"rl:{route}:{user_id}:{window}", 2 * window_s)
        prev = store.get(f"rl:{route}:{user_id}:{window - 1}") or 0
    except Exception:
        return
    weight = 1 - (now % window_s) / window_s
    if cur + int(prev) * weight > limit:
        per = "minute" if window_s == 60 else "day" if window_s == 86400 else f"{window_s} s"
        raise ApiError(429, "rate_limited", f"Too many requests; limit is {limit} per {per}.",
                       headers={"Retry-After": str(int(window_s - now % window_s) + 1)})
