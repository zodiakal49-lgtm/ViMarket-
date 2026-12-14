"""Aplicación de límites del catálogo oficial (PROMPT MAESTRO, sección 3).

Modalidad de publicación: Sin Tienda. Planes de Tienda aprobados: Básica,
Premium, Business y Empresarial. Los límites de Sin Tienda se aplican cuando
la publicación no pertenece a una Tienda.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import catalog
from .catalog import PLANS, SIN_TIENDA, PROMOTION_PRICE, PROMOTION_DAYS

# Zona horaria oficial: Guinea Ecuatorial (Africa/Malabo, UTC+1 todo el año).
MALABO_TZ = timezone(timedelta(hours=1))

PLAN_MIGRATION = dict(catalog.LEGACY_PLAN_ALIASES)


def get_plan(plan_key: str) -> dict:
    return PLANS.get(catalog.canonical_plan_key(plan_key), SIN_TIENDA)


def effective_plan(user: dict, has_shop: bool = True,
                   now: datetime | None = None) -> dict:
    """Single resolution of the currently effective commercial plan."""
    if not has_shop:
        return dict(SIN_TIENDA)
    now = now or datetime.now(timezone.utc)
    exp = user.get("plan_expires")
    if exp:
        try:
            end = datetime.fromisoformat(str(exp).replace("Z", "+00:00"))
            if end.tzinfo is None:
                end = end.replace(tzinfo=timezone.utc)
            if now >= end:
                return dict(SIN_TIENDA)
        except (ValueError, TypeError):
            return dict(SIN_TIENDA)
    return get_plan(user.get("plan", "sin_tienda"))


def effective_limits(user: dict, has_shop: bool) -> dict:
    """Límites aplicables: Sin Tienda (sin Tienda) o el plan contratado."""
    return effective_plan(user, has_shop)


def check_listing_creation(user: dict, active_listings_count: int, week_new_count: int,
                           has_shop: bool) -> dict:
    limits = effective_limits(user, has_shop)
    reasons = []
    limit_type = None
    if limits["active_listings"] is not None and active_listings_count >= limits["active_listings"]:
        reasons.append(f"{limits['name']} permite hasta {limits['active_listings']} publicaciones activas.")
        limit_type = "active_listings"
    if limits["new_listings_per_week"] is not None and week_new_count >= limits["new_listings_per_week"]:
        reasons.append(f"{limits['name']} permite hasta {limits['new_listings_per_week']} publicaciones nuevas por semana.")
        limit_type = limit_type or "weekly_new_listings"
    return {"allowed": len(reasons) == 0, "reasons": reasons, "plan": limits["name"],
            "limit_type": limit_type, "without_shop": not has_shop}


def check_photos(user: dict, photo_count: int, has_shop: bool = True) -> dict:
    limits = effective_limits(user, has_shop)
    maxp = limits["photos_per_listing"]
    return {
        "allowed": photo_count <= maxp,
        "max": maxp,
        "reason": None if photo_count <= maxp else f"{limits['name']} permite hasta {maxp} fotografías por publicación.",
        "limit_type": None if photo_count <= maxp else "photos_per_listing",
        "without_shop": not has_shop,
    }


def check_shop_creation(user: dict, current_shops: int, new_shop_module: str | None = None,
                        existing_shop_modules: list[str] | None = None) -> dict:
    plan = effective_plan(user, has_shop=True)
    reasons = []
    if plan.get("is_mode") or plan["shops"] == 0:
        reasons.append("La modalidad Sin Tienda no incluye Tiendas. Contrata un plan de Tienda.")
        return {"allowed": False, "reasons": reasons, "plan": plan["name"]}
    if current_shops >= plan["shops"]:
        reasons.append(f"El plan {plan['name']} permite hasta {plan['shops']} Tienda(s).")
    existing = existing_shop_modules or []
    if plan.get("shop_same_module_only") and new_shop_module and existing:
        if any(m != new_shop_module for m in existing):
            reasons.append(f"El plan {plan['name']} solo permite Tiendas dentro del mismo módulo.")
    if plan.get("shops_max_per_module") and new_shop_module:
        same = sum(1 for m in existing if m == new_shop_module)
        if same >= plan["shops_max_per_module"]:
            reasons.append(f"El plan {plan['name']} permite como máximo "
                           f"{plan['shops_max_per_module']} Tiendas por módulo.")
    return {"allowed": len(reasons) == 0, "reasons": reasons, "plan": plan["name"]}


def week_window_start(now: datetime | None = None) -> datetime:
    """Inicio de la semana (lunes 00:00, Africa/Malabo) para cuotas semanales."""
    now = now or datetime.now(MALABO_TZ)
    start = now - timedelta(days=now.weekday())
    return start.replace(hour=0, minute=0, second=0, microsecond=0)


def free_promotions_per_week(user: dict, has_shop: bool) -> int:
    """Promociones gratuitas incluidas en el plan (0 para Sin Tienda).
    DECISIÓN APROBADA: Básica 1, Premium 2, Business 4, Empresarial 10."""
    if not has_shop:
        return 0
    plan = effective_plan(user, has_shop)
    return plan["promotions_free_per_week"] or 0


def check_promotion(user: dict, week_promotions_count: int, has_shop: bool = True,
                    week_free_promotions: int = 0) -> dict:
    """Promoción de una publicación: primero consume la cuota gratuita del plan;
    agotada esta, queda disponible la promoción de pago (1.000 FCFA / 7 días)."""
    free_limit = free_promotions_per_week(user, has_shop)
    if week_free_promotions < free_limit:
        return {"allowed": True, "free": True, "price": 0, "days": PROMOTION_DAYS,
                "free_limit": free_limit, "free_used": week_free_promotions,
                "reason": None}
    return {"allowed": True, "free": False, "price": PROMOTION_PRICE, "days": PROMOTION_DAYS,
            "free_limit": free_limit, "free_used": week_free_promotions,
            "reason": None if free_limit == 0 else
            f"Cuota gratuita agotada ({free_limit}/semana). Se aplicará la tarifa de {PROMOTION_PRICE} FCFA."}


def check_automation_quota(user: dict, kind: str, week_count: int, has_shop: bool = True) -> dict:
    """Cuota semanal de publicaciones automáticas ('publicaciones') o
    sustituciones automáticas ('sustituciones'). Solo Premium y Business."""
    limits = effective_limits(user, has_shop)
    key = "auto_publications_per_week" if kind == "publicaciones" else "auto_substitutions_per_week"
    limit = limits[key]
    allowed = limit > 0 and week_count < limit
    reason = None if allowed else (
        f"{limits['name']} no incluye {kind.replace('_', ' ')} automáticas." if limit == 0
        else f"{limits['name']} permite hasta {limit} {kind.replace('_', ' ')} automáticas por semana.")
    return {"allowed": allowed, "limit": limit, "used": week_count, "reason": reason}


def intelligence_level(user: dict) -> str | None:
    return effective_plan(user, has_shop=True).get("market_intelligence")


def has_intelligence(user: dict, minimum: str) -> bool:
    """True si el nivel de inteligencia del usuario alcanza el mínimo pedido."""
    level = intelligence_level(user)
    if not level or minimum not in catalog.INTELLIGENCE_LEVELS:
        return False
    return catalog.INTELLIGENCE_LEVELS.index(level) >= catalog.INTELLIGENCE_LEVELS.index(minimum)


def plan_summary() -> list[dict]:
    """Solo los PLANES DE TIENDA contratables. 'Sin Tienda' es una modalidad de
    publicación (ver modality_summary): nunca aparece como suscripción."""
    out = []
    for key in catalog.PLAN_ORDER:
        p = dict(PLANS[key])
        if p.get("is_mode"):
            continue
        p["key"] = key
        out.append(p)
    return out


def modality_summary() -> list[dict]:
    """Modalidades de publicación (no son suscripciones): Sin Tienda / En Tienda."""
    out = []
    for key in catalog.PLAN_ORDER:
        p = dict(PLANS[key])
        if not p.get("is_mode"):
            continue
        p["key"] = key
        out.append(p)
    return out
