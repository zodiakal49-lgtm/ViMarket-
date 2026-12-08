"""Limitador de peticiones con backend Upstash Redis (REST oficial) y fallback
local en memoria.

- Cuando VIMARKET_UPSTASH_REDIS_REST_URL y VIMARKET_UPSTASH_REDIS_REST_TOKEN
  están definidas, el límite se aplica de forma DISTRIBUIDA mediante la API
  REST oficial de Upstash (comandos INCR + EXPIRE sobre claves de ventana),
  equivalente a @upstash/ratelimit con ventana fija.
- Sin credenciales, se usa el limitador local por IP (ventana deslizante),
  que es el comportamiento por defecto y el de las pruebas.

La interfaz pública (allow/remaining/reset) no cambia: el middleware de
app/core.py usa este módulo sin conocer el backend.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from collections import defaultdict, deque

_HITS: dict[str, deque[float]] = defaultdict(deque)
_LOCK = __import__("threading").Lock()

_UPSTASH_FAIL_UNTIL = [0.0]  # circuit breaker: si Upstash falla, fallback local 30 s
_UPSTASH_FAIL_SECONDS = 30.0


def upstash_configured() -> bool:
    return bool(os.environ.get("VIMARKET_UPSTASH_REDIS_REST_URL")
                and os.environ.get("VIMARKET_UPSTASH_REDIS_REST_TOKEN"))


def _upstash_command(commands: list[list[str]]) -> list | None:
    url = os.environ["VIMARKET_UPSTASH_REDIS_REST_URL"].rstrip("/") + "/pipeline"
    token = os.environ["VIMARKET_UPSTASH_REDIS_REST_TOKEN"]
    req = urllib.request.Request(
        url, data=json.dumps(commands).encode("utf-8"), method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=3) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, OSError, ValueError):
        _UPSTASH_FAIL_UNTIL[0] = time.monotonic() + _UPSTASH_FAIL_SECONDS
        return None


def _key(key: str, window_seconds: int) -> str:
    window = int(time.time()) // window_seconds
    digest = hashlib.sha1(f"{key}:{window_seconds}".encode()).hexdigest()[:16]
    return f"vimarket:rl:{digest}:{window}"


def _upstash_allow(key: str, limit: int, window_seconds: int) -> bool | None:
    if not upstash_configured() or time.monotonic() < _UPSTASH_FAIL_UNTIL[0]:
        return None
    rk = _key(key, window_seconds)
    res = _upstash_command([["INCR", rk], ["EXPIRE", rk, str(window_seconds), "NX"]])
    if not res or not isinstance(res, list) or not res[0]:
        return None
    try:
        current = int(res[0].get("result", 0))
    except (KeyError, TypeError, ValueError):
        return None
    return current <= limit


def allow(key: str, limit: int = 240, window_seconds: int = 60) -> bool:
    """True si la petición está dentro del límite. Upstash primero (distribuido,
    ventana fija); fallback local (ventana deslizante) sin credenciales o si
    Upstash no está disponible."""
    distributed = _upstash_allow(key, limit, window_seconds)
    if distributed is not None:
        return distributed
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
