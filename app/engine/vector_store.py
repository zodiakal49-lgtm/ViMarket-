"""Almacén vectorial pgvector (Objetivo 2).

Opera EXCLUSIVAMENTE cuando el backend es PostgreSQL (VIMARKET_DATABASE_URL).
Con SQLite devuelve resultados vacíos de forma controlada: el fallback semántico
(HashingVectorizer en memoria) sigue funcionando, pero no se almacenan vectores.

Diseño aprobado:
- 3 vectores de 512 dim por publicación/necesidad (Identidad, Características,
  Intención) + 1 combinado de 1536 dim (concatenación en orden fijo).
- Precio excluido del texto de los embeddings (usa semantic._identity_text etc.,
  que nunca incluyen price).
- Índices HNSW cosine ya creados por db/postgres_schema.sql.
- Actualización al editar y eliminación (NULL) al borrar/caducar publicación.

Espacios vectoriales:
- Cada fila persistida guarda embedding_provider (identificador de espacio
  proveedor:modelo:versión:esquema:dimensiones), embedding_meta (JSON con el
  detalle) y embedding_state ('sincronizado'|'pendiente'|'error'). NUNCA se
  comparan embeddings de espacios distintos: las búsquedas filtran por el
  espacio actual y las filas de otro espacio quedan pendientes de reindexar.

Errores observables:
- Los vectores se validan SIEMPRE antes de persistir (dimensiones, tipo
  numérico, finitos): un vector inválido lanza VectorSyncError y no se escribe.
- Los fallos de PostgreSQL se registran vía observability y se PROPAGAN: nunca
  se devuelve una lista vacía que simule "sin resultados".
"""
from __future__ import annotations

import json
import math

from .. import db
from . import observability

VECTOR_KINDS = ("identity", "details", "concepts")
COMBINED_DIM = 1536
DIM = 512

STATE_SYNCED = "sincronizado"
STATE_PENDING = "pendiente"
STATE_ERROR = "error"


class VectorSyncError(ValueError):
    """Vector inválido para persistir: dimensiones incorrectas, valores no
    numéricos, NaN/infinitos o vector ausente. Nunca se convierte ni rellena."""


def pg_available() -> bool:
    return db.backend() == "postgres"


def _vec_literal(vec) -> str | None:
    """Representación textual '[1,2,3]' que pgvector acepta como cast a vector."""
    try:
        return "[" + ",".join(f"{float(x):.6f}" for x in vec) + "]"
    except Exception:
        return None


def _validated_vector(kind: str, v) -> list[float]:
    """Valida un embedding individual (512): presente, tamaño exacto, numérico
    y finito. Acepta arrays de NumPy (nunca se evalúan con 'or'/truthiness)."""
    if v is None:
        raise VectorSyncError(f"Falta el vector '{kind}'.")
    vals = v.tolist() if hasattr(v, "tolist") else list(v)
    if len(vals) != DIM:
        raise VectorSyncError(
            f"Vector '{kind}' con {len(vals)} dimensiones; se requieren exactamente {DIM}.")
    out: list[float] = []
    for x in vals:
        if isinstance(x, bool) or not isinstance(x, (int, float)):
            try:
                x = float(x)
            except (TypeError, ValueError):
                raise VectorSyncError(f"Vector '{kind}' contiene un valor no numérico.")
        f = float(x)
        if not math.isfinite(f):
            raise VectorSyncError(f"Vector '{kind}' contiene NaN o infinitos.")
        out.append(f)
    return out


def combined_vector(vectors: dict) -> list[float] | None:
    """Concatenación en orden fijo identity+details+concepts = 1536 dim.
    Devuelve None si falta o invalida alguna representación (nunca rellena)."""
    parts = []
    for kind in VECTOR_KINDS:
        v = vectors.get(kind) if vectors else None
        if v is None:
            return None
        try:
            parts.append(_validated_vector(kind, v))
        except VectorSyncError:
            return None
    if len(parts) != 3:
        return None
    return parts[0] + parts[1] + parts[2]


def _space() -> tuple[str, str]:
    from . import embedding_provider
    sid = embedding_provider.space_id()
    meta = json.dumps(embedding_provider.provider_meta(), ensure_ascii=False)
    return sid, meta


def _record_state_error(table: str, resource_id) -> None:
    try:
        db.execute_rowcount(f"UPDATE {table} SET embedding_state = ? WHERE id = ?",
                            (STATE_ERROR, resource_id))
    except Exception:
        pass


def sync_listing(listing_id: int, vectors: dict) -> bool:
    """Guarda los 3 vectores (512) y el combinado (1536) de una publicación.

    vectors: {"identity": np.ndarray|list, "details": ..., "concepts": ...}.
    Devuelve True si se escribió en la fila correcta; False si el backend no es
    PG o la fila no existe. Lanza VectorSyncError ante vectores inválidos y
    propaga los errores de PostgreSQL (quedan registrados en observability).
    """
    if not pg_available():
        return False
    sid, meta = _space()
    t0 = observability.timed("vector_store", "sync_listing",
                             resource=listing_id, provider=sid)
    try:
        vals = {kind: _validated_vector(kind, vectors.get(kind)) for kind in VECTOR_KINDS}
    except VectorSyncError as exc:
        _record_state_error("listings", listing_id)
        t0.fail(observability.ERROR_DIMENSIONAL, error=exc)
        raise
    combined = vals["identity"] + vals["details"] + vals["concepts"]
    combined_lit = _vec_literal(combined)
    literals = {k: _vec_literal(vals[k]) for k in VECTOR_KINDS}
    if not combined_lit or any(literals[k] is None for k in VECTOR_KINDS):
        err = VectorSyncError("No se pudo serializar el vector combinado.")
        t0.fail(observability.ERROR_DIMENSIONAL, error=err)
        raise err
    sql = ("UPDATE listings SET embedding_identity = ?::vector, embedding_details = ?::vector, "
           "embedding_concepts = ?::vector, embedding_combined = ?::vector, "
           "embedding_state = ?, embedding_provider = ?, embedding_meta = ? WHERE id = ?")
    try:
        n = db.execute_rowcount(sql, (literals["identity"], literals["details"],
                                      literals["concepts"], combined_lit,
                                      STATE_SYNCED, sid, meta, listing_id))
    except Exception as exc:
        t0.fail(observability.ERROR_PERSISTENCIA, error=exc)
        raise
    if n == 0:
        t0.fail(observability.SIN_RESULTADOS,
                error=f"La publicación {listing_id} no existe.")
        return False
    t0.ok()
    return True


def sync_need(need_id: int, vectors: dict) -> bool:
    """Guarda los tres vectores (512) de una necesidad (identity, details y
    concepts, cada uno validado por separado) y el COMBINADO de 1536
    (concatenación en orden fijo), con la MISMA política que sync_listing:
    sin padding, sin truncado, sin promedios ni vectores artificiales. NO se
    sustituye nunca un vector ausente por la identidad (espacios con contenido
    distinto)."""
    if not pg_available():
        return False
    sid, meta = _space()
    t0 = observability.timed("vector_store", "sync_need",
                             resource=need_id, provider=sid)
    try:
        vals = {kind: _validated_vector(kind, vectors.get(kind)) for kind in VECTOR_KINDS}
        combined = vals["identity"] + vals["details"] + vals["concepts"]
        if len(combined) != COMBINED_DIM:
            raise VectorSyncError(
                f"Vector combinado de la necesidad con {len(combined)} dimensiones; "
                f"se requieren exactamente {COMBINED_DIM}.")
    except VectorSyncError as exc:
        _record_state_error("needs", need_id)
        t0.fail(observability.ERROR_DIMENSIONAL, error=exc)
        raise
    literals = {k: _vec_literal(vals[k]) for k in VECTOR_KINDS}
    combined_lit = _vec_literal(combined)
    if any(literals[k] is None for k in VECTOR_KINDS) or combined_lit is None:
        err = VectorSyncError("No se pudo serializar el vector de la necesidad.")
        t0.fail(observability.ERROR_DIMENSIONAL, error=err)
        raise err
    sql = ("UPDATE needs SET embedding_identity = ?::vector, embedding_details = ?::vector, "
           "embedding_concepts = ?::vector, embedding_combined = ?::vector, "
           "embedding_state = ?, embedding_provider = ?, "
           "embedding_meta = ? WHERE id = ?")
    try:
        n = db.execute_rowcount(sql, (literals["identity"], literals["details"],
                                      literals["concepts"], combined_lit,
                                      STATE_SYNCED, sid, meta, need_id))
    except Exception as exc:
        t0.fail(observability.ERROR_PERSISTENCIA, error=exc)
        raise
    if n == 0:
        t0.fail(observability.SIN_RESULTADOS,
                error=f"La necesidad {need_id} no existe.")
        return False
    t0.ok()
    return True


def delete_listing_vectors(listing_id: int) -> None:
    """Elimina los vectores de una publicación (evita vectores obsoletos)."""
    if not pg_available():
        return
    db.execute(
        "UPDATE listings SET embedding_identity = NULL, embedding_details = NULL, "
        "embedding_concepts = NULL, embedding_combined = NULL, embedding_state = ? "
        "WHERE id = ?", (STATE_PENDING, listing_id))


def delete_need_vectors(need_id: int) -> None:
    """Elimina TODAS las representaciones vectoriales de la necesidad,
    incluido el combinado de 1536 (evita vectores obsoletos si cambia el
    contenido o se cierra)."""
    if not pg_available():
        return
    db.execute(
        "UPDATE needs SET embedding_identity = NULL, embedding_details = NULL, "
        "embedding_concepts = NULL, embedding_combined = NULL, embedding_state = ? WHERE id = ?",
        (STATE_PENDING, need_id))


def _column_dim(kind: str) -> int:
    """Dimensión aprobada de cada columna vectorial: 512 por representación,
    1536 solo para el combinado (concatenación de las tres)."""
    return COMBINED_DIM if kind == "combined" else DIM


def search_similar(query_vector, kind: str = "combined", module: str | None = None,
                   limit: int = 20, space_id: str | None = None) -> list[dict]:
    """Recuperación semántica real con HNSW (cosine) sobre publicaciones activas.

    Devuelve [{"id", "title", "module", "similarity"}] ordenado por similitud.
    Lanza ValueError si las dimensiones son incompatibles: un vector de consulta
    de 512 NUNCA se compara con la columna combinada de 1536 (ni al revés); eso
    sería un error de código, no una ausencia de resultados.
    Con space_id solo se comparan vectores del MISMO espacio (jamás se mezclan
    fallback y EmbeddingGemma). Los errores de consulta se registran y se
    PROPAGAN: una búsqueda fallida nunca se informa como "sin resultados".
    """
    if not pg_available() or query_vector is None:
        return []
    if kind not in ("identity", "details", "concepts", "combined"):
        raise ValueError(f"Estrategia vectorial desconocida: {kind}")
    qv = list(query_vector) if not hasattr(query_vector, "tolist") else query_vector.tolist()
    if len(qv) != _column_dim(kind):
        raise ValueError(
            f"Dimensión incompatible: consulta de {len(qv)} dimensiones contra "
            f"columna '{kind}' de {_column_dim(kind)}.")
    lit = _vec_literal(qv)
    if not lit:
        raise VectorSyncError("No se pudo serializar el vector de consulta.")
    column = f"embedding_{kind}"
    space_clause = " AND embedding_provider = ?" if space_id else ""
    params_extra = (space_id,) if space_id else ()
    t = observability.timed("vector_store", f"search_{kind}", provider=space_id)
    try:
        if module:
            rows = db.query(
                f"SELECT id, title, module, 1 - ({column} <=> ?::vector) AS similarity "
                f"FROM listings WHERE status = 'activa' AND module = ? AND {column} IS NOT NULL"
                f"{space_clause} ORDER BY {column} <=> ?::vector LIMIT ?",
                (lit, module) + params_extra + (lit, int(limit)))
        else:
            rows = db.query(
                f"SELECT id, title, module, 1 - ({column} <=> ?::vector) AS similarity "
                f"FROM listings WHERE status = 'activa' AND {column} IS NOT NULL"
                f"{space_clause} ORDER BY {column} <=> ?::vector LIMIT ?",
                (lit,) + params_extra + (lit, int(limit)))
    except Exception as exc:
        t.fail(observability.ERROR_CONSULTA, error=exc)
        raise
    t.ok()
    return [dict(r) for r in rows]


NEED_COLUMN = {"identity": "embedding_identity", "details": "embedding_details",
               "concepts": "embedding_concepts", "combined": "embedding_combined"}


def search_needs_similar(query_vector, limit: int = 20,
                         space_id: str | None = None,
                         kind: str = "identity") -> list[dict]:
    """Recuperación de necesidades similares (para matching/oferta→demanda)
    en cualquiera de las CUATRO estrategias aprobadas: identity, details,
    concepts o combined (1536). Cada vector de consulta SOLO se compara con su
    columna correspondiente; nunca se mezclan espacios de proveedores
    distintos."""
    if not pg_available() or query_vector is None:
        return []
    if kind not in NEED_COLUMN:
        raise VectorSyncError(f"Estrategia vectorial no válida: {kind}.")
    column = NEED_COLUMN[kind]
    lit = _vec_literal(query_vector)
    if not lit:
        raise VectorSyncError("No se pudo serializar el vector de consulta.")
    space_clause = " AND embedding_provider = ?" if space_id else ""
    params_extra = (space_id,) if space_id else ()
    t = observability.timed("vector_store", "search_needs", provider=space_id)
    try:
        rows = db.query(
            f"SELECT id, title, category, 1 - ({column} <=> ?::vector) AS similarity "
            f"FROM needs WHERE status = 'activa' AND {column} IS NOT NULL"
            f"{space_clause} ORDER BY {column} <=> ?::vector LIMIT ?",
            (lit,) + params_extra + (lit, int(limit)))
    except Exception as exc:
        t.fail(observability.ERROR_CONSULTA, error=exc)
        raise
    t.ok()
    return [dict(r) for r in rows]


def stale_vector_rows(limit: int = 200) -> dict:
    """Filas cuyo espacio vectorial no coincide con el actual o cuyo estado no
    es 'sincronizado': deben reindexarse (cambio de proveedor, error previo)."""
    if not pg_available():
        return {"listings": [], "needs": []}
    sid, _ = _space()
    listings = [dict(r) for r in db.query(
        "SELECT id FROM listings WHERE status = 'activa' AND "
        "(embedding_provider IS DISTINCT FROM ? OR embedding_state IS DISTINCT FROM ?) "
        "ORDER BY id LIMIT ?", (sid, STATE_SYNCED, int(limit)))]
    # Una necesidad marcada 'sincronizado' pero sin vector combinado (filas
    # legacy anteriores al combinado de 1536) también está pendiente.
    needs = [dict(r) for r in db.query(
        "SELECT id FROM needs WHERE status = 'activa' AND "
        "(embedding_provider IS DISTINCT FROM ? OR embedding_state IS DISTINCT FROM ? "
        " OR (embedding_identity IS NOT NULL AND embedding_combined IS NULL)) "
        "ORDER BY id LIMIT ?", (sid, STATE_SYNCED, int(limit)))]
    return {"listings": listings, "needs": needs}


def reindex_stale(limit: int = 50) -> dict:
    """Reindexa (regenera y persiste) vectores obsoletos o pendientes con el
    espacio actual. No elimina el espacio anterior hasta que la nueva
    sincronización se confirma por fila (UPDATE atómico)."""
    if not pg_available():
        return {"backend": "sqlite", "reindexadas": 0}
    from . import semantic
    stale = stale_vector_rows(limit)
    ok = failed = 0
    for row in stale["listings"]:
        l = db.query_one("SELECT * FROM listings WHERE id = ?", (row["id"],))
        if not l:
            continue
        try:
            if sync_listing(row["id"], semantic.listing_views(dict(l))):
                ok += 1
            else:
                failed += 1
        except Exception as exc:
            observability.record("vector_store", "reindex_listing", resource=row["id"],
                                 result=observability.ERROR_SINCRONIZACION, error=exc)
            failed += 1
    for row in stale["needs"]:
        n = db.query_one("SELECT * FROM needs WHERE id = ?", (row["id"],))
        if not n:
            continue
        try:
            if sync_need(row["id"], semantic.listing_views(dict(n))):
                ok += 1
            else:
                failed += 1
        except Exception as exc:
            observability.record("vector_store", "reindex_need", resource=row["id"],
                                 result=observability.ERROR_SINCRONIZACION, error=exc)
            failed += 1
    return {"backend": "postgres", "reindexadas": ok, "fallidas": failed}


def vector_stats() -> dict:
    """Diagnóstico de los vectores almacenados (para /health)."""
    if not pg_available():
        return {"backend": "sqlite", "vectors_persistidos": False}
    try:
        rows = db.query(
            "SELECT count(*) AS total, count(embedding_combined) AS con_combined, "
            "count(*) FILTER (WHERE embedding_state = 'error') AS con_error "
            "FROM listings WHERE status = 'activa'")
        r = dict(rows[0]) if rows else {}
        nrows = db.query(
            "SELECT count(*) AS total, count(embedding_combined) AS con_combined, "
            "count(*) FILTER (WHERE embedding_state = 'error') AS con_error "
            "FROM needs WHERE status = 'activa'")
        nr = dict(nrows[0]) if nrows else {}
        spaces = [dict(x) for x in db.query(
            "SELECT embedding_provider AS espacio, count(*) AS filas FROM listings "
            "WHERE status = 'activa' AND embedding_provider IS NOT NULL "
            "GROUP BY embedding_provider")]
        return {"backend": "postgres", "vectors_persistidos": True,
                "publicaciones_activas": r.get("total", 0),
                "publicaciones_con_vectores": r.get("con_combined", 0),
                "publicaciones_con_error": r.get("con_error", 0),
                "necesidades_activas": nr.get("total", 0),
                "necesidades_con_vectores": nr.get("con_combined", 0),
                "necesidades_con_error": nr.get("con_error", 0),
                "espacios": spaces}
    except Exception as exc:
        observability.record("vector_store", "vector_stats",
                             result=observability.ERROR_CONSULTA, error=exc)
        return {"backend": "postgres", "vectors_persistidos": False,
                "diagnostico_error": type(exc).__name__}
