"""Adaptador de envío de SMS para verificación telefónica.

Implementación completa del cliente: configuración por variables de entorno,
envío HTTP con reintentos y tiempos de espera, y estados de resultado claros.
Sin credenciales, `provider_configured()` devuelve False y la API responde
que la verificación no está disponible (nunca finge un envío).

Variables (ver docs/EXTERNAL_SERVICES_SETUP.md):
- VIMARKET_SMS_URL        URL del endpoint HTTP del proveedor (obligatoria)
- VIMARKET_SMS_API_KEY    clave/API token del proveedor (obligatoria)
- VIMARKET_SMS_SENDER     remitente (opcional)
- VIMARKET_SMS_AUTH_HEADER  cabecera de autenticación (por defecto Authorization)
- VIMARKET_SMS_AUTH_PREFIX  prefijo del valor (por defecto "Bearer ")
- VIMARKET_SMS_TIMEOUT    segundos de espera por intento (por defecto 10)

El cuerpo JSON enviado es {"to": <teléfono>, "from": <remitente>, "message": <texto>},
formato común de pasarelas SMS; si el proveedor elegido usa otro esquema, se
ajusta en `build_payload` sin tocar el resto del sistema.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

_ATTEMPTS = 3
_RETRY_WAIT_SECONDS = 1.5


def provider_configured() -> bool:
    return bool(os.environ.get("VIMARKET_SMS_URL") and os.environ.get("VIMARKET_SMS_API_KEY"))


def missing_variables() -> list[str]:
    out = []
    if not os.environ.get("VIMARKET_SMS_URL"):
        out.append("VIMARKET_SMS_URL")
    if not os.environ.get("VIMARKET_SMS_API_KEY"):
        out.append("VIMARKET_SMS_API_KEY")
    return out


def build_payload(phone: str, message: str) -> dict:
    return {"to": phone, "from": os.environ.get("VIMARKET_SMS_SENDER", "ViMarket"),
            "message": message}


def _post_once(url: str, headers: dict, payload: dict) -> tuple[int, str]:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", **headers})
    timeout = float(os.environ.get("VIMARKET_SMS_TIMEOUT", "10"))
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8", "replace")[:500]


def send_sms(phone: str, message: str) -> dict:
    """Envía el SMS. Nunca lanza excepciones: devuelve un estado verificable.
    {"sent": True, "provider": ...} en éxito; {"sent": False, "error": ...} en fallo.
    """
    url = os.environ.get("VIMARKET_SMS_URL", "")
    key = os.environ.get("VIMARKET_SMS_API_KEY", "")
    if not url or not key:
        return {"sent": False, "error": "proveedor_no_configurado",
                "missing": missing_variables()}
    header_name = os.environ.get("VIMARKET_SMS_AUTH_HEADER", "Authorization")
    prefix = os.environ.get("VIMARKET_SMS_AUTH_PREFIX", "Bearer ")
    headers = {header_name: f"{prefix}{key}"}
    payload = build_payload(phone, message)
    last_error = "desconocido"
    for attempt in range(_ATTEMPTS):
        try:
            status, body = _post_once(url, headers, payload)
            if 200 <= status < 300:
                return {"sent": True, "status": status, "body": body}
            last_error = f"HTTP {status}: {body[:200]}"
        except urllib.error.HTTPError as e:
            last_error = f"HTTP {e.code}"
            if 400 <= e.code < 500 and e.code != 429:
                break
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last_error = f"{type(e).__name__}: {e}"
        if attempt < _ATTEMPTS - 1:
            time.sleep(_RETRY_WAIT_SECONDS * (attempt + 1))
    return {"sent": False, "error": last_error, "attempts": _ATTEMPTS}
