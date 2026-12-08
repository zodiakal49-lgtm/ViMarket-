"""Motor semántico local de ViMarket (documento: Objetivo 1, "Buscar con IA" y
búsqueda semántica con 3 vectores de 512 dimensiones por publicación).

Implementa localmente (100% gratuito, sin servicios externos) el equivalente a
los vectores de Cloudflare Workers AI descritos en la arquitectura:
  - HashingVectorizer (scikit-learn) a 512 dimensiones, hash "agotable" y
    determinista, sin vocabulario entrenado: funciona desde la primera
    publicación y nunca se dessincroniza.
  - Similitud coseno entre consulta y publicaciones sobre tres textos
    especializados (título+marca+modelo, descripción+características, texto
    expandido con sinónimos trilingües del tesauro).
  - Fusión Reciprocal Rank Fusion (RRF, k=60) que coordina los tres motores de
    búsqueda existentes (Whoosh BM25F, filtro inteligente local y motor
    semántico) en un único ranking estable, en lugar de dejarlos en paralelo
    sin coordinar.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np
from sklearn.feature_extraction.text import HashingVectorizer

N_FEATURES = 512
RRF_K = 60

# Separación por "vistas" especializadas de cada publicación (3 vectores).
_VIEW_WEIGHTS = {"identity": 0.45, "details": 0.25, "concepts": 0.30}


@lru_cache(maxsize=1)
def _vectorizer() -> HashingVectorizer:
    return HashingVectorizer(
        n_features=N_FEATURES,
        alternate_sign=False,
        ngram_range=(1, 2),
        norm="l2",
        analyzer="word",
        stop_words=None,
    )


def _identity_text(l: dict) -> str:
    return " ".join(filter(None, [l.get("title"), l.get("brand"), l.get("model"),
                                  l.get("category")]))


def _details_text(l: dict) -> str:
    return " ".join(filter(None, [l.get("description"), " ".join(l.get("tags") or []),
                                  l.get("condition"), l.get("city")]))


def _concepts_text(l: dict) -> str:
    from . import nlp
    tokens = nlp.tokenize(_identity_text(l) + " " + _details_text(l))
    return " ".join(sorted(nlp.expand_synonyms(tokens)))


def listing_views(l: dict) -> dict[str, np.ndarray]:
    """Los 3 vectores de 512 dimensiones de una publicación (con caché)."""
    identity, details = _identity_text(l), _details_text(l)
    concepts = _concepts_text(l)
    identity_v, details_v, concepts_v = _cached_vectors(identity, details, concepts)
    return {"identity": identity_v, "details": details_v, "concepts": concepts_v}


@lru_cache(maxsize=4096)
def _cached_vectors(identity: str, details: str, concepts: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    from . import embedding_provider
    if embedding_provider.available():
        embs = embedding_provider.embed_batch([identity, details, concepts])
        if embs is not None:
            return (embs[0], embs[1], embs[2])
    vec = _vectorizer()
    return (
        vec.transform([identity]).toarray()[0],
        vec.transform([details]).toarray()[0],
        vec.transform([concepts]).toarray()[0],
    )


def query_views(q: str) -> dict[str, np.ndarray]:
    """Las tres representaciones de una CONSULTA, cada una con su propio
    contenido semántico (espejo de listing_views):
    - identity: la consulta tal cual (título/marca/modelo del comprador).
    - details: consulta ampliada con sinónimos (características y contexto).
    - concepts: términos expandidos ordenados (intención conceptual).
    Nunca se generan tres copias del mismo embedding: el vector combinado de
    consulta (1536) concatena estas tres representaciones distintas."""
    from . import nlp
    expanded = sorted(nlp.expand_synonyms(nlp.tokenize(q)))
    identity = (q or "").strip()
    details = (" ".join(expanded) + " " + identity).strip()
    concepts = " ".join(expanded)
    identity_v, details_v, concepts_v = _cached_vectors(identity, details, concepts)
    return {"identity": identity_v, "details": details_v, "concepts": concepts_v}


def query_vector(q: str) -> np.ndarray:
    return query_views(q)["details"]


def _cos(a: np.ndarray, b: np.ndarray) -> float:
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na == 0 or nb == 0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def semantic_scores(query: str, listings: list[dict]) -> dict[int, float]:
    """Similitud semántica ponderada (0..1) consulta->publicación, 0..1."""
    qv = query_vector(query)
    out: dict[int, float] = {}
    for l in listings:
        views = listing_views(l)
        total = sum(w * _cos(qv, views[name]) for name, w in _VIEW_WEIGHTS.items())
        out[l["id"]] = max(0.0, min(1.0, total))
    return out


def reciprocal_rank_fusion(rankings: list[list[int]], k: int = RRF_K) -> list[tuple[int, float]]:
    """Fusión RRF estable de varios rankings de listing_ids.
    score(id) = sum(1 / (k + rank)) sobre cada lista que contiene el id."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for pos, lid in enumerate(ranking):
            scores[lid] = scores.get(lid, 0.0) + 1.0 / (k + pos + 1)
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))


def fused_search(base_results: list[dict], whoosh_ranked: list[int],
                 query: str, limit: int = 30,
                 extra_rankings: list[list[int]] | None = None) -> tuple[list[dict], dict]:
    """Coordina los motores de recuperación: filtro inteligente local, Whoosh
    BM25F, motor semántico local y (si está disponible) Orama v3, mediante RRF.
    Devuelve (resultados ordenados, info)."""
    base_order = [r["id"] for r in base_results if r.get("id") is not None]
    semantic = semantic_scores(query, base_results)
    semantic_order = [lid for lid, _ in sorted(semantic.items(), key=lambda kv: (-kv[1], kv[0]))
                      if semantic[lid] > 0.01]
    rankings = [base_order, whoosh_ranked, semantic_order]
    orama_online = False
    if extra_rankings:
        rankings.extend(extra_rankings)
        orama_online = True
    fused = reciprocal_rank_fusion(rankings)
    order = {lid: (pos, score) for pos, (lid, score) in enumerate(fused)}
    ranked = [r for r in base_results if r["id"] in order]
    ranked.sort(key=lambda r: order[r["id"]][0])
    info = {
        "engines": {"local": len(base_order), "whoosh_bm25f": len(whoosh_ranked),
                    "semantic_vectors": N_FEATURES, "orama": orama_online},
        "semantic_scores": {str(k): round(v, 4) for k, v in semantic.items()
                            if v > 0.05},
        "fusion": "reciprocal_rank_fusion(k=%d)" % RRF_K,
    }
    return ranked, info
