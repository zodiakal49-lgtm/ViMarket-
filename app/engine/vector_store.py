"""Almacén vectorial pgvector (Objetivo 2).

Opera EXCLUSIVAMENTE cuando el backend es PostgreSQL (VIMARKET_DATABASE_URL).
Con SQLite devuelve resultados vacíos de forma controlada: el fallback semántico
(HashingVectorizer en memoria) sigue funcionando, pero no se almacenan vectores.

Diseño aprobado:
- 3 vectores de 512 dim por publicación (Identidad, Características/Details,
  Intención/Concepts) + 1 combinado de 1536 dim (concatenación en orden fijo).
- Precio excluido del texto de los embeddings (usa semantic._identity_text etc.,
  que nunca incluyen price).
- Índices HNSW cosine ya creados por db/postgres_schema.sql.
- Actualización al editar y eliminación (NULL) al borrar/caducar publicación.
"""
from __future__ import annotations

import json

from .. import db

VECTOR_KINDS = ("identity", "details", "concepts")
COMBINED_DIM = 1536
DIM = 512


def pg_available() -> bool:
    return db.backend() == "postgres"


def _vec_literal(vec) -> str:
    """Representación textual '[1,2,3]' que pgvector acepta como cast a vector."""
    try:
        return "[" + ",".join(f"{float(x):.6f}" for x in vec) + "]"
    except Exception:
        return None


def combined_vector(vectors: dict) -> list[float] | None:
    """Concatenación en orden fijo identity+details+concepts = 1536 dim."""
    parts = []
    for kind in VECTOR_KINDS:
        v = vectors.get(kind)
        if v is None:
            return None
        vals = v.tolist() if hasattr(v, "tolist") else list(v)
        if len(vals) != DIM:
            return None
        parts.append(vals)
    if len(parts) != 3:
        return None
    return parts[0] + parts[1] + parts[2]


def sync_listing(listing_id: int, vectors: dict) -> bool:
    """Guarda los 3 vectores (512) y el combinado (1536) de una publicación.

    vectors: {"identity": np.ndarray, "details": ..., "concepts": ...}.
    Devuelve True si se escribió; False si el backend no es PG o faltan vectores.
    """
    if not pg_available():
        return False
    literals = {}
    for kind in VECTOR_KINDS:
        lit = _vec_literal(vectors.get(kind))
        if lit is None:
            return False
        literals[kind] = lit
    combined = combined_vector(vectors)
    combined_lit = _vec_literal(combined) if combined else None
    if not combined_lit:
        return False
    db.execute(
        "UPDATE listings SET embedding_identity = ?::vector, embedding_details = ?::vector, "
        "embedding_concepts = ?::vector, embedding_combined = ?::vector WHERE id = ?",
        (literals["identity"], literals["details"], literals["concepts"],
         combined_lit, listing_id))
    return True


def sync_need(need_id: int, vectors: dict) -> bool:
    """Guarda los vectores de una necesidad (identity, details y concepts, 512)."""
    if not pg_available():
        return False
    identity_lit = _vec_literal(vectors.get("identity"))
    if not identity_lit:
        return False
    details_lit = _vec_literal(vectors.get("details"))
    concepts_lit = _vec_literal(vectors.get("concepts") or vectors.get("identity"))
    db.execute(
        "UPDATE needs SET embedding_identity = ?::vector, embedding_details = ?::vector, "
        "embedding_concepts = ?::vector WHERE id = ?",
        (identity_lit, details_lit, concepts_lit or identity_lit, need_id))
    return True


def delete_listing_vectors(listing_id: int) -> None:
    """Elimina los vectores de una publicación (evita vectores obsoletos)."""
    if not pg_available():
        return
    db.execute(
        "UPDATE listings SET embedding_identity = NULL, embedding_details = NULL, "
        "embedding_concepts = NULL, embedding_combined = NULL WHERE id = ?",
        (listing_id,))


def delete_need_vectors(need_id: int) -> None:
    """Elimina TODAS las representaciones vectoriales de la necesidad (evita
    vectores obsoletos si cambia el contenido o se cierra)."""
    if not pg_available():
        return
    db.execute(
        "UPDATE needs SET embedding_identity = NULL, embedding_details = NULL, "
        "embedding_concepts = NULL WHERE id = ?", (need_id,))


def _column_dim(kind: str) -> int:
    """Dimensión aprobada de cada columna vectorial: 512 por representación,
    1536 solo para el combinado (concatenación de las tres)."""
    return COMBINED_DIM if kind == "combined" else DIM


def search_similar(query_vector, kind: str = "combined", module: str | None = None,
                   limit: int = 20) -> list[dict]:
    """Recuperación semántica real con HNSW (cosine) sobre publicaciones activas.

    Devuelve [{"id", "title", "module", "similarity"}] ordenado por similitud.
    Vacío si no hay backend PG o no hay vectores cargados.
    Lanza ValueError si las dimensiones son incompatibles: un vector de consulta
    de 512 NUNCA se compara con la columna combinada de 1536 (ni al revés); eso
    sería un error de código, no una ausencia de resultados."""
    if not pg_available() or query_vector is None:
        return []
    if kind not in ("identity", "details", "concepts", "combined"):
        return []
    qv = list(query_vector) if not hasattr(query_vector, "tolist") else query_vector.tolist()
    if len(qv) != _column_dim(kind):
        raise ValueError(
            f"Dimensión incompatible: consulta de {len(qv)} dimensiones contra "
            f"columna '{kind}' de {_column_dim(kind)}.")
    lit = _vec_literal(qv)
    if not lit:
        return []
    column = f"embedding_{kind}"
    try:
        if module:
            rows = db.query(
                f"SELECT id, title, module, 1 - ({column} <=> ?::vector) AS similarity "
                f"FROM listings WHERE status = 'activa' AND module = ? AND {column} IS NOT NULL "
                f"ORDER BY {column} <=> ?::vector LIMIT ?",
                (lit, module, lit, int(limit)))
        else:
            rows = db.query(
                f"SELECT id, title, module, 1 - ({column} <=> ?::vector) AS similarity "
                f"FROM listings WHERE status = 'activa' AND {column} IS NOT NULL "
                f"ORDER BY {column} <=> ?::vector LIMIT ?",
                (lit, lit, int(limit)))
    except Exception:
        return []
    return [dict(r) for r in rows]


def search_needs_similar(query_vector, limit: int = 20) -> list[dict]:
    """Recuperación de necesidades similares (para matching/oferta→demanda)."""
    if not pg_available() or query_vector is None:
        return []
    lit = _vec_literal(query_vector)
    if not lit:
        return []
    try:
        rows = db.query(
            "SELECT id, title, category, 1 - (embedding_identity <=> ?::vector) AS similarity "
            "FROM needs WHERE status = 'activa' AND embedding_identity IS NOT NULL "
            "ORDER BY embedding_identity <=> ?::vector LIMIT ?",
            (lit, lit, int(limit)))
    except Exception:
        return []
    return [dict(r) for r in rows]


def vector_stats() -> dict:
    """Diagnóstico de los vectores almacenados (para /health)."""
    if not pg_available():
        return {"backend": "sqlite", "vectors_persistidos": False}
    try:
        rows = db.query(
            "SELECT count(*) AS total, count(embedding_combined) AS con_combined "
            "FROM listings WHERE status = 'activa'")
        r = dict(rows[0]) if rows else {}
        return {"backend": "postgres", "vectors_persistidos": True,
                "publicaciones_activas": r.get("total", 0),
                "publicaciones_con_vectores": r.get("con_combined", 0)}
    except Exception:
        return {"backend": "postgres", "vectors_persistidos": False}
