"""Sistema integral de análisis de comportamiento (documento: Objetivo 2).

Registra y analiza: clics, vistas, compradores, vendedores, movimientos, acciones,
tendencias y patrones de uso. Alimenta el matching, las oportunidades, las campañas
de clientes potenciales y la Inteligencia de Mercado.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone


def record_event(events: list[dict], user_id: int | None, session_id: str | None,
                 event_type: str, target_type: str | None = None,
                 target_id: int | None = None, module: str | None = None,
                 category: str | None = None, meta: dict | None = None) -> dict:
    ev = {
        "user_id": user_id,
        "session_id": session_id,
        "event_type": event_type,
        "target_type": target_type,
        "target_id": target_id,
        "module": module,
        "category": category,
        "meta": meta or {},
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    events.append(ev)
    return ev


def user_profile(events: list[dict], user_id: int) -> dict:
    """Perfil de comportamiento de un usuario (clics, vistas, búsquedas, intereses)."""
    mine = [e for e in events if e.get("user_id") == user_id]
    searches = [e for e in mine if e["event_type"] == "search"]
    views = [e for e in mine if e["event_type"] == "view"]
    clicks = [e for e in mine if e["event_type"] == "click"]
    favs = [e for e in mine if e["event_type"] == "favorite"]
    return {
        "user_id": user_id,
        "searches": len(searches),
        "views": len(views),
        "clicks": len(clicks),
        "favorites": len(favs),
        "top_categories": Counter(e.get("category") for e in views if e.get("category")).most_common(5),
        "top_modules": Counter(e.get("module") for e in mine if e.get("module")).most_common(4),
        "recent_search_terms": [e.get("meta", {}).get("query") for e in searches[-10:] if e.get("meta", {}).get("query")],
    }


def lead_candidates(events: list[dict], campaign_products: list[dict], window_days: int = 1,
                    min_sellers_viewed: int = 5) -> list[dict]:
    """Candidatos a clientes potenciales para una campaña (documento 7.5):
    - consentimiento previo (se comprueba fuera, campo user.consent_campaigns),
    - coincidencia de módulo, categoría compatible, producto/marca/modelo compatible,
    - actividad de búsqueda: señales de búsqueda durante 1 día y visitas a más de
      cinco vendedores.
    Nunca se venden bases de datos ni se identifican compradores sin autorización.
    """
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=window_days)
    users_signals: dict[int, dict] = defaultdict(lambda: {"searches": 0, "seller_views": set(), "categories": Counter(), "modules": Counter(), "terms": []})
    for e in events:
        uid = e.get("user_id")
        if uid is None:
            continue
        ts = datetime.fromisoformat(e["ts"]) if isinstance(e.get("ts"), str) else None
        if e["event_type"] == "search" and ts and ts >= since:
            users_signals[uid]["searches"] += 1
            q = (e.get("meta") or {}).get("query") or ""
            if q:
                users_signals[uid]["terms"].append(q)
        if e["event_type"] in ("view", "click") and e.get("target_type") == "listing":
            users_signals[uid]["seller_views"].add(e.get("meta", {}).get("seller_id"))
            if e.get("category"):
                users_signals[uid]["categories"][e["category"]] += 1
            if e.get("module"):
                users_signals[uid]["modules"][e["module"]] += 1
            if ts and ts >= since:
                users_signals[uid]["recent_activity"] = True

    out = []
    for uid, sig in users_signals.items():
        if sig["searches"] < 1:
            continue
        if len([s for s in sig["seller_views"] if s]) <= min_sellers_viewed:
            continue
        matched = False
        for prod in campaign_products:
            if prod.get("module") and prod["module"] in sig["modules"]:
                matched = True
            if prod.get("category") and sig["categories"][prod["category"]] > 0:
                matched = True
            text = " ".join(sig["terms"]).lower()
            if prod.get("title") and prod["title"].lower()[:12] in text:
                matched = True
        if matched:
            out.append({
                "user_id": uid,
                "signals": {
                    "searches_last_day": sig["searches"],
                    "sellers_viewed": len([s for s in sig["seller_views"] if s]),
                    "top_categories": sig["categories"].most_common(3),
                    "top_modules": sig["modules"].most_common(3),
                },
            })
    return out


def listing_stats(events: list[dict], listing_id: int) -> dict:
    views = [e for e in events if e["event_type"] == "view" and e.get("target_id") == listing_id]
    clicks = [e for e in events if e["event_type"] == "click" and e.get("target_id") == listing_id]
    favs = [e for e in events if e["event_type"] == "favorite" and e.get("target_id") == listing_id]
    contacts = [e for e in events if e["event_type"] == "contact" and e.get("target_id") == listing_id]
    return {
        "listing_id": listing_id,
        "views": len(views),
        "clicks": len(clicks),
        "favorites": len(favs),
        "contacts": len(contacts),
        "ctr": round(len(clicks) / len(views), 4) if views else 0.0,
    }


def platform_trends(events: list[dict], days: int = 7) -> dict:
    """Tendencias globales: búsquedas, módulos activos, categorías en auge."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    recent = [e for e in events if datetime.fromisoformat(e["ts"]) >= since]
    searches = [e for e in recent if e["event_type"] == "search"]
    terms = Counter((e.get("meta") or {}).get("query", "").lower() for e in searches if (e.get("meta") or {}).get("query"))
    daily = Counter(e["ts"][:10] for e in recent)
    return {
        "window_days": days,
        "events": len(recent),
        "searches": len(searches),
        "top_search_terms": terms.most_common(10),
        "activity_by_day": dict(sorted(daily.items())),
        "top_modules": Counter(e.get("module") for e in recent if e.get("module")).most_common(4),
        "top_categories": Counter(e.get("category") for e in recent if e.get("category")).most_common(8),
    }


def weekly_signal(terms_searched: list[str], category_viewed: str | None) -> dict:
    """Señales de búsqueda durante un día / visitas a vendedores (criterios 7.5)."""
    return {
        "search_terms_last_day": terms_searched,
        "category_viewed": category_viewed,
        "meets_search_activity": len(terms_searched) >= 1,
    }
