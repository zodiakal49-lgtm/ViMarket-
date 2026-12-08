"""Aplicación de límites del plan aprobado (documento: secciones 6 y 7.1).
Gratis / Básico / Profesional / Premium / Business.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .catalog import PLANS, PROMOTION_PRICE, PROMOTION_DAYS


def get_plan(plan_key: str) -> dict:
    return PLANS.get(plan_key, PLANS["gratis"])


def check_listing_creation(user: dict, active_listings_count: int, week_new_count: int,
                           has_shop: bool) -> dict:
    plan = get_plan(user.get("plan", "gratis"))
    reasons = []
    if active_listings_count >= plan["active_listings"]:
        reasons.append(f"Tu plan {plan['name']} permite hasta {plan['active_listings']} publicaciones activas.")
    if plan.get("week_limit_without_shop_only") and not has_shop and week_new_count >= plan["new_listings_per_week"]:
        reasons.append(f"Tu plan {plan['name']} permite hasta {plan['new_listings_per_week']} publicaciones nuevas por semana para vendedores sin Tienda.")
    if not plan.get("week_limit_without_shop_only") and week_new_count >= plan["new_listings_per_week"]:
        reasons.append(f"Tu plan {plan['name']} permite hasta {plan['new_listings_per_week']} publicaciones nuevas por semana.")
    return {"allowed": len(reasons) == 0, "reasons": reasons, "plan": plan["name"]}


def check_photos(user: dict, photo_count: int) -> dict:
    plan = get_plan(user.get("plan", "gratis"))
    maxp = plan["photos_per_listing"]
    return {
        "allowed": photo_count <= maxp,
        "max": maxp,
        "reason": None if photo_count <= maxp else f"Tu plan {plan['name']} permite hasta {maxp} fotografías por publicación.",
    }


def check_shop_creation(user: dict, current_shops: int, new_shop_module: str | None = None,
                        existing_shop_modules: list[str] | None = None) -> dict:
    plan = get_plan(user.get("plan", "gratis"))
    reasons = []
    if current_shops >= plan["shops"]:
        reasons.append(f"Tu plan {plan['name']} permite hasta {plan['shops']} Tienda(s).")
    if plan["shop_same_module_only"] and new_shop_module and existing_shop_modules:
        if any(m != new_shop_module for m in existing_shop_modules):
            reasons.append("Tu plan solo permite Tiendas dentro del mismo módulo.")
    return {"allowed": len(reasons) == 0, "reasons": reasons, "plan": plan["name"]}


def week_window_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    start = now - timedelta(days=now.weekday())
    return start.replace(hour=0, minute=0, second=0, microsecond=0)


def check_promotion(user: dict, week_promotions_count: int) -> dict:
    """Publicaciones promocionadas: 1.000 FCFA por 7 días, límite semanal por plan."""
    plan = get_plan(user.get("plan", "gratis"))
    limit = plan["promotions_per_week"]
    return {
        "allowed": week_promotions_count < limit,
        "price": PROMOTION_PRICE,
        "days": PROMOTION_DAYS,
        "limit": limit,
        "used": week_promotions_count,
        "reason": None if week_promotions_count < limit else f"Tu plan {plan['name']} permite hasta {limit} publicaciones promocionadas por semana.",
    }


def intelligence_level(user: dict) -> str | None:
    return get_plan(user.get("plan", "gratis")).get("market_intelligence")


def plan_summary() -> list[dict]:
    out = []
    for key in ["gratis", "basico", "profesional", "premium", "business"]:
        p = dict(PLANS[key])
        p["key"] = key
        out.append(p)
    return out
