"""Limitador de peticiones local por IP (equivalente 100% gratuito y local de
@upstash/ratelimit): ventana deslizante en memoria, sin servicios externos."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

_HITS: dict[str, deque[float]] = defaultdict(deque)
_LOCK = threading.Lock()


def allow(key: str, limit: int = 240, window_seconds: int = 60) -> bool:
    now = time.monotonic()
    with _LOCK:
        q = _HITS[key]
        cutoff = now - window_seconds
        while q and q[0] < cutoff:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        if len(_HITS) > 10000:
            for k in [k for k, v in _HITS.items() if not v]:
                _HITS.pop(k, None)
        return True


def remaining(key: str, limit: int = 240, window_seconds: int = 60) -> int:
    now = time.monotonic()
    with _LOCK:
        q = _HITS.get(key, deque())
        cutoff = now - window_seconds
        return max(0, limit - sum(1 for t in q if t >= cutoff))


def reset() -> None:
    with _LOCK:
        _HITS.clear()
