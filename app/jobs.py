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
    """Marca como 'expirada' las publicaciones activas caducadas (VIMARKET_LISTING_DAYS)."""
    from app import db
    now = datetime.now(timezone.utc).isoformat()
    cur = db.query_one(
        "SELECT COUNT(*) AS c FROM listings WHERE status = 'activa' AND expires_at IS NOT NULL AND expires_at < ?",
        (now,))
    db.execute(
        "UPDATE listings SET status = 'expirada' WHERE status = 'activa' AND expires_at IS NOT NULL AND expires_at < ?",
        (now,))
    return {"expiradas": cur["c"]}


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
    _ensure_index()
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

    Seguro: solo borra claves que no aparecen en el campo photos de listings."""
    from app import db, storage
    referenced: set[str] = set()
    for (photos_json,) in db.query("SELECT photos FROM listings"):
        try:
            for url in json.loads(photos_json or "[]"):
                referenced.add(str(url).rsplit("/", 1)[-1])
        except (ValueError, TypeError):
            continue
    removed = 0
    for key in storage.list_keys():
        name = key.rsplit("/", 1)[-1]
        if name not in referenced:
            if storage.delete_object(name):
                removed += 1
    return {"huerfanos_eliminados": removed, "referenciados": len(referenced)}


def automation_cycle_entry() -> dict:
    from app.automations import automation_cycle
    return automation_cycle()


JOBS = {
    "recordatorios": reminder_cycle,
    "automatizaciones": automation_cycle_entry,
    "caducidad": expiry_cycle,
    "relaciones": relation_engine_cycle,
    "oportunidades": distribution_cycle,
    "indices": index_refresh_cycle,
    "embeddings": reembed_cycle,
    "limpieza_huerfanos": orphan_cleanup_cycle,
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
