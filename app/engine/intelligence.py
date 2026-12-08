"""Inteligencia de Mercado con niveles aprobados: Básica, Avanzada y Business
(documento: Objetivo 3 y 7.6). Sin información privada de compradores ni datos
personales sin autorización.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone

import numpy as np

from . import analytics
from .catalog import INTELLIGENCE_LEVELS


def _daily_slope(pairs: list[tuple[str, float]]) -> dict | None:
    """Tendencia estadística (polyfit grado 1 de numpy) sobre puntos
    (fecha_iso, valor): devuelve pendiente diaria y dirección."""
    pts = sorted((datetime.fromisoformat(ts[:19]).timestamp(), v) for ts, v in pairs if ts)
    if len(pts) < 3:
        return None
    xs = np.array([(t - pts[0][0]) / 86400.0 for t, _ in pts])
    ys = np.array([v for _, v in pts], dtype=float)
    try:
        slope = float(np.polyfit(xs, ys, 1)[0])
    except Exception:
        return None
    direction = "estable"
    if slope > 0.05 * max(1.0, float(np.mean(abs(ys)))):
        direction = "al alza"
    elif slope < -0.05 * max(1.0, float(np.mean(abs(ys)))):
        direction = "a la baja"
    return {"daily_slope": round(slope, 4), "direction": direction, "points": len(pts)}


def _level_rank(level: str | None) -> int:
    if level is None:
        return -1
    return INTELLIGENCE_LEVELS.index(level) if level in INTELLIGENCE_LEVELS else -1


def market_intelligence(level: str | None, needs: list[dict], listings: list[dict],
                        events: list[dict], days: int = 7) -> dict:
    rank = _level_rank(level)
    data: dict = {"level": level, "available": rank >= 0}
    if rank < 0:
        data["message"] = "Inteligencia de Mercado no incluida en tu plan. Cambia de plan para acceder (Básica, Avanzada o Business)."
        return data

    since = datetime.now(timezone.utc) - timedelta(days=days)
    recent = [e for e in events if datetime.fromisoformat(e["ts"]) >= since]
    searches = [e for e in recent if e["event_type"] == "search"]
    terms = Counter((e.get("meta") or {}).get("query", "").lower() for e in searches if (e.get("meta") or {}).get("query"))

    # ---- Nivel Básica: demanda por módulo/categoría, términos más buscados,
    #      conteo de publicaciones y vistas de las propias publicaciones.
    demand_by_category = Counter(n.get("category") for n in needs if n.get("status", "activa") == "activa")
    data["basica"] = {
        "top_search_terms": terms.most_common(10),
        "demand_by_category": demand_by_category.most_common(10),
        "active_listings_by_module": Counter(l.get("module") for l in listings if l.get("status") == "activa").most_common(),
    }

    if rank >= 1:
        # ---- Nivel Avanzada: tendencias temporales, rangos de precio por categoría,
        #      rendimiento (vistas/clics/CTA) por categoría, patrones de uso.
        prices: dict[str, list[float]] = {}
        for l in listings:
            if l.get("status") == "activa" and l.get("price") and l.get("category"):
                prices.setdefault(l["category"], []).append(float(l["price"]))
        price_stats = {}
        for cat, ps in prices.items():
            ps.sort()
            price_stats[cat] = {
                "min": ps[0], "max": ps[-1],
                "avg": round(sum(ps) / len(ps), 2),
                "median": ps[len(ps) // 2],
                "count": len(ps),
            }
        views_by_cat = Counter(e.get("category") for e in recent if e["event_type"] == "view" and e.get("category"))
        clicks_by_cat = Counter(e.get("category") for e in recent if e["event_type"] == "click" and e.get("category"))
        price_trends = {}
        for cat, ps in prices.items():
            t = _daily_slope([(l["created_at"], float(l["price"]))
                              for l in listings
                              if l.get("status") == "activa" and l.get("price")
                              and l.get("category") == cat and l.get("created_at")])
            if t:
                price_trends[cat] = t
        search_daily = Counter(e["ts"][:10] for e in searches)
        search_trend = _daily_slope([(d, float(n)) for d, n in search_daily.items()])
        data["avanzada"] = {
            "trends": analytics.platform_trends(events, days=days),
            "price_trend_by_category": price_trends,
            "search_volume_trend": search_trend,
            "price_stats_by_category": price_stats,
            "views_by_category": views_by_cat.most_common(8),
            "clicks_by_category": clicks_by_cat.most_common(8),
            "conversion_by_category": {
                cat: round(clicks_by_cat.get(cat, 0) / views_by_cat[cat], 4)
                for cat in views_by_cat if views_by_cat[cat] > 0
            },
        }

    if rank >= 2:
        # ---- Nivel Business: demanda no cubierta, oportunidades sin cubrir,
        #      movimientos y modus operandi (patrones de uso agregados y anónimos).
        from . import opportunities as opp_engine
        gaps = opp_engine.category_demand_gaps(needs, listings)
        active_needs = [n for n in needs if n.get("status", "activa") == "activa"]
        uncovered = [opp_engine.detect_uncovered_demand(n, listings) for n in active_needs]
        uncovered = [u for u in uncovered if u["uncovered"]]
        hourly = Counter(e["ts"][11:13] for e in recent)
        data["business"] = {
            "demand_gaps": gaps[:10],
            "uncovered_demand": uncovered[:20],
            "uncovered_demand_count": len(uncovered),
            "usage_patterns_by_hour": dict(sorted(hourly.items())),
            "buyer_side_signals_aggregated": {
                "searches_total": len(searches),
                "searches_with_budget": sum(1 for e in searches if (e.get("meta") or {}).get("budget")),
                "repeat_searchers": len({e.get("user_id") for e in searches if e.get("user_id")}),
            },
            "privacy_note": "Datos agregados y anónimos. Nunca se revela la identidad de compradores sin autorización.",
        }
    return data
