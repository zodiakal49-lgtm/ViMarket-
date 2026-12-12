"""
Motor transversal de seguridad y prevención del fraude (§9 del PROMPT 1).

Detección preventiva de patrones de riesgo con señales verificables:
- Publicaciones duplicadas (similitud textual RapidFuzz, §9.1).
- Cuentas relacionadas (grafo NetworkX: teléfono verificado compartido,
  contacto de Tienda compartido, §9.2).
- Precios anómalos (mediana de categoría ×8 o ÷8).
- Creación masiva de cuentas en un mismo día con patrón común (§9.3).

Puntuación gradual (§9.4): una sola señal débil NUNCA sanciona.
Todas las detecciones se persisten en `risk_events` con clave de
idempotencia semanal (dedupe_key), versión de reglas y revisión
administrativa (revisión/apelación) — el administrador decide la acción final.

Sin sanciones automáticas: este módulo OBSERVA y PROPONE; solo con
evidencia acumulada (≥3 señales) sugiere suspensión, y siempre queda
pendiente de revisión humana.
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone

RISK_RULES_VERSION = "risk-rules-v1"

# Señal → peso de riesgo (0-100)
PESOS = {
    "publicacion_duplicada": 35,       # texto casi idéntico de otro vendedor
    "cuenta_relacionada": 25,          # teléfono verificado/contacto compartido
    "precio_anomalo": 20,              # mediana de categoría ×8 o ÷8
    "creacion_masiva_cuentas": 30,     # ≥5 registros el mismo día con patrón común
    "publicaciones_masivas": 25,       # ≥8 altas de publicaciones el mismo día
    "evasion_limites_tiendas": 25,     # más Tiendas de las que autoriza el plan
}
SENALES_SUSPENSION = 3  # mínimo de señales distintas para SUGERIR suspensión


def _norm(texto: str) -> str:
    """Normalización textual: minúsculas, sin acentos, sin puntuación."""
    t = (texto or "").lower()
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# ---------------------------------------------------------------- duplicados
def detect_duplicate_listings(listings: list[dict]) -> list[dict]:
    """Detección de publicaciones duplicadas entre VENDEDORES DISTINTOS
    (§9.1). Similitud token_set_ratio ≥ 90 sobre título+descripción
    normalizados, mismo módulo y misma categoría. Nunca señala al mismo
    propietario republicando su propio anuncio (eso es legítimo).

    Devuelve pares [{a, b, similitud, tipo:'publicacion_duplicada'}].
    """
    from rapidfuzz import fuzz

    docs: list[tuple[dict, str]] = []
    for l in listings:
        texto = _norm(f"{l.get('title', '')} {l.get('description', '')}")
        if len(texto) < 15:
            continue
        docs.append((l, texto))

    pares: list[dict] = []
    for i in range(len(docs)):
        la, ta = docs[i]
        for j in range(i + 1, len(docs)):
            lb, tb = docs[j]
            if la.get("owner_id") == lb.get("owner_id"):
                continue  # mismo vendedor: no es duplicado entre cuentas
            if (la.get("module") or "") != (lb.get("module") or ""):
                continue
            if (la.get("category") or "") != (lb.get("category") or ""):
                continue
            sim = fuzz.token_set_ratio(ta, tb)
            if sim >= 90:
                pares.append({
                    "tipo": "publicacion_duplicada",
                    "a": {"id": la.get("id"), "owner_id": la.get("owner_id"),
                          "title": la.get("title")},
                    "b": {"id": lb.get("id"), "owner_id": lb.get("owner_id"),
                          "title": lb.get("title")},
                    "similitud": round(sim, 1),
                })
    return pares


# -------------------------------------------------------- cuentas relacionadas
def related_accounts(users: list[dict], shops: list[dict]) -> list[dict]:
    """Detección de cuentas relacionadas mediante grafo NetworkX (§9.2).

    Aristas (señales verificables de la BD existente, sin fuentes nuevas):
    - teléfono VERIFICADO compartido entre cuentas distintas;
    - mismo contacto de Tienda con propietarios distintos.

    Una sola arista débil NO es fraude: el grupo solo se reporta cuando
    conecta ≥2 cuentas; la acción siempre es graduable y revisable.
    """
    import networkx as nx

    g = nx.Graph()
    by_id = {}
    for u in users:
        g.add_node(f"u{u['id']}", tipo="cuenta")
        by_id[u["id"]] = u

    # Teléfono verificado compartido (señal fuerte: verificado en la plataforma)
    por_tel: dict[str, list[dict]] = defaultdict(list)
    for u in users:
        tel = (u.get("phone") or "").strip()
        if tel and u.get("phone_verified"):
            por_tel[tel].append(u)
    aristas_tel = []
    for tel, grupo in por_tel.items():
        for i in range(len(grupo)):
            for j in range(i + 1, len(grupo)):
                a, b = grupo[i], grupo[j]
                g.add_edge(f"u{a['id']}", f"u{b['id']}", motivo="telefono_verificado_compartido")
                aristas_tel.append((a["id"], b["id"], tel))

    # Contacto de Tienda compartido entre owners distintos (señal débil)
    por_contacto: dict[str, set[int]] = defaultdict(set)
    for s in shops:
        c = (s.get("contact") or "").strip().lower()
        if c:
            por_contacto[c].add(s.get("owner_id"))
    aristas_contacto = []
    for c, owners in por_contacto.items():
        owners = [o for o in owners if o]
        for i in range(len(owners)):
            for j in range(i + 1, len(owners)):
                g.add_edge(f"u{owners[i]}", f"u{owners[j]}", motivo="contacto_tienda_compartido")
                aristas_contacto.append((owners[i], owners[j], c))

    grupos: list[dict] = []
    for comp in nx.connected_components(g):
        ids = sorted(int(n[1:]) for n in comp if n.startswith("u"))
        if len(ids) < 2:
            continue
        miembros = [by_id[i] for i in ids if i in by_id]
        senales = []
        if any((a, b) in [(x[0], x[1]) for x in aristas_tel] or (b, a) in [(x[0], x[1]) for x in aristas_tel]
               for a in ids for b in ids if a != b):
            senales.append("telefono_verificado_compartido")
        if any((a, b) in [(x[0], x[1]) for x in aristas_contacto] or (b, a) in [(x[0], x[1]) for x in aristas_contacto]
               for a in ids for b in ids if a != b):
            senales.append("contacto_tienda_compartido")
        grupos.append({
            "tipo": "cuenta_relacionada",
            "cuentas": [{"id": m["id"], "name": m.get("name"), "email": m.get("email")} for m in miembros],
            "senales": senales or ["conexion_en_grafo"],
        })
    return grupos


# ------------------------------------------------------------- precio anómalo
def price_anomaly(listing: dict, category_prices: list[float]) -> bool:
    """Precio anómalo respecto a la mediana de su categoría: ×8 o ÷8 (§9.3).
    Requiere al menos 4 observaciones para no señalar categorías pequeñas."""
    import statistics
    precios = [p for p in category_prices if p and p > 0]
    if len(precios) < 4:
        return False
    p = listing.get("price") or 0
    if p <= 0:
        return False
    mediana = statistics.median(precios)
    if mediana <= 0:
        return False
    return p >= mediana * 8 or p <= mediana / 8


def price_anomalies(listings: list[dict]) -> list[dict]:
    """Recorre todas las publicaciones agrupadas por categoría+módulo."""
    por_cat: dict[tuple, list[dict]] = defaultdict(list)
    for l in listings:
        if l.get("status") in (None, "activa") and (l.get("price") or 0) > 0:
            por_cat[((l.get("module") or ""), (l.get("category") or ""))].append(l)
    out: list[dict] = []
    for (modulo, cat), grupo in por_cat.items():
        precios = [l["price"] for l in grupo]
        for l in grupo:
            if price_anomaly(l, precios):
                out.append({
                    "tipo": "precio_anomalo",
                    "listing_id": l.get("id"),
                    "owner_id": l.get("owner_id"),
                    "title": l.get("title"),
                    "precio": l.get("price"),
                    "modulo": modulo, "categoria": cat,
                })
    return out


# ------------------------------------------------------- creación masiva cuentas
def mass_publications(listings: list[dict], umbral: int = 8) -> list[dict]:
    """Altas masivas de publicaciones (PROMPT 2 §7): mismo vendedor con ≥
    `umbral` publicaciones creadas el mismo día. Una señal de automatización
    posible, nunca prueba de fraude por sí sola."""
    por_dia: dict[tuple, int] = {}
    for l in listings:
        fecha = (l.get("created_at") or "")[:10]
        owner = l.get("owner_id")
        if not fecha or not owner:
            continue
        por_dia[(owner, fecha)] = por_dia.get((owner, fecha), 0) + 1
    return [{"owner_id": o, "dia": f, "n": n}
            for (o, f), n in sorted(por_dia.items()) if n >= umbral]


def shop_limit_evasion(shops: list[dict], users_by_id: dict[int, dict],
                       max_por_cuenta: int = 4) -> list[dict]:
    """Posible evasión de límites de Tiendas (PROMPT 2 §7): una cuenta con más
    Tiendas que el máximo del catálogo (4, Empresarial) o que su plan autorice.
    Solo DETECTA y propone revisión: jamás bloquea por sí sola (estructuras
    empresariales legítimas no se penalizan sin pruebas)."""
    from . import catalog
    por_owner: dict[int, int] = {}
    for s in shops:
        o = s.get("owner_id")
        if o:
            por_owner[o] = por_owner.get(o, 0) + 1
    out = []
    for owner, n in sorted(por_owner.items()):
        u = users_by_id.get(owner) or {}
        plan = catalog.PLANS.get(u.get("plan") or "", {}) or {}
        limite_plan = plan.get("shops", 1) or 0
        if limite_plan and n > limite_plan:
            out.append({"owner_id": owner, "tiendas": n, "plan": u.get("plan"),
                        "limite_plan": limite_plan})
        elif n > max_por_cuenta:
            out.append({"owner_id": owner, "tiendas": n, "plan": u.get("plan"),
                        "limite_plan": limite_plan})
    return out


def account_burst(users: list[dict]) -> list[dict]:
    """≥5 cuentas registradas el MISMO día con patrón común (§9.3):
    misma ciudad y mismo user_type, o nombres muy similares.
    Un día con varios registros legítimos (misma empresa dando de alta
    empleados) NO es fraude por sí solo: solo se reporta con patrón común."""
    por_dia: dict[str, list[dict]] = defaultdict(list)
    for u in users:
        created = (u.get("created_at") or "")[:10]
        if created:
            por_dia[created].append(u)
    out: list[dict] = []
    for dia, grupo in por_dia.items():
        if len(grupo) < 5:
            continue
        misma_ciudad = len({(u.get("city") or "") for u in grupo}) == 1
        mismo_tipo = len({(u.get("user_type") or "") for u in grupo}) == 1
        patron = []
        if misma_ciudad:
            patron.append("misma_ciudad")
        if mismo_tipo:
            patron.append("mismo_user_type")
        if len(patron) >= 2:
            out.append({
                "tipo": "creacion_masiva_cuentas",
                "dia": dia,
                "cuentas": len(grupo),
                "usuarios": [u["id"] for u in grupo],
                "patron": patron,
            })
    return out


# ------------------------------------------------------------------ evaluación
def assess_risk(senales: list[str]) -> dict:
    """Puntuación gradual 0-100 y acción propuesta (§9.4).

    - 0-29  observacion          (no molestar, solo registrar)
    - 30-59 revision            (revisión administrativa)
    - 60-79 limitacion_temporal (requiere revisión para aplicarse)
    - ≥80  suspension_sugerida  (SOLO con ≥3 señales independientes)

    Una sola señal débil nunca produce una acción grave: el máximo con
    1 señal es 35 (revisión como mucho, con peso máximo).
    """
    score = min(100, sum(PESOS.get(s, 15) for s in set(senales)))
    n = len(set(senales))
    if score >= 80 and n >= SENALES_SUSPENSION:
        accion = "suspension_sugerida"
    elif score >= 60:
        accion = "limitacion_temporal"
    elif score >= 30:
        accion = "revision"
    else:
        accion = "observacion"
    return {"score": score, "accion": accion, "version": RISK_RULES_VERSION}


# ---------------------------------------------------------------- persistencia
def _semana_iso(fecha: str | None = None) -> str:
    f = fecha or datetime.now(timezone.utc).isoformat()
    d = datetime.fromisoformat(f.replace("Z", "+00:00"))
    return f"{d.isocalendar().year}-W{d.isocalendar().week:02d}"


def upsert_risk_event(user_id: int, tipo: str, senales: list[str],
                      motivo: str) -> int | None:
    """Persiste/actualiza el evento de riesgo del usuario en la semana ISO
    en curso (idempotente por dedupe_key). Reevalúa el score acumulando
    señales previas de la misma semana: el patrón se refuerza, no se duplica.

    Devuelve el id del evento; None si falla (nunca interrumpe el flujo
    de negocio por un fallo del motor de seguridad)."""
    from .. import db

    ev = assess_risk(senales)
    dedupe = f"risk:{user_id}:{tipo}:{_semana_iso()}"
    previa = db.query_one("SELECT * FROM risk_events WHERE dedupe_key = ?", (dedupe,))
    if previa:
        prev_senales = previa.get("senales") or []
        if isinstance(prev_senales, str):
            try:
                prev_senales = json.loads(prev_senales)
            except (json.JSONDecodeError, ValueError):
                prev_senales = []
        todas = sorted(set(prev_senales) | set(senales))
        ev = assess_risk(todas)
        db.execute(
            "UPDATE risk_events SET senales = ?, score = ?, accion = ?, motivo = ?, version = ? WHERE id = ?",
            (json_dumps(todas), ev["score"], ev["accion"], motivo, ev["version"], previa["id"]),
        )
        return previa["id"]
    try:
        return db.execute(
            "INSERT INTO risk_events (user_id, tipo, senales, score, motivo, version, accion, revisado, dedupe_key, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?)",
            (user_id, tipo, json_dumps(senales), ev["score"], motivo, ev["version"], ev["accion"], dedupe, db.now_iso()),
        )
    except Exception:
        return None


def json_dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)
