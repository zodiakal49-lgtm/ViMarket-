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
# Estados que cuentan como demanda CONFIRMADA (PROMPT 2 §6): una necesidad
# pendiente de confirmacion, una busqueda o una intencion debil JAMAS cuentan
# como comprador confirmado.
ESTADOS_DEMANDA_CONFIRMADA = (
    "confirmada", "en_busqueda", "con_coincidencias", "con_alternativas", "no_resuelta")

# Niveles de relevancia del vendedor (PROMPT 2 §5). SOLO los dos primeros
# superan el umbral para recibir una notificacion comercial; 'vendedor_relacionado'
# se usa para analisis interno, nunca para notificar.
NIVEL_EXACTO = "especialista_exacto"
NIVEL_COMPATIBLE = "especialista_compatible"
NIVEL_RELACIONADO = "vendedor_relacionado"
NIVEL_NO_RELEVANTE = "no_relevante"
NIVELES_NOTIFICABLES = (NIVEL_EXACTO, NIVEL_COMPATIBLE)


def _conceptos_busqueda(need: dict | None) -> set[str]:
    """Conceptos normalizados del producto solicitado (titulo + marca + modelo)."""
    if not need:
        return set()
    texto = " ".join(str(need.get(k) or "") for k in ("title", "brand", "model"))
    tokens = nlp.normalize(texto).split()
    conceptos = set(nlp.concepts_of_tokens(tokens))
    for campo in ("brand", "model"):
        v = nlp.normalize(str(need.get(campo) or ""))
        if v:
            conceptos.add(v)
    return {c for c in conceptos if len(c) >= 3}


def _listing_coincide_concepts(l: dict, need: dict | None) -> bool:
    """Coincidencia de producto con restricciones estructuradas primero.
    Una marca/modelo explícitos nunca se sustituyen por una palabra compartida
    de la categoría o por similitud textual."""
    if not need:
        return False
    titulo = " " + nlp.normalize(str(l.get("title") or "")) + " "
    for campo in ("brand", "model"):
        solicitado = nlp.normalize(str(need.get(campo) or "")).strip()
        if not solicitado:
            continue
        publicado = nlp.normalize(str(l.get(campo) or "")).strip()
        # Si el dato estructurado existe, debe coincidir exactamente.
        if publicado:
            if publicado != solicitado:
                return False
        else:
            # Si el vendedor no rellenó el campo, solo aceptamos el dato
            # cuando aparece como frase completa en el título de su publicación.
            if " " + solicitado + " " not in titulo:
                return False
    conceptos = _conceptos_busqueda(need)
    if not conceptos:
        return False
    texto = " ".join(str(l.get(k) or "") for k in ("title", "brand", "model", "tags"))
    tokens = set(nlp.concepts_of_tokens(nlp.normalize(texto).split()))
    for campo in ("brand", "model"):
        publicado = nlp.normalize(str(l.get(campo) or ""))
        solicitado = nlp.normalize(str(need.get(campo) or ""))
        if publicado:
            tokens.add(publicado)
        elif solicitado:
            # El campo estructurado ya fue validado contra la frase completa
            # del título; se incorpora como evidencia equivalente.
            tokens.add(solicitado)
    return bool(conceptos & tokens)


def referent_sellers(module: str, category: str | None, listings: list[dict],
                     users_by_id: dict[int, dict], top: int = 5,
                     need: dict | None = None) -> list[dict]:
    """Vendedores referentes con señales VERIFICABLES y nivel de especialización
    (PROMPT 2 §5). La categoria general SOLO sirve para descubrir candidatos:
    no basta para enviar una notificacion comercial. Cada vendedor se clasifica:
      - especialista_exacto: vende el producto solicitado Y tiene actividad
        demostrada (>=2 activas o >=1 venta cerrada).
      - especialista_compatible: vende el producto solicitado.
      - vendedor_relacionado: actividad en la categoria, otro producto.
      - no_relevante: se excluye.
    Devuelve solo vendedores relevantes (nivel != no_relevante) con su 'nivel'."""
    conceptos = _conceptos_busqueda(need)
    por_vendedor: dict[int, dict] = {}
    for l in listings:
        if (l.get("module") or "") != module:
            continue
        if category and (l.get("category") or "") != category:
            continue
        d = por_vendedor.setdefault(l.get("owner_id"),
                                    {"activas": 0, "vendidas": 0, "coinciden": 0})
        activa = l.get("status") == "activa" and not l.get("sold")
        if activa:
            d["activas"] += 1
            if _listing_coincide_concepts(l, need):
                d["coinciden"] += 1
        if l.get("sold"):
            d["vendidas"] += 1
    if not por_vendedor:
        return []
    max_act = max(d["activas"] for d in por_vendedor.values()) or 1
    max_ven = max(d["vendidas"] for d in por_vendedor.values()) or 1
    out = []
    for owner_id, d in por_vendedor.items():
        # Clasificacion por especializacion demostrada (nunca por una sola
        # publicacion generica: con 1 activa que coincide es 'compatible', no 'exacto')
        if d["coinciden"] and (d["activas"] >= 2 or d["vendidas"] >= 1):
            nivel = NIVEL_EXACTO
        elif d["coinciden"]:
            nivel = NIVEL_COMPATIBLE
        elif d["activas"] or d["vendidas"]:
            nivel = NIVEL_RELACIONADO
        else:
            nivel = NIVEL_NO_RELEVANTE
        if nivel == NIVEL_NO_RELEVANTE:
            continue
        u = users_by_id.get(owner_id) or {}
        equity = float(u.get("equity_score", 1.0) or 1.0)
        score = (0.30 * d["activas"] / max_act
                 + 0.20 * d["vendidas"] / max_ven
                 + 0.25 * min(d["coinciden"], 3) / 3.0
                 + 0.15 * min(equity, 2.0) / 2.0
                 + 0.10 * (1.0 if u.get("last_seen") else 0.0))
        razones = []
        if d["coinciden"]:
            razones.append(f"oferta activa del producto solicitado ({d['coinciden']})")
        if d["activas"]:
            razones.append(f"{d['activas']} publicación(es) activa(s) en la categoría")
        if d["vendidas"]:
            razones.append(f"{d['vendidas']} venta(s) cerrada(s)")
        if equity > 1.0:
            razones.append(f"buena reputación del sistema ({equity:.2f})")
        out.append({"seller_id": owner_id, "score": round(score, 4), "nivel": nivel,
                    "razones": razones or ["vendedor de la categoría"]})
    # Los especialistas exactos primero; todos los devueltos son relevantes.
    out.sort(key=lambda r: (0 if r["nivel"] == NIVEL_EXACTO else
                            1 if r["nivel"] == NIVEL_COMPATIBLE else 2, -r["score"]))
    return out[:top]


# ------------------------------------------------------------------ agrupación de demanda equivalente
def group_equivalent_needs(needs: list[dict]) -> list[dict]:
    """Agrupa demanda por identidad comercial estructurada. Las necesidades
    permanecen individualizadas; solo compradores con confirmación vigente
    cuentan en la métrica comercial."""
    from datetime import datetime, timezone

    def vigente(n: dict) -> bool:
        if n.get("demand_state") not in ESTADOS_DEMANDA_CONFIRMADA:
            return False
        # En filas reales esta columna siempre existe: NULL significa que no
        # hay confirmación formal. Se tolera su ausencia solo en datos legacy.
        if "demand_confirmed_at" in n and not n.get("demand_confirmed_at"):
            return False
        exp = n.get("expires_at")
        if exp:
            try:
                fecha = datetime.fromisoformat(str(exp).replace("Z", "+00:00"))
                if fecha.tzinfo is None:
                    fecha = fecha.replace(tzinfo=timezone.utc)
                if fecha <= datetime.now(timezone.utc):
                    return False
            except (TypeError, ValueError):
                return False
        return True

    grupos: dict[tuple, list[dict]] = {}
    for n in needs:
        titulo = nlp.normalize(str(n.get("title") or ""))
        conceptos = tuple(sorted(nlp.concepts_of_tokens(titulo.split())))
        # Marca, modelo, modalidad y ubicación son parte de la identidad de
        # una oportunidad. No mezclar, por ejemplo, Hilux con Corolla.
        clave = (
            n.get("module"), n.get("category"), n.get("listing_type"),
            nlp.normalize(str(n.get("brand") or "")),
            nlp.normalize(str(n.get("model") or "")),
            nlp.normalize(str(n.get("condition") or "")),
            nlp.normalize(str(n.get("city") or "")),
            conceptos,
        )
        grupos.setdefault(clave, []).append(n)

    resultado = []
    for clave, group in grupos.items():
        m, c, listing_type, brand, model, condition, city, conceptos = clave
        confirmadores = {
            n.get("owner_id") for n in group
            if n.get("owner_id") is not None and vigente(n)
        }
        resultado.append({
            "module": m, "category": c, "listing_type": listing_type,
            "brand": brand or None, "model": model or None,
            "condition": condition or None, "city": city or None,
            "conceptos": list(conceptos),
            "compradores_confirmados": len(confirmadores),
            "necesidades": len(group),
            "need_ids": [n["id"] for n in group if "id" in n],
            "presupuestos": [n.get("budget_max") for n in group if n.get("budget_max")],
            "ciudades": sorted({n.get("city") for n in group if n.get("city")}),
        })
    return resultado
