"""Observabilidad: logs estructurados, identificadores de solicitud y Sentry
opcional (solo se activa con VIMARKET_SENTRY_DSN configurada).

- Cada petición recibe un X-Request-ID y se registra en formato JSON una línea
  con método, ruta, estado y duración.
- Las operaciones sensibles (pagos, administración) quedan registradas por sus
  propios endpoints mediante log_event(...) + logger de este módulo.
"""
from __future__ import annotations

import json
import logging
import os
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger("vimarket")


def setup_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    root = logging.getLogger("vimarket")
    root.handlers = [handler]
    root.setLevel(os.environ.get("VIMARKET_LOG_LEVEL", "INFO"))


def log_event_structured(event: str, **fields) -> None:
    logger.info(json.dumps({"event": event, **fields}, ensure_ascii=False, default=str))


def init_sentry() -> bool:
    """Inicializa Sentry solo si hay DSN. Devuelve True si se activó."""
    dsn = os.environ.get("VIMARKET_SENTRY_DSN", "").strip()
    if not dsn:
        return False
    try:
        import sentry_sdk
        from sentry_sdk.integrations.starlette import StarletteIntegration
        from sentry_sdk.integrations.fastapi import FastApiIntegration
        sentry_sdk.init(
            dsn=dsn,
            environment=os.environ.get("VIMARKET_ENV", "production"),
            traces_sample_rate=float(os.environ.get("VIMARKET_SENTRY_TRACES_RATE", "0.1")),
            integrations=[StarletteIntegration(), FastApiIntegration()],
        )
        log_event_structured("sentry_activado")
        return True
    except Exception as e:
        log_event_structured("sentry_error", error=str(e))
        return False


class RequestIDMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000, 1)
        response.headers["X-Request-ID"] = request_id
        log_event_structured(
            "http", request_id=request_id, method=request.method,
            path=request.url.path, status=response.status_code, ms=duration_ms)
        return response
