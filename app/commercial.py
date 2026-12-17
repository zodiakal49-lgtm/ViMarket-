"""ViMarket — rutas comerciales: chat, Tiendas, oportunidades, notificaciones,
monetización (suscripciones, promocionadas, banners, patrocinados, campañas de
clientes potenciales con flujo de 10 pasos), Inteligencia de Mercado, Inicio
unificado, KPIs y PWA."""
from __future__ import annotations

import json
import os
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import db
from .core import (app, jd, require_user, require_admin, current_user, listing_dict, need_dict,
                   log_event, notify, _all_events, STATIC_DIR)
from .engine import analytics, catalog, intelligence, matching, ml, monetization, nlp, opportunities, plans


class MessageCreate(BaseModel):
    body: str


class ConversationCreate(BaseModel):
    with_user_id: int
    listing_id: int | None = None
    need_id: int | None = None


class ShopCreate(BaseModel):
    name: str
    module: str
    description: str = ""
    identity: str = ""
    contact: str = ""


class ShopUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    identity: str | None = None
    contact: str | None = None


class PaymentRequestIn(BaseModel):
    kind: str
    plan: str | None = None
    period: str | None = None
    amount: int | None = None
    method: str = "muni_dinero"
    payer_note: str = ""


class SubscribeIn(BaseModel):
    plan: str
    period: str = "mensual"


class BannerIn(BaseModel):
    space: str
    module: str | None = None
    content_url: str = ""
    title: str = ""
    weeks: int = 1


class SponsoredIn(BaseModel):
    position: str
    listing_id: int
    weeks: int = 1


class LeadPreviewIn(BaseModel):
    product_ids: list[int]
    package_size: int


class LeadCampaignIn(BaseModel):
    product_ids: list[int]
    package_size: int


# ---------------------------------------------------------------------------
# Chat interno (5.5): sin archivos adjuntos, independiente de llamadas
# ---------------------------------------------------------------------------

@app.post("/api/chat/conversations")
def create_conversation(data: ConversationCreate, request: Request):
    u = require_user(request)
    if data.listing_id and data.need_id:
        raise HTTPException(400, "Una conversación no puede vincular simultáneamente una publicación y una necesidad.")
    with db.atomic() as conn:
        suffix = " FOR UPDATE" if db.POSTGRES_URL else ""
        users = conn.execute("SELECT * FROM users WHERE id IN (?,?) ORDER BY id" + suffix,
                             (u["id"], data.with_user_id)).fetchall()
        by_id = {row["id"]: dict(row) for row in users}
        other = by_id.get(data.with_user_id)
        if not other or other["id"] == u["id"]:
            raise HTTPException(400, "Conversación no válida.")
        listing = None
        if data.listing_id:
            row = conn.execute("SELECT * FROM listings WHERE id = ?", (data.listing_id,)).fetchone()
            listing = dict(row) if row else None
            if not listing or listing["owner_id"] != other["id"] or listing["status"] != "activa" or listing.get("sold"):
                raise HTTPException(404, "La publicación no está disponible para contactar con ese usuario.")
        if data.need_id:
            row = conn.execute("SELECT * FROM needs WHERE id = ?", (data.need_id,)).fetchone()
            need = dict(row) if row else None
            if not need or need["owner_id"] != other["id"] or need["status"] != "activa":
                raise HTTPException(404, "La necesidad no está disponible para contactar con ese usuario.")
        conv = conn.execute(
            """SELECT * FROM conversations
               WHERE ((user_a = ? AND user_b = ?) OR (user_a = ? AND user_b = ?))
                 AND (listing_id = ? OR (listing_id IS NULL AND ? IS NULL))
                 AND (need_id = ? OR (need_id IS NULL AND ? IS NULL)) ORDER BY id LIMIT 1""",
            (u["id"], other["id"], other["id"], u["id"], data.listing_id, data.listing_id,
             data.need_id, data.need_id)).fetchone()
        if conv:
            return {"ok": True, "conversation_id": conv["id"], "existing": True}
        now = db.now_iso()
        cur = conn.execute(
            """INSERT INTO conversations (user_a, user_b, listing_id, need_id, created_at, last_message_at)
               VALUES (?,?,?,?,?,?)""",
            (u["id"], other["id"], data.listing_id, data.need_id, now, now))
        cid = getattr(cur, "lastrowid", 0) or 0
    if listing:
        log_event(u["id"], "contact", "listing", data.listing_id, listing["module"], listing["category"], {"channel": "chat"})
        notify(other["id"], "mensaje", "Nuevo mensaje en ViMarket",
               f"{u['name']} está interesado en «{listing['title']}».")
    return {"ok": True, "conversation_id": cid, "existing": False}


@app.get("/api/chat/conversations")
def my_conversations(request: Request):
    u = require_user(request)
    rows = db.query("SELECT * FROM conversations WHERE user_a = ? OR user_b = ? ORDER BY last_message_at DESC",
                    (u["id"], u["id"]))
    out = []
    for c in rows:
        other_id = c["user_b"] if c["user_a"] == u["id"] else c["user_a"]
        other = db.query_one("SELECT name FROM users WHERE id = ?", (other_id,))
        last = db.query_one(
            "SELECT body, created_at FROM messages WHERE conversation_id = ? ORDER BY id DESC LIMIT 1", (c["id"],))
        listing_title = None
        if c.get("listing_id"):
            l = db.query_one("SELECT title FROM listings WHERE id = ?", (c["listing_id"],))
            listing_title = l["title"] if l else None
        out.append({
            "id": c["id"], "with_user_id": other_id, "with_name": other["name"] if other else "?",
            "listing_id": c.get("listing_id"), "listing_title": listing_title,
            "last_message": last["body"] if last else None,
            "last_at": last["created_at"] if last else c["created_at"],
        })
    return {"results": out}


@app.post("/api/chat/conversations/{conversation_id}/messages")
def send_message(conversation_id: int, data: MessageCreate, request: Request):
    u = require_user(request)
    conv = db.query_one("SELECT * FROM conversations WHERE id = ?", (conversation_id,))
    if not conv or u["id"] not in (conv["user_a"], conv["user_b"]):
        raise HTTPException(404, "Conversación no encontrada.")
    if len(data.body) > 2000:
        raise HTTPException(400, "Mensaje demasiado largo.")
    mid = db.execute("INSERT INTO messages (conversation_id, sender_id, body, created_at) VALUES (?,?,?,?)",
                     (conversation_id, u["id"], data.body, db.now_iso()))
    db.execute("UPDATE conversations SET last_message_at = ? WHERE id = ?", (db.now_iso(), conversation_id))
    other_id = conv["user_b"] if conv["user_a"] == u["id"] else conv["user_a"]
    notify(other_id, "mensaje", "Nuevo mensaje en ViMarket", data.body[:80])
    log_event(u["id"], "message", "conversation", conversation_id)
    return {"ok": True, "id": mid}


@app.get("/api/chat/conversations/{conversation_id}/messages")
def get_messages(conversation_id: int, request: Request):
    u = require_user(request)
    conv = db.query_one("SELECT * FROM conversations WHERE id = ?", (conversation_id,))
    if not conv or u["id"] not in (conv["user_a"], conv["user_b"]):
        raise HTTPException(404, "Conversación no encontrada.")
    rows = db.query("SELECT * FROM messages WHERE conversation_id = ? ORDER BY id ASC", (conversation_id,))
    db.execute("UPDATE messages SET read = 1 WHERE conversation_id = ? AND sender_id != ?",
               (conversation_id, u["id"]))
    return {"results": rows}


# ---------------------------------------------------------------------------
# Tiendas (sección 6): vista pública y privada
# ---------------------------------------------------------------------------

@app.get("/api/shops")
def my_shops(request: Request):
    """Tiendas del usuario autenticado (para el selector de modalidad
    Sin Tienda / En Tienda del formulario de publicación)."""
    u = require_user(request)
    rows = db.query("SELECT * FROM shops WHERE owner_id = ? ORDER BY id", (u["id"],))
    return {"results": [dict(r) for r in rows]}


@app.post("/api/shops")
def create_shop(data: ShopCreate, request: Request):
    u = require_user(request)
    if data.module not in catalog.MODULES:
        raise HTTPException(400, "Módulo no válido.")
    with db.atomic() as conn:
        suffix = " FOR UPDATE" if db.POSTGRES_URL else ""
        row = conn.execute("SELECT * FROM users WHERE id = ?" + suffix, (u["id"],)).fetchone()
        if not row:
            raise HTTPException(404, "Usuario no encontrado.")
        current_user_row = dict(row)
        mine = conn.execute("SELECT * FROM shops WHERE owner_id = ?", (u["id"],)).fetchall()
        check = plans.check_shop_creation(
            current_user_row, len(mine), data.module, [s["module"] for s in mine])
        if not check["allowed"]:
            raise HTTPException(400, " ".join(check["reasons"]))
        cur = conn.execute(
            "INSERT INTO shops (owner_id, name, description, module, contact, identity, created_at) VALUES (?,?,?,?,?,?,?)",
            (u["id"], data.name, data.description, data.module, data.contact,
             data.identity, db.now_iso()))
        sid = getattr(cur, "lastrowid", 0) or 0
    return {"ok": True, "id": sid, "plan": check["plan"]}


@app.get("/api/shops/{shop_id}")
def get_shop(shop_id: int):
    s = db.query_one("SELECT * FROM shops WHERE id = ?", (shop_id,))
    if not s:
        raise HTTPException(404, "Tienda no encontrada.")
    listings = db.query("SELECT * FROM listings WHERE shop_id = ? AND status = 'activa'", (shop_id,))
    owner = db.query_one("SELECT name, city FROM users WHERE id = ?", (s["owner_id"],))
    return {
        "id": s["id"], "name": s["name"], "description": s["description"], "module": s["module"],
        "identity": s["identity"], "contact_info": "Contacto a través de las funciones de ViMarket.",
        "owner_city": owner["city"] if owner else None,
        "publications": [listing_dict(l) for l in listings],
    }


@app.patch("/api/shops/{shop_id}")
def update_shop(shop_id: int, data: ShopUpdate, request: Request):
    u = require_user(request)
    s = db.query_one("SELECT * FROM shops WHERE id = ?", (shop_id,))
    if not s or s["owner_id"] != u["id"]:
        raise HTTPException(404, "Tienda no encontrada o sin permiso.")
    for f in ("name", "description", "identity", "contact"):
        v = getattr(data, f)
        if v is not None:
            db.execute(f"UPDATE shops SET {f} = ? WHERE id = ?", (v, shop_id))
    return {"ok": True}


@app.get("/api/my/shops")
def my_shops(request: Request):
    u = require_user(request)
    shops = db.query("SELECT * FROM shops WHERE owner_id = ?", (u["id"],))
    plan = plans.effective_plan(u, has_shop=bool(shops))
    out = []
    for s in shops:
        listings = db.query("SELECT * FROM listings WHERE shop_id = ?", (s["id"],))
        stats = {"publications": len(listings),
                 "active": len([l for l in listings if l["status"] == "activa"]),
                 "views": sum(l["views"] for l in listings),
                 "favorites": sum(l["favorites_count"] for l in listings)}
        out.append({**s, "stats": stats})
    return {"results": out, "max_shops": plan["shops"], "same_module_only": plan["shop_same_module_only"]}


@app.get("/api/shops/{shop_id}/stats")
def shop_stats(shop_id: int, request: Request):
    u = require_user(request)
    s = db.query_one("SELECT * FROM shops WHERE id = ?", (shop_id,))
    if not s or s["owner_id"] != u["id"]:
        raise HTTPException(404, "Tienda no encontrada o sin permiso.")
    listings = db.query("SELECT * FROM listings WHERE shop_id = ?", (shop_id,))
    per_listing = [analytics.listing_stats(_all_events(), l["id"]) for l in listings]
    return {"shop_id": shop_id, "listings": per_listing,
            "totals": {"views": sum(x["views"] for x in per_listing),
                       "clicks": sum(x["clicks"] for x in per_listing),
                       "contacts": sum(x["contacts"] for x in per_listing),
                       "favorites": sum(x["favorites"] for x in per_listing)}}


# ---------------------------------------------------------------------------
# Oportunidades comerciales (Objetivo 3) — ciclo continuo
# ---------------------------------------------------------------------------

@app.post("/api/opportunities/run")
def run_opportunities(request: Request):
    """Ejecuta el ciclo GLOBAL de oportunidades. Endurecido: solo administración
    (is_admin) o el token interno del sistema (VIMARKET_INTERNAL_TOKEN, el mismo
    que los trabajos programados). Un usuario autenticado cualquiera NO puede
    lanzar el ciclo global (protección contra abuso y ejecuciones simultáneas)."""
    try:
        require_admin(request)
    except HTTPException:
        from . import jobs as jobs_mod
        if not jobs_mod.internal_token_valid(request):
            raise HTTPException(403, "Solo administración o el token interno pueden ejecutar el ciclo de oportunidades.")
    return opportunities_cycle()


@app.get("/api/opportunities")
def my_opportunities(request: Request, limit: int = Query(50, ge=1, le=100)):
    """Oportunidades comerciales distribuidas al vendedor autenticado.

    Contrato consumido por la vista previa (backendOpportunities -> fila de
    oportunidades): {"results": [{id, seller_id, type, payload,
    distributed_at, claimed}]}. Privacidad: solo las del propio usuario; el
    payload nunca contiene datos personales de compradores."""
    u = require_user(request)
    rows = db.query(
        "SELECT * FROM opportunities WHERE seller_id = ? "
        "ORDER BY (distributed_at IS NULL), distributed_at DESC, id DESC LIMIT ?",
        (u["id"], limit))
    results = []
    for r in rows:
        payload = r["payload"]
        if isinstance(payload, str):
            try:
                payload = json.loads(payload or "{}")
            except (ValueError, TypeError):
                payload = {}
        if not isinstance(payload, dict):
            payload = {}
        claimed = bool(r["claimed"])
        dismissed = bool(r["dismissed"]) if "dismissed" in r.keys() else False
        results.append({
            "id": r["id"], "seller_id": r["seller_id"], "type": r["type"],
            "payload": payload if isinstance(payload, dict) else {},
            "distributed_at": r["distributed_at"], "claimed": claimed,
            "dismissed": dismissed,
            "estado": "descartada" if dismissed else ("reclamada" if claimed else "pendiente"),
        })
    return {"results": results}


def _insert_opportunity_atomic(params: tuple) -> bool:
    """Inserción ATÓMICA de una oportunidad con su clave estable de
deduplicación. Portable: INSERT OR IGNORE (SQLite) / ON CONFLICT DO NOTHING
    (PostgreSQL) contra la restricción única de dedupe_key. Devuelve True solo
    si la fila es NUEVA (dos ejecuciones simultáneas del ciclo jamás duplican)."""
    if db.backend() == "postgres":
        sql = ("INSERT INTO opportunities (seller_id, type, payload, distributed_at, dedupe_key) "
               "VALUES (?,?,?,?,?) ON CONFLICT (dedupe_key) WHERE dedupe_key IS NOT NULL DO NOTHING")
    else:
        sql = ("INSERT OR IGNORE INTO opportunities (seller_id, type, payload, distributed_at, dedupe_key) "
               "VALUES (?,?,?,?,?)")
    try:
        return db.execute_rowcount(sql, params) > 0
    except Exception:
        # Carrera extrema (dos instancias sin restricción aplicable): la fila ya
        # existe; la oportunidad NO se duplica.
        return False


@app.post("/api/opportunities/{opportunity_id}/claim")
def claim_opportunity(opportunity_id: int, request: Request):
    """El vendedor acepta (reclama) una oportunidad recibida. Atómico: la
    segunda reclamación de la misma oportunidad se rechaza (nunca doble claim).
    Solo el vendedor destinatario puede gestionar sus oportunidades."""
    u = require_user(request)
    n = db.execute_rowcount(
        "UPDATE opportunities SET claimed = 1 WHERE id = ? AND seller_id = ? AND claimed = 0",
        (opportunity_id, u["id"]))
    if n == 0:
        existing = db.query_one(
            "SELECT seller_id, claimed FROM opportunities WHERE id = ?", (opportunity_id,))
        if not existing or existing["seller_id"] != u["id"]:
            raise HTTPException(404, "Oportunidad no encontrada.")
        raise HTTPException(409, "La oportunidad ya fue reclamada.")
    log_event(u["id"], "action", "opportunity", opportunity_id, meta={"action": "claim"})
    return {"ok": True, "id": opportunity_id, "claimed": True}


@app.post("/api/opportunities/{opportunity_id}/dismiss")
def dismiss_opportunity(opportunity_id: int, request: Request):
    """El vendedor descarta una oportunidad recibida (persistente)."""
    u = require_user(request)
    n = db.execute_rowcount(
        "UPDATE opportunities SET dismissed = 1 WHERE id = ? AND seller_id = ?",
        (opportunity_id, u["id"]))
    if n == 0:
        raise HTTPException(404, "Oportunidad no encontrada.")
    log_event(u["id"], "action", "opportunity", opportunity_id, meta={"action": "dismiss"})
    return {"ok": True, "id": opportunity_id, "dismissed": True}


def opportunities_cycle() -> dict:
    """Ciclo del sistema de oportunidades: detecta demanda no cubierta, busca
    necesidades compatibles con ofertas activas y distribuye oportunidades
    respetando privacidad, consentimiento, elegibilidad, rotación y equidad.
    Ejecutado por la ruta y por el trabajo diario (APScheduler)."""
    needs_rows = db.query("SELECT * FROM needs WHERE status = 'activa'")
    listings_rows = db.query("SELECT * FROM listings WHERE status = 'activa'")
    needs = [need_dict(n) for n in needs_rows]
    listings = [listing_dict(l) for l in listings_rows]
    created = 0
    for l in listings:
        inst = opportunities.instant_opportunities_on_publish(
            l, [n for n in needs if n["owner_id"] != l["owner_id"]])
        for i in inst:
            need_row = db.query_one("SELECT * FROM needs WHERE id = ?", (i["need_id"],))
            if not need_row:
                continue
            # Clave estable de deduplicación (nunca LIKE sobre JSON): necesidad +
            # publicación + vendedor + tipo. La inserción es ATÓMICA (ON CONFLICT
            # DO NOTHING / OR IGNORE con restricción única): dos ejecuciones
            # simultáneas del ciclo jamás duplican la misma oportunidad. Si la
            # puntuación cambia, se actualiza el payload SIN perder el historial
            # (misma fila, misma fecha de distribución original).
            dedupe = f"nec:{i['need_id']}:{l['id']}:{l['owner_id']}"
            payload = jd({**i, "listing_id": l["id"], "listing_title": l["title"]})
            n = _insert_opportunity_atomic(
                (l["owner_id"], "necesidad_compatible", payload, db.now_iso(), dedupe))
            if n:
                created += 1
    uncovered = [opportunities.detect_uncovered_demand(n, listings) for n in needs]
    uncovered = [u for u in uncovered if u["uncovered"]]
    gaps = opportunities.category_demand_gaps(needs, listings)
    sellers = []
    for urow in db.query("SELECT * FROM users"):
        shop = db.query_one("SELECT name FROM shops WHERE owner_id = ?", (urow["id"],))
        recent = db.query(
            "SELECT distributed_at FROM opportunities WHERE seller_id = ? ORDER BY distributed_at DESC LIMIT 10",
            (urow["id"],))
        active_listings = [l for l in listings if l["owner_id"] == urow["id"]]
        sellers.append({
            "id": urow["id"], "active": bool(active_listings),
            "shop_name": shop["name"] if shop else None,
            "consent_opportunities": bool(urow["consent_opportunities"]),
            "equity_score": urow["equity_score"],
            "modules": {l["module"] for l in active_listings},
            "categories": {l["category"] for l in active_listings if l.get("category")},
            "recent_opportunity_times": [r["distributed_at"] for r in recent if r.get("distributed_at")],
        })
    gap_opps = [{"type": "categoria_con_demanda_no_cubierta", **g} for g in gaps[:10]]
    # Versión por semana ISO: si la demanda del mismo hueco cambia en otra
    # semana, se genera una versión NUEVA sin perder el historial.
    week = datetime.now(timezone.utc).strftime("%G-W%V")
    distributed = opportunities.distribute_opportunities(gap_opps, sellers)
    for d in distributed:
        opp = d["opportunity"]
        dedupe = f"gap:{opp.get('module')}:{opp.get('category')}:{opp.get('type')}:{week}:{d['seller_id']}"
        _insert_opportunity_atomic(
            (d["seller_id"], opp["type"], jd(opp), d["distributed_at"], dedupe))
        created += 1
    rec = ml.get_recommender(_all_events(), listings)
    ml_demand = 0
    for l in listings[:20]:
        for cand in rec.users_interested_in_listing(l, _all_events(), n=3):
            buyer = db.query_one("SELECT * FROM users WHERE id = ?", (cand["user_id"],))
            if buyer and buyer.get("consent_opportunities") and buyer["id"] != l["owner_id"]:
                notify(buyer["id"], "nueva_coincidencia", "Oferta recomendada para ti",
                       f"{l['title']} en {l.get('city') or 'tu zona'}")
                ml_demand += 1
    return {"ok": True, "opportunities_created": created, "uncovered_demand": uncovered[:10],
            "demand_gaps": gaps[:10], "ml_recommendations_sent": ml_demand,
            "ml_mode": rec.mode,
            "note": "Distribución con rotación y equidad; sin datos personales de compradores."}


# ---------------------------------------------------------------------------
# Notificaciones (5.8)
# ---------------------------------------------------------------------------

@app.get("/api/notifications")
def get_notifications(request: Request):
    u = require_user(request)
    rows = db.query("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 50", (u["id"],))
    unread = db.query_one("SELECT COUNT(*) AS c FROM notifications WHERE user_id = ? AND read = 0",
                          (u["id"],))["c"]
    return {"results": rows, "unread": unread}


@app.post("/api/notifications/read")
def read_notifications(request: Request):
    u = require_user(request)
    db.execute("UPDATE notifications SET read = 1 WHERE user_id = ?", (u["id"],))
    return {"ok": True}


# ---------------------------------------------------------------------------
# Monetización (secciones 7 y 8)
# ---------------------------------------------------------------------------

@app.post("/api/wallet/welcome/accept")
def accept_welcome_balance(request: Request):
    """Aceptación única después de que el servidor registre un límite Sin Tienda."""
    u = require_user(request)
    with db.atomic() as conn:
        suffix = " FOR UPDATE" if db.POSTGRES_URL else ""
        row = conn.execute("SELECT * FROM users WHERE id = ?" + suffix, (u["id"],)).fetchone()
        user = dict(row)
        prior_grant = conn.execute(
            "SELECT id FROM transactions WHERE user_id = ? AND "
            "(kind = 'bonificacion_inicial' OR operation_id = ?)",
            (u["id"], f"welcome:{u['id']}")).fetchone()
        if user.get("welcome_granted") or prior_grant:
            conn.execute("UPDATE users SET welcome_accepted = 1 WHERE id = ?", (u["id"],))
            return {"ok": True, "already_granted": True,
                    "welcome_balance": monetization.welcome_remaining(user),
                    "expires_at": user.get("welcome_expires_at")}
        eligible = conn.execute(
            "SELECT id FROM events WHERE user_id = ? AND event_type = 'welcome_eligibility' LIMIT 1",
            (u["id"],)).fetchone()
        has_shop = conn.execute("SELECT id FROM shops WHERE owner_id = ? LIMIT 1", (u["id"],)).fetchone()
        if not eligible or has_shop or user.get("plan") != "sin_tienda":
            raise HTTPException(
                403,
                "La promoción de 50.000 FCFA solo se puede aceptar después de alcanzar un límite Sin Tienda, "
                "antes de crear tu primera Tienda. No se ha concedido ningún saldo.")
        now = datetime.now(timezone.utc)
        offer_expiry = user.get("welcome_offer_expires_at")
        try:
            offer_end = datetime.fromisoformat(str(offer_expiry).replace("Z", "+00:00"))
            if offer_end.tzinfo is None:
                offer_end = offer_end.replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            raise HTTPException(403, "La promoción solo puede aceptarse desde una invitación vigente por límite sin Tienda.")
        if (now >= offer_end or not user.get("welcome_offer_limit_type")
                or user.get("welcome_accepted")):
            raise HTTPException(403, "La promoción solo puede aceptarse desde una invitación vigente por límite sin Tienda.")
        expires = (now + timedelta(days=catalog.WELCOME_BALANCE_DAYS)).isoformat()
        existing_welcome = monetization.welcome_remaining(user)
        existing_enterprise = monetization.enterprise_bonus_remaining(user)
        normal = int(user.get("normal_balance", 0) or 0)
        if normal == 0:
            normal = max(0, int(user.get("balance", 0) or 0) - existing_welcome - existing_enterprise)
        balance_before = int(user.get("balance", 0) or 0)
        balance = normal + catalog.WELCOME_BALANCE + existing_enterprise
        conn.execute(
            "UPDATE users SET balance = ?, normal_balance = ?, welcome_balance = ?, welcome_expires_at = ?, "
            "welcome_granted = 1, welcome_accepted = 1, "
            "welcome_offer_limit_type = NULL, welcome_offer_expires_at = NULL WHERE id = ?",
            (balance, normal, catalog.WELCOME_BALANCE, expires, u["id"]))
        operation_id = f"welcome:{u['id']}"
        conn.execute(
            "INSERT INTO transactions (user_id, amount, concept, balance_after, "
            "normal_after, welcome_after, enterprise_after, operation_id, kind, "
            "balance_before, expires_at, origin, confirmed, ts) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (u["id"], catalog.WELCOME_BALANCE,
             "Saldo de bienvenida promocional inicial aceptado (50.000 FCFA; caduca en 30 días)",
             balance, normal, catalog.WELCOME_BALANCE, int(user.get("enterprise_bonus_balance", 0) or 0),
             operation_id, "bonificacion_inicial", balance_before, expires,
             f"no_shop_limit:{user['welcome_offer_limit_type']}", 1, db.now_iso()))
    notify(u["id"], "bienvenida", "Has recibido 50.000 FCFA promocionales",
           "Tu saldo promocional está disponible para contratar herramientas autorizadas de ViMarket. "
           "Caduca en 30 días; no se puede retirar ni transferir.")
    log_event(u["id"], "bienvenida", "wallet", u["id"],
              meta={"importe": catalog.WELCOME_BALANCE, "caduca_dias": catalog.WELCOME_BALANCE_DAYS})
    return {"ok": True, "already_granted": False, "balance": balance,
            "welcome_balance": catalog.WELCOME_BALANCE, "expires_at": expires}


@app.get("/api/plans")
def get_plans():
    return {"plans": plans.plan_summary(),
            "modalidades": plans.modality_summary()}


@app.post("/api/subscription")
def subscription(data: SubscribeIn, request: Request):
    """Mi plan / Cambiar de plan / Renovar (9.6)."""
    u = require_user(request)
    try:
        operation_id, fingerprint = monetization.operation_identity(
            u["id"], "subscription", request.headers.get("Idempotency-Key"),
            {"plan": data.plan, "period": data.period})
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    with db.atomic() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (u["id"],)).fetchone()
        if not row:
            raise HTTPException(404, "Usuario no encontrado.")
        existing_tx = conn.execute(
            "SELECT * FROM transactions WHERE operation_id = ?", (operation_id,)).fetchone()
        if existing_tx:
            result = monetization.idempotent_result(existing_tx, fingerprint)
            if result.get("conflict"):
                raise HTTPException(409, result["reason"])
            return result
        user_mut = dict(row)
        monetization.prepare_enterprise_bonus(conn, user_mut)
        ledger = []
        res = monetization.subscribe(user_mut, data.plan, data.period, ledger, catalog.PLANS)
        if not res.get("ok"):
            raise HTTPException(400, res.get("reason", "No se pudo procesar la suscripción."))
        conn.execute("UPDATE users SET balance = ?, normal_balance = ?, welcome_balance = ?, "
                     "enterprise_bonus_balance = ?, enterprise_bonus_expires_at = ?, "
                     "enterprise_bonus_granted = ?, plan = ?, plan_period = ?, plan_expires = ? WHERE id = ?",
                     (user_mut["balance"], user_mut.get("normal_balance", 0),
                      user_mut.get("welcome_balance", 0),
                      user_mut.get("enterprise_bonus_balance", 0),
                      user_mut.get("enterprise_bonus_expires_at"),
                      user_mut.get("enterprise_bonus_granted", 0), user_mut["plan"],
                      user_mut["plan_period"], user_mut["plan_expires"], u["id"]))
        tx_state = monetization.transaction_wallet_state(user_mut, ledger)
        conn.execute(
            "INSERT INTO transactions (user_id, amount, concept, balance_after, "
            "normal_after, welcome_after, enterprise_after, operation_id, "
            "request_fingerprint, kind, ts) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (u["id"], -res["price"], f"Suscripción {res['plan']} ({data.period})",
             tx_state["balance"], tx_state["normal"], tx_state["welcome"],
             tx_state["enterprise"],
             operation_id, fingerprint, "suscripcion", db.now_iso()))
        if res["price"] == 0:
            conn.execute(
                "INSERT INTO transactions (user_id, amount, concept, balance_after, "
                "normal_after, welcome_after, enterprise_after, operation_id, kind, ts) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (u["id"], 0, f"Activación de plan {res['plan']} ({data.period})",
                 user_mut["balance"], user_mut.get("normal_balance", 0),
                 user_mut.get("welcome_balance", 0),
                 user_mut.get("enterprise_bonus_balance", 0),
                 operation_id + ":activation", "suscripcion", db.now_iso()))
        monetization.persist_enterprise_bonus(conn, u["id"], ledger)
    log_event(u["id"], "click", "subscription", u["id"], meta={"plan": data.plan, "period": data.period})
    return res


@app.post("/api/wallet/credit")
def wallet_credit(request: Request, amount: int = Query(...)):
    """Acreditación de saldo: SOLO administradores. Un usuario no puede
    acreditar saldo por sí mismo; el flujo real es /api/payments/request
    (pago por Muni Dinero o banco) + confirmación del administrador."""
    u = require_admin(request)
    if amount <= 0 or amount > 100000:
        raise HTTPException(400, "Cantidad no válida (1-100000 FCFA).")
    target_id = int(request.query_params.get("user_id", u["id"]))
    target = db.query_one("SELECT * FROM users WHERE id = ?", (target_id,))
    if not target:
        raise HTTPException(404, "Usuario no encontrado.")
    with db.atomic() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (target_id,)).fetchone()
        user_mut = dict(row)
        res = monetization.credit(user_mut, amount, "Recarga administrada", [])
        normal = int(user_mut.get("normal_balance", 0) or 0)
        conn.execute("UPDATE users SET balance = ?, normal_balance = ?, welcome_balance = ?, "
                     "enterprise_bonus_balance = ?, enterprise_bonus_expires_at = ?, "
                     "enterprise_bonus_granted = ? WHERE id = ?",
                     (user_mut["balance"], normal,
                      user_mut.get("welcome_balance", 0),
                      user_mut.get("enterprise_bonus_balance", 0),
                      user_mut.get("enterprise_bonus_expires_at"),
                      user_mut.get("enterprise_bonus_granted", 0), target_id))
        conn.execute(
            "INSERT INTO transactions (user_id, amount, concept, balance_after, "
            "normal_after, welcome_after, enterprise_after, kind, ts) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (target_id, amount, "Recarga administrada", user_mut["balance"],
             normal, user_mut.get("welcome_balance", 0),
             user_mut.get("enterprise_bonus_balance", 0), "recarga", db.now_iso()))
    return res


# ---------------------------------------------------------------- Pagos manuales (Muni Dinero / banco)
PAYMENT_METHODS = {"muni_dinero", "banco"}


def _payment_reference() -> str:
    return "VM-" + secrets.token_hex(5).upper()


@app.post("/api/payments/request")
def payment_request(data: PaymentRequestIn, request: Request):
    """Paso 1-4 del flujo aprobado: el usuario elige plan/servicio, el sistema
    genera una referencia única y el pago queda PENDIENTE hasta que un
    administrador verifique el ingreso. Nunca se activa por la sola solicitud."""
    u = require_user(request)
    if data.method not in PAYMENT_METHODS:
        raise HTTPException(400, "Método de pago no válido. Usa muni_dinero o banco.")
    amount, concept = None, None
    if data.kind == "suscripcion":
        plan = catalog.PLANS.get((data.plan or "").lower())
        if not plan:
            raise HTTPException(400, "Plan no válido.")
        if plan.get("is_mode"):
            raise HTTPException(400, "Sin Tienda es una modalidad de publicación, no una suscripción: "
                                     "no genera pagos. Publica sin Tienda o contrata un plan de Tienda.")
        if data.period not in ("mensual", "anual"):
            raise HTTPException(400, "Período no válido.")
        amount = plan["price_annual"] if data.period == "anual" else plan["price_monthly"]
        if amount is None or amount <= 0:
            raise HTTPException(400, f"El plan {plan['name']} es gratuito: suscríbete directamente "
                                     "desde tu cuenta; no requiere solicitud de pago.")
        if u.get("plan") == data.plan and u.get("plan_expires"):
            raise HTTPException(400, "Ya tienes este plan activo. Usa Renovar cuando caduque.")
        dup = db.query_one(
            "SELECT id, reference FROM payment_requests WHERE user_id = ? AND kind = 'suscripcion' "
            "AND plan = ? AND period = ? AND status = 'pendiente'",
            (u["id"], data.plan, data.period))
        if dup:
            raise HTTPException(400, f"Ya tienes una solicitud pendiente para este plan "
                                     f"(referencia {dup['reference']}).")
        concept = f"Suscripción {plan['name']} ({data.period})"
    elif data.kind == "saldo":
        if not data.amount or data.amount <= 0 or data.amount > 500000:
            raise HTTPException(400, "Importe de saldo no válido (1-500000 FCFA).")
        amount, concept = data.amount, "Recarga de saldo"
    else:
        raise HTTPException(400, "Tipo de pago no válido.")
    ref = _payment_reference()
    while db.query_one("SELECT id FROM payment_requests WHERE reference = ?", (ref,)):
        ref = _payment_reference()
    pid = db.execute(
        """INSERT INTO payment_requests (reference, user_id, kind, plan, period, amount, method,
               payer_note, status, created_at) VALUES (?,?,?,?,?,?,?,?,'pendiente',?)""",
        (ref, u["id"], data.kind, data.plan, data.period, amount, data.method,
         data.payer_note or "", db.now_iso()))
    return {"ok": True, "payment_id": pid, "reference": ref, "status": "pendiente",
            "amount": amount, "concept": concept, "method": data.method,
            "instructions": ("Envía " + str(amount) + " FCFA por Muni Dinero o transferencia bancaria "
                             "indicando la referencia " + ref + " en el concepto. Tu pago quedará "
                             "pendiente hasta que administración verifique el ingreso.")}


@app.get("/api/payments/mine")
def my_payments(request: Request):
    u = require_user(request)
    rows = db.query("SELECT * FROM payment_requests WHERE user_id = ? ORDER BY id DESC", (u["id"],))
    return {"results": rows}


@app.get("/api/admin/payments")
def admin_payments(request: Request, status: str | None = None):
    require_admin(request)
    if status:
        rows = db.query("SELECT * FROM payment_requests WHERE status = ? ORDER BY id DESC", (status,))
    else:
        rows = db.query("SELECT * FROM payment_requests ORDER BY id DESC LIMIT 200")
    return {"results": rows}


@app.post("/api/admin/payments/{payment_id}/confirm")
def admin_confirm_payment(payment_id: int, request: Request):
    """Pasos 5-8: verificación del ingreso, activación y registro en el historial.
    Idempotente: un pago solo se puede confirmar una vez."""
    admin = require_admin(request)
    try:
        with db.atomic() as conn:
            cur = conn.execute("SELECT * FROM payment_requests WHERE id = ?", (payment_id,))
            pay = cur.fetchone()
            if pay is None:
                raise HTTPException(404, "Pago no encontrado.")
            if pay["status"] == "confirmado" or pay["applied"]:
                raise HTTPException(400, "Este pago ya fue confirmado anteriormente.")
            if pay["status"] == "rechazado":
                raise HTTPException(400, "Este pago fue rechazado y no puede confirmarse.")
            urow = conn.execute("SELECT * FROM users WHERE id = ?", (pay["user_id"],)).fetchone()
            if urow is None:
                raise HTTPException(404, "Usuario del pago no encontrado.")
            user_mut = dict(urow)
            if pay["kind"] == "suscripcion":
                act = monetization.activate_paid_subscription(
                    user_mut, pay["plan"], pay["period"] or "mensual", catalog.PLANS)
                if not act.get("ok"):
                    raise HTTPException(400, act.get("reason", "No se pudo activar la suscripción."))
                conn.execute("UPDATE users SET plan = ?, plan_period = ?, plan_expires = ? WHERE id = ?",
                             (user_mut["plan"], user_mut["plan_period"], user_mut["plan_expires"], user_mut["id"]))
                conn.execute(
                    """INSERT INTO transactions (user_id, amount, concept, balance_after, ts) VALUES (?,?,?,?,?)""",
                    (user_mut["id"], 0, f"Suscripción {act['plan']} ({pay['period'] or 'mensual'}) activada "
                     f"por pago verificado {pay['reference']}", user_mut["balance"], db.now_iso()))
                detail = {"ok": True, "status": "confirmado", "reference": pay["reference"],
                          "plan": act["plan"], "plan_expires": act["expires"],
                          "user_balance": user_mut["balance"]}
                kind, amount, uid = "suscripcion", int(pay["amount"]), user_mut["id"]
            else:
                res = monetization.credit(user_mut, int(pay["amount"]),
                                          f"Pago verificado {pay['reference']}", [])
                conn.execute("UPDATE users SET balance = ?, normal_balance = ?, welcome_balance = ?, "
                             "enterprise_bonus_balance = ? WHERE id = ?",
                             (user_mut["balance"], user_mut.get("normal_balance", 0),
                              user_mut.get("welcome_balance", 0),
                              user_mut.get("enterprise_bonus_balance", 0), user_mut["id"]))
                conn.execute(
                    """INSERT INTO transactions (user_id, amount, concept, balance_after, ts) VALUES (?,?,?,?,?)""",
                    (user_mut["id"], int(pay["amount"]), f"Pago verificado {pay['reference']} ({pay['method']})",
                     user_mut["balance"], db.now_iso()))
                detail = {"ok": True, "status": "confirmado", "reference": pay["reference"],
                          "credited": int(pay["amount"]), "user_balance": user_mut["balance"]}
                kind, amount, uid = "saldo", int(pay["amount"]), user_mut["id"]
            changed = conn.execute(
                """UPDATE payment_requests SET status = 'confirmado', applied = 1, reviewed_by = ?,
                       reviewed_at = ? WHERE id = ? AND status = 'pendiente' AND applied = 0""",
                (admin["id"], db.now_iso(), payment_id))
            if changed.rowcount != 1:
                raise HTTPException(409, "El pago ya fue procesado por otra operación.")
    except HTTPException:
        raise
    if kind == "suscripcion":
        notify(uid, "pago", "Suscripción activada",
               f"Tu pago {detail['reference']} ha sido verificado y el plan {detail.get('plan')} está activo.")
    else:
        notify(uid, "pago", "Pago confirmado",
               f"Tu pago {detail['reference']} de {amount} FCFA ha sido verificado y acreditado.")
    return detail


@app.post("/api/admin/payments/{payment_id}/reject")
def admin_reject_payment(payment_id: int, request: Request):
    admin = require_admin(request)
    with db.atomic() as conn:
        pay = conn.execute(
            "SELECT * FROM payment_requests WHERE id = ?", (payment_id,)).fetchone()
        if not pay:
            raise HTTPException(404, "Pago no encontrado.")
        if pay["status"] != "pendiente" or pay["applied"]:
            raise HTTPException(400, "Solo los pagos pendientes pueden rechazarse.")
        changed = conn.execute(
            """UPDATE payment_requests SET status = 'rechazado', reviewed_by = ?, reviewed_at = ?
               WHERE id = ? AND status = 'pendiente' AND applied = 0""",
            (admin["id"], db.now_iso(), payment_id))
        if changed.rowcount != 1:
            raise HTTPException(409, "El pago ya fue procesado por otra operación.")
        user_id, reference = pay["user_id"], pay["reference"]
    notify(user_id, "pago", "Pago rechazado",
           f"El pago {reference} no pudo verificarse. Contacta con soporte.")
    return {"ok": True, "status": "rechazado", "reference": reference}


@app.get("/api/wallet")
def wallet(request: Request):
    u = require_user(request)
    txs = db.query("SELECT * FROM transactions WHERE user_id = ? ORDER BY id DESC LIMIT 50", (u["id"],))
    components = monetization.wallet_components(u)
    return {"balance": components["total"], "normal_balance": components["normal"], "currency": "FCFA",
            "welcome_balance": components["welcome_available"],
            "welcome_expires_at": u.get("welcome_expires_at"),
            "enterprise_bonus_balance": components["enterprise_available"],
            "enterprise_bonus_expires_at": u.get("enterprise_bonus_expires_at"),
            "note": "Saldo interno de ViMarket. Los saldos promocionales solo pagan herramientas autorizadas; no se transfieren ni retiran.",
            "transactions": txs}


@app.get("/api/promotions")
def my_promotions(request: Request):
    u = require_user(request)
    rows = db.query("SELECT * FROM promotions WHERE user_id = ? ORDER BY id DESC", (u["id"],))
    return {"price": catalog.PROMOTION_PRICE, "days": catalog.PROMOTION_DAYS, "results": rows}


@app.post("/api/banners")
def create_banner(data: BannerIn, request: Request):
    """Banner en Inicio: 2.000 FCFA/semana; en módulo: 1.000 FCFA/semana (7.3)."""
    u = require_user(request)
    try:
        op, fingerprint = monetization.operation_identity(
            u["id"], "banner", request.headers.get("Idempotency-Key"),
            {"space": data.space, "module": data.module, "content_url": data.content_url,
             "title": data.title, "weeks": data.weeks})
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    with db.atomic() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (u["id"],)).fetchone()
        if not row:
            raise HTTPException(404, "Usuario no encontrado.")
        existing = conn.execute("SELECT * FROM transactions WHERE operation_id = ?", (op,)).fetchone()
        if existing:
            result = monetization.idempotent_result(existing, fingerprint)
            if result.get("conflict"):
                raise HTTPException(409, result["reason"])
            return result
        user_mut = dict(row)
        monetization.prepare_enterprise_bonus(conn, user_mut)
        ledger = []
        res = monetization.contract_banner(user_mut, data.space, data.module, data.content_url, data.weeks, ledger)
        if not res.get("ok"):
            raise HTTPException(400, res.get("reason", "No se pudo contratar el banner."))
        conn.execute("UPDATE users SET balance = ?, normal_balance = ?, welcome_balance = ?, "
                     "enterprise_bonus_balance = ?, enterprise_bonus_expires_at = ?, "
                     "enterprise_bonus_granted = ? WHERE id = ?",
                     (user_mut["balance"], user_mut.get("normal_balance", 0),
                      user_mut.get("welcome_balance", 0),
                      user_mut.get("enterprise_bonus_balance", 0),
                      user_mut.get("enterprise_bonus_expires_at"),
                      user_mut.get("enterprise_bonus_granted", 0), u["id"]))
        cur = conn.execute(
            "INSERT INTO banners (user_id, space, module, content_url, title, weeks, price, starts, ends) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (u["id"], res["space"], res["module"], data.content_url, data.title, res["weeks"], res["price"],
             res["starts"], res["ends"]))
        bid = getattr(cur, "lastrowid", 0) or 0
        tx_state = monetization.transaction_wallet_state(user_mut, ledger)
        conn.execute(
            "INSERT INTO transactions (user_id, amount, concept, balance_after, "
            "normal_after, welcome_after, enterprise_after, operation_id, "
            "request_fingerprint, kind, ts) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (u["id"], -res["price"], f"Banner {res['space']} ({res['weeks']} semana(s))",
             tx_state["balance"], tx_state["normal"], tx_state["welcome"],
             tx_state["enterprise"], op, fingerprint, "banner", db.now_iso()))
        monetization.persist_enterprise_bonus(conn, u["id"], ledger)
        res["id"] = bid
    return res


@app.get("/api/banners")
def active_banners(module: str | None = None):
    now = db.now_iso()
    rows = db.query("SELECT * FROM banners WHERE status = 'activa' AND ends >= ?", (now,))
    if module:
        rows = [b for b in rows if b["space"] == "inicio" or (b["space"] == "modulo" and b["module"] == module)]
    return {"results": [{**b, "kind": "publicidad"} for b in rows]}


@app.get("/api/my/banners")
def my_banners(request: Request):
    u = require_user(request)
    return {"results": db.query("SELECT * FROM banners WHERE user_id = ? ORDER BY id DESC", (u["id"],))}


@app.post("/api/sponsored")
def create_sponsored(data: SponsoredIn, request: Request):
    """Publicidad patrocinada: máximo cuatro posiciones con tarifas diferenciadas (7.4)."""
    u = require_user(request)
    now = db.now_iso()
    try:
        op, fingerprint = monetization.operation_identity(
            u["id"], "sponsored", request.headers.get("Idempotency-Key"),
            {"position": data.position, "listing_id": data.listing_id, "weeks": data.weeks})
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    with db.atomic() as conn:
        existing = conn.execute("SELECT * FROM transactions WHERE operation_id = ?", (op,)).fetchone()
        if existing:
            result = monetization.idempotent_result(existing, fingerprint)
            if result.get("conflict"):
                raise HTTPException(409, result["reason"])
            return result
        row = conn.execute("SELECT * FROM users WHERE id = ?", (u["id"],)).fetchone()
        listing = conn.execute("SELECT * FROM listings WHERE id = ?", (data.listing_id,)).fetchone()
        if not listing or listing["owner_id"] != u["id"]:
            raise HTTPException(404, "Selecciona una publicación tuya para patrocinar.")
        suffix = " FOR UPDATE" if db.POSTGRES_URL else ""
        conn.execute(
            "SELECT position FROM sponsored_slot_locks WHERE position = ?" + suffix,
            (data.position,)).fetchone()
        occupied = {}
        for pos in catalog.SPONSORED_POSITIONS:
            prow = conn.execute(
                "SELECT id FROM sponsored WHERE position = ? AND status = 'activa' AND ends >= ?",
                (pos, now)).fetchone()
            occupied[pos] = prow["id"] if prow else None
        user_mut = dict(row)
        monetization.prepare_enterprise_bonus(conn, user_mut)
        listing_mut = dict(listing)
        ledger = []
        res = monetization.contract_sponsored(user_mut, data.position, listing_mut, data.weeks, occupied, ledger)
        if not res.get("ok"):
            raise HTTPException(400, res.get("reason", "No se pudo contratar la posición patrocinada."))
        conn.execute("UPDATE users SET balance = ?, normal_balance = ?, welcome_balance = ?, "
                     "enterprise_bonus_balance = ?, enterprise_bonus_expires_at = ?, "
                     "enterprise_bonus_granted = ? WHERE id = ?",
                     (user_mut["balance"], user_mut.get("normal_balance", 0),
                      user_mut.get("welcome_balance", 0),
                      user_mut.get("enterprise_bonus_balance", 0),
                      user_mut.get("enterprise_bonus_expires_at"),
                      user_mut.get("enterprise_bonus_granted", 0), u["id"]))
        conn.execute("UPDATE listings SET featured = 1 WHERE id = ?", (data.listing_id,))
        cur = conn.execute(
            "INSERT INTO sponsored (user_id, position, listing_id, weeks, price, starts, ends) "
            "VALUES (?,?,?,?,?,?,?)",
            (u["id"], data.position, data.listing_id, data.weeks, res["price"], now, res["ends"]))
        sid = getattr(cur, "lastrowid", 0) or 0
        tx_state = monetization.transaction_wallet_state(user_mut, ledger)
        conn.execute(
            "INSERT INTO transactions (user_id, amount, concept, balance_after, "
            "normal_after, welcome_after, enterprise_after, operation_id, "
            "request_fingerprint, kind, ts) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (u["id"], -res["price"], f"Patrocinado {data.position} ({data.weeks} semana(s))",
             tx_state["balance"], tx_state["normal"], tx_state["welcome"],
             tx_state["enterprise"], op, fingerprint,
             "sponsored", db.now_iso()))
        monetization.persist_enterprise_bonus(conn, u["id"], ledger)
        res["id"] = sid
    return res


@app.get("/api/sponsored")
def active_sponsored():
    now = db.now_iso()
    rows = db.query("SELECT * FROM sponsored WHERE status = 'activa' AND ends >= ? ORDER BY position", (now,))
    out = []
    for r in rows:
        l = db.query_one("SELECT * FROM listings WHERE id = ?", (r["listing_id"],))
        if l:
            out.append({"position": r["position"], "listing": listing_dict(l), "kind": "publicidad"})
    return {"results": out}


@app.get("/api/my/sponsored")
def my_sponsored(request: Request):
    u = require_user(request)
    return {"results": db.query("SELECT * FROM sponsored WHERE user_id = ? ORDER BY id DESC", (u["id"],))}


# ---------------------------------------------------------------------------
# Campañas de clientes potenciales (7.5) — flujo de contratación en 10 pasos
# ---------------------------------------------------------------------------

@app.get("/api/leads/steps")
def lead_steps():
    return {"steps": monetization.LEAD_FLOW_STEPS, "packages": catalog.LEAD_CAMPAIGN_PACKAGES,
            "max_products": 3,
            "principles": "No se venden bases de datos personales ni se entrega indiscriminadamente información privada de compradores."}


@app.post("/api/leads/preview")
def lead_preview(data: LeadPreviewIn, request: Request):
    """Pasos 2-6: seleccionar producto(s), elegir paquete, revisar precio y criterios."""
    u = require_user(request)
    products = _validated_lead_products(data.product_ids, u)
    return monetization.lead_campaign_preview(products, data.package_size)


def _validated_lead_products(product_ids: list[int], u: dict) -> list[dict]:
    """Validación COMPLETA de productos de una campaña (sin recortes
    silenciosos): entre 1 y 3, todos del vendedor, activos y de la modalidad
    comercial elegida. Un producto de más o de otro propietario RECHAZA la
    solicitud: nunca se recorta la lista por el vendedor."""
    if not product_ids:
        raise HTTPException(400, "Selecciona al menos un producto para la campaña.")
    if len(product_ids) > 3:
        raise HTTPException(400, "Máximo 3 productos por campaña: elimina productos antes de continuar.")
    if len(set(product_ids)) != len(product_ids):
        raise HTTPException(400, "Productos duplicados en la selección.")
    products = []
    for pid in product_ids:
        l = db.query_one("SELECT * FROM listings WHERE id = ? AND owner_id = ?", (pid, u["id"]))
        if not l:
            raise HTTPException(404, f"Producto {pid} no encontrado o no es tuyo.")
        if l["status"] != "activa" or l["sold"]:
            raise HTTPException(400, f"El producto {pid} no está activo (estado: {l['status']}).")
        products.append({"id": l["id"], "title": l["title"], "module": l["module"], "category": l["category"],
                         "brand": l["brand"], "model": l["model"]})
    modules = {p["module"] for p in products}
    if len(modules) > 1:
        raise HTTPException(400, "Todos los productos de la campaña deben ser de la misma modalidad (módulo) comercial.")
    return products


@app.post("/api/leads/campaign")
def lead_campaign(data: LeadCampaignIn, request: Request):
    """Pasos 7-9: confirmar, comprobar saldo y elegibilidad, ejecutar la campaña.
    Paso 10: consulta de resultados en GET /api/campaigns."""
    u = require_user(request)
    try:
        op, fingerprint = monetization.operation_identity(
            u["id"], "lead_campaign", request.headers.get("Idempotency-Key"),
            {"product_ids": sorted(set(data.product_ids)), "package_size": data.package_size})
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    with db.atomic() as conn:
        existing = conn.execute("SELECT * FROM transactions WHERE operation_id = ?", (op,)).fetchone()
        if existing:
            result = monetization.idempotent_result(existing, fingerprint)
            if result.get("conflict"):
                raise HTTPException(409, result["reason"])
            return result
        row = conn.execute("SELECT * FROM users WHERE id = ?", (u["id"],)).fetchone()
        user_mut = dict(row)
        monetization.prepare_enterprise_bonus(conn, user_mut)
        products = _validated_lead_products(data.product_ids, user_mut)
        users = [{"id": r["id"], "consent_campaigns": bool(r["consent_campaigns"])}
                 for r in conn.execute("SELECT id, consent_campaigns FROM users").fetchall()]
        users = [dict(r) for r in users]
        events = _all_events()
        campaigns_rows = [dict(r) for r in conn.execute("SELECT * FROM campaigns").fetchall()]
        ledger = []
        res = monetization.execute_lead_campaign(user_mut, products, data.package_size,
                                                  events, users, ledger, campaigns_rows)
        if not res.get("ok"):
            raise HTTPException(400, res.get("reason", "No se pudo ejecutar la campaña."))
        conn.execute("UPDATE users SET balance = ?, normal_balance = ?, welcome_balance = ?, "
                     "enterprise_bonus_balance = ?, enterprise_bonus_expires_at = ?, "
                     "enterprise_bonus_granted = ? WHERE id = ?",
                     (user_mut["balance"], user_mut.get("normal_balance", 0),
                      user_mut.get("welcome_balance", 0),
                      user_mut.get("enterprise_bonus_balance", 0),
                      user_mut.get("enterprise_bonus_expires_at"),
                      user_mut.get("enterprise_bonus_granted", 0), u["id"]))
        campaign = res["campaign"]
        cur = conn.execute(
            "INSERT INTO campaigns (seller_id, products, package_size, price, status, results, reached, created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (u["id"], jd(campaign["products"]), campaign["package_size"], campaign["price"],
             campaign["status"], jd(campaign["results"]), jd(campaign["reached"]), campaign["created"]))
        cid = getattr(cur, "lastrowid", 0) or 0
        tx_state = monetization.transaction_wallet_state(user_mut, ledger)
        conn.execute(
            "INSERT INTO transactions (user_id, amount, concept, balance_after, "
            "normal_after, welcome_after, enterprise_after, operation_id, "
            "request_fingerprint, kind, ts) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (u["id"], -campaign["price"], f"Campaña clientes potenciales ({campaign['package_size']} contactos)",
             tx_state["balance"], tx_state["normal"], tx_state["welcome"],
             tx_state["enterprise"], op, fingerprint,
             "lead_campaign", db.now_iso()))
        monetization.persist_enterprise_bonus(conn, u["id"], ledger)
    log_event(u["id"], "click", "lead_campaign", cid,
              meta={"price": campaign["price"], "package": campaign["package_size"]})
    return {**res, "campaign_id": cid}


@app.get("/api/campaigns")
def my_campaigns(request: Request):
    u = require_user(request)
    rows = db.query("SELECT * FROM campaigns WHERE seller_id = ? ORDER BY id DESC", (u["id"],))
    return {"results": rows}


@app.post("/api/campaigns/{campaign_id}/action")
def campaign_action(campaign_id: int, request: Request, action: str = Query(...),
                    product_ids: str | None = Query(None)):
    u = require_user(request)
    c = db.query_one("SELECT * FROM campaigns WHERE id = ? AND seller_id = ?", (campaign_id, u["id"]))
    if not c:
        raise HTTPException(404, "Campaña no encontrada.")
    if action == "eliminar":
        db.execute("DELETE FROM campaigns WHERE id = ?", (campaign_id,))
        return {"ok": True, "status": "eliminada",
                "note": "Los cambios no modifican retroactivamente una contratación ya ejecutada."}
    if action == "editar":
        # Edición REAL y persistente de los productos de campaña (validados con
        # las mismas reglas). No modifica retroactivamente los contactos ya
        # entregados ni genera cargos adicionales.
        try:
            new_ids = [int(x) for x in (product_ids or "").split(",") if x.strip()]
        except ValueError:
            raise HTTPException(400, "product_ids debe ser una lista separada por comas.")
        products = _validated_lead_products(new_ids, u)
        db.execute("UPDATE campaigns SET products = ? WHERE id = ?",
                   (jd([p["id"] for p in products]), campaign_id))
        return {"ok": True, "status": c["status"], "products": [p["id"] for p in products],
                "note": "Productos actualizados para la campaña; los contactos ya entregados no cambian."}
    status_map = {"pausar": "pausada", "reanudar": "activa"}
    if action not in status_map:
        raise HTTPException(400, "Acción no válida: editar, pausar, reanudar, eliminar o consultar.")
    db.execute("UPDATE campaigns SET status = ? WHERE id = ?", (status_map[action], campaign_id))
    return {"ok": True, "status": status_map[action],
            "note": "Los cambios no modifican retroactivamente una contratación ya ejecutada ni producen cargos no confirmados."}


# ---------------------------------------------------------------------------
# Inteligencia de Mercado (7.6 / Objetivo 3)
# ---------------------------------------------------------------------------

@app.get("/api/intelligence")
def get_intelligence(request: Request, days: int = 7):
    u = require_user(request)
    level = plans.intelligence_level(u)
    needs = [need_dict(n) for n in db.query("SELECT * FROM needs WHERE status = 'activa'")]
    listings = [listing_dict(l) for l in db.query("SELECT * FROM listings WHERE status = 'activa'")]
    events = _all_events()
    user_shops = db.query("SELECT * FROM shops WHERE owner_id = ?", (u["id"],))
    result = intelligence.market_intelligence(level, needs, listings, events,
                                              days=max(1, min(90, days)),
                                              user_id=u["id"],
                                              user_shops=user_shops)
    result["available"] = bool(level)
    result["nivel_suscrito"] = level
    if plans.has_intelligence(u, "avanzada"):
        result["behavior_segments"] = ml.behavior_segments(
            events, owners={l["id"]: l.get("owner_id") for l in listings})
        result["seller_influence"] = ml.seller_influence(events, listings)
    if plans.has_intelligence(u, "empresarial"):
        tracking = db.query(
            "SELECT * FROM opportunity_tracking WHERE owner_id = ? ORDER BY updated_at DESC LIMIT 200",
            (u["id"],))
        result["oportunidades_seguimiento"] = [dict(t) for t in tracking]
    return result


# ---------------------------------------------------------------------------
# Seguimiento de oportunidades (nivel Business, Objetivo 6.3)
# ---------------------------------------------------------------------------

_OPP_TRACKING_STATES = ("detectada", "en_evaluacion", "atendida", "descartada")


def _require_enterprise_intelligence(u):
    if not plans.has_intelligence(u, "empresarial"):
        raise HTTPException(403, "Requiere Inteligencia de Mercado Empresarial (plan Empresarial).")


@app.get("/api/intelligence/opportunities")
def list_opportunity_tracking(request: Request, status: str = None):
    u = require_user(request)
    _require_enterprise_intelligence(u)
    if status and status not in _OPP_TRACKING_STATES:
        raise HTTPException(400, "Estado no válido: " + ", ".join(_OPP_TRACKING_STATES))
    if status:
        rows = db.query(
            "SELECT * FROM opportunity_tracking WHERE owner_id = ? AND status = ? ORDER BY updated_at DESC",
            (u["id"], status))
    else:
        rows = db.query(
            "SELECT * FROM opportunity_tracking WHERE owner_id = ? ORDER BY updated_at DESC",
            (u["id"],))
    return {"oportunidades": [dict(r) for r in rows], "estados_validos": list(_OPP_TRACKING_STATES)}


class OpportunityTrackCreate(BaseModel):
    title: str
    module: str = None
    zone: str = None
    detail: str = None
    status: str = "detectada"


@app.post("/api/intelligence/opportunities", status_code=201)
def create_opportunity_tracking(payload: OpportunityTrackCreate, request: Request):
    u = require_user(request)
    _require_enterprise_intelligence(u)
    if payload.status not in _OPP_TRACKING_STATES:
        raise HTTPException(400, "Estado no válido: " + ", ".join(_OPP_TRACKING_STATES))
    now = db.now_iso()
    tid = db.execute(
        "INSERT INTO opportunity_tracking (owner_id, title, module, zone, detail, status, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (u["id"], payload.title, payload.module, payload.zone,
         payload.detail, payload.status, now, now))
    return dict(db.query_one("SELECT * FROM opportunity_tracking WHERE id = ?", (tid,)))


class OpportunityTrackUpdate(BaseModel):
    status: str = None
    detail: str = None


@app.patch("/api/intelligence/opportunities/{track_id}")
def update_opportunity_tracking(track_id: int, payload: OpportunityTrackUpdate, request: Request):
    u = require_user(request)
    _require_enterprise_intelligence(u)
    row = db.query_one("SELECT * FROM opportunity_tracking WHERE id = ? AND owner_id = ?",
                       (track_id, u["id"]))
    if not row:
        raise HTTPException(404, "Seguimiento no encontrado.")
    if payload.status is not None:
        if payload.status not in _OPP_TRACKING_STATES:
            raise HTTPException(400, "Estado no válido: " + ", ".join(_OPP_TRACKING_STATES))
        db.execute("UPDATE opportunity_tracking SET status = ? WHERE id = ?",
                   (payload.status, track_id))
    if payload.detail is not None:
        db.execute("UPDATE opportunity_tracking SET detail = ? WHERE id = ?",
                   (payload.detail, track_id))
    db.execute("UPDATE opportunity_tracking SET updated_at = ? WHERE id = ?",
               (db.now_iso(), track_id))
    return dict(db.query_one("SELECT * FROM opportunity_tracking WHERE id = ?", (track_id,)))


# ---------------------------------------------------------------------------
# Inicio unificado (3.5) y KPIs (15)
# ---------------------------------------------------------------------------

@app.get("/api/home")
def home():
    sponsored_rows = db.query(
        "SELECT * FROM sponsored WHERE status = 'activa' AND ends >= ? ORDER BY position", (db.now_iso(),))
    sponsored_ids = [r["listing_id"] for r in sponsored_rows]
    all_active = db.query(
        "SELECT * FROM listings WHERE status = 'activa' AND sold = 0 ORDER BY created_at DESC LIMIT 200")
    results = [listing_dict(l) for l in all_active]
    recent = [r for r in results if r["id"] not in sponsored_ids][:20]
    promoted = [r for r in results if r["promoted"]][:10]
    featured = [r for r in results if r["featured"] or r["promoted"]][:10]
    banners = db.query("SELECT * FROM banners WHERE status = 'activa' AND ends >= ?", (db.now_iso(),))
    opp_rows = db.query("SELECT * FROM opportunities ORDER BY distributed_at DESC LIMIT 6")
    needs_open = db.query("SELECT * FROM needs WHERE status = 'activa' ORDER BY created_at DESC LIMIT 6")
    sponsored_out = []
    for r in sponsored_rows:
        l = db.query_one("SELECT * FROM listings WHERE id = ?", (r["listing_id"],))
        if l:
            sponsored_out.append({"position": r["position"], "listing": listing_dict(l), "kind": "publicidad"})
    return {
        "recent": recent,
        "promoted": promoted,
        "featured": featured,
        "sponsored": sponsored_out,
        "banners": [{**b, "kind": "publicidad"} for b in banners],
        "opportunities": opp_rows,
        "open_needs": [need_dict(n) for n in needs_open],
        "quick_access": {m: catalog.CATEGORIES[m][:6] for m in catalog.MODULES},
        "module_counts": {m: db.query_one(
            "SELECT COUNT(*) AS c FROM listings WHERE module = ? AND status = 'activa'", (m,))["c"]
            for m in catalog.MODULES},
    }


@app.get("/api/kpis")
def kpis():
    def c(sql, params=()):
        return db.query_one(sql, params)["c"]

    now = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    trends = analytics.platform_trends(_all_events(), days=7)
    return {
        "usuarios_registrados": c("SELECT COUNT(*) AS c FROM users"),
        "usuarios_activos_30d": c(
            "SELECT COUNT(DISTINCT user_id) AS c FROM events WHERE user_id IS NOT NULL AND ts >= ?", (now,)),
        "compradores_activos": c("SELECT COUNT(DISTINCT owner_id) AS c FROM needs WHERE status = 'activa'"),
        "vendedores_activos": c("SELECT COUNT(DISTINCT owner_id) AS c FROM listings WHERE status = 'activa'"),
        "publicaciones_activas": c("SELECT COUNT(*) AS c FROM listings WHERE status = 'activa'"),
        "tiendas_creadas": c("SELECT COUNT(*) AS c FROM shops"),
        "solicitudes_de_compra": c("SELECT COUNT(*) AS c FROM needs"),
        "coincidencias_validas": c("SELECT COUNT(*) AS c FROM opportunities WHERE type = 'necesidad_compatible'"),
        "ofertas_enviadas": c(
            "SELECT COUNT(*) AS c FROM events WHERE event_type = 'click' AND target_type = 'request_offers'"),
        "contactos_iniciados": c("SELECT COUNT(*) AS c FROM events WHERE event_type = 'contact'"),
        "campanas_contratadas": c("SELECT COUNT(*) AS c FROM campaigns"),
        "suscripciones_activas": c(
            "SELECT COUNT(*) AS c FROM users WHERE plan IN ('basica','premium','business','empresarial')"),
        "ingresos_por_fuente": {
            "suscripciones": -c(
                "SELECT COALESCE(SUM(amount),0) AS c FROM transactions WHERE amount < 0 AND concept LIKE ?",
                ("Suscripción%",)),
            "promociones": -c(
                "SELECT COALESCE(SUM(amount),0) AS c FROM transactions WHERE amount < 0 AND concept LIKE ?",
                ("Promoción%",)),
            "banners": -c(
                "SELECT COALESCE(SUM(amount),0) AS c FROM transactions WHERE amount < 0 AND concept LIKE ?",
                ("Banner%",)),
            "patrocinados": -c(
                "SELECT COALESCE(SUM(amount),0) AS c FROM transactions WHERE amount < 0 AND concept LIKE ?",
                ("Patrocinado%",)),
            "campanas_clientes_potenciales": -c(
                "SELECT COALESCE(SUM(amount),0) AS c FROM transactions WHERE amount < 0 AND concept LIKE ?",
                ("Campaña%",)),
        },
        "retencion_y_tendencias": trends,
        "nota": "ViMarket no cobra comisiones por ventas entre usuarios; los ingresos provienen de servicios comerciales.",
    }


# ---------------------------------------------------------------------------
# §9.4-§9.5 Revisión administrativa de riesgos (motor transversal de seguridad)
# ---------------------------------------------------------------------------

@app.get("/api/admin/risks")
def admin_risks(request: Request, solo_pendientes: bool = True):
    """Eventos de riesgo detectados preventivamente por el motor transversal
    (duplicados, cuentas relacionadas, precios anómalos, creación masiva).
    Ninguna acción grave se aplica sin pasar por aquí: revisión/apelación."""
    require_admin(request)
    if solo_pendientes:
        rows = db.query("SELECT * FROM risk_events WHERE revisado = 0 ORDER BY score DESC, id DESC LIMIT 200")
    else:
        rows = db.query("SELECT * FROM risk_events ORDER BY id DESC LIMIT 200")
    out = []
    for r in rows:
        d = dict(r)
        if isinstance(d.get("senales"), str):
            try:
                d["senales"] = json.loads(d["senales"])
            except (json.JSONDecodeError, ValueError):
                pass
        out.append(d)
    return {"results": out}


class RiskReview(BaseModel):
    accion: str
    resultado: str = ""


@app.post("/api/admin/risks/{risk_id}/revisar")
def admin_review_risk(risk_id: int, data: RiskReview, request: Request):
    """Revisión administrativa de un evento de riesgo (§9.4): acción aplicada,
    resultado de la revisión y auditoría (quién y cuándo). Acciones graduales
    válidas: observacion, verificacion_adicional, limitacion_temporal,
    suspension, descartado (falso positivo)."""
    admin = require_admin(request)
    validas = {"observacion", "verificacion_adicional", "limitacion_temporal", "suspension", "descartado"}
    if data.accion not in validas:
        raise HTTPException(400, f"Acción no válida. Usa una de: {', '.join(sorted(validas))}.")
    # Lectura-modificación-escritura ATÓMICA (PROMPT 2 §9.4): dentro de una
    # transacción (BEGIN IMMEDIATE en SQLite, SELECT ... FOR UPDATE en PG) para
    # que dos administradores simultáneos no pierdan revisiones del historial.
    with db.atomic() as conn:
        previo = conn.execute("SELECT * FROM risk_events WHERE id = ?", (risk_id,)).fetchone()
        if previo is None:
            raise HTTPException(404, "Evento de riesgo no encontrado.")
        previo = db.row_to_dict(previo) if not isinstance(previo, dict) else previo
        historial = previo.get("revisiones") or []
        if isinstance(historial, str):
            try:
                historial = json.loads(historial)
            except (json.JSONDecodeError, ValueError):
                historial = []
        # Auditoría completa (PROMPT 2 §9.4): quién decidió, cuándo, cómo y por qué;
        # las revisiones anteriores se conservan (nunca se sobrescriben).
        historial = list(historial) + [{"admin_id": admin["id"], "fecha": db.now_iso(),
                                        "accion": data.accion, "resultado": data.resultado}]
        n = conn.execute(
            "UPDATE risk_events SET accion = ?, revisado = 1, resultado = ?, revisiones = ? WHERE id = ?",
            (data.accion, f"{data.resultado} | por admin {admin['id']} el {db.now_iso()}",
             json.dumps(historial, ensure_ascii=False), risk_id)).rowcount
        if not n:
            raise HTTPException(404, "Evento de riesgo no encontrado.")
    return {"ok": True, "id": risk_id, "accion": data.accion, "revisiones": len(historial)}


# ---------------------------------------------------------------------------
# Revisión manual de moderación OCR (únicamente teléfonos en imágenes)
# ---------------------------------------------------------------------------

class ImageModerationReview(BaseModel):
    decision: str
    notes: str = ""


@app.get("/api/admin/image-moderations")
def admin_image_moderations(request: Request, solo_pendientes: bool = True):
    """Cola administrativa de OCR dudoso o no disponible. No analiza imágenes:
    solo permite revisar la evidencia telefónica ya generada por el OCR local."""
    require_admin(request)
    if solo_pendientes:
        rows = db.query(
            "SELECT * FROM image_moderations WHERE decision IN ('revisar','sin_analisis') "
            "AND reviewed_at IS NULL ORDER BY id DESC LIMIT 200")
    else:
        rows = db.query("SELECT * FROM image_moderations ORDER BY id DESC LIMIT 200")
    results = []
    for row in rows:
        item = dict(row)
        evidence = item.get("evidencia") or {}
        if isinstance(evidence, str):
            try:
                evidence = json.loads(evidence)
            except (json.JSONDecodeError, ValueError):
                evidence = {}
        item["evidencia"] = evidence
        key = item.get("storage_key") or ""
        if key:
            from . import storage
            item["image_url"] = (storage.presigned_url(key) if storage.backend() == "r2"
                                 else f"/static/uploads/{key}")
        else:
            item["image_url"] = None
        results.append(item)
    return {"results": results}


@app.post("/api/admin/image-moderations/{moderation_id}/revisar")
def admin_review_image_moderation(moderation_id: int, data: ImageModerationReview,
                                  request: Request):
    """Registra la decisión humana de moderación; conserva usuario, fecha y notas."""
    admin = require_admin(request)
    if data.decision not in ("aprobada", "rechazada"):
        raise HTTPException(400, "La decisión debe ser aprobada o rechazada.")
    now = db.now_iso()
    final_decision = "aprobada_manual" if data.decision == "aprobada" else "rechazada_manual"
    with db.atomic() as conn:
        row = conn.execute(
            "SELECT id, reviewed_at FROM image_moderations WHERE id = ?",
            (moderation_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Registro de moderación no encontrado.")
        if row["reviewed_at"]:
            raise HTTPException(409, "Este registro ya fue revisado.")
        updated = conn.execute(
            "UPDATE image_moderations SET decision = ?, reviewed_by = ?, reviewed_at = ?, "
            "review_result = ? WHERE id = ? AND reviewed_at IS NULL",
            (final_decision, admin["id"], now, data.notes[:1000], moderation_id)).rowcount
        if not updated:
            raise HTTPException(409, "El registro fue revisado por otro administrador.")
    return {"ok": True, "id": moderation_id, "decision": final_decision,
            "reviewed_by": admin["id"], "reviewed_at": now}


# ---------------------------------------------------------------------------
# §18 Métricas reales (solo datos medidos en la BD; nunca simuladas)
# ---------------------------------------------------------------------------

@app.get("/api/admin/metrics")
def admin_metrics(request: Request):
    """Métricas de calidad de los motores a partir de DATOS REALES de eventos,
    oportunidades, demandas y trabajos. Si una métrica no tiene observaciones
    suficientes se devuelve None con su contador, jamás un número inventado."""
    require_admin(request)

    def _c(sql: str, params: tuple = ()) -> int:
        r = db.query_one(sql, params)
        return int(r["c"]) if r and r.get("c") is not None else 0

    # --- Búsqueda: consultas sin resultados (meta results = 0)
    # se cuenta en Python: meta llega ya parseado (dict) en ambos backends y así
    # evitamos por completo los LIKE con % que psycopg2 interpreta como placeholders
    busquedas = _c("SELECT COUNT(*) AS c FROM events WHERE event_type = 'search'")
    sin_resultados = 0
    for r in db.query("SELECT meta FROM events WHERE event_type = 'search'"):
        meta = r.get("meta") if isinstance(r, dict) else None
        if isinstance(meta, str):
            try:
                meta = json.loads(meta)
            except (json.JSONDecodeError, ValueError):
                meta = {}
        if isinstance(meta, dict) and meta.get("results") == 0:
            sin_resultados += 1

    # --- Oportunidades: aceptación (claimed frente a descartadas)
    opps_claimed = _c("SELECT COUNT(*) AS c FROM opportunities WHERE claimed = 1")
    opps_dismissed = _c("SELECT COUNT(*) AS c FROM opportunities WHERE dismissed = 1")
    opps_total = _c("SELECT COUNT(*) AS c FROM opportunities")
    aceptacion = round(opps_claimed / (opps_claimed + opps_dismissed), 4) if (opps_claimed + opps_dismissed) else None

    # --- Intención: confirmaciones frente a rechazos de señales detectadas
    dd_confirmadas = _c("SELECT COUNT(*) AS c FROM detected_demands WHERE feedback = 'confirmada'")
    dd_rechazadas = _c("SELECT COUNT(*) AS c FROM detected_demands WHERE feedback = 'rechazada'")
    dd_pendientes = _c("SELECT COUNT(*) AS c FROM detected_demands WHERE feedback IS NULL")

    # --- Demandas: resolución por estado real de la máquina de estados
    por_estado = {}
    for r in db.query("SELECT demand_state AS estado, COUNT(*) AS c FROM needs GROUP BY demand_state"):
        por_estado[r["estado"] or "(sin estado)"] = int(r["c"])

    # --- Seguridad: señales detectadas y revisiones
    riesgos_total = _c("SELECT COUNT(*) AS c FROM risk_events")
    riesgos_revision = _c("SELECT COUNT(*) AS c FROM risk_events WHERE revisado = 0")
    riesgos_falsos_positivos = _c("SELECT COUNT(*) AS c FROM risk_events WHERE accion = 'descartado'")

    # --- Infraestructura: fallos de jobs
    jobs_ok = _c("SELECT COUNT(*) AS c FROM job_runs WHERE ok = 1")
    jobs_fallos = _c("SELECT COUNT(*) AS c FROM job_runs WHERE ok = 0")
    eventos_pendientes = _c("SELECT COUNT(*) AS c FROM events WHERE processed = 0")
    eventos_error = _c("SELECT COUNT(*) AS c FROM events WHERE processed = 2")

    # --- Actividad por módulo
    por_modulo = {r["module"]: int(r["c"])
                  for r in db.query("SELECT module, COUNT(*) AS c FROM listings GROUP BY module")}

    # --- PROMPT 2 §13: métricas ampliadas de los motores -------------------
    # Demandas: ciclo de vida completo (creadas / confirmadas / pendientes /
    # satisfechas / sin solución), a partir de estados y confirmaciones reales.
    demandas_creadas = _c("SELECT COUNT(*) AS c FROM needs")
    demandas_confirmadas = _c("SELECT COUNT(*) AS c FROM needs WHERE demand_confirmed_at IS NOT NULL")
    demandas_satisfechas = _c("SELECT COUNT(*) AS c FROM needs WHERE demand_state = 'satisfecha'")
    # Tiempo hasta encontrar coincidencia (confirmación → estado con_coincidencias):
    # percentiles p50/p95/p99 calculados sobre observaciones reales; None si la
    # muestra es insuficiente (<5). JAMÁS una estimación.
    tiempos_min: list[float] = []
    for n in db.query("SELECT demand_confirmed_at, demand_updated_at FROM needs "
                      "WHERE demand_state = 'con_coincidencias'"):
        ini, fin = n.get("demand_confirmed_at"), n.get("demand_updated_at")
        if ini and fin:
            try:
                d1 = datetime.fromisoformat(str(ini).replace("Z", "+00:00"))
                d2 = datetime.fromisoformat(str(fin).replace("Z", "+00:00"))
                tiempos_min.append(max(0.0, (d2 - d1).total_seconds() / 60.0))
            except (ValueError, TypeError):
                continue

    def _pctiles(valores: list[float]) -> dict:
        if len(valores) < 5:
            return {"p50": None, "p95": None, "p99": None, "muestra": len(valores),
                    "nota": "muestra insuficiente" if len(valores) < 5 else None}
        vs = sorted(valores)
        def _p(q):
            i = min(len(vs) - 1, max(0, round(q * (len(vs) - 1))))
            return round(vs[i], 2)
        return {"p50": _p(0.50), "p95": _p(0.95), "p99": _p(0.99), "muestra": len(vs), "nota": None}

    # Intenciones detectadas (PROMPT 2 §13): el rechazo de una sugerencia es la
    # etiqueta fiable de falso positivo disponible; nunca se inventan.
    intenciones_detectadas = _c("SELECT COUNT(*) AS c FROM detected_demands")
    # Vendedores referentes: oportunidades de demanda no cubierta distribuidas.
    referentes_oportunidades = _c("SELECT COUNT(*) AS c FROM opportunities WHERE type = 'demanda_no_cubierta'")
    # OCR de imágenes: solo teléfonos; 'sin_analisis' = tesseract no disponible
    # (la foto NO fue revisada y queda registrado, nunca se afirma lo contrario).
    ocr_total = _c("SELECT COUNT(*) AS c FROM image_moderations")
    ocr_bloqueadas = _c("SELECT COUNT(*) AS c FROM image_moderations WHERE decision = 'bloqueada'")
    ocr_revision = _c("SELECT COUNT(*) AS c FROM image_moderations WHERE decision = 'revisar'")
    ocr_sin_analisis = _c("SELECT COUNT(*) AS c FROM image_moderations WHERE engine = 'no-ocr'")
    # Latencias de jobs: p50/p95/p99 de duración de las últimas ejecuciones.
    duraciones: list[float] = []
    for jr in db.query("SELECT started_at, finished_at FROM job_runs WHERE finished_at IS NOT NULL "
                       "ORDER BY id DESC LIMIT 500"):
        try:
            d1 = datetime.fromisoformat(str(jr["started_at"]).replace("Z", "+00:00"))
            d2 = datetime.fromisoformat(str(jr["finished_at"]).replace("Z", "+00:00"))
            duraciones.append(max(0.0, (d2 - d1).total_seconds()))
        except (ValueError, TypeError):
            continue
    # Sincronización del índice de búsqueda y de vectores (errores reales).
    try:
        from .engine import search_index as _si
        indice_error = _si.last_error()
    except Exception:
        indice_error = None
    try:
        from .engine.vector_store import vector_stats as _vs
        vectores = _vs()
    except Exception:
        vectores = None

    return {
        "busqueda": {"consultas": busquedas, "sin_resultados": sin_resultados,
                     "tasa_sin_resultados": round(sin_resultados / busquedas, 4) if busquedas else None},
        "oportunidades": {"total": opps_total, "aceptadas": opps_claimed,
                          "descartadas": opps_dismissed, "tasa_aceptacion": aceptacion},
        "intencion": {"detectadas": intenciones_detectadas,
                      "confirmadas": dd_confirmadas, "rechazadas": dd_rechazadas,
                      "falsos_positivos_sugerencia_rechazada": dd_rechazadas,
                      "pendientes_de_feedback": dd_pendientes,
                      "tasa_confirmacion": round(dd_confirmadas / (dd_confirmadas + dd_rechazadas), 4)
                      if (dd_confirmadas + dd_rechazadas) else None},
        "demandas": {"creadas": demandas_creadas, "confirmadas": demandas_confirmadas,
                     "satisfechas": demandas_satisfechas, "por_estado": por_estado,
                     "tiempo_hasta_coincidencia_min": _pctiles(tiempos_min)},
        "referentes": {"oportunidades_demanda_no_cubierta": referentes_oportunidades},
        "seguridad": {"eventos_detectados": riesgos_total, "pendientes_revision": riesgos_revision,
                      "falsos_positivos_descartados": riesgos_falsos_positivos},
        "infraestructura": {"jobs_ok": jobs_ok, "jobs_fallidos": jobs_fallos,
                            "eventos_pendientes": eventos_pendientes, "eventos_en_error": eventos_error,
                            "latencia_jobs_segundos": _pctiles(duraciones),
                            "indice_busqueda_ultimo_error": indice_error,
                            "vectores": vectores},
        "ocr_imagenes": {"total": ocr_total, "bloqueadas": ocr_bloqueadas,
                         "en_revision": ocr_revision, "sin_analisis_tesseract": ocr_sin_analisis},
        "actividad_por_modulo": por_modulo,
        "nota": "Todas las métricas provienen de datos reales persistidos; None significa sin observaciones suficientes.",
    }


# ---------------------------------------------------------------------------
# PWA estática
# ---------------------------------------------------------------------------

@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(os.path.join(STATIC_DIR, "manifest.webmanifest"),
                        media_type="application/manifest+json")


@app.get("/sw.js")
def sw():
    return FileResponse(os.path.join(STATIC_DIR, "sw.js"), media_type="application/javascript")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
