"""Detección de intención de compra (PROMPT 1 §7 y DECISIONES §4).

Niveles distinguibles y NUNCA intercambiables:
- busqueda: la persona consulta un producto. NO demuestra intención.
- interes: atención repetida (búsquedas/vistas repetidas en una categoría,
  en más de un momento). Sigue sin ser compra.
- intencion: señales CONVERGENTES e independientes (interés + acción explícita
  de acercamiento: contacto, favorito, solicitud de ofertas, contacto repetido
  con la misma publicación).
- demanda_confirmada: SOLO cuando el usuario publica y CONFIRMA una necesidad.
  Jamás se infiere del comportamiento.

Reglas deterministas y explicables (cada nivel conserva su PROCEDENCIA).
Una búsqueda aislada jamás se convierte en demanda ni en lead facturable.
La confirmación humana (§7.4) se pide al usuario; su respuesta (confirmar o
rechazar) se registra como etiqueta de aprendizaje (§7.5).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import json

MALABO_TZ = ZoneInfo("Africa/Malabo")

NIVEL_BUSQUEDA = "busqueda"
NIVEL_INTERES = "interes"
NIVEL_INTENCION = "intencion"
NIVEL_CONFIRMADA = "demanda_confirmada"

NIVELES = (NIVEL_BUSQUEDA, NIVEL_INTERES, NIVEL_INTENCION, NIVEL_CONFIRMADA)
RANGO_NIVEL = {n: i for i, n in enumerate(NIVELES)}

# Umbrales deterministas, auditables y versionados
VENTANA_DIAS = 7          # señales dentro de la ventana de observación
BUSQUEDAS_INTERES = 3     # ≥3 búsquedas en la misma categoría
VISTAS_INTERES = 4        # o ≥4 interacciones (views/clicks) en la categoría
DIAS_DISTINTOS = 1        # y actividad en ≥2 días naturales distintos
ACCIONES_INTENCION = {"chat_started", "contact", "favorite", "request_offers", "llamada"}
VISTAS_MISMA_PUBLICACION = 2  # vuelve ≥2 veces a la misma publicación


def _parse_ts(ts) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(ts))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed
    except (TypeError, ValueError):
        return None


def classify_user_intent(events: list[dict], user_id: int,
                         now: datetime | None = None) -> dict | None:
    """Nivel de comportamiento del usuario a partir de SUS eventos permitidos.
    Devuelve None si no hay señal alguna. La demanda confirmada SOLO procede de
    una necesidad formal (evento need_created / need_confirmed)."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    desde = now - timedelta(days=VENTANA_DIAS)
    mios = [e for e in events
            if e.get("user_id") == user_id and e.get("module")]
    mios = [e for e in mios if (_t := _parse_ts(e.get("ts"))) and _t >= desde]
    if not mios:
        return None

    busquedas = [e for e in mios if e.get("event_type") == "search"]
    interacciones = [e for e in mios if e.get("event_type") in ("view", "click")]
    acciones = [e for e in mios if e.get("event_type") in ACCIONES_INTENCION]
    necesidades = [e for e in mios if e.get("event_type") in ("need_created", "need_confirmed")]

    dias = {_t.astimezone(MALABO_TZ).date()
            if (_t := _parse_ts(e.get("ts"))) else None for e in mios} - {None}
    senales: list[dict] = []

    # Consultas originales para PREFILL de la confirmación humana. No crean
    # una necesidad ni un lead; solo conservan lo que el usuario buscó.
    consultas = []
    for evento in busquedas:
        meta = evento.get("meta") or {}
        if isinstance(meta, str):
            try:
                meta = json.loads(meta)
            except (json.JSONDecodeError, ValueError):
                meta = {}
        consulta = str(meta.get("query") or "").strip() if isinstance(meta, dict) else ""
        if consulta and consulta.casefold() not in {q.casefold() for q in consultas}:
            consultas.append(consulta[:180])
    consultas = consultas[:5]

    # Demanda confirmada: únicamente necesidad formal del usuario
    if necesidades:
        mods = sorted({e["module"] for e in necesidades})
        cats = sorted({e.get("category") for e in necesidades if e.get("category")})
        return {
            "module": mods[0], "category": cats[0] if cats else None,
            "level": NIVEL_CONFIRMADA, "confidence": 1.0,
            "signals": [{"tipo": "necesidad_confirmada_por_el_usuario",
                         "evento": e.get("event_type"), "ts": e.get("ts")} for e in necesidades],
            "summary": "Necesidad formal registrada y confirmada por el usuario.",
        }

    # Categoría dominante de la actividad (donde se concentra el usuario)
    def _dominante(evts, campo="category"):
        conteo: dict[str, int] = {}
        for e in evts:
            k = e.get(campo) or "(sin categoría)"
            conteo[k] = conteo.get(k, 0) + 1
        return max(conteo.items(), key=lambda kv: kv[1]) if conteo else (None, 0)

    cat_busquedas, n_busq = _dominante(busquedas)
    cat_interaccion, n_inter = _dominante(interacciones)
    module = (busquedas or interacciones or acciones or mios)[0].get("module")
    # Una acción en otro módulo no demuestra intención sobre lo que se buscó.
    acciones_modulo = [e for e in acciones if e.get("module") == module]

    interes = False
    if n_busq >= BUSQUEDAS_INTERES and len(dias) > DIAS_DISTINTOS:
        interes = True
        senales.append({"tipo": "busquedas_repetidas_misma_categoria",
                        "categoria": cat_busquedas, "veces": n_busq, "dias": len(dias)})
    if n_inter >= VISTAS_INTERES and len(dias) > DIAS_DISTINTOS:
        interes = True
        senales.append({"tipo": "interaccion_repetida_misma_categoria",
                        "categoria": cat_interaccion, "veces": n_inter, "dias": len(dias)})

    if not interes:
        if busquedas or interacciones:
            nivel = NIVEL_BUSQUEDA
            confianza = 0.2 if len(busquedas) == 1 and not interacciones else 0.35
            senales.append({"tipo": "busqueda_aislada" if len(busquedas) == 1 and not interacciones
                            else "actividad_ligera",
                            "categoria": cat_busquedas or cat_interaccion,
                            "busquedas": len(busquedas), "interacciones": len(interacciones)})
            return {"module": module, "category": cat_busquedas or cat_interaccion,
                    "level": nivel, "confidence": confianza, "signals": senales,
                    "summary": "Actividad de consulta sin señales suficientes de interés."}
        return None

    if consultas:
        senales.append({"tipo": "consultas_recientes", "consultas": consultas})

    # Intención: interés CONVERGENTE con acción explícita de acercamiento
    if acciones_modulo:
        senales.append({"tipo": "accion_explicita_de_acercamiento",
                        "acciones": sorted({e.get("event_type") for e in acciones_modulo})})
        # reforzamiento: vuelve repetidamente a la misma publicación
        por_publicacion: dict[tuple, int] = {}
        for e in interacciones:
            por_publicacion[(e.get("target_type"), e.get("target_id"))] = \
                por_publicacion.get((e.get("target_type"), e.get("target_id")), 0) + 1
        repetidas = [k for k, v in por_publicacion.items() if v >= VISTAS_MISMA_PUBLICACION]
        if repetidas:
            senales.append({"tipo": "revisita_misma_publicacion", "veces": len(repetidas)})
        conf = min(0.9, 0.55 + 0.1 * len(acciones_modulo) + (0.1 if repetidas else 0.0))
        return {"module": module, "category": cat_busquedas or cat_interaccion,
                "level": NIVEL_INTENCION, "confidence": round(conf, 2),
                "signals": senales,
                "summary": "Interés repetido más acciones explícitas: intención de compra acreditada."}

    return {"module": module, "category": cat_busquedas or cat_interaccion,
            "level": NIVEL_INTERES, "confidence": round(min(0.5, 0.3 + 0.05 * (n_busq + n_inter)), 2),
            "signals": senales,
            "summary": "Atención repetida a una categoría. Aún sin intención acreditada."}


CONFIRMACION_PREGUNTA = ("Hemos observado que estás buscando {categoria} en {modulo}. "
                         "¿Sigues interesado en comprar uno? Puedes confirmar tu necesidad "
                         "y te avisaremos cuando aparezcan ofertas compatibles.")


def pide_confirmacion(nivel: str, confianza: float) -> bool:
    """¿Toca pedir confirmación humana? Solo con intención acreditada (§7.4):
    ni búsqueda ni interés bastan para molestar al usuario."""
    return nivel == NIVEL_INTENCION and confianza >= 0.6
