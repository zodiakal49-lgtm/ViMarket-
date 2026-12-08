"""Contratos de datos compartidos entre motores.

Única fuente de normalización entre el esquema real de la base de datos y los
campos que consumen los motores (intelligence, analytics, oportunidades).

Esquema BD (fuente de verdad):
- events(user_id, session_id, event_type, target_type, target_id, module, category, meta TEXT-JSON, ts)
- listings(owner_id, ..., status 'activa'|'retirada'|'vendida', created_at)
- needs(owner_id, ..., status 'activa'|'cerrada', created_at)

Contrato normalizado de evento para los motores:
- kind:       tipo de evento ("view", "click", "search", "ai_search", "contact", ...)
- ts:         fecha ISO del evento
- listing_id: id de publicación cuando target_type lo referencia
- query:      texto de búsqueda (desde meta JSON)
- user_id, module, category, session_id: tal cual
"""

import json


def normalize_event(e: dict) -> dict:
    """Adapta un evento del esquema BD al contrato de los motores.

    Idempotente: si ya recibe el contrato normalizado (p. ej. en pruebas),
    lo devuelve sin pérdida."""
    meta = e.get("meta")
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except Exception:
            meta = {}
    meta = meta if isinstance(meta, dict) else {}
    target_type = e.get("target_type") or ""
    listing_id = e.get("listing_id")
    if listing_id is None and target_type == "listing":
        listing_id = e.get("target_id")
    return {
        "kind": e.get("kind") or e.get("event_type") or "",
        "ts": e.get("ts") or e.get("created_at"),
        "listing_id": listing_id,
        "query": e.get("query") or meta.get("query"),
        "user_id": e.get("user_id"),
        "module": e.get("module"),
        "category": e.get("category"),
        "session_id": e.get("session_id"),
    }


def normalize_listing(l: dict) -> dict:
    """Adapta una publicación al contrato de los motores: propietario siempre
    disponible como user_id (la BD usa owner_id). El estado se mantiene con el
    valor real de la BD ('activa'); los motores comparan con 'activa'."""
    out = dict(l)
    if out.get("user_id") is None:
        out["user_id"] = out.get("owner_id")
    return out


def normalize_need(n: dict) -> dict:
    out = dict(n)
    if out.get("user_id") is None:
        out["user_id"] = out.get("owner_id")
    return out


def normalize_events(events: list[dict]) -> list[dict]:
    return [normalize_event(e) for e in (events or [])]


def normalize_listings(listings: list[dict]) -> list[dict]:
    return [normalize_listing(l) for l in (listings or [])]


def normalize_needs(needs: list[dict]) -> list[dict]:
    return [normalize_need(n) for n in (needs or [])]
