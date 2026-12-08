"""Generación y distribución de oportunidades comerciales (documento: Objetivo 3).

- Detección de demanda no cubierta: necesidades con pocas ofertas compatibles.
- Identificación de oportunidades para vendedores: productos demandados,
  necesidades compatibles, categorías con demanda, huecos sin cubrir.
- Distribución respetando compatibilidad, consentimiento, elegibilidad,
  privacidad, rotación y equidad (evitar monopolio de unos pocos).
- Opera de forma continua: al publicar una oferta se buscan necesidades
  compatibles al instante, y periódicamente se vuelve a explorar.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import nlp
from . import matching
from .catalog import FAIRNESS_PENALTY, VALID_MATCH_THRESHOLD


def detect_uncovered_demand(need: dict, listings: list[dict], min_offers: int = 3) -> dict:
    """Una necesidad sin suficientes ofertas compatibles es una oportunidad."""
    matches = matching.match_need_to_listings(need, listings, limit=min_offers)
    return {
        "need_id": need.get("id"),
        "need_title": need.get("title"),
        "module": need.get("module"),
        "category": need.get("category"),
        "city": need.get("city"),
        "compatible_offers": len(matches),
        "uncovered": len(matches) < min_offers,
        "demand_signals": need.get("views", 0) + need.get("search_signals", 0),
    }


def category_demand_gaps(needs: list[dict], listings: list[dict]) -> list[dict]:
    """Categorías con demanda y poca oferta (numerosas personas buscan y hay poca oferta)."""
    demand: dict[tuple, int] = {}
    supply: dict[tuple, int] = {}
    for n in needs:
        if n.get("status", "activa") == "activa":
            key = (n.get("module"), n.get("category"))
            demand[key] = demand.get(key, 0) + 1 + (n.get("search_signals", 0) // 3)
    for l in listings:
        if l.get("status") == "activa":
            key = (l.get("module"), l.get("category"))
            supply[key] = supply.get(key, 0) + 1
    gaps = []
    for (module, category), d in demand.items():
        s = supply.get((module, category), 0)
        if d > s:
            gaps.append({
                "module": module,
                "category": category,
                "demand": d,
                "supply": s,
                "gap": d - s,
                "opportunity": "demanda_no_cubierta" if s == 0 else "demanda_superior_a_oferta",
            })
    gaps.sort(key=lambda g: g["gap"], reverse=True)
    return gaps


def opportunities_for_seller(seller_listings: list[dict], needs: list[dict], all_listings: list[dict]) -> list[dict]:
    """Oportunidades para un vendedor: necesidades compatibles con sus publicaciones,
    productos demandados y categorías con demanda no cubierta."""
    out = []
    seen_needs: set = set()
    for listing in seller_listings:
        if listing.get("status") != "activa":
            continue
        for m in matching.match_listing_to_needs(listing, [n for n in needs if n.get("status", "activa") == "activa"], limit=5):
            need = m.need
            if need.get("id") in seen_needs:
                continue
            seen_needs.add(need.get("id"))
            out.append({
                "type": "necesidad_compatible",
                "listing_id": listing.get("id"),
                "listing_title": listing.get("title"),
                "need_id": need.get("id"),
                "need_title": need.get("title"),
                "score": round(m.score, 4),
                "explanation": m.explanation,
            })
    gaps = category_demand_gaps(needs, all_listings)
    for g in gaps[:5]:
        seller_cats = {l.get("category") for l in seller_listings if l.get("status") == "activa"}
        if g["category"] in seller_cats:
            out.append({
                "type": "categoria_con_demanda_no_cubierta",
                "module": g["module"],
                "category": g["category"],
                "demand": g["demand"],
                "supply": g["supply"],
                "gap": g["gap"],
            })
    return out


def distribute_opportunities(opportunities: list[dict], sellers: list[dict], max_per_seller: int = 5) -> list[dict]:
    """Distribuye oportunidades entre vendedores respetando:
    - RELEVANCIA (regla crítica): solo vendedores con actividad real en el
      módulo de la oportunidad; preferencia por su categoría exacta. Nunca se
      envía una oportunidad de vehículos a un vendedor de servicios.
    - elegibilidad (vendedor activo con publicaciones, consentimiento),
    - privacidad (nunca expone datos personales del comprador),
    - rotación y equidad (penalización acumulativa por recepciones recientes).
    """
    eligible = [s for s in sellers if s.get("active") and s.get("consent_opportunities", True)]
    now = datetime.now(timezone.utc)
    ledger: dict[int, list[datetime]] = {}
    for s in eligible:
        ledger[s.get("id")] = [
            datetime.fromisoformat(t) for t in s.get("recent_opportunity_times", [])[-10:]
        ]
    distributed = []
    for opp in opportunities:
        module = opp.get("module")
        category = opp.get("category")
        relevant = [s for s in eligible
                    if not module or module in (s.get("modules") or set())]
        scores = []
        for s in relevant:
            base = s.get("equity_score", 1.0)
            recent = [t for t in ledger[s.get("id")] if now - t < timedelta(days=7)]
            penalty = FAIRNESS_PENALTY * len(recent)
            bonus = 0.25 if category and category in (s.get("categories") or set()) else 0.0
            scores.append((s, base + bonus - penalty))
        if not scores:
            continue
        scores.sort(key=lambda pair: pair[1], reverse=True)
        seller = scores[0][0]
        if len([d for d in distributed if d["seller_id"] == seller.get("id")]) >= max_per_seller:
            continue
        ledger[seller.get("id")].append(now)
        distributed.append({
            "seller_id": seller.get("id"),
            "seller_shop": seller.get("shop_name"),
            "opportunity": opp,
            "distributed_at": now.isoformat(),
            "privacy": "sin_datos_personales_de_compradores",
            "consent_required": True,
            "relevance": {"module": module, "category": category,
                          "same_module": bool(module and module in (seller.get("modules") or set()))},
        })
    return distributed


def instant_opportunities_on_publish(listing: dict, needs: list[dict]) -> list[dict]:
    """Al publicar un producto, el sistema trabaja al instante: busca necesidades
    compatibles y prepara oportunidades para el vendedor."""
    matches = matching.match_listing_to_needs(listing, [n for n in needs if n.get("status", "activa") == "activa"], limit=10)
    return [
        {
            "need_id": m.need.get("id"),
            "need_title": m.need.get("title"),
            "score": round(m.score, 4),
            "explanation": m.explanation,
        }
        for m in matches
    ]
