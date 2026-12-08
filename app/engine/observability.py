"""Observabilidad de los motores de ViMarket.

Registro coherente de las operaciones importantes (sincronización vectorial,
búsquedas pgvector, indexación) para distinguir de un vistazo:

- éxito            (resultado="ok")
- sin resultados   (resultado="sin_resultados")
- error de persistencia / consulta / sincronización / dimensional
- servicio no disponible (p. ej. backend sin PostgreSQL)

Cada evento incluye motor, operación, identificador de recurso (solo datos no
sensibles), proveedor, duración, tipo de error y reintentos. Los eventos se
exponen por logging (`vimarket.motores`) y quedan disponibles en memoria para
diagnóstico (/api/health y pruebas). Nunca se registran secretos.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import Counter, deque
from datetime import datetime, timezone

_log = logging.getLogger("vimarket.motores")

_MAX_EVENTS = 250
_events: deque = deque(maxlen=_MAX_EVENTS)
_lock = threading.Lock()

# Resultados canónicos
OK = "ok"
SIN_RESULTADOS = "sin_resultados"
ERROR_PERSISTENCIA = "error_persistencia"
ERROR_CONSULTA = "error_consulta"
ERROR_SINCRONIZACION = "error_sincronizacion"
ERROR_DIMENSIONAL = "error_dimensional"
NO_DISPONIBLE = "servicio_no_disponible"


def record(engine: str, operation: str, *, resource=None, provider: str | None = None,
           duration_ms: float | None = None, result: str = OK,
           error: Exception | str | None = None, error_type: str | None = None,
           retries: int = 0) -> dict:
    """Registra una operación de motor y devuelve el evento registrado."""
    event = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "motor": engine,
        "operacion": operation,
        "recurso": resource,
        "proveedor": provider,
        "duracion_ms": round(duration_ms, 2) if duration_ms is not None else None,
        "resultado": result,
        "tipo_error": error_type or (type(error).__name__ if isinstance(error, Exception) else None),
        "error": (str(error)[:300] if error else None),
        "reintentos": retries,
    }
    with _lock:
        _events.appendleft(event)
    if result == OK:
        _log.info("motor=%s op=%s recurso=%s resultado=ok %.1fms",
                  engine, operation, resource, duration_ms or 0.0)
    else:
        _log.warning("motor=%s op=%s recurso=%s resultado=%s tipo=%s reintentos=%s error=%s",
                     engine, operation, resource, result, event["tipo_error"],
                     retries, event["error"])
    return event


def timed(engine: str, operation: str, **kwargs) -> dict:
    """Context manager que registra la operación con su duración real."""
    return _Timed(engine, operation, kwargs)


class _Timed:
    def __init__(self, engine: str, operation: str, kwargs: dict):
        self._engine, self._op, self._kw = engine, operation, kwargs
        self._t0 = time.perf_counter()
        self._done = False

    def __enter__(self):
        self._t0 = time.perf_counter()
        return self

    def ok(self, **extra):
        return self._finish(OK, **extra)

    def fail(self, result: str, error=None, **extra):
        return self._finish(result, error=error, **extra)

    def _finish(self, result: str, error=None, **extra):
        if self._done:
            return None
        self._done = True
        ms = (time.perf_counter() - self._t0) * 1000.0
        kw = dict(self._kw)
        kw.update(extra)
        return record(self._engine, self._op, duration_ms=ms, result=result,
                      error=error, **kw)

    def __exit__(self, exc_type, exc, tb):
        if exc is not None:
            self._finish(ERROR_CONSULTA, error=exc)
            return False
        self._finish(OK)
        return False


def recent(limit: int = 50) -> list[dict]:
    with _lock:
        return list(_events)[:max(0, limit)]


def error_summary() -> dict:
    """Conteo de errores por (motor, tipo) para diagnóstico rápido."""
    with _lock:
        errors = [e for e in _events if e["resultado"] != OK]
    counts = Counter((e["motor"], e["tipo_error"] or e["resultado"]) for e in errors)
    return {f"{motor}:{tipo}": n for (motor, tipo), n in counts.most_common()}
