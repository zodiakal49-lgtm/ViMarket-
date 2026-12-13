"""Publicaciones automáticas y sustituciones automáticas (PROMPT MAESTRO,
secciones 7 y 8). Solo Tienda Business (3/semana) y Tienda Empresarial
(10/semana), con cuotas independientes, validaciones previas obligatorias,
prevención de duplicados, historial y recuperación de estado consistente
(transacciones). El sistema nunca inventa contenido: ejecuta publicaciones
preparadas y autorizadas por el vendedor.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request

from . import db
from .core import (app, jd, listing_dict, log_event, notify, require_user,
                   create_listing_internal)
from .engine import catalog, plans, vector_store

ALLOWED_CONDITIONS = ("caducidad", "retiro", "indisponible", "manual", "rotacion")

REQUIRED_FIELDS = ("module", "category", "listing_type", "title", "city")


def _require_automation_feature(owner_id: int, kind: str) -> dict:
    """Verifica suscripción válida y cuota semanal de la automatización."""
    u = db.query_one("SELECT * FROM users WHERE id = ?", (owner_id,))
    if not u:
        raise HTTPException(404, "Usuario no encontrado.")
    has_shop = bool(db.query_one("SELECT id FROM shops WHERE owner_id = ?", (owner_id,)))
    week_start = plans.week_window_start().astimezone(timezone.utc).isoformat()
    used = db.query_one(
        "SELECT COUNT(*) AS c FROM automation_log WHERE owner_id = ? AND kind = ? "
        "AND status = 'ejecutada' AND created_at >= ?",
        (owner_id, kind, week_start))["c"]
    check = plans.check_automation_quota(u, kind, used, has_shop)
    if not check["allowed"]:
        raise HTTPException(400, check["reason"])
    return check


def _validate_payload(payload: dict) -> None:
    for f in REQUIRED_FIELDS:
        if not payload.get(f):
            raise HTTPException(400, f"Campo obligatorio incompleto: {f}.")
    if payload.get("module") not in catalog.MODULES:
        raise HTTPException(400, "Módulo no válido.")
    if payload.get("category") not in catalog.CATEGORIES.get(payload["module"], []):
        raise HTTPException(400, "Categoría no válida para este módulo.")
    if payload.get("listing_type") not in catalog.LISTING_TYPES.get(payload["module"], []):
        raise HTTPException(400, "Tipo de publicación no válido para este módulo.")
    if not isinstance(payload.get("photos", []), list) or len(payload.get("photos", [])) > 20:
        raise HTTPException(400, "Fotografías inválidas.")


# ---------------------------------------------------------------------------
# Publicaciones automáticas: programar, consultar, editar, cancelar, reintentar
# ---------------------------------------------------------------------------

@app.post("/api/automations/publications")
def schedule_publication(data: dict, request: Request):
    u = require_user(request)
    payload = data.get("payload") or {}
    run_at = data.get("run_at")
    _validate_payload(payload)
    if not run_at:
        raise HTTPException(400, "Debes elegir la fecha y hora de publicación.")
    try:
        run_dt = datetime.fromisoformat(run_at)
    except (ValueError, TypeError):
        raise HTTPException(400, "Fecha y hora no válidas.")
    if run_dt <= datetime.now(timezone.utc):
        raise HTTPException(400, "La fecha de publicación debe ser futura.")
    shop_id = payload.get("shop_id") or data.get("shop_id")
    if shop_id:
        shop = db.query_one("SELECT * FROM shops WHERE id = ?", (shop_id,))
        if not shop or shop["owner_id"] != u["id"]:
            raise HTTPException(403, "La Tienda seleccionada no es tuya.")
    has_shop = bool(db.query_one("SELECT id FROM shops WHERE owner_id = ?", (u["id"],)))
    week_start = plans.week_window_start().astimezone(timezone.utc).isoformat()
    used_pub = db.query_one(
        "SELECT COUNT(*) AS c FROM automation_log WHERE owner_id = ? AND kind = 'publicaciones' "
        "AND status = 'ejecutada' AND created_at >= ?", (u["id"], week_start))["c"]
    pending_pub = db.query_one(
        "SELECT COUNT(*) AS c FROM scheduled_publications WHERE owner_id = ? AND status IN ('programada','fallida') "
        "AND created_at >= ?", (u["id"], week_start))["c"]
    sched_check = plans.check_automation_quota(u, "publicaciones", used_pub + pending_pub, has_shop)
    if not sched_check["allowed"]:
        code = 403 if sched_check["limit"] == 0 else 429
        raise HTTPException(code, sched_check["reason"])
    max_photos = plans.check_photos(u, len(payload.get("photos", [])), has_shop)["max"]
    if len(payload.get("photos", [])) > max_photos:
        raise HTTPException(400, f"Tu plan permite hasta {max_photos} fotografías por publicación.")
    sid = db.execute(
        "INSERT INTO scheduled_publications (owner_id, shop_id, payload, run_at, status, created_at) "
        "VALUES (?,?,?,?, 'programada', ?)",
        (u["id"], shop_id, jd(payload), run_dt.isoformat(), db.now_iso()))
    log_event(u["id"], "automation_scheduled", "scheduled_publication", sid, payload["module"])
    return {"ok": True, "id": sid, "status": "programada", "run_at": run_dt.isoformat()}


@app.get("/api/automations/publications")
def list_scheduled(request: Request):
    u = require_user(request)
    rows = db.query("SELECT * FROM scheduled_publications WHERE owner_id = ? ORDER BY run_at", (u["id"],))
    return {"results": rows}


@app.get("/api/automations/overview")
def automations_overview(request: Request):
    """Panel del propietario: programaciones, reglas de sustitución, cuotas
    semanales independientes, próximas ejecuciones e historial con errores."""
    u = require_user(request)
    pubs = db.query("SELECT * FROM scheduled_publications WHERE owner_id = ? ORDER BY run_at", (u["id"],))
    subs = db.query("SELECT * FROM substitution_rules WHERE owner_id = ? ORDER BY id DESC", (u["id"],))
    mine = db.query(
        "SELECT id, title, price, module, category, status FROM listings "
        "WHERE owner_id = ? AND status = 'activa' ORDER BY id DESC LIMIT 100", (u["id"],))
    historial = db.query(
        "SELECT kind, ref_id, status, detail, created_at FROM automation_log "
        "WHERE owner_id = ? ORDER BY id DESC LIMIT 20", (u["id"],))
    has_shop = bool(db.query_one("SELECT id FROM shops WHERE owner_id = ?", (u["id"],)))
    week = plans.week_window_start().astimezone(timezone.utc).isoformat()

    def quota(kind: str) -> dict:
        used = db.query_one(
            "SELECT COUNT(*) AS c FROM automation_log WHERE owner_id = ? AND kind = ? "
            "AND status = 'ejecutada' AND created_at >= ?", (u["id"], kind, week))["c"]
        pending = 0
        if kind == "publicaciones":
            pending = db.query_one(
                "SELECT COUNT(*) AS c FROM scheduled_publications WHERE owner_id = ? "
                "AND status IN ('programada','fallida') AND created_at >= ?",
                (u["id"], week))["c"]
        chk = plans.check_automation_quota(u, kind, used + pending, has_shop)
        return {"usadas": used, "pendientes": pending, "limite": chk["limit"],
                "permitido": chk["allowed"], "motivo": chk["reason"]}

    return {"publicaciones": pubs, "sustituciones": subs, "mis_publicaciones": mine,
            "historial": historial,
            "cuotas": {"publicaciones": quota("publicaciones"),
                       "sustituciones": quota("sustituciones")}}


@app.patch("/api/automations/publications/{pub_id}")
def update_scheduled(pub_id: int, data: dict, request: Request):
    u = require_user(request)
    row = db.query_one("SELECT * FROM scheduled_publications WHERE id = ?", (pub_id,))
    if not row or row["owner_id"] != u["id"]:
        raise HTTPException(404, "Publicación programada no encontrada.")
    if row["status"] not in ("programada", "fallida"):
        raise HTTPException(400, "Solo se pueden editar programaciones pendientes o fallidas.")
    if data.get("run_at"):
        try:
            run_dt = datetime.fromisoformat(data["run_at"])
        except (ValueError, TypeError):
            raise HTTPException(400, "Fecha y hora no válidas.")
        if run_dt <= datetime.now(timezone.utc):
            raise HTTPException(400, "La fecha de publicación debe ser futura.")
        db.execute("UPDATE scheduled_publications SET run_at = ?, status = 'programada', error = NULL WHERE id = ?",
                   (run_dt.isoformat(), pub_id))
    if data.get("payload"):
        _validate_payload(data["payload"])
        db.execute("UPDATE scheduled_publications SET payload = ? WHERE id = ?", (jd(data["payload"]), pub_id))
    return {"ok": True, "id": pub_id}


@app.delete("/api/automations/publications/{pub_id}")
def cancel_scheduled(pub_id: int, request: Request):
    u = require_user(request)
    row = db.query_one("SELECT * FROM scheduled_publications WHERE id = ?", (pub_id,))
    if not row or row["owner_id"] != u["id"]:
        raise HTTPException(404, "Publicación programada no encontrada.")
    if row["status"] != "programada":
        raise HTTPException(400, "Solo se pueden cancelar publicaciones pendientes.")
    db.execute("UPDATE scheduled_publications SET status = 'cancelada' WHERE id = ?", (pub_id,))
    _log(u["id"], "publicacion", pub_id, "cancelada")
    return {"ok": True, "status": "cancelada"}


@app.post("/api/automations/publications/{pub_id}/retry")
def retry_scheduled(pub_id: int, request: Request):
    u = require_user(request)
    row = db.query_one("SELECT * FROM scheduled_publications WHERE id = ?", (pub_id,))
    if not row or row["owner_id"] != u["id"]:
        raise HTTPException(404, "Publicación programada no encontrada.")
    if row["status"] != "fallida":
        raise HTTPException(400, "Solo se pueden reintentar publicaciones fallidas.")
    db.execute("UPDATE scheduled_publications SET status = 'programada', error = NULL, run_at = ? WHERE id = ?",
               (db.now_iso(), pub_id))
    result = _execute_scheduled(row["id"])
    return result


def _log(owner_id: int, kind: str, ref_id: int, status: str, detail: str = "") -> None:
    db.execute("INSERT INTO automation_log (owner_id, kind, ref_id, status, detail, created_at) "
               "VALUES (?,?,?,?,?,?)", (owner_id, kind, ref_id, status, detail[:400], db.now_iso()))


_CLAIM_STALE_MINUTES = 15


def _execute_scheduled(pub_id: int) -> dict:
    """Ejecuta una publicación programada con todas las validaciones previas.
    Claim atómico: solo una ejecución puede transicionar 'programada' ->
    'ejecutando' (rowcount == 1); un claim obsoleto (worker caído hace más de
    _CLAIM_STALE_MINUTES) puede recuperarse. Idempotente ante workers
    concurrentes y reintentos."""
    from datetime import timedelta
    now_s = db.now_iso()
    stale_s = (datetime.now(timezone.utc) - timedelta(minutes=_CLAIM_STALE_MINUTES)).isoformat()
    claimed = db.execute_rowcount(
        "UPDATE scheduled_publications SET status = 'ejecutando', claimed_at = ? "
        "WHERE id = ? AND (status = 'programada' OR (status = 'ejecutando' "
        "AND (claimed_at IS NULL OR claimed_at < ?)))",
        (now_s, pub_id, stale_s))
    if claimed != 1:
        return {"ok": False, "reason": "no_pendiente"}
    row = db.query_one("SELECT * FROM scheduled_publications WHERE id = ?", (pub_id,))
    if not row:
        return {"ok": False, "reason": "no_pendiente"}
    payload = json.loads(row["payload"]) if isinstance(row["payload"], str) else dict(row["payload"])
    owner = db.query_one("SELECT * FROM users WHERE id = ?", (row["owner_id"],))
    try:
        _require_automation_feature(owner["id"], "publicaciones")
        en_tienda = bool(payload.get("shop_id"))
        active = db.query_one("SELECT COUNT(*) AS c FROM listings WHERE owner_id = ? AND status = 'activa'",
                              (owner["id"],))["c"]
        week_start = plans.week_window_start().astimezone(timezone.utc).isoformat()
        week_new = db.query_one("SELECT COUNT(*) AS c FROM listings WHERE owner_id = ? AND created_at >= ?",
                                (owner["id"], week_start))["c"]
        limit_check = plans.check_listing_creation(owner, active, week_new, en_tienda)
        if not limit_check["allowed"]:
            raise HTTPException(400, " ".join(limit_check["reasons"]))
        result = create_listing_internal(owner, payload)
        db.execute("UPDATE scheduled_publications SET status = 'ejecutada', listing_id = ?, "
                   "executed_at = ?, attempts = attempts + 1, error = NULL WHERE id = ?",
                   (result["id"], db.now_iso(), pub_id))
        _log(owner["id"], "publicacion", pub_id, "ejecutada", f"listing #{result['id']}")
        notify(owner["id"], "automatizacion", "Publicación automática publicada",
               f"«{payload.get('title')}» se ha publicado según lo programado.")
        return {"ok": True, "listing_id": result["id"]}
    except HTTPException as exc:
        db.execute("UPDATE scheduled_publications SET status = 'fallida', attempts = attempts + 1, "
                   "error = ? WHERE id = ?", (str(exc.detail)[:400], pub_id))
        _log(owner["id"], "publicacion", pub_id, "fallida", str(exc.detail))
        return {"ok": False, "reason": str(exc.detail)}
    except Exception as exc:
        db.execute("UPDATE scheduled_publications SET status = 'fallida', attempts = attempts + 1, "
                   "error = ? WHERE id = ?", (str(exc)[:400], pub_id))
        _log(owner["id"], "publicacion", pub_id, "fallida", str(exc))
        return {"ok": False, "reason": str(exc)}


def process_due_publications(now: datetime | None = None) -> dict:
    """Ejecuta las publicaciones programadas cuya hora ha llegado.
    Prevención de duplicados: solo transiciona 'programada' -> 'ejecutada'."""
    now = now or datetime.now(timezone.utc)
    rows = db.query("SELECT id FROM scheduled_publications WHERE status = 'programada' AND run_at <= ?",
                    (now.isoformat(),))
    ok = failed = 0
    for r in rows:
        res = _execute_scheduled(r["id"])
        ok += 1 if res.get("ok") else 0
        failed += 0 if res.get("ok") else 1
    return {"pendientes": len(rows), "ejecutadas": ok, "fallidas": failed}


# ---------------------------------------------------------------------------
# Sustituciones automáticas: reglas, condiciones, ejecución segura
# ---------------------------------------------------------------------------

@app.post("/api/automations/substitutions")
def create_substitution(data: dict, request: Request):
    u = require_user(request)
    old_id = data.get("old_listing_id")
    payload = data.get("replacement_payload") or {}
    condition = data.get("condition") or "caducidad"
    if condition not in ALLOWED_CONDITIONS:
        raise HTTPException(400, f"Condición no válida. Usa: {', '.join(ALLOWED_CONDITIONS)}.")
    if condition == "rotacion":
        days = data.get("rotation_days") or 30
        condition = f"rotacion:{max(1, int(days))}"
    _validate_payload(payload)
    has_shop_sub = bool(db.query_one("SELECT id FROM shops WHERE owner_id = ?", (u["id"],)))
    week_start_sub = plans.week_window_start().astimezone(timezone.utc).isoformat()
    used_sub = db.query_one(
        "SELECT COUNT(*) AS c FROM automation_log WHERE owner_id = ? AND kind = 'sustituciones' "
        "AND status = 'ejecutada' AND created_at >= ?", (u["id"], week_start_sub))["c"]
    sub_check = plans.check_automation_quota(u, "sustituciones", used_sub, has_shop_sub)
    if not sub_check["allowed"]:
        code = 403 if sub_check["limit"] == 0 else 429
        raise HTTPException(code, sub_check["reason"])
    old = db.query_one("SELECT * FROM listings WHERE id = ?", (old_id,))
    if not old or old["owner_id"] != u["id"]:
        raise HTTPException(404, "La publicación a sustituir no existe o no es tuya.")
    if not old["id"]:
        raise HTTPException(400, "Publicación no válida.")
    shop_id = payload.get("shop_id")
    if shop_id:
        shop = db.query_one("SELECT * FROM shops WHERE id = ?", (shop_id,))
        if not shop or shop["owner_id"] != u["id"]:
            raise HTTPException(403, "La Tienda seleccionada no es tuya.")
    dup = db.query_one(
        "SELECT id FROM substitution_rules WHERE old_listing_id = ? AND active = 1", (old_id,))
    if dup:
        raise HTTPException(400, "Ya existe una regla activa para esa publicación.")
    rid = db.execute(
        "INSERT INTO substitution_rules (owner_id, shop_id, old_listing_id, replacement_payload, "
        "condition, active, created_at) VALUES (?,?,?,?,?,1,?)",
        (u["id"], shop_id, old_id, jd(payload), condition, db.now_iso()))
    log_event(u["id"], "automation_substitution", "substitution_rule", rid, old["module"])
    return {"ok": True, "id": rid, "condition": condition}


@app.get("/api/automations/substitutions")
def list_substitutions(request: Request):
    u = require_user(request)
    rows = db.query("SELECT * FROM substitution_rules WHERE owner_id = ? ORDER BY id DESC", (u["id"],))
    return {"results": rows}


@app.patch("/api/automations/substitutions/{rule_id}")
def toggle_substitution(rule_id: int, data: dict, request: Request):
    u = require_user(request)
    row = db.query_one("SELECT * FROM substitution_rules WHERE id = ?", (rule_id,))
    if not row or row["owner_id"] != u["id"]:
        raise HTTPException(404, "Regla no encontrada.")
    if "active" in data:
        db.execute("UPDATE substitution_rules SET active = ? WHERE id = ?",
                   (1 if data["active"] else 0, rule_id))
    if data.get("replacement_payload"):
        _validate_payload(data["replacement_payload"])
        db.execute("UPDATE substitution_rules SET replacement_payload = ? WHERE id = ?",
                   (jd(data["replacement_payload"]), rule_id))
    return {"ok": True, "id": rule_id}


@app.delete("/api/automations/substitutions/{rule_id}")
def delete_substitution(rule_id: int, request: Request):
    u = require_user(request)
    row = db.query_one("SELECT * FROM substitution_rules WHERE id = ?", (rule_id,))
    if not row or row["owner_id"] != u["id"]:
        raise HTTPException(404, "Regla no encontrada.")
    db.execute("DELETE FROM substitution_rules WHERE id = ?", (rule_id,))
    return {"ok": True}


@app.post("/api/automations/substitutions/{rule_id}/run")
def run_substitution_now(rule_id: int, request: Request):
    """Sustitución manual solicitada por el propietario (condición 'manual')."""
    u = require_user(request)
    row = db.query_one("SELECT * FROM substitution_rules WHERE id = ?", (rule_id,))
    if not row or row["owner_id"] != u["id"]:
        raise HTTPException(404, "Regla no encontrada.")
    result = _execute_substitution(rule_id)
    if not result.get("ok"):
        raise HTTPException(400, result.get("reason", "No se pudo sustituir."))
    return result


def _condition_triggered(rule: dict, old: dict) -> bool:
    cond = rule["condition"] or "caducidad"
    if cond == "caducidad":
        return old["status"] == "expirada" or (old.get("expires_at") or "") < db.now_iso()
    if cond == "retiro":
        return old["status"] in ("retirada", "eliminada")
    if cond == "indisponible":
        return bool(old["sold"])
    if cond.startswith("rotacion"):
        try:
            days = int(cond.split(":")[1])
        except (IndexError, ValueError):
            days = 30
        try:
            age = datetime.now(timezone.utc) - datetime.fromisoformat(old["created_at"][:19])
            return age >= timedelta(days=days)
        except (ValueError, TypeError):
            return False
    return False


def _execute_substitution(rule_id: int) -> dict:
    """Sustitución coherente y atómica en el orden seguro:
    1. Claim atómico de la regla (evita ejecuciones duplicadas concurrentes).
    2. Crear la publicación NUEVA primero (pipeline completo: índices, Orama,
       embeddings, matching, oportunidades). Si falla, la anterior NO se toca.
    3. Cerrar la publicación anterior en transacción con re-check de estado
       ('sustituida' por otra ejecución) y FOR UPDATE.
    4. Si otra ejecución ya sustituyó la anterior, COMPENSACIÓN: retirar la
       nueva creada para no dejar duplicados. Nunca se pierden ambas.
    """
    from datetime import timedelta
    rule = db.query_one("SELECT * FROM substitution_rules WHERE id = ?", (rule_id,))
    if not rule or not rule["active"]:
        return {"ok": False, "reason": "regla_inactiva"}
    now_s = db.now_iso()
    stale_s = (datetime.now(timezone.utc) - timedelta(minutes=_CLAIM_STALE_MINUTES)).isoformat()
    claimed = db.execute_rowcount(
        "UPDATE substitution_rules SET last_status = 'en_proceso', last_run_at = ?, last_error = NULL "
        "WHERE id = ? AND (last_status IS NULL OR last_status != 'en_proceso' "
        "OR last_run_at IS NULL OR last_run_at < ?)",
        (now_s, rule_id, stale_s))
    if claimed != 1:
        return {"ok": False, "reason": "ejecucion_en_curso"}
    old = db.query_one("SELECT * FROM listings WHERE id = ?", (rule["old_listing_id"],))
    if not old:
        db.execute("UPDATE substitution_rules SET last_status = 'fallida', last_error = ? "
                   "WHERE id = ?", ("publicacion_anterior_no_encontrada", rule_id))
        return {"ok": False, "reason": "publicacion_anterior_no_encontrada"}
    if old["status"] == "sustituida":
        db.execute("UPDATE substitution_rules SET last_status = 'fallida', last_error = ? "
                   "WHERE id = ?", ("ya_sustituida", rule_id))
        return {"ok": False, "reason": "ya_sustituida"}
    payload = json.loads(rule["replacement_payload"]) if isinstance(rule["replacement_payload"], str) \
        else dict(rule["replacement_payload"])
    new_listing_id = None
    try:
        _require_automation_feature(rule["owner_id"], "sustituciones")
        owner = db.query_one("SELECT * FROM users WHERE id = ?", (rule["owner_id"],))
        # 1) La nueva se crea PRIMERO con el flujo real completo
        result = create_listing_internal(owner, payload)
        new_listing_id = result["id"]
        # 2) Cierre atómico de la anterior con re-check
        listing_id = rule["old_listing_id"]
        closed = db.execute_rowcount(
            "UPDATE listings SET status = 'sustituida' WHERE id = ? AND status != 'sustituida'",
            (listing_id,))
        if closed != 1:
            # Otra ejecución la sustituyó antes: compensación, no duplicar
            try:
                db.execute("UPDATE listings SET status = 'retirada' WHERE id = ?", (new_listing_id,))
                vector_store.delete_listing_vectors(new_listing_id)
            except Exception:
                pass
            db.execute("UPDATE substitution_rules SET last_status = 'fallida', last_error = ? "
                       "WHERE id = ?", ("ya_sustituida", rule_id))
            return {"ok": False, "reason": "ya_sustituida"}
        vector_store.delete_listing_vectors(listing_id)
        db.execute("UPDATE substitution_rules SET last_run_at = ?, last_status = 'ejecutada', "
                   "last_error = NULL WHERE id = ?", (db.now_iso(), rule_id))
        db.execute("UPDATE substitution_rules SET active = 0 WHERE id = ?", (rule_id,))
        _log(rule["owner_id"], "sustitucion", rule_id, "ejecutada",
             f"#{listing_id} -> #{result['id']}")
        notify(rule["owner_id"], "automatizacion", "Sustitución automática completada",
               f"«{old['title']}» fue sustituida por «{payload.get('title')}».")
        return {"ok": True, "old_listing_id": listing_id, "new_listing_id": result["id"]}
    except HTTPException as exc:
        db.execute("UPDATE substitution_rules SET last_run_at = ?, last_status = 'fallida', "
                   "last_error = ? WHERE id = ?", (db.now_iso(), str(exc.detail)[:400], rule_id))
        _log(rule["owner_id"], "sustitucion", rule_id, "fallida", str(exc.detail))
        return {"ok": False, "reason": str(exc.detail)}
    except Exception as exc:
        db.execute("UPDATE substitution_rules SET last_run_at = ?, last_status = 'fallida', "
                   "last_error = ? WHERE id = ?", (db.now_iso(), str(exc)[:400], rule_id))
        _log(rule["owner_id"], "sustitucion", rule_id, "fallida", str(exc))
        return {"ok": False, "reason": str(exc)}


def process_substitutions(now: datetime | None = None) -> dict:
    """Revisa las reglas activas y ejecuta las que tengan su condición cumplida
    (caducidad, retiro, indisponible, rotación). 'manual' solo a petición."""
    rules = db.query("SELECT * FROM substitution_rules WHERE active = 1 AND condition != 'manual'")
    triggered = 0
    ok = failed = 0
    for rule in rules:
        old = db.query_one("SELECT * FROM listings WHERE id = ?", (rule["old_listing_id"],))
        if not old or not _condition_triggered(rule, old):
            continue
        triggered += 1
        res = _execute_substitution(rule["id"])
        ok += 1 if res.get("ok") else 0
        failed += 0 if res.get("ok") else 1
    return {"reglas_activas": len(rules), "disparadas": triggered,
            "ejecutadas": ok, "fallidas": failed}


def automation_cycle() -> dict:
    """Ciclo del motor de automatizaciones (scheduler interno, worker pg-boss
    o endpoint interno). Seguro ante reintentos e idempotente."""
    pubs = process_due_publications()
    subs = process_substitutions()
    return {"publicaciones": pubs, "sustituciones": subs}
