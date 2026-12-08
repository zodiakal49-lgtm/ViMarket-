"""Búsqueda con IA (documento: Objetivo 1 y 10.2).

Interpreta consultas en lenguaje natural: tipo de producto/vehículo, marca y modelo,
estado solicitado, presupuesto máximo y ubicación. Aplica condiciones obligatorias
antes de ordenar (ej: una pieza de automóvil nunca es válida para un vehículo completo).
Incluye cuotas diarias por módulo.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict

from . import nlp
from .catalog import AI_SEARCH_DAILY_QUOTA


@dataclass
class ParsedIntent:
    raw_query: str
    language: str
    intent: str | None = None
    concepts: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    brands: list[str] = field(default_factory=list)
    model_terms: list[str] = field(default_factory=list)
    budget_max: float | None = None
    budget_min: float | None = None
    location: str | None = None
    condition: str | None = None          # nuevo / usado / buen estado
    rental: bool = False
    exclude_parts: bool = False           # regla de separación vehículo completo vs piezas
    urgent: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


CONDITION_WORDS = {
    "nuevo": {"nuevo", "nueva", "neuf", "neuve", "new", "estrenar", "cero km"},
    "usado": {"usado", "usada", "segunda mano", "used", "occasion", "ocasión"},
    "buen_estado": {"buen estado", "bon etat", "good condition", "bien cuidada", "bien cuidado", "en buen estado", "impecable", "como nuevo", "comme neuf"},
}

MODEL_HINT = re.compile(r"(?:modelo|marque|model|brand|marca)\s*:?\s*([a-z0-9 \-]{2,30})", re.IGNORECASE)


def parse_ai_query(query: str) -> ParsedIntent:
    """Convierte una consulta en lenguaje natural en condiciones estructuradas.
    Corrige primero erratas en la frase completa (SymSpell)."""
    corrected = nlp.correct_query(query)
    query = corrected if corrected and nlp.normalize(corrected) else query
    parsed = ParsedIntent(raw_query=query, language=nlp.detect_language(query))
    parsed.intent = nlp.parse_intent(query)
    parsed.budget_max = nlp.parse_budget(query)
    parsed.location = nlp.parse_location(query)
    parsed.brands = nlp.extract_brands(query)

    n = nlp.normalize(query)
    if nlp.contains_parts_word(query):
        parsed.exclude_parts = True
    if re.search(r"\b(complet[oa]|entier|complete)\b", n) and re.search(r"\b(vehiculo|vehicle|voiture|coche)\b", n):
        parsed.exclude_parts = True

    if re.search(r"\b(alquil|louer|location|rent)\w*", n):
        parsed.rental = True

    for cond, words in CONDITION_WORDS.items():
        for w in words:
            wn = nlp.normalize(w)
            if wn and wn in n:
                parsed.condition = cond
                break
        if parsed.condition:
            break

    m = MODEL_HINT.search(query)
    if m:
        parsed.model_terms = [t for t in nlp.tokenize(m.group(1)) if len(t) >= 2]

    tokens = nlp.tokenize(query)
    parsed.concepts = sorted(nlp.expand_synonyms(tokens))
    parsed.keywords = [t for t in tokens if len(t) >= 3]
    if re.search(r"\b(urgente|urgent|asap)\b", n):
        parsed.urgent = True
    return parsed


def check_daily_quota(module: str, used_today: int) -> bool:
    limit = AI_SEARCH_DAILY_QUOTA.get(module, 0)
    return used_today < limit


def quota_info(module: str, used_today: int) -> dict:
    limit = AI_SEARCH_DAILY_QUOTA.get(module, 0)
    remaining = max(0, limit - used_today)
    return {
        "module": module,
        "daily_limit": limit,
        "used_today": used_today,
        "remaining": remaining,
        "available": remaining > 0,
    }
