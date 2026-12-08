"""Motor de aprendizaje automático local (Objetivos 2 y 3).

Herramientas gratuitas integradas, cada una con un rol no solapado:
- scikit-learn (KMeans + StandardScaler): segmentación del modus operandi de
  compradores y vendedores a partir de sus eventos (Objetivo 2).
- NetworkX (grafo bipartito + PageRank): influencia real de cada vendedor según
  las interacciones que su oferta genera en la plataforma (Objetivo 2).
- implicit (ALS, filtrado colaborativo implícito): recomienda ofertas a cada
  usuario y demanda a cada publicación a partir de vistas, clics, favoritos y
  contactos (Objetivo 3). Fallback NumPy puro si hay pocos datos.
- NumPy: vectores de contenido usuario↔categoría para arranque en frío y
  para el fallback del recomendador.

Todo 100% local, sin servicios externos ni de pago.
"""
from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

EVENT_WEIGHTS = {"view": 1.0, "click": 2.0, "favorite": 3.0, "contact": 5.0}


def nlp_text_match(listing: dict, query: str | None) -> bool:
    """Afinidad entre una publicación y una búsqueda reciente: comparten algún
    concepto (sinónimos multiidioma) o algún término significativo."""
    if not query:
        return False
    from . import nlp
    text = " ".join(filter(None, [listing.get("title"), listing.get("description"), " ".join(listing.get("tags") or [])]))
    cq = nlp.expand_synonyms(nlp.tokenize(query))
    ct = nlp.expand_synonyms(nlp.tokenize(text))
    if cq & ct:
        return True
    tq = {t for t in nlp.tokenize(query) if len(t) >= nlp.FUZZY_MIN_LEN}
    tt = {t for t in nlp.tokenize(text) if len(t) >= nlp.FUZZY_MIN_LEN}
    return bool(tq & tt) or nlp.similar_texts(nlp.normalize(query), nlp.normalize(text)) >= 0.45


# ---------------------------------------------------------------------------
# Objetivo 2a — Segmentación de comportamiento (scikit-learn)
# ---------------------------------------------------------------------------
SEGMENT_LABELS = [
    "explorador",
    "comprador activo",
    "comprador decidido",
    "vendedor establecido",
]


def behavior_segments(events: list[dict], owners: dict[int, int] | None = None,
                      n_clusters: int = 3) -> dict:
    """Clusters de usuarios por modus operandi (búsquedas, vistas, clics, favoritos).

    owners: mapa listing_id -> seller_id para detectar actividad de venta.
    Devuelve {'segments': {etiqueta: [user_ids]}, 'features': [...], 'n_users': int}.
    """
    owners = owners or {}
    acts: dict[int, Counter] = defaultdict(Counter)
    for e in events:
        uid = e.get("user_id")
        if uid is None:
            continue
        acts[uid][e["event_type"]] += 1
        if e["event_type"] in ("view", "click", "contact", "favorite") and e.get("target_type") == "listing":
            seller = owners.get(e.get("target_id"))
            if seller == uid:
                acts[uid]["own_activity"] += 1
    users = sorted(acts)
    if len(users) < n_clusters:
        n_clusters = max(1, len(users))
    features = np.array([
        [acts[u]["search"], acts[u]["view"], acts[u]["click"], acts[u]["favorite"], acts[u]["contact"], acts[u]["own_activity"]]
        for u in users
    ], dtype=float) if users else np.zeros((0, 6))
    labels = [0] * len(users)
    if len(users) >= n_clusters and n_clusters > 1:
        from sklearn.cluster import KMeans
        from sklearn.preprocessing import StandardScaler
        X = StandardScaler().fit_transform(features)
        distinct = len({tuple(row) for row in X})
        n_clusters = max(2, min(n_clusters, distinct))
        km = KMeans(n_clusters=n_clusters, n_init=10, random_state=42)
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", category=UserWarning)
            labels = km.fit_predict(X).tolist()
    lab = np.array(labels)
    order = sorted(range(n_clusters), key=lambda c: -float(np.sum(features[lab == c][:, 1:5])) if (lab == c).any() else 0)
    label_of = {c: SEGMENT_LABELS[min(i, len(SEGMENT_LABELS) - 1)] for i, c in enumerate(order)}
    segments: dict[str, list[int]] = defaultdict(list)
    for u, c in zip(users, labels):
        segments[label_of[c]].append(u)
    return {"segments": dict(segments), "features": ["searches", "views", "clicks", "favorites", "contacts", "own_activity"], "n_users": len(users)}


# ---------------------------------------------------------------------------
# Objetivo 2b — Influencia de vendedores (NetworkX, grafo bipartito + PageRank)
# ---------------------------------------------------------------------------
def seller_influence(events: list[dict], listings: list[dict]) -> dict[int, float]:
    """Puntuación 0..1 de influencia por vendedor según el PageRank del grafo
    usuario↔publicación construido con las interacciones reales."""
    try:
        import networkx as nx
    except Exception:
        return {}
    owner_of = {l["id"]: l.get("owner_id") for l in listings if l.get("id") is not None}
    g = nx.DiGraph()
    for e in events:
        uid, lid = e.get("user_id"), e.get("target_id")
        if uid is None or lid is None or e.get("target_type") != "listing":
            continue
        seller = owner_of.get(lid)
        if seller is None or seller == uid:
            continue
        w = EVENT_WEIGHTS.get(e["event_type"], 1.0)
        if g.has_edge(f"u{uid}", f"s{seller}"):
            g[f"u{uid}"][f"s{seller}"]["weight"] += w
        else:
            g.add_edge(f"u{uid}", f"s{seller}", weight=w)
    if not g.number_of_nodes():
        return {}
    try:
        pr = nx.pagerank(g, weight="weight", alpha=0.85)
    except Exception:
        return {}
    scores: dict[int, float] = defaultdict(float)
    for node, v in pr.items():
        if node.startswith("s"):
            scores[int(node[1:])] += v
    top = max(scores.values()) if scores else 0.0
    return {s: round(v / top, 4) if top else 0.0 for s, v in scores.items()}


# ---------------------------------------------------------------------------
# Objetivo 3 — Recomendador ALS (implicit) con fallback NumPy
# ---------------------------------------------------------------------------
class Recommender:
    """Filtrado colaborativo implícito sobre vistas/clics/favoritos/contactos.

    - Con datos suficientes: modelo ALS de `implicit` (factores latentes).
    - Con pocos datos o arranque en frío: similitud contenido-usuario (NumPy)
      por categorías vistas/buscadas.
    """

    def __init__(self) -> None:
        self.mode = "cold"
        self.user_ids: list[int] = []
        self.item_ids: list[int] = []
        self.u_pos: dict[int, int] = {}
        self.i_pos: dict[int, int] = {}
        self.matrix = None
        self.user_factors = None
        self.item_factors = None
        self.user_cat: dict[int, np.ndarray] = {}
        self.cat_index: dict[str, int] = {}
        self.item_cat: dict[int, np.ndarray] = {}

    def fit(self, events: list[dict], listings: list[dict]) -> "Recommender":
        pairs: dict[tuple[int, int], float] = defaultdict(float)
        cats = sorted({(l.get("category") or "") for l in listings if l.get("category")})
        self.cat_index = {c: i for i, c in enumerate(cats)}
        self.user_cat = {}
        for e in events:
            uid, lid = e.get("user_id"), e.get("target_id")
            if uid is None:
                continue
            if e["event_type"] in EVENT_WEIGHTS and e.get("target_type") == "listing" and lid is not None:
                pairs[(uid, lid)] += EVENT_WEIGHTS.get(e["event_type"], 1.0)
            cat = e.get("category")
            if cat in self.cat_index:
                vec = self.user_cat.setdefault(uid, np.zeros(len(cats)))
                vec[self.cat_index[cat]] += 1.0
        self.user_ids = sorted({u for u, _ in pairs})
        self.item_ids = sorted({i for _, i in pairs})
        self.u_pos = {u: i for i, u in enumerate(self.user_ids)}
        self.i_pos = {i: j for j, i in enumerate(self.item_ids)}
        self.item_cat = {}
        for l in listings:
            if l.get("id") is None:
                continue
            vec = np.zeros(len(cats))
            if (l.get("category") or "") in self.cat_index:
                vec[self.cat_index[l["category"]]] = 1.0
            self.item_cat[l["id"]] = vec
        if not pairs:
            self.mode = "cold"
            return self
        try:
            from scipy.sparse import csr_matrix
            rows = [self.u_pos[u] for u, _ in pairs]
            cols = [self.i_pos[i] for _, i in pairs]
            data = list(pairs.values())
            self.matrix = csr_matrix((data, (rows, cols)), shape=(len(self.user_ids), len(self.item_ids)))
        except Exception:
            dense = np.zeros((len(self.user_ids), len(self.item_ids)))
            for (u, i), v in pairs.items():
                dense[self.u_pos[u], self.i_pos[i]] = v
            self.matrix = dense
        if len(pairs) >= 20 and len(self.user_ids) >= 3 and len(self.item_ids) >= 3:
            try:
                from implicit.als import AlternatingLeastSquares
                model = AlternatingLeastSquares(factors=16, iterations=15, regularization=0.05, random_state=42)
                model.fit(self.matrix)
                self.user_factors = np.asarray(model.user_factors)
                self.item_factors = np.asarray(model.item_factors)
                self.mode = "als"
            except Exception:
                self.mode = "numpy"
        else:
            self.mode = "numpy"
        return self

    def recommend_for_user(self, user_id: int, listings: list[dict], n: int = 5) -> list[dict]:
        listing_by_id = {l["id"]: l for l in listings if l.get("id") is not None}
        if self.mode == "als" and user_id in self.u_pos:
            vec = self.user_factors[self.u_pos[user_id]]
            scores = self.item_factors @ vec
            ranked = np.argsort(-scores)
            seen = set()
            out = []
            row = self.matrix[self.u_pos[user_id]].tocoo() if hasattr(self.matrix, "tocoo") else None
            if row is not None:
                seen = {self.item_ids[j] for j in row.col}
            for j in ranked:
                lid = self.item_ids[int(j)]
                if lid in seen or lid not in listing_by_id:
                    continue
                out.append({"listing_id": lid, "score": round(float(scores[j]) / (float(scores[int(ranked[0])]) or 1.0), 4), "source": "als"})
                if len(out) >= n:
                    return out
        if user_id in self.user_cat:
            uvec = self.user_cat[user_id]
            norm = float(np.linalg.norm(uvec))
            if norm > 0:
                scored = []
                for lid, lvec in self.item_cat.items():
                    if lid in listing_by_id:
                        denom = float(np.linalg.norm(lvec))
                        if denom > 0:
                            scored.append((lid, float(uvec @ lvec) / (norm * denom)))
                scored.sort(key=lambda kv: -kv[1])
                return [{"listing_id": lid, "score": round(float(s), 4), "source": "contenido"}
                        for lid, s in scored[:n] if s > 0]
        return []

    def users_interested_in_listing(self, listing: dict, events: list[dict], n: int = 10) -> list[dict]:
        """Demanda instantánea para una publicación nueva o existente (Objetivo 3):
        combina el modelo ALS con afinidad de contenido por categoría."""
        lid = listing.get("id")
        lcat = listing.get("category") or ""
        scores: dict[int, float] = defaultdict(float)
        if self.mode == "als" and lid in self.i_pos:
            ivec = self.item_factors[self.i_pos[lid]]
            for uid, pos in self.u_pos.items():
                scores[uid] = max(scores[uid], float(self.user_factors[pos] @ ivec))
            m = max(scores.values()) if scores else 0.0
            if m > 0:
                scores = {u: v / m for u, v in scores.items()}
        for uid, uvec in self.user_cat.items():
            denom = float(np.linalg.norm(uvec))
            if denom > 0 and lcat in self.cat_index:
                aff = float(uvec[self.cat_index[lcat]]) / denom
                scores[uid] = max(scores.get(uid, 0.0), aff)
        recent_search = set()
        for e in events:
            if e["event_type"] == "search" and e.get("user_id") is not None:
                if (e.get("meta") or {}).get("category") == lcat:
                    recent_search.add(e["user_id"])
                elif nlp_text_match(listing, (e.get("meta") or {}).get("query")):
                    recent_search.add(e["user_id"])
        for uid in recent_search:
            scores[uid] = max(scores.get(uid, 0.0), 0.5)
        ranked = sorted(scores.items(), key=lambda kv: -kv[1])[:n]
        return [{"user_id": u, "score": round(float(s), 4)} for u, s in ranked if s > 0]


_cache: dict = {}


def get_recommender(events: list[dict], listings: list[dict]) -> Recommender:
    """Instancia cacheada; se reentrena si cambian los datos."""
    key = (len(events), len(listings))
    if "rec" not in _cache or _cache["key"] != key:
        _cache["rec"] = Recommender().fit(events, listings)
        _cache["key"] = key
    return _cache["rec"]
