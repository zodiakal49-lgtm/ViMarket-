"""Cliente del microservicio Orama v3 (services/orama-search).

Integración interoperable real: el índice Orama vive en un proceso Node
(127.0.0.1, token interno compartido) y este cliente lo usa como una fuente
más del ranking coordinado (RRF) junto a Whoosh BM25F y el motor semántico.

- Configuración: VIMARKET_ORAMA_URL (p. ej. http://127.0.0.1:8710) y
  VIMARKET_INTERNAL_TOKEN (misma variable que usa el microservicio).
- Sin URL configurada o con el servicio caído, `available()` es False y la
  búsqueda funciona igual con los motores restantes (fallback BM25).
- El índice se sincroniza al arrancar (_reindex si está vacío) y en cada
  alta/baja/edición de publicación.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

_TIMEOUT = float(os.environ.get("VIMARKET_ORAMA_TIMEOUT", "2"))
_indexed_once = [False]  # reindexación inicial una vez por proceso


def base_url() -> str:
    return os.environ.get("VIMARKET_ORAMA_URL", "").strip().rstrip("/")


def _headers() -> dict:
    token = os.environ.get("VIMARKET_INTERNAL_TOKEN", "").strip()
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def health() -> dict | None:
    """Estado real del microservicio, incluido el tamaño del índice."""
    if not base_url():
        return None
    try:
        with urllib.request.urlopen(
                urllib.request.Request(f"{base_url()}/health", headers=_headers()),
                timeout=_TIMEOUT) as resp:
            if resp.status != 200:
                return None
            payload = json.loads(resp.read().decode("utf-8"))
            return payload if isinstance(payload, dict) else None
    except (urllib.error.URLError, OSError, ValueError):
        return None


def available() -> bool:
    return health() is not None


def _post(path: str, payload: dict) -> dict | None:
    try:
        req = urllib.request.Request(
            f"{base_url()}{path}", data=json.dumps(payload).encode("utf-8"),
            headers=_headers(), method="POST")
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, OSError, ValueError):
        return None


def _doc(l: dict) -> dict:
    return {"id": l["id"], "title": l.get("title", ""),
            "description": l.get("description", ""), "brand": l.get("brand") or "",
            "model": l.get("model") or "", "category": l.get("category") or "",
            "tags": l.get("tags") or [], "city": l.get("city") or "",
            "module": l.get("module") or ""}


def reindex(listings: list[dict]) -> bool:
    """Reemplaza el contenido del índice con las publicaciones activas."""
    return _post("/index", {"docs": [_doc(l) for l in listings]}) is not None


def upsert_listing(listing: dict) -> None:
    _post("/upsert", {"doc": _doc(listing)})


def remove_listing(listing_id: int) -> None:
    _post("/delete", {"ids": [listing_id]})


def search(query: str, module: str | None = None, limit: int = 30) -> list[int]:
    """Ranking BM25 de Orama (ids ordenados por puntuación). [] si no disponible."""
    payload: dict = {"q": query, "limit": limit}
    if module:
        payload["module"] = module
    res = _post("/search", payload)
    if not res:
        return []
    out = []
    for h in res.get("hits", []):
        try:
            out.append(int(h["id"]))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def status() -> dict:
    configured = bool(base_url())
    state = health() if configured else None
    online = state is not None
    return {"configured": configured, "online": online,
            "docs": int(state.get("docs", 0)) if state else None,
            "engine": "orama_v3_node" if online else "fallback_bm25_interno"}
