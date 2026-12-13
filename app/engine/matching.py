"""Matching bidireccional (documento: Objetivo 2).

- Dos direcciones: demanda->oferta y oferta->demanda.
- Criterios: módulo, categoría, tipo, marca/modelo, características, precio,
  ubicación, disponibilidad, condiciones obligatorias e intención.
- Los filtros obligatorios se aplican ANTES de ordenar los resultados.
- Si se piden 3 ofertas y solo hay 2 compatibles, se devuelven 2 (nunca se
  completan plazas con publicaciones irrelevantes).
- Explicación de coincidencias basada en características reales.
- Llamadas solo con compatibilidad >= 90% + condiciones aprobadas.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict

from math import asin, cos, radians, sin, sqrt

from . import nlp
from .catalog import (CALL_COMPATIBILITY_THRESHOLD, CITY_COORDS,
                      DISTANCE_NEAR_KM, DISTANCE_SAME_REGION_KM,
                      VALID_MATCH_THRESHOLD)

BM25_PREFILTER_SIZE = 100


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distancia Haversine en km (equivalente local de haversine-distance)."""
    phi1, phi2 = radians(lat1), radians(lat2)
    dphi = radians(lat2 - lat1)
    dl = radians(lon2 - lon1)
    h = sin(dphi / 2) ** 2 + cos(phi1) * cos(phi2) * sin(dl / 2) ** 2
    return 2 * 6371.0088 * asin(sqrt(h))


def cities_distance_km(city_a: str | None, city_b: str | None) -> float | None:
    ca, cb = CITY_COORDS.get(city_a or ""), CITY_COORDS.get(city_b or "")
    if not ca or not cb:
        return None
    return haversine_km(ca[0], ca[1], cb[0], cb[1])


def price_in_band(price: float, target: float, band: float = 0.15) -> bool:
    """Banda de precio del documento (±10-20%; se usa ±15% por defecto):
    el precio de una oferta es compatible si cae en [target*(1-band), target*(1+band)]."""
    if target <= 0:
        return False
    return target * (1 - band) <= price <= target * (1 + band)


def _concept_overlap(text_a: str, text_b: str) -> float:
    """Coincidencia por conceptos (sinónimos y equivalentes multi-idioma) más
    términos propios (marcas, modelos, denominaciones locales).
    Ej: 'celular' vs 'teléfono móvil (smartphone)' comparten el concepto 'telefono';
    'Toyota Hilux' comparte los términos 'toyota' y 'hilux' con la oferta."""
    toks_a = nlp.tokenize(text_a)
    toks_b = nlp.tokenize(text_b)
    ca = nlp.expand_synonyms(toks_a) | {t for t in toks_a if len(t) >= nlp.FUZZY_MIN_LEN}
    cb = nlp.expand_synonyms(toks_b) | {t for t in toks_b if len(t) >= nlp.FUZZY_MIN_LEN}
    if not ca or not cb:
        return 0.0
    return len(ca & cb) / min(len(ca), len(cb))


@dataclass
class MandatoryCheck:
    passed: bool
    failed_rules: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class MatchResult:
    listing: dict
    need: dict
    score: float
    valid: bool
    explanation: list[str]
    mandatory: MandatoryCheck

    def to_dict(self) -> dict:
        return {
            "listing": self.listing,
            "need": self.need,
            "score": round(self.score, 4),
            "valid": self.valid,
            "explanation": self.explanation,
            "mandatory": self.mandatory.to_dict(),
        }


def mandatory_checks(need: dict, listing: dict) -> MandatoryCheck:
    """Condiciones obligatorias: se evalúan ANTES de puntuar. Fallos duros excluyen."""
    failed = []
    if (need.get("module") or "") != (listing.get("module") or ""):
        failed.append("modulo")
    if need.get("module") == "vehiculos":
        if need.get("complete_vehicle") and listing.get("is_part"):
            failed.append("pieza_vs_vehiculo_completo")
    if need.get("listing_type") and listing.get("listing_type"):
        if need["listing_type"] == "venta" and listing["listing_type"] == "alquiler":
            failed.append("venta_vs_alquiler")
        if need["listing_type"] == "alquiler" and listing["listing_type"] == "venta":
            failed.append("alquiler_vs_venta")
    elif need.get("listing_type") and not listing.get("listing_type"):
        failed.append("listing_type_no_verificable")
    if need.get("category") and listing.get("category"):
        if need["category"] != listing["category"] and not need.get("any_category"):
            failed.append("categoria")
    elif need.get("category") and not listing.get("category") and not need.get("any_category"):
        failed.append("categoria_no_verificable")
    if need.get("model") and listing.get("model"):
        if nlp.normalize(need["model"]) != nlp.normalize(listing["model"]):
            failed.append("modelo")
    elif need.get("model") and not listing.get("model"):
        failed.append("modelo_no_verificable")
    if need.get("brand") and listing.get("brand"):
        if nlp.normalize(need["brand"]) != nlp.normalize(listing["brand"]):
            failed.append("marca")
    elif need.get("brand") and not listing.get("brand"):
        failed.append("marca_no_verificable")
    if listing.get("price") is None:
        if need.get("budget_max") is not None or need.get("budget_min") is not None:
            failed.append("precio_no_verificable")
    else:
        if need.get("budget_max") is not None and listing["price"] > need["budget_max"]:
            failed.append("presupuesto")
        if need.get("budget_min") is not None and listing["price"] < need["budget_min"]:
            failed.append("presupuesto_minimo")
    if need.get("city") and listing.get("city"):
        same_city = nlp.normalize(need["city"]) == nlp.normalize(listing["city"])
        dist = cities_distance_km(need["city"], listing["city"])
        if not same_city and not need.get("any_city"):
            if dist is None or dist > DISTANCE_SAME_REGION_KM:
                failed.append("ubicacion")
    elif need.get("city") and not listing.get("city") and not need.get("any_city"):
        failed.append("ubicacion_no_verificable")
    if listing.get("status") != "activa":
        failed.append("no_activa")
    if listing.get("sold"):
        failed.append("no_disponible")
    return MandatoryCheck(passed=len(failed) == 0, failed_rules=failed)


def compatibility_score(need: dict, listing: dict) -> tuple[float, list[str]]:
    """Devuelve (puntuación 0..1, explicación con características reales)."""
    explanation = []
    score = 0.0
    weights_total = 0.0

    text_a = " ".join(filter(None, [need.get("title"), need.get("description"), " ".join(need.get("tags") or [])])).strip()
    text_b = " ".join(filter(None, [listing.get("title"), listing.get("description"), listing.get("category") or "", " ".join(listing.get("tags") or [])])).strip()
    structured_evaluated = 0
    structured_matched = 0
    if text_a and text_b:
        sim = nlp.similar_texts(text_a, text_b)
        score += 0.30 * sim
        weights_total += 0.30
        if sim >= 0.4:
            explanation.append(f"Descripción y búsqueda coinciden ({int(sim*100)}% de similitud semántica)")

        concept = _concept_overlap(text_a, text_b)
        score += 0.20 * concept
        weights_total += 0.20
        if concept > 0:
            explanation.append("Coincidencia por conceptos y sinónimos (p. ej., celular = teléfono = smartphone)")

    if need.get("category") and listing.get("category"):
        cat = need["category"].lower() == listing["category"].lower()
        structured_evaluated += 1
        structured_matched += 1 if cat else 0
        score += 0.15 if cat else 0.0
        weights_total += 0.15
        if cat:
            explanation.append(f"Misma categoría: {listing.get('category')}")

    if need.get("brand") and listing.get("brand"):
        same = nlp.normalize(need["brand"]) == nlp.normalize(listing["brand"])
        structured_evaluated += 1
        structured_matched += 1 if same else 0
        score += 0.10 if same else 0.0
        weights_total += 0.10
        if same:
            explanation.append(f"Marca compatible: {listing.get('brand')}")

    inferred_brand = None
    if not need.get("brand") and listing.get("brand") and text_a:
        found_brands = nlp.extract_brands(text_a)
        inferred_brand = found_brands[0] if found_brands else None
    if inferred_brand:
        same = nlp.normalize(inferred_brand) == nlp.normalize(listing["brand"])
        structured_evaluated += 1
        structured_matched += 1 if same else 0
        score += 0.10 if same else 0.0
        weights_total += 0.10
        if same:
            explanation.append(f"Marca compatible: {listing.get('brand')}")

    model_a = [nlp.normalize(x) for x in ([need.get("model")] if need.get("model") else [])]
    model_b = [nlp.normalize(x) for x in ([listing.get("model")] if listing.get("model") else [])]
    if model_a and model_b:
        same = any(nlp.fuzzy_match(a, b) >= 0.85 for a in model_a for b in model_b)
        structured_evaluated += 1
        structured_matched += 1 if same else 0
        score += 0.10 if same else 0.0
        weights_total += 0.10
        if same:
            explanation.append(f"Modelo compatible: {listing.get('model')}")

    if need.get("budget_max") is not None and listing.get("price") is not None:
        p = listing["price"]
        bmax = need["budget_max"]
        if p <= bmax:
            structured_evaluated += 1
            structured_matched += 1
            ratio = 1.0 if bmax == 0 else min(1.0, p / bmax)
            fit = 1.0 - 0.25 * ratio
            score += 0.15 * fit
            weights_total += 0.15
            explanation.append(f"Precio dentro del presupuesto ({int(p)} FCFA <= {int(bmax)} FCFA)")
            if price_in_band(p, bmax, band=0.10):
                explanation.append("Precio en la banda más ajustada del presupuesto (±10%)")
        elif price_in_band(p, bmax, band=0.15):
            structured_evaluated += 1
            score += 0.15 * 0.3
            weights_total += 0.15
            explanation.append(f"Precio ligeramente superior al presupuesto (banda ±15%: {int(p)} FCFA vs {int(bmax)} FCFA): negociable")

    if need.get("city") and listing.get("city"):
        same = nlp.normalize(need["city"]) == nlp.normalize(listing["city"])
        dist = cities_distance_km(need["city"], listing["city"])
        structured_evaluated += 1
        if same:
            structured_matched += 1
            score += 0.10
            explanation.append(f"Misma ubicación: {listing.get('city')}")
        elif dist is not None and dist <= DISTANCE_NEAR_KM:
            structured_matched += 1
            score += 0.075
            explanation.append(f"Ubicación muy cercana: {int(dist)} km de {need['city']}")
        elif dist is not None and dist <= DISTANCE_SAME_REGION_KM:
            score += 0.05
            explanation.append(f"Ubicación en la misma zona ({int(dist)} km): posible entrega o visita")
        else:
            if dist is not None:
                explanation.append(f"Ubicación distante ({int(dist)} km de {need['city']})")
        weights_total += 0.10

    if need.get("condition") and listing.get("condition"):
        same = need["condition"] == listing["condition"]
        structured_evaluated += 1
        structured_matched += 1 if same else 0
        score += 0.05 if same else 0.0
        weights_total += 0.05
        if same:
            explanation.append(f"Estado solicitado disponible: {listing.get('condition')}")

    if need.get("tags"):
        a, b = set(t.lower() for t in need.get("tags") or []), set(t.lower() for t in listing.get("tags") or [])
        if a and b:
            tags = len(a & b) / min(len(a), len(b))
            score += 0.10 * tags
            weights_total += 0.10
            if tags > 0:
                explanation.append("Características coincidentes en la publicación")

    if listing.get("featured"):
        score += 0.02
        weights_total += 0.02
        explanation.append("Publicación destacada")

    final = score / weights_total if weights_total else 0.0
    if structured_evaluated >= 3 and structured_matched == structured_evaluated:
        final = max(final, 0.92)
    return min(1.0, final), explanation


def match_need_to_listings(need: dict, listings: list[dict], limit: int = 10) -> list[MatchResult]:
    """Demanda -> oferta. Filtros obligatorios primero; luego orden por puntuación.
    Con catálogos grandes (> 100), preselección BM25 (rank-bm25) por texto antes
    de puntuar la compatibilidad completa sobre los mejores candidatos."""
    valid = [l for l in listings if mandatory_checks(need, l).passed]
    if len(valid) > BM25_PREFILTER_SIZE:
        valid = _bm25_prefilter(need, valid)
    results = []
    for listing in valid:
        score, explanation = compatibility_score(need, listing)
        if score >= VALID_MATCH_THRESHOLD:
            results.append(MatchResult(listing=listing, need=need, score=score, valid=True, explanation=explanation,
                                       mandatory=mandatory_checks(need, listing)))
    results.sort(key=lambda r: r.score, reverse=True)
    return results[:limit]


def _bm25_prefilter(need: dict, listings: list[dict], top: int = 100) -> list[dict]:
    """Preselección por relevancia textual con BM25 (rank-bm25, gratuito)."""
    try:
        from rank_bm25 import BM25Okapi
    except Exception:
        return listings[:top]
    def text_of(l: dict) -> list[str]:
        return nlp.tokenize(" ".join(filter(None, [l.get("title"), l.get("description"),
                                                    l.get("category"), l.get("brand"), l.get("model"),
                                                    " ".join(l.get("tags") or [])])))
    corpus = [text_of(l) for l in listings]
    if not corpus or not any(corpus):
        return listings[:top]
    try:
        bm25 = BM25Okapi(corpus)
        q_tokens = nlp.tokenize(" ".join(filter(None, [need.get("title"), need.get("description"),
                                                        need.get("category"), need.get("brand"), need.get("model"),
                                                        " ".join(need.get("tags") or [])])))
        if not q_tokens:
            return listings[:top]
        scores = bm25.get_scores(q_tokens)
        ranked = sorted(zip(listings, scores), key=lambda kv: -kv[1])
        return [l for l, s in ranked[:top]]
    except Exception:
        return listings[:top]


def match_listing_to_needs(listing: dict, needs: list[dict], limit: int = 10) -> list[MatchResult]:
    """Oferta -> demanda."""
    results = []
    for need in needs:
        m = mandatory_checks(need, listing)
        if not m.passed:
            continue
        score, explanation = compatibility_score(need, listing)
        if score >= VALID_MATCH_THRESHOLD:
            results.append(MatchResult(listing=listing, need=need, score=score, valid=True, explanation=explanation, mandatory=m))
    results.sort(key=lambda r: r.score, reverse=True)
    return results[:limit]


def call_eligibility(need: dict, listing: dict, seller_phone_verified: bool) -> dict:
    """Condiciones obligatorias para habilitar llamadas (documento Objetivo 2):
    oferta activa, necesidad activa, compatibilidad >= 90%, condiciones obligatorias
    cumplidas, ausencia de incompatibilidades y teléfono verificado."""
    reasons = []
    if listing.get("status") != "activa":
        reasons.append("La oferta no está activa")
    if need.get("status") not in (None, "activa"):
        reasons.append("La necesidad no está activa")
    m = mandatory_checks(need, listing)
    if not m.passed:
        reasons.append("Incumple condiciones obligatorias: " + ", ".join(m.failed_rules))
    score, _ = compatibility_score(need, listing)
    if score < CALL_COMPATIBILITY_THRESHOLD:
        reasons.append(f"Compatibilidad {int(score*100)}% inferior al 90% requerido")
    if not seller_phone_verified:
        reasons.append("Teléfono del vendedor no verificado")
    return {
        "eligible": len(reasons) == 0,
        "compatibility": round(score, 4),
        "threshold": CALL_COMPATIBILITY_THRESHOLD,
        "reasons": reasons,
    }
