"""Monetización y contrataciones (documento: secciones 7 y 8).

Fuentes de ingresos: (1) Suscripciones, (2) Publicaciones promocionadas,
(3) Banners publicitarios, (4) Posiciones patrocinadas (máximo 4),
(5) Campañas de clientes potenciales + Inteligencia de Mercado.

- Sin comisiones por ventas entre usuarios, sin escrow, sin pagos entre
  compradores y vendedores, sin compra/revenda (documento 12 y 17).
- El saldo es interno de la plataforma para contratar servicios de ViMarket;
  no existen métodos de pago externos ni cobros a terceros.
- Principio de selección: no se contrata una promoción sin seleccionar primero
  la publicación / el espacio / el contenido.
- Administración de contrataciones: editar, pausar, reanudar, eliminar,
  consultar y crear nueva. Los cambios no modifican retroactivamente una
  contratación ya ejecutada ni producen cargos no confirmados.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone

from . import analytics, catalog
from .catalog import (
    BANNER_PRICES, LEAD_CAMPAIGN_PACKAGES, PROMOTION_DAYS, PROMOTION_PRICE,
    SPONSORED_POSITIONS,
)


# ---------------------------------------------------------------------------
# Saldo y cargos (interno, sin métodos de pago)
# ---------------------------------------------------------------------------

def operation_identity(user_id: int, operation_type: str, idempotency_key: str | None,
                       payload: dict) -> tuple[str, str]:
    """Build an account/type-scoped idempotency key and request fingerprint."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    fingerprint = hashlib.sha256(canonical.encode()).hexdigest()
    if idempotency_key:
        key = idempotency_key.strip()
        if not key or len(key) > 256:
            raise ValueError("Idempotency-Key debe tener entre 1 y 256 caracteres.")
        key_hash = hashlib.sha256(key.encode()).hexdigest()
        return f"{operation_type}:{user_id}:{key_hash}", fingerprint
    return f"{operation_type}:{user_id}:{uuid.uuid4().hex}", fingerprint


def idempotent_result(existing: dict, fingerprint: str) -> dict:
    existing = dict(existing)
    if existing.get("request_fingerprint") != fingerprint:
        return {"ok": False, "conflict": True,
                "reason": "Idempotency-Key ya se utilizó con datos distintos."}
    return {"ok": True, "already_applied": True,
            "balance": int(existing.get("balance_after") or 0)}


def prepare_enterprise_bonus(conn, user: dict) -> None:
    """Prevent re-grants to legacy accounts whose bonus flag was not persisted."""
    row = conn.execute(
        "SELECT id FROM transactions WHERE user_id = ? AND "
        "(kind = 'bonificacion_empresarial' OR "
        "(length(replace(lower(concept), 'empresarial', '')) < length(lower(concept)) AND "
        "(length(replace(lower(concept), 'bonificacion', '')) < length(lower(concept)) OR "
        "length(replace(lower(concept), 'bonificación', '')) < length(lower(concept))))) "
        "LIMIT 1", (user["id"],)).fetchone()
    if row:
        user["enterprise_bonus_granted"] = 1


def persist_enterprise_bonus(conn, user_id: int, ledger: list[dict]) -> None:
    """Persist the bonus as an independent, idempotent wallet transaction."""
    for entry in ledger:
        if entry.get("kind") != "bonificacion_empresarial":
            continue
        conn.execute(
            "INSERT INTO transactions (user_id, amount, concept, balance_after, "
            "normal_after, welcome_after, enterprise_after, operation_id, kind, "
            "balance_before, expires_at, origin, confirmed, ts) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (user_id, entry["amount"], entry["concept"], entry["balance_after"],
             entry["normal_after"], entry["welcome_after"], entry["enterprise_after"],
             entry["operation_id"], entry["kind"], entry["balance_before"],
             entry["expires_at"], entry["origin"], 1, entry["ts"]))


def transaction_wallet_state(user: dict, ledger: list[dict]) -> dict:
    """Wallet snapshot after the paid operation but before a separate bonus grant."""
    paid = next((entry for entry in ledger
                 if entry.get("kind") != "bonificacion_empresarial"
                 and "balance_after" in entry), None)
    if paid:
        return {
            "balance": paid["balance_after"],
            "normal": paid.get("normal_after", user.get("normal_balance", 0)),
            "welcome": paid.get("welcome_after", user.get("welcome_balance", 0)),
            "enterprise": paid.get("enterprise_after", user.get("enterprise_bonus_balance", 0)),
        }
    bonus = next((entry for entry in ledger
                  if entry.get("kind") == "bonificacion_empresarial"), None)
    if bonus:
        return {
            "balance": bonus["balance_before"],
            "normal": bonus.get("normal_after", user.get("normal_balance", 0)),
            "welcome": bonus.get("welcome_after", user.get("welcome_balance", 0)),
            "enterprise": 0,
        }
    return {
        "balance": user.get("balance", 0),
        "normal": user.get("normal_balance", 0),
        "welcome": user.get("welcome_balance", 0),
        "enterprise": user.get("enterprise_bonus_balance", 0),
    }


def balance_of(user: dict) -> int:
    return int(user.get("balance", 0))


def wallet_components(user: dict, now: datetime | None = None) -> dict:
    """Return a consistent, non-minting view of wallet balances.

    The aggregate `balance` remains the accounting ceiling for legacy rows.
    If old component columns disagree, ordinary money is derived as the
    residual; promotional tranches are capped in grant order so their sum
    cannot exceed the persisted aggregate.
    """
    now = now or datetime.now(timezone.utc)
    total = max(0, balance_of(user))
    welcome_raw = max(0, int(user.get("welcome_balance", 0) or 0))
    enterprise_raw = max(0, int(user.get("enterprise_bonus_balance", 0) or 0))
    stored_normal = max(0, int(user.get("normal_balance", 0) or 0))

    if "normal_balance" not in user or stored_normal + welcome_raw + enterprise_raw != total:
        normal = max(0, total - welcome_raw - enterprise_raw)
    else:
        normal = stored_normal

    promo_capacity = max(0, total - normal)
    welcome = min(welcome_raw, promo_capacity)
    enterprise = min(enterprise_raw, promo_capacity - welcome)

    def active(value: int, expiry: object) -> int:
        if value <= 0 or not expiry:
            return 0
        try:
            expires = datetime.fromisoformat(str(expiry).replace("Z", "+00:00"))
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            return 0
        return value if now < expires else 0

    return {
        "total": total,
        "normal": normal,
        "welcome": welcome,
        "enterprise": enterprise,
        "welcome_available": active(welcome, user.get("welcome_expires_at")),
        "enterprise_available": active(enterprise, user.get("enterprise_bonus_expires_at")),
    }


def welcome_remaining(user: dict) -> int:
    """Saldo de bienvenida disponible y no vencido."""
    return wallet_components(user)["welcome_available"]


def enterprise_bonus_remaining(user: dict) -> int:
    """Saldo adicional Empresarial disponible y no vencido."""
    return wallet_components(user)["enterprise_available"]


def apply_welcome_expiry(user: dict) -> int:
    """Expire each due tranche once without changing other wallet components."""
    now = datetime.now(timezone.utc)
    state = wallet_components(user, now)
    old_total = state["total"]
    normal = state["normal"]
    welcome = state["welcome"]
    enterprise = state["enterprise"]
    def due(expiry: object) -> bool:
        if not expiry:
            return False
        try:
            expires = datetime.fromisoformat(str(expiry).replace("Z", "+00:00"))
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            return False
        return now >= expires

    welcome_expired = bool(welcome and due(user.get("welcome_expires_at")))
    enterprise_expired = bool(enterprise and due(user.get("enterprise_bonus_expires_at")))
    expired = (welcome if welcome_expired else 0) + (enterprise if enterprise_expired else 0)
    if not expired:
        return 0

    user["normal_balance"] = normal
    user["welcome_balance"] = 0 if welcome_expired else welcome
    user["enterprise_bonus_balance"] = 0 if enterprise_expired else enterprise
    user["balance"] = max(0, old_total - expired)
    return expired


def maybe_grant_enterprise_bonus(user: dict, ledger: list[dict] | None = None,
                                origin: str = "eligible_spend") -> int:
    """Concede 15.000 FCFA una sola vez cuando se agota el primer tramo
    promocional y el plan Empresarial está vigente."""
    if (not user.get("welcome_granted") or int(user.get("welcome_balance", 0) or 0) > 0
            or user.get("enterprise_bonus_granted")
            or int(user.get("enterprise_bonus_balance", 0) or 0) > 0
            or user.get("plan") != "empresarial"):
        return 0
    welcome_expiry = user.get("welcome_expires_at")
    if not welcome_expiry:
        return 0
    try:
        welcome_end = datetime.fromisoformat(str(welcome_expiry).replace("Z", "+00:00"))
        if welcome_end.tzinfo is None:
            welcome_end = welcome_end.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return 0
    if datetime.now(timezone.utc) >= welcome_end:
        return 0
    exp = user.get("plan_expires")
    if not exp:
        return 0
    try:
        plan_end = datetime.fromisoformat(str(exp).replace("Z", "+00:00"))
        if plan_end.tzinfo is None:
            plan_end = plan_end.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return 0
    now = datetime.now(timezone.utc)
    if plan_end <= now:
        return 0
    amount = 15000
    balance_before = int(user.get("balance", 0) or 0)
    user["balance"] = int(user.get("balance", 0) or 0) + amount
    user["enterprise_bonus_balance"] = amount
    expires_at = (now + timedelta(days=30)).isoformat()
    user["enterprise_bonus_expires_at"] = expires_at
    user["enterprise_bonus_granted"] = 1
    if ledger is not None:
        ledger.append({"user_id": user.get("id"), "amount": amount,
                       "concept": "Bonificación adicional Empresarial (15.000 FCFA; caduca en 30 días)",
                       "balance_before": balance_before, "balance_after": user["balance"],
                       "normal_after": int(user.get("normal_balance", 0) or 0),
                       "welcome_after": int(user.get("welcome_balance", 0) or 0),
                       "enterprise_after": amount, "expires_at": expires_at,
                       "origin": origin, "operation_id": f"enterprise-bonus:{user.get('id')}",
                       "kind": "bonificacion_empresarial", "ts": now.isoformat(),
                       "confirmed": True})
    return amount


def charge(user: dict, amount: int, concept: str, ledger: list[dict],
           promo_eligible: bool = False, operation_type: str = "") -> dict:
    """Debita saldo normal y/o promocional con origen verificable.

    `operation_type` debe existir explícitamente en
    catalog.PROMO_ELIGIBLE_OPERATIONS. El saldo inicial puede financiar
    suscripciones mensuales y herramientas; el tramo Empresarial solo
    herramientas. Los servicios anuales, externos y superiores a un mes
    rechazan el uso promocional.
    """
    amount = int(amount)
    if amount <= 0:
        return {"ok": False, "reason": "Importe no válido."}
    operation_allowed = bool(operation_type) and operation_type in catalog.PROMO_ELIGIBLE_OPERATIONS
    use_promo = bool(promo_eligible and operation_allowed)
    before = wallet_components(user)
    welcome = before["welcome_available"] if use_promo else 0
    enterprise = (enterprise_bonus_remaining(user)
                  if use_promo and operation_type != "subscription_monthly" else 0)
    total_normal = before["normal"]
    available = total_normal + (welcome + enterprise if use_promo else 0)
    if available < amount:
        promo_held = welcome_remaining(user) + enterprise_bonus_remaining(user)
        if promo_held and balance_of(user) >= amount:
            if operation_type == "subscription_monthly" and welcome <= 0 and enterprise > 0:
                reason = ("El bono adicional Empresarial solo puede utilizarse en herramientas de ViMarket, "
                          "no para contratar planes. No se ha cobrado nada.")
            elif not use_promo:
                reason = ("El saldo promocional no cubre esta contratación: solo admite planes mensuales "
                          "y servicios de hasta un mes. Esta operación requiere saldo normal; no se ha cobrado nada.")
            else:
                reason = ("El saldo promocional disponible no es válido para esta operación. "
                          "No se ha cobrado nada.")
            return {"ok": False, "reason": reason, "balance": balance_of(user)}
        return {"ok": False,
                "reason": f"Saldo insuficiente ({available} FCFA utilizables, {amount} FCFA requeridos).",
                "balance": balance_of(user)}
    remaining = amount
    welcome_used = 0
    enterprise_used = 0
    if use_promo and welcome:
        welcome_used = min(welcome, remaining)
        user["welcome_balance"] = welcome - welcome_used
        remaining -= welcome_used
    if use_promo and remaining and enterprise:
        enterprise_used = min(enterprise, remaining)
        user["enterprise_bonus_balance"] = enterprise - enterprise_used
        remaining -= enterprise_used
    normal_used = remaining
    normal_after = total_normal - normal_used
    if normal_after < 0:
        return {"ok": False, "reason": "Saldo insufisible para completar la operación."}
    user["normal_balance"] = normal_after
    user["welcome_balance"] = before["welcome"] - welcome_used
    user["enterprise_bonus_balance"] = before["enterprise"] - enterprise_used
    user["balance"] = normal_after + user["welcome_balance"] + user["enterprise_bonus_balance"]
    now = datetime.now(timezone.utc)
    breakdown = {
        "normal": normal_used,
        "welcome": welcome_used,
        "enterprise": enterprise_used,
    }
    entry = {"user_id": user.get("id"), "amount": -amount, "concept": concept,
             "balance_after": user["balance"], "normal_after": normal_after,
             "welcome_after": int(user.get("welcome_balance", 0) or 0),
             "enterprise_after": int(user.get("enterprise_bonus_balance", 0) or 0),
             "breakdown": breakdown, "ts": now.isoformat(), "confirmed": True}
    ledger.append(entry)
    bonus = maybe_grant_enterprise_bonus(user, ledger, operation_type) if use_promo else 0
    return {"ok": True, "balance": user["balance"], "entry": entry,
            "welcome_balance": int(user.get("welcome_balance", 0) or 0),
            "enterprise_bonus_balance": int(user.get("enterprise_bonus_balance", 0) or 0),
            "enterprise_bonus_granted": bonus}


def credit(user: dict, amount: int, concept: str, ledger: list[dict]) -> dict:
    amount = int(amount)
    normal = int(user.get("normal_balance", 0) or 0)
    if "normal_balance" not in user:
        promo = welcome_remaining(user) + enterprise_bonus_remaining(user)
        normal = max(0, balance_of(user) - promo)
    user["normal_balance"] = normal + amount
    user["balance"] = user["normal_balance"] + welcome_remaining(user) + enterprise_bonus_remaining(user)
    entry = {
        "user_id": user.get("id"),
        "amount": int(amount),
        "concept": concept,
        "balance_after": user["balance"],
        "ts": datetime.now(timezone.utc).isoformat(),
        "confirmed": True,
    }
    ledger.append(entry)
    return {"ok": True, "balance": user["balance"], "entry": entry}


# ---------------------------------------------------------------------------
# Suscripciones (7.1)
# ---------------------------------------------------------------------------

def subscribe(user: dict, plan_key: str, period: str, ledger: list[dict],
              price_map: dict) -> dict:
    """Cambia/renueva el plan. Precio mensual o anual del catálogo aprobado.
    'Sin Tienda' NO es contratable: es una modalidad de publicación, no una
    suscripción."""
    if period not in ("mensual", "anual"):
        return {"ok": False, "reason": "Periodo no válido (mensual o anual)."}
    plan_key = (plan_key or "").lower()
    if plan_key not in price_map:
        return {"ok": False, "reason": "Plan no existe en el catálogo aprobado."}
    plan = price_map[plan_key]
    if plan.get("is_mode"):
        return {"ok": False,
                "reason": "Sin Tienda es una modalidad de publicación, no una suscripción. "
                          "Publica sin Tienda o contrata un plan de Tienda."}
    price = plan["price_monthly"] if period == "mensual" else plan["price_annual"]
    if plan_key == user.get("plan") and user.get("plan_expires"):
        return {"ok": False, "reason": "Ya tienes este plan activo. Usa Renovar."}
    if price > 0:
        res = charge(user, price, f"Suscripción {plan['name']} ({period})", ledger,
                      promo_eligible=(period == "mensual"),
                      operation_type="subscription_monthly" if period == "mensual" else "")
        if not res["ok"]:
            return res
    days = 30 if period == "mensual" else 365
    user["plan"] = plan_key
    user["plan_period"] = period
    user["plan_expires"] = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()
    bonus = sum(int(entry["amount"]) for entry in ledger
                if entry.get("kind") == "bonificacion_empresarial")
    return {"ok": True, "plan": plan["name"], "price": price, "expires": user["plan_expires"],
            "balance": user["balance"], "enterprise_bonus_granted": bonus}


def activate_paid_subscription(user: dict, plan_key: str, period: str,
                               price_map: dict) -> dict:
    """Activa un plan tras la confirmación manual del pago por administración
    (paso 7 del flujo aprobado). El cargo externo ya fue verificado: no se
    descuenta saldo. Si renueva el mismo plan vigente, suma sobre su fecha fin."""
    plan_key = (plan_key or "").lower()
    if plan_key not in price_map:
        return {"ok": False, "reason": "Plan no existe en el catálogo aprobado."}
    if period not in ("mensual", "anual"):
        return {"ok": False, "reason": "Periodo no válido (mensual o anual)."}
    plan = price_map[plan_key]
    if plan.get("is_mode"):
        return {"ok": False,
                "reason": "Sin Tienda es una modalidad de publicación, no una suscripción contratable."}
    days = 30 if period == "mensual" else 365
    now = datetime.now(timezone.utc)
    base = user.get("plan_expires")
    start = now
    if base and plan_key == user.get("plan"):
        try:
            current_end = datetime.fromisoformat(base)
            if current_end.tzinfo is None:
                current_end = current_end.replace(tzinfo=timezone.utc)
            if current_end > now:
                start = current_end
        except ValueError:
            pass
    user["plan"] = plan_key
    user["plan_period"] = period
    user["plan_expires"] = (start + timedelta(days=days)).isoformat()
    return {"ok": True, "plan": plan["name"], "price": plan["price_monthly"] if period == "mensual" else plan["price_annual"],
            "expires": user["plan_expires"]}


# ---------------------------------------------------------------------------
# Publicaciones promocionadas (7.2)
# ---------------------------------------------------------------------------

def contract_promotion(user: dict, listing: dict, ledger: list[dict],
                       week_promotions_count: int) -> dict:
    """Selección obligatoria de la publicación; 1.000 FCFA por 7 días;
    identificación clara como promocionada; no altera la compatibilidad."""
    if not listing:
        return {"ok": False, "reason": "Debes seleccionar primero la publicación que deseas promocionar."}
    if listing.get("promoted_until") and datetime.fromisoformat(listing["promoted_until"]) > datetime.now(timezone.utc):
        return {"ok": False, "reason": "Esta publicación ya está promocionada."}
    result = {
        "ok": True,
        "price": PROMOTION_PRICE,
        "days": PROMOTION_DAYS,
        "listing_id": listing.get("id"),
        "identified_as": "promocionada",
    }
    res = charge(user, PROMOTION_PRICE, f"Promoción publicación #{listing.get('id')} ({PROMOTION_DAYS} días)", ledger,
                  promo_eligible=True, operation_type="publication_promotion")
    if not res["ok"]:
        result.update({"ok": False, "reason": res["reason"]})
        return result
    listing["promoted_until"] = (datetime.now(timezone.utc) + timedelta(days=PROMOTION_DAYS)).isoformat()
    listing["promoted"] = True
    result["promoted_until"] = listing["promoted_until"]
    result["balance"] = user["balance"]
    result["week_promotions_count"] = week_promotions_count + 1
    return result


# ---------------------------------------------------------------------------
# Banners publicitarios (7.3)
# ---------------------------------------------------------------------------

def contract_banner(user: dict, space: str, module: str | None, content_url: str,
                    weeks: int, ledger: list[dict]) -> dict:
    """Banner en Inicio (2.000 FCFA/semana) o en un módulo (1.000 FCFA/semana).
    Selecciona el espacio, asocia el contenido y define el período. Identificado
    claramente como publicidad."""
    if space not in BANNER_PRICES:
        return {"ok": False, "reason": "Espacio publicitario no válido (inicio o módulo)."}
    if space == "modulo" and module not in ["compra_venta", "viviendas_terrenos", "vehiculos", "servicios"]:
        return {"ok": False, "reason": "Selecciona el módulo del banner."}
    if not content_url and not module:
        return {"ok": False, "reason": "Debes asociar el contenido del banner."}
    price = BANNER_PRICES[space] * max(1, int(weeks))
    res = charge(user, price, f"Banner {space}" + (f" {module}" if module else "") + f" ({weeks} semana(s))",
                  ledger, promo_eligible=(1 <= int(weeks) <= 4),
                  operation_type="banner")
    if not res["ok"]:
        return res
    return {
        "ok": True, "space": space, "module": module, "price": price,
        "weeks": weeks, "kind": "publicidad", "balance": user["balance"],
        "starts": datetime.now(timezone.utc).isoformat(),
        "ends": (datetime.now(timezone.utc) + timedelta(weeks=max(1, int(weeks)))).isoformat(),
    }


# ---------------------------------------------------------------------------
# Publicidad patrocinada (7.4): máximo cuatro posiciones q1_p1, q1_p2, q2_p1, q2_p2
# ---------------------------------------------------------------------------

def contract_sponsored(user: dict, position: str, listing: dict, weeks: int,
                       occupied: dict[str, int | None], ledger: list[dict]) -> dict:
    """Posición patrocinada con tarifa diferenciada, identificada como publicidad
    y diferenciada de los resultados orgánicos. Se elige la publicación primero."""
    if position not in SPONSORED_POSITIONS:
        return {"ok": False, "reason": "Posición no válida. Usa q1_p1, q1_p2, q2_p1 o q2_p2."}
    if not listing:
        return {"ok": False, "reason": "Debes elegir primero la publicación o contenido de la posición."}
    if occupied.get(position):
        return {"ok": False, "reason": f"La posición {position} ya está ocupada."}
    price = SPONSORED_POSITIONS[position] * max(1, int(weeks))
    res = charge(user, price, f"Patrocinado {position} ({weeks} semana(s))", ledger,
                  promo_eligible=(1 <= int(weeks) <= 4),
                  operation_type="sponsored")
    if not res["ok"]:
        return res
    return {
        "ok": True, "position": position, "listing_id": listing.get("id"),
        "price": price, "kind": "publicidad", "balance": user["balance"],
        "ends": (datetime.now(timezone.utc) + timedelta(weeks=max(1, int(weeks)))).isoformat(),
    }


# ---------------------------------------------------------------------------
# Campañas de clientes potenciales (7.5) — flujo de contratación en 10 pasos
# ---------------------------------------------------------------------------

LEAD_FLOW_STEPS = [
    "Entrar en Clientes potenciales",
    "Seleccionar un producto",
    "Añadir hasta un máximo de tres productos",
    "Elegir el paquete",
    "Revisar el precio",
    "Consultar los criterios de la campaña",
    "Confirmar la contratación",
    "Comprobación de saldo y elegibilidad por ViMarket",
    "Ejecución de la campaña",
    "Consulta de resultados",
]


def lead_package_options(n_products: int) -> dict:
    mode = "un_producto" if n_products <= 1 else "hasta_tres_productos"
    return LEAD_CAMPAIGN_PACKAGES[mode]


def lead_campaign_preview(products: list[dict], package_size: int) -> dict:
    """Pasos 4-6: elegir paquete, revisar precio y consultar criterios."""
    if not products or len(products) > 3:
        return {"ok": False, "reason": "Selecciona entre 1 y un máximo de 3 productos."}
    mode = lead_package_options(len(products))
    if len(products) > mode["max_products"]:
        return {"ok": False, "reason": f"Este modo admite hasta {mode['max_products']} producto(s)."}
    pkg = next((p for p in mode["packages"] if p["size"] == package_size), None)
    if not pkg:
        return {"ok": False, "reason": "Paquete no válido para este modo.", "available": mode["packages"]}
    return {
        "ok": True,
        "products": [p.get("id") for p in products],
        "package_size": pkg["size"],
        "price": pkg["price"],
        "criteria": [
            "Consentimiento previo del comprador",
            "Coincidencia de módulo",
            "Categoría compatible",
            "Producto/marca/modelo compatible cuando corresponda",
            "Actividad de búsqueda (señales durante un día y visitas a más de cinco vendedores)",
            "Revisión de elegibilidad",
            "Comprobación del saldo antes de iniciar la campaña",
        ],
        "privacy": "No se venden bases de datos personales ni se revela la identidad del comprador sin autorización.",
        "steps": LEAD_FLOW_STEPS,
    }


def execute_lead_campaign(user: dict, products: list[dict], package_size: int,
                          events: list[dict], users: list[dict], ledger: list[dict],
                          campaign_store: list[dict]) -> dict:
    """Pasos 7-9: confirmar, comprobar saldo y elegibilidad, y ejecutar la campaña.
    Paso 10 (consulta de resultados) queda disponible en campaign['results']."""
    preview = lead_campaign_preview(products, package_size)
    if not preview.get("ok"):
        return preview

    # Elegibilidad de compradores con consentimiento previo (paso 8b, ANTES del
    # cobro): nunca se cobra por contactos que no se van a entregar.
    consent_users = {u.get("id") for u in users if u.get("consent_campaigns", False)}
    candidates = analytics.lead_candidates(events, products, window_days=1, min_sellers_viewed=5)
    eligible = [c for c in candidates if c["user_id"] in consent_users]
    reached = eligible[: preview["package_size"]]
    if not reached:
        return {"ok": False,
                "reason": "No hay compradores potenciales elegibles (con actividad reciente y consentimiento) para estos productos. No se ha cobrado nada.",
                "step": 8,
                "candidatos_evaluados": len(candidates),
                "elegibles_con_consentimiento": 0}

    # Comprobación de saldo (paso 8a) sobre el IMPORTE REAL: se cobra solo por
    # los contactos entregados (prorrateo del precio del paquete), nunca más
    # que el precio completo del paquete contratado.
    delivered = len(reached)
    price_full = preview["price"]
    price_due = min(price_full, -(-delivered * price_full // preview["package_size"]))
    if balance_of(user) < price_due:
        return {"ok": False, "reason": f"Saldo insuficiente. Los {delivered} contactos elegibles cuestan {price_due} FCFA y tienes {balance_of(user)} FCFA.", "step": 8}

    # Cobro confirmado (paso 8c) por la cantidad REALMENTE entregada
    res = charge(user, price_due, f"Campaña clientes potenciales ({delivered} contactos entregados de {preview['package_size']})", ledger,
                  promo_eligible=True, operation_type="lead_campaign")
    if not res["ok"]:
        return res

    # Ejecución (paso 9): distribución respetando consentimiento y privacidad.
    # Entrega parcial: si hay menos elegibles que el paquete, la campaña queda
    # 'parcial' y se informa de la cantidad real; nunca se inflan resultados.
    campaign = {
        "id": len(campaign_store) + 1,
        "seller_id": user.get("id"),
        "products": preview["products"],
        "package_size": preview["package_size"],
        "price": price_due,
        "status": "activa" if delivered >= preview["package_size"] else "parcial",
        "created": datetime.now(timezone.utc).isoformat(),
        "reached": [
            {
                "anonymous_ref": f"potencial-{c['user_id']}",
                "signals": c["signals"],
                "privacy": "identidad protegida; contacto solo vía ViMarket y con consentimiento",
            }
            for c in reached
        ],
        "results": {
            "clientes_potenciales_alcanzados": len(reached),
            "paquete": preview["package_size"],
            "precio_paquete_completo": price_full,
            "importe_cobrado": price_due,
            "elegibles_con_consentimiento": len(eligible),
            "candidatos_evaluados": len(candidates),
        },
    }
    campaign_store.append(campaign)
    campaign["results"]["step10"] = "Consulta de resultados disponible en tu área comercial."
    return {"ok": True, "campaign": campaign, "balance": user["balance"]}


def campaign_admin_actions(campaign: dict, action: str, products: list | None = None) -> dict:
    """Editar, pausar, reanudar, eliminar, consultar. Los cambios no modifican
    retroactivamente una contratación ya ejecutada ni producen cargos no confirmados.
    'editar' actualiza REALMENTE los productos de la campaña (sin operación vacía)."""
    if action == "pausar":
        campaign["status"] = "pausada"
    elif action == "reanudar":
        campaign["status"] = "activa"
    elif action == "eliminar":
        campaign["status"] = "eliminada"
    elif action == "editar":
        if products is None:
            return {"ok": False, "reason": "Indica los nuevos productos (product_ids) para editar la campaña."}
        campaign["products"] = [p.get("id") for p in products]
    return {"ok": True, "status": campaign["status"], "note": "Los cambios no afectan a la ejecución ya realizada ni generan cargos no confirmados."}
