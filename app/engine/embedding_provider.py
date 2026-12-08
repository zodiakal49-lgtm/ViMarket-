"""Proveedor de embeddings semánticos (EmbeddingGemma 2 vía proveedor HTTP).

Arquitectura aprobada: 512 dimensiones, tres representaciones (Identidad,
Características, Intención) y fallback textual cuando el proveedor no está
disponible. Este adaptador:

- Se activa SOLO con VIMARKET_EMBEDDING_URL y VIMARKET_EMBEDDING_API_KEY.
- Envía POST JSON {"model": ..., "texts": [...]} y espera {"embeddings": [[...]]}.
- EXIGE exactamente 512 dimensiones por embedding (nunca trunca ni rellena:
  dimensiones incorrectas se rechazan con EmbeddingDimensionError).
- NUNCA mezcla espacios vectoriales: si el proveedor falla, se desactiva para
  todo el proceso, se limpian las cachés de vectores y todo el sistema pasa
  de forma coherente al fallback textual (HashingVectorizer) hasta reiniciar.
- Cada espacio vectorial queda identificado por space_id() (proveedor, modelo,
  versión del modelo, versión del esquema y dimensiones); los vectores
  persistidos guardan ese identificador, por lo que los espacios nunca se
  comparan entre sí y la reindexación al cambiar de proveedor es detectable.

Variables (ver docs/EXTERNAL_SERVICES_SETUP.md):
- VIMARKET_EMBEDDING_URL      endpoint del servicio de embeddings (obligatoria)
- VIMARKET_EMBEDDING_API_KEY  clave del servicio (obligatoria)
- VIMARKET_EMBEDDING_MODEL    identificador del modelo (por defecto el modelo
                              aprobado EmbeddingGemma 2; confirmar el ID exacto
                              que exponga el proveedor contratado)
- VIMARKET_EMBEDDING_DIM      dimensión objetivo (por defecto 512)
- VIMARKET_EMBEDDING_TIMEOUT  segundos por intento (por defecto 10)
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from functools import lru_cache

import numpy as np

MODEL_APPROVED = "embeddinggemma-2"
PROVIDER_NAME = "embeddinggemma"
FALLBACK_PROVIDER = "hashing_512"
SCHEMA_VERSION = "2"
_ATTEMPTS = 2


class EmbeddingUnavailable(Exception):
    pass


@lru_cache(maxsize=1)
def _config() -> dict:
    return {
        "url": os.environ.get("VIMARKET_EMBEDDING_URL", "").strip(),
        "key": os.environ.get("VIMARKET_EMBEDDING_API_KEY", "").strip(),
        "model": os.environ.get("VIMARKET_EMBEDDING_MODEL", MODEL_APPROVED),
        "dim": int(os.environ.get("VIMARKET_EMBEDDING_DIM", "512")),
        "timeout": float(os.environ.get("VIMARKET_EMBEDDING_TIMEOUT", "10")),
    }


def configured() -> bool:
    c = _config()
    return bool(c["url"] and c["key"])


def missing_variables() -> list[str]:
    c = _config()
    out = []
    if not c["url"]:
        out.append("VIMARKET_EMBEDDING_URL")
    if not c["key"]:
        out.append("VIMARKET_EMBEDDING_API_KEY")
    return out


_provider_failed = False


def available() -> bool:
    """True si el proveedor está configurado y no ha fallado en este proceso."""
    return configured() and not _provider_failed


class EmbeddingDimensionError(ValueError):
    """El proveedor devolvió un embedding con dimensiones incorrectas.
    NO se trunca ni se rellena: un embedding de 511 o 513 dimensiones no es
    compatible con el espacio vectorial aprobado (EmbeddingGemma 2, 512)."""


def _validate_vector(vec: list, dim: int) -> np.ndarray:
    """Valida y normaliza un embedding del proveedor. Rechaza (nunca convierte):
    - dimensiones distintas de `dim` (512 por representación),
    - valores no numéricos, NaN o infinito,
    - vectores vacíos o nulos."""
    if not isinstance(vec, (list, tuple)) or len(vec) != dim:
        raise EmbeddingDimensionError(
            f"El proveedor devolvió {len(vec) if isinstance(vec, (list, tuple)) else 'no-lista'} "
            f"dimensiones; se requieren exactamente {dim}.")
    if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in vec):
        raise EmbeddingDimensionError("El embedding contiene valores no numéricos.")
    a = np.asarray(vec, dtype=np.float32)
    if not np.all(np.isfinite(a)):
        raise EmbeddingDimensionError("El embedding contiene NaN o infinitos.")
    n = float(np.linalg.norm(a))
    if n <= 0:
        raise EmbeddingDimensionError("El embedding es nulo (norma 0).")
    return a / n


def _call_provider(texts: list[str]) -> list[np.ndarray]:
    c = _config()
    req = urllib.request.Request(
        c["url"], method="POST",
        data=json.dumps({"model": c["model"], "texts": texts}).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {c['key']}"})
    try:
        with urllib.request.urlopen(req, timeout=c["timeout"]) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError,
            OSError, json.JSONDecodeError):
        return []
    embeddings = payload.get("embeddings") if isinstance(payload, dict) else None
    if not isinstance(embeddings, list) or len(embeddings) != len(texts):
        return []
    try:
        return [_validate_vector(e, c["dim"]) for e in embeddings]
    except EmbeddingDimensionError:
        return []


def mark_provider_failed() -> None:
    """Desactiva el proveedor para este proceso y limpia TODAS las cachés de
    vectores para que ninguna consulta mezcle espacios vectoriales."""
    global _provider_failed
    _provider_failed = True
    _provider_vectors.cache_clear()
    from . import semantic
    semantic._cached_vectors.cache_clear()


def embed_batch(texts: list[str]) -> list[np.ndarray] | None:
    """Vectores de 512 dim para las consultas y representaciones de publicaciones.
    Devuelve None si el proveedor no está disponible (la llamada debe usar el
    fallback textual). En caso de fallo con proveedor configurado, desactiva el
    proveedor y limpia cachés: el fallback es coherente para todo el proceso."""
    global _provider_failed
    if not texts:
        return None
    if not available():
        return None
    vectors = _call_provider(list(texts))
    if len(vectors) != len(texts):
        mark_provider_failed()
        return None
    return vectors


@lru_cache(maxsize=4096)
def _provider_vectors(texts: tuple[str, ...]) -> tuple[np.ndarray, ...] | None:
    return tuple(embed_batch(list(texts)) or []) or None


def model_version() -> str:
    """Versión del modelo en uso (configurable al contratar el proveedor)."""
    return os.environ.get("VIMARKET_EMBEDDING_MODEL_VERSION", "1").strip() or "1"


def space_id() -> str:
    """Identificador inequívoco del espacio vectorial actual:
    proveedor:modelo:versión:esquema:dimensiones. Los vectores persistidos
    guardan este identificador; embeddings de espacios distintos NUNCA se
    comparan entre sí (ni fallback con EmbeddingGemma)."""
    c = _config()
    if available():
        return f"{PROVIDER_NAME}:{c['model']}:{model_version()}:esquema{SCHEMA_VERSION}:{c['dim']}"
    return f"{FALLBACK_PROVIDER}:hashingvectorizer:1:esquema{SCHEMA_VERSION}:{c['dim']}"


def provider_meta() -> dict:
    """Metadatos completos del espacio vectorial actual (se persisten por fila)."""
    c = _config()
    return {
        "provider": PROVIDER_NAME if available() else FALLBACK_PROVIDER,
        "model": c["model"] if available() else "hashingvectorizer",
        "model_version": model_version() if available() else "1",
        "schema_version": SCHEMA_VERSION,
        "dim": c["dim"],
    }


def provider_status() -> dict:
    c = _config()
    return {
        "provider": PROVIDER_NAME if available() else FALLBACK_PROVIDER,
        "model": c["model"] if configured() else None,
        "model_version": model_version(),
        "schema_version": SCHEMA_VERSION,
        "dim": c["dim"],
        "space_id": space_id(),
        "fallback": "hashing_512",
        "configured": configured(),
        "available": available(),
        "missing_variables": [] if configured() else missing_variables(),
    }
