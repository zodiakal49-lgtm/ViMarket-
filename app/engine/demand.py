"""Motor de conexión oferta-demanda: ESCENARIOS A/B/C del flujo de demanda
(PROMPT 1 §5.2 y docs/DECISIONES_DEMANDA_INTENCION_Y_ALTERNATIVAS.md §1-§2, §5).

Distinción OBLIGATORIA que nunca debe confundirse:
- Coincidencia exacta: cumple TODAS las condiciones obligatorias.
- Alternativa útil: no cumple todo lo solicitado, pero se acerca lo suficiente;
  se presentan COMO MÁXIMO 5, explicando qué cumple y qué no cumple cada una.
- Demanda no resuelta: SOLO cuando no hay coincidencias exactas NI alternativas
  suficientemente útiles en el catálogo de ViMarket.
- Fallo técnico: nunca se presenta como inexistencia de oferta.

Las alternativas NUNCA incumplen condiciones innegociables (módulo, modalidad
venta/alquiler, marca o modelo declarados). Las diferencias admisibles en una
alternativa son: precio (fuera de presupuesto), ubicación lejana, categoría
distinta y datos no verificables — SIEMPRE explicadas al comprador.
"""
from __future__ import annotations

from . import matching, nlp

ALTERNATIVAS_MAX = 5
# Afinidad mínima para considerarse alternativa ÚTIL (no rellenar con irrelevantes)
AFINIDAD_MINIMA = 0.20

# Reglas que hacen INVÁLIDA una alternativa cuando fallan (condiciones
# obligatorias e innegociables declaradas por el comprador):
INNEGOCIABLES = {
    "modulo",
    "venta_vs_alquiler", "alquiler_vs_venta",   # modalidad comercial
    "marca", "modelo",                          # producto pedido explícitamente
    "pieza_vs_vehiculo_completo",
    "no_activa", "no_disponible",
}

# Etiquetas comprensibles para cada regla incumplida
LABELS = {
    "presupuesto": "precio",
    "presupuesto_minimo": "precio mínimo",
    "ubicacion": "ubicación",
    "categoria": "categoría",
    "marca": "marca",
    "modelo": "modelo",
    "venta_vs_alquiler": "modalidad (venta/alquiler)",
    "alquiler_vs_venta": "modalidad (venta/alquiler)",
    "pieza_vs_vehiculo_completo": "vehículo completo frente a pieza",
    "precio_no_verificable": "precio no indicado",
    "presupuesto_minimo": "precio mínimo",
    "marca_no_verificable": "marca no indicada",
    "modelo_no_verificable": "modelo no indicado",
    "categoria_no_verificable": "categoría no indicada",
    "ubicacion_no_verificable": "ubicación no indicada",
    "listing_type_no_verificable": "modalidad no indicada",
}

MSG_EXACTA = "Hemos encontrado ofertas que cumplen todos tus requisitos."
MSG_ALTERNATIVAS = ("No hemos encontrado coincidencias exactas con todos tus requisitos, "
                    "pero estas ofertas podrían interesarte.")
MSG_NO_RESUELTA = ("Todavía no hemos encontrado una oferta adecuada en ViMarket para tu "
                   "necesidad. Queda registrada como demanda pendiente: seguiremos "
                   "buscando y avisaremos a vendedores relevantes de tu categoría, "
                   "sin revelar nunca tus datos personales.")


def _fmt_precio(p) -> str:
    try:
        return f"{int(p):,}".replace(",", ".") + " FCFA"
    except (TypeError, ValueError):
        return str(p)


def _detalle_regla(regla: str, need: dict, listing: dict) -> str:
    """Diferencia COMPRENSIBLE de cada requisito incumplido (sin ocultar nada)."""
    if regla == "presupuesto":
        return (f"precio {_fmt_precio(listing.get('price'))}, por encima de tu "
                f"presupuesto máximo de {_fmt_precio(need.get('budget_max'))}")
    if regla == "presupuesto_minimo":
        return (f"precio {_fmt_precio(listing.get('price'))}, por debajo de tu "
                f"mínimo de {_fmt_precio(need.get('budget_min'))}")
    if regla == "ubicacion":
        return f"está en {listing.get('city') or 'ubicación no indicada'}, tú buscas en {need.get('city')}"
    if regla == "categoria":
        return (f"categoría «{listing.get('category') or 'sin categoría'}», "
                f"tú buscas en «{need.get('category')}»")
    if regla == "precio_no_verificable":
        return "el vendedor no ha indicado precio"
    if regla == "marca_no_verificable":
        return "el vendedor no ha indicado marca"
    if regla == "modelo_no_verificable":
        return "el vendedor no ha indicado modelo"
    if regla == "categoria_no_verificable":
        return "el vendedor no ha indicado categoría"
    if regla == "ubicacion_no_verificable":
        return "el vendedor no ha indicado ubicación"
    return LABELS.get(regla, regla)


def useful_alternatives(need: dict, listings: list[dict], max_n: int = ALTERNATIVAS_MAX) -> list[dict]:
    """Hasta `max_n` alternativas ÚTILES: fallan alguna condición admisible
    (precio, ubicación, categoría o datos no indicados) pero mantienen las
    condiciones innegociables y una afinidad real con la demanda. Ordenadas por
    compatibilidad global. Devuelve lista de dicts con explicación."""
    candidatos = []
    for l in listings:
        chk = matching.mandatory_checks(need, l)
        if chk.passed:
            continue  # es coincidencia exacta, no alternativa
        if INNEGOCIABLES & set(chk.failed_rules):
            continue  # incumple una condición innegociable: nunca alternativa
        score, explicacion = matching.compatibility_score(need, l)
        if score < AFINIDAD_MINIMA:
            continue  # sin afinidad real: NO se rellena la lista
        no_cumple = [{"requisito": LABELS.get(r, r),
                      "detalle": _detalle_regla(r, need, l)}
                     for r in chk.failed_rules]
        cumple = [e for e in explicacion if e.startswith("+")]
        candidatos.append({
            "listing": l,
            "score": round(score, 4),
            "cumple": cumple,
            "no_cumple": no_cumple,
            "por_que_util": ("Mantiene lo que buscas y solo difiere en: "
                             + "; ".join(d["requisito"] for d in no_cumple) + "."),
        })
    candidatos.sort(key=lambda a: -a["score"])
    return candidatos[:max_n]


def evaluate_demand(need: dict, listings: list[dict]) -> dict:
    """Clasificación A/B/C de una necesidad frente al catálogo real.
    Nunca lanza por fallo técnico: el llamador decide qué hacer si la búsqueda
    no pudo completarse (estado 'fallo_tecnico')."""
    exactas = matching.match_need_to_listings(need, listings, limit=20)
    exactas_validas = [m for m in exactas if m.valid]
    if exactas_validas:
        return {
            "estado": "con_coincidencias",
            "mensaje": MSG_EXACTA,
            "coincidencias": [m.to_dict() for m in exactas_validas],
            "alternativas": [],
            "demanda_no_cubierta": False,
        }
    alts = useful_alternatives(need, listings)
    if alts:
        return {
            "estado": "con_alternativas",
            "mensaje": MSG_ALTERNATIVAS,
            "coincidencias": [],
            "alternativas": alts,
            "demanda_no_cubierta": False,
        }
    return {
        "estado": "no_resuelta",
        "mensaje": MSG_NO_RESUELTA,
        "coincidencias": [],
        "alternativas": [],
        "demanda_no_cubierta": True,
    }


# ------------------------------------------------------------------ §5 vendedores referentes
def referent_sellers(module: str, category: str | None, listings: list[dict],
                     users_by_id: dict[int, dict], top: int = 5) -> list[dict]:
    """Vendedores referentes por señales VERIFICABLES (nunca autodeclaradas):
    publicaciones activas en la categoría, ventas cerradas (sold=1),
    reputación (equity_score del sistema) y actividad reciente."""
    por_vendedor: dict[int, dict] = {}
    for l in listings:
        if (l.get("module") or "") != module:
            continue
        if category and (l.get("category") or "") != category:
            continue
        d = por_vendedor.setdefault(l.get("owner_id"), {"activas": 0, "vendidas": 0})
        if l.get("status") == "activa" and not l.get("sold"):
            d["activas"] += 1
        if l.get("sold"):
            d["vendidas"] += 1
    if not por_vendedor:
        return []
    max_act = max(d["activas"] for d in por_vendedor.values()) or 1
    max_ven = max(d["vendidas"] for d in por_vendedor.values()) or 1
    out = []
    for owner_id, d in por_vendedor.items():
        u = users_by_id.get(owner_id) or {}
        equity = float(u.get("equity_score", 1.0) or 1.0)
        score = (0.4 * d["activas"] / max_act
                 + 0.3 * d["vendidas"] / max_ven
                 + 0.2 * min(equity, 2.0) / 2.0
                 + 0.1 * (1.0 if u.get("last_seen") else 0.0))
        razones = []
        if d["activas"]:
            razones.append(f"{d['activas']} publicación(es) activa(s) en la categoría")
        if d["vendidas"]:
            razones.append(f"{d['vendidas']} venta(s) cerrada(s)")
        if equity > 1.0:
            razones.append(f"buena reputación del sistema ({equity:.2f})")
        out.append({"seller_id": owner_id, "score": round(score, 4),
                    "razones": razones or ["vendedor de la categoría"]})
    out.sort(key=lambda r: -r["score"])
    return out[:top]


# ------------------------------------------------------------------ agrupación de demanda equivalente
def group_equivalent_needs(needs: list[dict]) -> list[dict]:
    """Agrupa necesidades equivalentes (mismo módulo + categoría + conceptos
    normalizados del título) SIN perder los requisitos individuales."""
    grupos: dict[tuple, list[dict]] = {}
    for n in needs:
        conceptos = tuple(sorted(nlp.concepts_of_tokens(nlp.normalize(n.get("title", "")).split())))
        clave = (n.get("module"), n.get("category"), conceptos)
        grupos.setdefault(clave, []).append(n)
    return [{"module": m, "category": c, "conceptos": list(conceptos),
             "compradores_confirmados": len(group),
             "need_ids": [n["id"] for n in group],
             "presupuestos": [n.get("budget_max") for n in group if n.get("budget_max")],
             "ciudades": sorted({n.get("city") for n in group if n.get("city")})}
            for (m, c, conceptos), group in grupos.items()]
