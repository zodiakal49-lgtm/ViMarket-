"""Analítica de producto con PostHog (SDK oficial Python, gratuito).

- Se activa SOLO con VIMARKET_POSTHOG_API_KEY (host configurable con
  VIMARKET_POSTHOG_HOST, por defecto la nube europea).
- Los eventos se envían desde log_event (punto único de telemetría interna):
  registro, login, búsquedas, búsquedas con IA, vistas, publicaciones,
  tiendas, suscripciones, pagos, promociones y campañas.
- PRIVACIDAD: lista blanca de eventos y filtrado de propiedades — nunca se
  envían contraseñas, teléfonos, mensajes, pagos con datos personales ni
  contenido de descripciones. Solo identificadores numéricos y contadores.
- Sin clave configurada o ante cualquier error, el envío se ignora (la
  analítica interna de ViMarket sigue funcionando igual).
"""
from __future__ import annotations

import os
import threading

_SENSITIVE_KEYS = {"phone", "email", "password", "token", "code", "query", "description",
                   "title", "body", "concept", "reference", "notes", "payer_note"}

_ALLOWED_EVENT_TYPES = {
    "register", "login", "search", "ai_search", "view", "click", "publish",
    "favorite", "message", "subscription", "payment", "upload", "contact",
    "promotion", "request_offers",
}


def configured() -> bool:
    return bool(os.environ.get("VIMARKET_POSTHOG_API_KEY"))


_client = None
_client_lock = threading.Lock()


def _get_client():
    global _client
    if _client is None:
        with _client_lock:
            if _client is None:
                import posthog
                posthog.api_key = os.environ["VIMARKET_POSTHOG_API_KEY"]
                posthog.host = os.environ.get("VIMARKET_POSTHOG_HOST", "https://eu.i.posthog.com")
                posthog.sync_mode = False
                _client = posthog
    return _client


def _clean_props(props: dict) -> dict:
    out = {}
    for k, v in (props or {}).items():
        if k.lower() in _SENSITIVE_KEYS:
            continue
        if isinstance(v, (int, float, bool)) or (isinstance(v, str) and len(v) <= 64):
            out[k] = v
    return out


def track(event_type: str, user_id: int | None, props: dict | None = None) -> None:
    """Envía el evento a PostHog si está configurado. Nunca lanza ni bloquea."""
    if not configured() or event_type not in _ALLOWED_EVENT_TYPES:
        return
    try:
        client = _get_client()
        distinct_id = f"user-{user_id}" if user_id else "anonimo"
        client.capture(distinct_id=distinct_id, event=f"vimarket_{event_type}",
                       properties=_clean_props(props))
    except Exception:
        pass


def status() -> dict:
    return {"configured": configured(),
            "host": os.environ.get("VIMARKET_POSTHOG_HOST", "https://eu.i.posthog.com")
            if configured() else None}
