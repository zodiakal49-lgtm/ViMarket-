"""Trabajos en segundo plano de ViMarket.

Fuente unica de la logica de los ciclos: los usan tanto el scheduler local
(APScheduler, run.py) como los endpoints internos /api/internal/jobs/*
llamados por el worker pg-boss (services/jobs-worker, requiere PostgreSQL).
Toda ejecucion queda registrada en la tabla job_runs (trazabilidad e
idempotencia ante reintentos).
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta, timezone


def run_job(name: str, fn) -> dict:
    """Ejecuta un trabajo con registro en job_runs: un fallo queda registrado
    (ok=0, error) y NO se propaga, para no detener el scheduler ni el resto de
    ciclos. Devuelve el resultado, o {"ok": False, "error": ...} ante fallo."""
    from app import db
    started = datetime.now(timezone.utc).isoformat()
    rid = db.execute(
        "INSERT INTO job_runs (job_name, started_at, ok) VALUES (?,?,0)", (name, started))
    try:
        result = fn()
        db.execute(
            "UPDATE job_runs SET finished_at = ?, ok = 1, result = ? WHERE id = ?",
            (datetime.now(timezone.utc).isoformat(), str(result)[:400], rid))
        return result if isinstance(result, dict) else {"ok": True}
    except Exception as exc:
        db.execute(
            "UPDATE job_runs SET finished_at = ?, ok = 0, error = ? WHERE id = ?",
            (datetime.now(timezone.utc).isoformat(), str(exc)[:400], rid))
        print(f"[jobs] error en {name}:", exc)
        return {"ok": False, "error": str(exc)[:200]}


def expiry_cycle() -> dict:
    """Marca como 'expirada' las publicaciones activas caducadas
    (VIMARKET_LISTING_DAYS) y caduca el SALDO DE BIENVENIDA vencido
    (DECISIÓN APROBADA: 50.000 FCFA al registrarse, 30 días; lo que quede
    sin usar expira). Idempotente: dos ejecuciones no doble-descuentan."""
    from app import db
    now = datetime.now(timezone.utc).isoformat()
    cur = db.query_one(
        "SELECT COUNT(*) AS c FROM listings WHERE status = 'activa' AND expires_at IS NOT NULL AND expires_at < ?",
        (now,))
    db.execute(
        "UPDATE listings SET status = 'expirada' WHERE status = 'activa' AND expires_at IS NOT NULL AND expires_at < ?",
        (now,))
    # Caducidad del saldo de bienvenida: baja el saldo EXACTAMENTE lo que
    # queda de bienvenida vencido (sin bajar de 0) y pone el tramo a 0.
    vencidos = db.query(
        "SELECT id FROM users WHERE "
        "(welcome_balance > 0 AND welcome_expires_at IS NOT NULL AND welcome_expires_at <= ?) "
        "OR (enterprise_bonus_balance > 0 AND enterprise_bonus_expires_at IS NOT NULL AND enterprise_bonus_expires_at <= ?)",
        (now, now))
    welcome_caducado = 0
    afectados = 0
    for v in vencidos:
        with db.atomic() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (v["id"],)).fetchone()
            if not row:
                continue
            fresh = dict(row)
            from app.engine import monetization
            before = monetization.wallet_components(fresh)
            expired = monetization.apply_welcome_expiry(fresh)
            restante = expired
            if restante <= 0:
                continue
            conn.execute(
                "UPDATE users SET balance = ?, normal_balance = ?, welcome_balance = ?, "
                "enterprise_bonus_balance = ? WHERE id = ?",
                (fresh["balance"], fresh["normal_balance"], fresh["welcome_balance"],
                 fresh["enterprise_bonus_balance"], v["id"]))
            welcome_expired = before["welcome"] - int(fresh["welcome_balance"] or 0)
            enterprise_expired = before["enterprise"] - int(fresh["enterprise_bonus_balance"] or 0)
            after_total = int(fresh["balance"] or 0)
            after_welcome = int(fresh["welcome_balance"] or 0)
            after_enterprise = int(fresh["enterprise_bonus_balance"] or 0)
            after_normal = int(fresh["normal_balance"] or 0)
            for tranche, amount in (("bienvenida", welcome_expired),
                                    ("Empresarial", enterprise_expired)):
                if amount <= 0:
                    continue
                conn.execute(
                    "INSERT INTO transactions (user_id, amount, concept, balance_after, "
                    "normal_after, welcome_after, enterprise_after, operation_id, kind, ts) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (v["id"], -amount, f"Caducidad del saldo promocional {tranche}",
                     after_total, after_normal, after_welcome, after_enterprise,
                     f"expiry:{v['id']}:{uuid.uuid4().hex}", "caducidad", now))
            welcome_caducado += restante
            welcome_caducado += restante
            afectados += 1
    return {"expiradas": cur["c"], "usuarios_bienvenida_caducado": afectados,
            "fcfa_bienvenida_caducado": welcome_caducado}


def reminder_cycle() -> dict:
    """Notifica a los vendedores 3 dias antes de que caduquen sus publicaciones activas."""
    from app import db
    from app.core import notify
    limit = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    rows = db.query(
        "SELECT id, owner_id, title FROM listings "
        "WHERE status = 'activa' AND expires_at IS NOT NULL AND expires_at < ? AND expires_at > ?",
        (limit, datetime.now(timezone.utc).isoformat()))
    sent = 0
    for row in rows:
        already = db.query_one(
            "SELECT id FROM notifications WHERE user_id = ? AND kind = 'caducidad' AND body LIKE ?",
            (row["owner_id"], f"%{row['id']}%"))
        if already:
            continue
        notify(row["owner_id"], "caducidad", "Tu publicacion caduca pronto",
               f"'{row['title']}' (#{row['id']}) caduca en menos de 3 dias. Renuevala para seguir vendiendo.")
        sent += 1
    return {"recordatorios_enviados": sent, "por_caducar": len(rows)}


def relation_engine_cycle() -> dict:
    """Motor de relaciones: oportunidades + recomendaciones ML, sin parar."""
    from app.commercial import opportunities_cycle
    result = opportunities_cycle()
    print("[motor-relaciones] ciclo:", result.get("opportunities_created"),
          "oportunidades creadas,", result.get("ml_recommendations_sent", 0), "recomendaciones ML")
    return result


def distribution_cycle() -> dict:
    """Distribucion de oportunidades (mismo motor, entrada dedicada para colas)."""
    return relation_engine_cycle()


def index_refresh_cycle() -> dict:
    """Refresco de indices de busqueda (Whoosh y Orama si esta disponible)."""
    from app.core import _ensure_index
    _ensure_index(force=True)
    return {"ok": True, "indices": "refrescados"}


def reembed_cycle() -> dict:
    """Precalcula los 3 vectores semanticos de las publicaciones activas.

    Con proveedor externo configurado llama de verdad al servicio de embeddings
    y deja los vectores cacheados; con fallback hashing los vectores se
    calculan localmente. El precio nunca entra en los textos.
    """
    from app import db
    from app.engine import semantic, embedding_provider, vector_store
    rows = db.query(
        "SELECT id, title, description, tags, category, module FROM listings WHERE status = 'activa'")
    processed = 0
    for row in rows:
        tags = json.loads(row["tags"] or "[]") if isinstance(row["tags"], str) else (row["tags"] or [])
        listing = {"title": row["title"], "description": row["description"] or "",
                   "tags": tags, "category": row["category"] or "",
                   "module": row["module"] or ""}
        semantic.listing_views(listing)
        processed += 1
    reindex = vector_store.reindex_stale(limit=50) if vector_store.pg_available() else {"backend": "sqlite", "reindexadas": 0}
    return {"publicaciones": processed,
            "proveedor": embedding_provider.space_id(),
            "vectores_por_publicacion": 3,
            "reindexacion": reindex}


def orphan_cleanup_cycle() -> dict:
    """Elimina archivos de imagen que ninguna publicacion referencia (huerfanos).

    Seguro: conserva claves referenciadas y da 24 horas a cargas en curso para
    completar su asociación antes de considerarlas huérfanas."""
    from app import db, storage
    referenced: set[str] = set()
    for row in db.query("SELECT photos FROM listings"):
        try:
            photos = row.get("photos", "[]")
            if isinstance(photos, str):
                photos = json.loads(photos or "[]")
            if not isinstance(photos, list):
                continue
            for url in photos:
                key = storage.key_from_reference(str(url))
                if key:
                    referenced.add(key)
        except (ValueError, TypeError):
            continue
    for row in db.query("SELECT content_url FROM banners WHERE content_url IS NOT NULL"):
        key = storage.key_from_reference(str(row["content_url"]))
        if key:
            referenced.add(key)
    removed = 0
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    for item in storage.list_objects():
        key, modified = item["key"], item["modified"]
        if modified is None:
            continue
        if modified.tzinfo is None:
            modified = modified.replace(tzinfo=timezone.utc)
        if key not in referenced and modified < cutoff and storage.delete_object(key):
            removed += 1
    return {"huerfanos_eliminados": removed, "referenciados": len(referenced)}


def automation_cycle_entry() -> dict:
    from app.automations import automation_cycle
    return automation_cycle()


# ------------------------------------------------------------------
# §13 Arquitectura de eventos: consumo IDEMPOTENTE de la cola persistida
#
# La tabla `events` es el outbox persistente. Cada ciclo consume SOLO los
# eventos nuevos por marca de agua (system_state['events_last_id']); los
# fallidos quedan en dead-letter (processed=2 + process_error) y se
# reintentan al ciclo siguiente (recuperación, §6). Todo consumidor es
# idempotente: entregar un trabajo dos veces NUNCA duplica efectos
# (notificaciones guardadas por dedupe, estados fijados de forma idempotente).
# ------------------------------------------------------------------

_EVENTS_BATCH = 500


def _watermark() -> int:
    from app import db
    row = db.query_one("SELECT value FROM system_state WHERE key = 'events_last_id'")
    try:
        return int(row["value"]) if row else 0
    except (TypeError, ValueError):
        return 0


def _set_watermark(v: int) -> None:
    from app import db
    if db.backend() == "postgres":
        db.execute(
            "INSERT INTO system_state (key, value, updated_at) VALUES ('events_last_id', ?, ?) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at",
            (str(v), db.now_iso()))
    else:
        db.execute(
            "INSERT OR REPLACE INTO system_state (key, value, updated_at) VALUES ('events_last_id', ?, ?)",
            (str(v), db.now_iso()))


def _procesar_evento(ev: dict) -> None:
    """Procesa UN evento según su tipo. Idempotente: si se re-entrega, el
    efecto es el mismo (upserts/estados/dedupe, sin duplicados)."""
    from app import db
    from app.engine import matching
    tipo = ev.get("event_type")
    uid = ev.get("user_id")

    if tipo in ("need_created", "need_confirmed") and ev.get("target_id"):
        # Garantiza estado de demanda coherente (la creación ya evalúa; este
        # consumo es la red de seguridad de eventos perdidos). Idempotente.
        from app.core import need_dict, listing_dict, _evaluar_demanda, _actualizar_estado_demanda
        need = db.query_one("SELECT * FROM needs WHERE id = ?", (ev["target_id"],))
        if need and not (need.get("demand_state") or "").startswith(("cancelada", "satisfecha", "caducada", "pausada")):
            mapa = {"con_coincidencias": "con_coincidencias", "con_alternativas": "con_alternativas",
                    "no_resuelta": "no_resuelta"}
            resultado = _evaluar_demanda(need)
            if (need.get("demand_state") or "pendiente_confirmacion") in ("pendiente_confirmacion", "confirmada", "en_busqueda"):
                _actualizar_estado_demanda(need["id"], mapa.get(resultado["estado"], "en_busqueda"))

    elif tipo in ("publish", "listing_created", "listing_updated", "price_changed") and ev.get("target_id"):
        # BÚSQUEDA INVERSA (§5.3): nueva oferta frente a demandas registradas.
        # Idempotente: la notificación solo se inserta la primera vez (dedupe
        # por publicación+comprador en el cuerpo del aviso).
        from app.core import need_dict, listing_dict, notify
        listing = db.query_one("SELECT * FROM listings WHERE id = ?", (ev["target_id"],))
        if listing:
            ldict = listing_dict(listing)
            needs = db.query(
                "SELECT * FROM needs WHERE module = ? AND status IN ('activa','confirmada') "
                "AND (demand_state IN ('confirmada','en_busqueda','con_coincidencias','con_alternativas','no_resuelta','pendiente_confirmacion')) "
                "AND owner_id != ?",
                (listing["module"], listing["owner_id"]))
            matches = matching.match_listing_to_needs(ldict, [need_dict(n) for n in needs], limit=10)
            for m in matches:
                buyer = m.need
                dedupe_body = f"oferta #{listing['id']} para tu necesidad #{buyer.get('id')}"
                ya = db.query_one(
                    "SELECT id FROM notifications WHERE user_id = ? AND body LIKE ?",
                    (buyer.get("owner_id"), dedupe_body + "%"))
                if ya:
                    continue
                notify(buyer.get("owner_id"), "nueva_coincidencia", "Nueva oferta compatible con tu necesidad",
                       dedupe_body + f" — «{listing['title']}», compatibilidad {int(m.score*100)}%")

    elif tipo == "search" and uid:
        # Señal de intención: re-evalúa y persiste (upsert idempotente) la
        # demanda detectada del usuario. NUNCA genera leads por sí sola.
        from app.core import _detectar_demanda_intencionada
        user = db.query_one("SELECT * FROM users WHERE id = ?", (uid,))
        if user:
            _detectar_demanda_intencionada(user)


def events_cycle() -> dict:
    """Consume eventos nuevos (marca de agua) + reintenta dead-letter.
    Idempotente: dos ejecuciones seguidas no duplican ningún efecto."""
    from app import db
    # 1) Recuperación: reintenta (una vez por ciclo) los eventos en error
    fallidos = db.query("SELECT * FROM events WHERE processed = 2 ORDER BY id LIMIT 50")
    recuperados = 0
    for ev in fallidos:
        try:
            _procesar_evento(dict(ev))
            db.execute("UPDATE events SET processed = 1, process_error = NULL WHERE id = ?", (ev["id"],))
            recuperados += 1
        except Exception as exc:
            db.execute("UPDATE events SET process_error = ? WHERE id = ?", (str(exc)[:200], ev["id"]))

    # 2) Consumo nuevo por marca de agua
    wm = _watermark()
    nuevos = db.query("SELECT * FROM events WHERE id > ? ORDER BY id LIMIT ?", (wm, _EVENTS_BATCH))
    procesados, errores = 0, 0
    max_id = wm
    for ev in nuevos:
        max_id = max(max_id, ev["id"])
        if ev.get("processed") == 1:
            continue
        try:
            _procesar_evento(dict(ev))
            db.execute("UPDATE events SET processed = 1 WHERE id = ?", (ev["id"],))
            procesados += 1
        except Exception as exc:
            db.execute("UPDATE events SET processed = 2, process_error = ? WHERE id = ?",
                       (str(exc)[:200], ev["id"]))
            errores += 1
    if max_id > wm:
        _set_watermark(max_id)
    return {"procesados": procesados, "errores": errores, "recuperados": recuperados,
            "marca_agua": max_id}


def demand_cycle() -> dict:
    """Trabajo continuo de la demanda (§6): reevalúa necesidades activas
    confirmadas/en búsqueda, caduca las vencidas y avisa al comprador cuando
    su demanda pasa a estar cubierta. Idempotente (estados y dedupe)."""
    from app import db
    from app.core import need_dict, listing_dict, notify, _evaluar_demanda, _actualizar_estado_demanda
    now = datetime.now(timezone.utc).isoformat()
    # 1) Caducidad de necesidades vencidas (vigencia §5.1)
    db.execute(
        "UPDATE needs SET demand_state = 'caducada', demand_updated_at = ? "
        "WHERE expires_at IS NOT NULL AND expires_at < ? "
        "AND demand_state NOT IN ('cancelada','satisfecha','caducada')", (now, now))
    # 2) Reevaluación continua de necesidades vivas (incluidas las que estaban
    # con_coincidencias: si la oferta compatible se vende, se retira o caduca,
    # el estado BAJA de nuevo — la máquina de estados refleja la situación real
    # y no conserva estados optimistas obsoletos, PROMPT 2 §5.3).
    vivas = db.query(
        "SELECT * FROM needs WHERE demand_state IN ('confirmada','en_busqueda',"
        "'con_coincidencias','con_alternativas','no_resuelta')")
    mapa = {"con_coincidencias": "con_coincidencias", "con_alternativas": "con_alternativas",
            "no_resuelta": "no_resuelta"}
    reevaluadas = cubiertas = 0
    for n in vivas:
        previo = n.get("demand_state")
        resultado = _evaluar_demanda(n)
        nuevo = mapa.get(resultado["estado"], "en_busqueda")
        if nuevo != previo:
            _actualizar_estado_demanda(n["id"], nuevo)
            reevaluadas += 1
            # El comprador recibe la buena noticia cuando su demanda se CUBRE
            if previo in ("no_resuelta", "en_busqueda", "confirmada") and nuevo in ("con_coincidencias", "con_alternativas"):
                dedupe_body = f"tu necesidad #{n['id']} ya tiene ofertas compatibles"
                ya = db.query_one("SELECT id FROM notifications WHERE user_id = ? AND body = ?",
                                  (n["owner_id"], dedupe_body))
                if not ya:
                    notify(n["owner_id"], "demanda_cubierta", "Tu necesidad ya tiene ofertas",
                           dedupe_body + ". Revisa las coincidencias en tu panel.")
                    cubiertas += 1
    return {"reevaluadas": reevaluadas, "avisos_cubierta": cubiertas, "vivas": len(vivas)}


def risk_cycle() -> dict:
    """Motor transversal de seguridad (§9): ejecuta los detectores preventivos
    y persiste eventos de riesgo (idempotentes por dedupe_key semanal).
    NUNCA sanciona: propone; la decisión es de revisión administrativa."""
    from app import db
    from app.engine import risk
    listings = db.query("SELECT * FROM listings")
    users = db.query("SELECT * FROM users")
    shops = db.query("SELECT * FROM shops")
    senales_por_usuario: dict[int, list] = {}

    duplicados = risk.detect_duplicate_listings([dict(r) for r in listings])
    for par in duplicados:
        for lado in (par["a"], par["b"]):
            uid = lado.get("owner_id")
            if uid:
                senales_por_usuario.setdefault(uid, []).append("publicacion_duplicada")
                risk.upsert_risk_event(
                    uid, "publicacion_duplicada", ["publicacion_duplicada"],
                    f"Similitud {par['similitud']}% con publicación #{par['b']['id'] if lado is par['a'] else par['a']['id']} de otro vendedor")

    grupos = risk.related_accounts([dict(u) for u in users], [dict(s) for s in shops])
    for g in grupos:
        for cuenta in g["cuentas"]:
            senales_por_usuario.setdefault(cuenta["id"], []).append("cuenta_relacionada")
            risk.upsert_risk_event(
                cuenta["id"], "cuenta_relacionada", g["senales"],
                "Cuentas conectadas: " + ", ".join(g["senales"]) + " (una señal débil NO es fraude; requiere revisión)")

    anomalos = risk.price_anomalies([dict(r) for r in listings])
    for a in anomalos:
        uid = a.get("owner_id")
        if uid:
            senales_por_usuario.setdefault(uid, []).append("precio_anomalo")
            risk.upsert_risk_event(
                uid, "precio_anomalo", ["precio_anomalo"],
                f"Precio {a.get('precio')} fuera de rango en {a.get('categoria')} (publicación #{a.get('listing_id')})")

    burst = risk.account_burst([dict(u) for u in users])
    for b in burst:
        for uid in b["usuarios"]:
            senales_por_usuario.setdefault(uid, []).append("creacion_masiva_cuentas")
            risk.upsert_risk_event(
                uid, "creacion_masiva_cuentas", ["creacion_masiva_cuentas"],
                f"{b['cuentas']} cuentas creadas el {b['dia']} con patrón común: {', '.join(b['patron'])}")

    # Publicaciones masivas (PROMPT 2 §7): posible automatización, nunca prueba
    masivas = risk.mass_publications([dict(r) for r in listings])
    for m in masivas:
        uid = m.get("owner_id")
        if uid:
            senales_por_usuario.setdefault(uid, []).append("publicaciones_masivas")
            risk.upsert_risk_event(
                uid, "publicaciones_masivas", ["publicaciones_masivas"],
                f"{m['n']} publicaciones creadas el {m['dia']}: posible automatización (requiere revisión)")

    # Posible evasión de límites de Tiendas (PROMPT 2 §7 y §12): solo detecta
    evasores = risk.shop_limit_evasion([dict(s) for s in shops], {u["id"]: dict(u) for u in users})
    for e in evasores:
        uid = e.get("owner_id")
        if uid:
            senales_por_usuario.setdefault(uid, []).append("evasion_limites_tiendas")
            risk.upsert_risk_event(
                uid, "evasion_limites_tiendas", ["evasion_limites_tiendas"],
                f"{e['tiendas']} Tiendas con plan '{e.get('plan')}' (límite del plan: {e.get('limite_plan')})")

    # Consolidación transversal (PROMPT 2 §7): usuarios con ≥2 señales distintas
    # reciben UN evento consolidado con la puntuación CONJUNTA. Nunca sanciona:
    # la acción es propuesta y la decisión siempre es de revisión administrativa.
    consolidados = 0
    for uid, senales in senales_por_usuario.items():
        unicas = sorted(set(senales))
        if len(unicas) >= 2:
            risk.upsert_risk_event(
                uid, "senales_consolidadas", unicas,
                "Señales múltiples consolidadas (" + ", ".join(unicas) +
                "): puntuación conjunta, revisión administrativa obligatoria")
            consolidados += 1

    return {"duplicados": len(duplicados), "grupos_relacionados": len(grupos),
            "precios_anomalos": len(anomalos), "explosiones_cuentas": len(burst),
            "publicaciones_masivas": len(masivas), "evasores_tiendas": len(evasores),
            "usuarios_consolidados": consolidados}


JOBS = {
    "recordatorios": reminder_cycle,
    "automatizaciones": automation_cycle_entry,
    "caducidad": expiry_cycle,
    "relaciones": relation_engine_cycle,
    "oportunidades": distribution_cycle,
    "indices": index_refresh_cycle,
    "embeddings": reembed_cycle,
    "limpieza_huerfanos": orphan_cleanup_cycle,
    "eventos": events_cycle,
    "demanda": demand_cycle,
    "riesgos": risk_cycle,
}


def internal_token_valid(request) -> bool:
    """Autorizacion de endpoints internos: Bearer VIMARKET_INTERNAL_TOKEN.

    Si el token no esta configurado, los endpoints internos estan desactivados
    (403): nunca se exponen abiertos."""
    expected = os.environ.get("VIMARKET_INTERNAL_TOKEN", "").strip()
    if not expected:
        return False
    header = request.headers.get("authorization", "")
    return header == f"Bearer {expected}"
