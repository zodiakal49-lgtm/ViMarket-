"""Inteligencia de Mercado de ViMarket.

Niveles oficiales (catálogo nuevo):
- Básica: plan "premium" (Tienda Premium).
- Profesional: plan "business" (Tienda Business).
- Empresarial: plan "empresarial" (Tienda Empresarial).

Reglas:
- Solo datos reales de la base (necesidades, publicaciones, eventos).
- Cuando la muestra es insuficiente se indica observaciones y no se inventa tendencia.
- Nunca se revelan datos privados ni identificables de terceros vendedores.
- La autorización se aplica en backend (plans.intelligence_level) antes de servir datos.
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from . import contracts
from .catalog import INTELLIGENCE_LEVELS

try:
    import numpy as np
except Exception:
    np = None

MIN_SAMPLE = 5

TZ = timezone(timedelta(hours=1))


def _now():
    return datetime.now(timezone.utc)


def _parse_dt(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except Exception:
        return None


def _sample(n):
    return {
        "observaciones": int(n),
        "suficiente": int(n) >= MIN_SAMPLE,
        "nota": None if int(n) >= MIN_SAMPLE else
        f"Muestra insuficiente ({n} observaciones, mínimo {MIN_SAMPLE}); datos orientativos.",
    }


def _daily_slope(dates, values):
    """Pendiente diaria de una serie temporal. None si hay <3 puntos o sin numpy."""
    if np is None or len(dates) < 3:
        return None
    try:
        base = min(dates)
        x = np.array([(d - base).total_seconds() / 86400.0 for d in dates], dtype=float)
        y = np.array([float(v) for v in values], dtype=float)
        if len(set(x.tolist())) < 2:
            return None
        return float(np.polyfit(x, y, 1)[0])
    except Exception:
        return None


def _level_rank(level):
    try:
        return INTELLIGENCE_LEVELS.index(level)
    except ValueError:
        return -1


def _percentile(sorted_vals, q):
    if not sorted_vals:
        return None
    k = (len(sorted_vals) - 1) * q
    f = math.floor(k)
    c = min(f + 1, len(sorted_vals) - 1)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f)


def _bump(d, key, field, amount=1):
    e = d.setdefault(key, {})
    e[field] = e.get(field, 0) + amount


def market_intelligence(level, needs, listings, events, days=7, user_id=None, user_shops=None):
    """Devuelve el panel de Inteligencia de Mercado para el nivel solicitado.

    needs/listings/events: listas de diccionarios ya autorizadas (propias o agregadas
    y anonimizadas). user_id: id del vendedor consultante. user_shops: tiendas propias.
    """
    since = _now() - timedelta(days=days)
    panel = {
        "nivel": level,
        "periodo_dias": days,
        "generado": _now().isoformat(),
    }

    wants_professional = _level_rank(level) >= 1
    wants_enterprise = _level_rank(level) >= 2

    listings = contracts.normalize_listings(listings)
    needs = contracts.normalize_needs(needs)
    events = contracts.normalize_events(events)

    my_listings = [l for l in listings if user_id is None or str(l.get("user_id")) == str(user_id)]
    my_shop_ids = {str(s.get("id")) for s in (user_shops or [])}

    # ---------- Nivel Básico: rendimiento propio y demanda ----------
    events_by_listing = defaultdict(lambda: defaultdict(int))
    search_events = []
    for e in events:
        kind = e.get("kind") or e.get("event") or ""
        ts = _parse_dt(e.get("created_at") or e.get("ts"))
        if kind in ("search", "ai_search"):
            if ts is None or ts >= since:
                search_events.append(e)
        lid = e.get("listing_id")
        if lid:
            events_by_listing[str(lid)][kind] += 1

    rendimiento = []
    for l in my_listings:
        lid = str(l.get("id"))
        stats = events_by_listing.get(lid, {})
        views = stats.get("view", 0)
        favs = stats.get("favorite", 0)
        contacts = stats.get("contact", 0)
        rendimiento.append({
            "listing_id": l.get("id"),
            "titulo": l.get("title"),
            "modulo": l.get("module"),
            "categoria": l.get("category"),
            "visualizaciones": views,
            "favoritos": favs,
            "contactos": contacts,
        })

    evolucion = defaultdict(list)
    for e in events:
        lid = e.get("listing_id")
        kind = e.get("kind") or ""
        ts = _parse_dt(e.get("created_at") or e.get("ts"))
        if lid and kind in ("view", "contact") and ts:
            evolucion[str(lid)].append(ts)
    for r in rendimiento:
        ts_list = evolucion.get(str(r["listing_id"]), [])
        daily = defaultdict(int)
        for ts in ts_list:
            daily[ts.date().isoformat()] += 1
        if daily:
            dates = sorted(daily)
            r["evolucion_interes"] = _daily_slope([_parse_dt(d) for d in dates],
                                                  [daily[d] for d in dates])
        else:
            r["evolucion_interes"] = None

    mejores = sorted(rendimiento, key=lambda r: (r["contactos"], r["visualizaciones"]), reverse=True)[:5] \
        if rendimiento else []
    pocas_contactos = [r for r in rendimiento if r["visualizaciones"] >= 5 and r["contactos"] == 0]
    baja_actividad = [r for r in rendimiento if r["visualizaciones"] < 3]

    panel["rendimiento_publicaciones"] = {
        "publicaciones": rendimiento,
        "mejores_publicaciones": mejores,
        "visitas_pocos_contactos": pocas_contactos,
        "baja_actividad": baja_actividad,
        "comparacion_propias": {
            "total_publicaciones": len(rendimiento),
            "total_visualizaciones": sum(r["visualizaciones"] for r in rendimiento),
            "total_contactos": sum(r["contactos"] for r in rendimiento),
        },
        "muestra": _sample(len(rendimiento)),
    }

    # Demanda: búsquedas y necesidades
    term_counts = defaultdict(int)
    for e in search_events:
        q = (e.get("query") or e.get("term") or "").strip().lower()
        if q:
            term_counts[q] += 1
    demand_by_category = defaultdict(int)
    for n in needs:
        if n.get("category"):
            demand_by_category[n["category"]] += 1
    demand_by_city = defaultdict(int)
    for n in needs:
        if n.get("city"):
            demand_by_city[n["city"]] += 1
    search_daily = defaultdict(int)
    for e in search_events:
        ts = _parse_dt(e.get("created_at") or e.get("ts"))
        if ts:
            search_daily[ts.date().isoformat()] += 1

    panel["demanda_mercado"] = {
        "top_busquedas": sorted(term_counts.items(), key=lambda kv: -kv[1])[:10],
        "demanda_por_categoria": dict(demand_by_category),
        "demanda_por_ciudad": dict(demand_by_city),
        "evolucion_busquedas": _daily_slope(
            sorted(_parse_dt(d) for d in search_daily),
            [search_daily[d] for d in sorted(search_daily)]) if search_daily else None,
        "muestra_demanda": _sample(len(needs)),
    }

    active_by_module = defaultdict(int)
    for l in listings:
        if l.get("status") == "activa":
            active_by_module[l.get("module")] += 1
    panel["oferta_activa_por_modulo"] = dict(active_by_module)

    # Alertas y recomendaciones (nivel básico)
    alertas = []
    if pocas_contactos:
        alertas.append({"tipo": "visitas_sin_contactos",
                        "mensaje": "Tienes publicaciones con muchas visitas y ningún contacto; revisa precio, fotos y descripción.",
                        "publicaciones": [r["listing_id"] for r in pocas_contactos[:5]]})
    if baja_actividad:
        alertas.append({"tipo": "actividad_baja",
                        "mensaje": "Publicaciones con actividad muy baja; considera mejorar su contenido.",
                        "publicaciones": [r["listing_id"] for r in baja_actividad[:5]]})
    top_cats = sorted(demand_by_category.items(), key=lambda kv: -kv[1])[:3]
    my_cats = {l.get("category") for l in my_listings}
    for cat, cnt in top_cats:
        if cat and cat in my_cats and cnt >= MIN_SAMPLE:
            alertas.append({"tipo": "necesidades_relacionadas",
                            "mensaje": f"Hay {cnt} necesidades activas en tu categoría '{cat}'.",
                            "categoria": cat})
    panel["alertas"] = alertas

    recomendaciones = []
    for r in pocas_contactos[:3]:
        recomendaciones.append({
            "tipo": "mejorar_contenido",
            "listing_id": r["listing_id"],
            "porque": f"Recibió {r['visualizaciones']} visitas y 0 contactos; el contenido o el precio no están convirtiendo.",
        })
    for cat, cnt in top_cats:
        if cat and cat not in my_cats and cnt >= MIN_SAMPLE * 2:
            recomendaciones.append({
                "tipo": "nueva_categoria",
                "categoria": cat,
                "porque": f"{cnt} necesidades activas sin oferta tuya en esa categoría.",
            })
    panel["recomendaciones"] = recomendaciones

    if not wants_professional:
        return panel

    # ---------- Nivel Profesional: precios, competencia, oportunidades ----------
    try:
        from . import opportunities as opp_engine
    except Exception:
        opp_engine = None

    price_by_cat = defaultdict(list)
    for l in listings:
        if l.get("price") is not None and l.get("category"):
            try:
                price_by_cat[l["category"]].append(float(l["price"]))
            except (TypeError, ValueError):
                continue

    comparador = {}
    for cat, prices in price_by_cat.items():
        sp = sorted(prices)
        comparador[cat] = {
            "min": sp[0],
            "max": sp[-1],
            "mediana": _percentile(sp, 0.5),
            "media": round(sum(sp) / len(sp), 2),
            "ofertas_comparables": len(sp),
            "muestra": _sample(len(sp)),
        }
    panel["comparador_precios"] = comparador

    posicion = {}
    if user_id is not None:
        for l in my_listings:
            if l.get("price") is None or not l.get("category"):
                continue
            cat = l["category"]
            stats = comparador.get(cat)
            if not stats or stats["ofertas_comparables"] < 2:
                continue
            p = float(l["price"])
            lo, hi = stats["min"], stats["max"]
            if hi == lo:
                pos = 1
            else:
                pos = max(1, min(stats["ofertas_comparables"],
                                 sum(1 for x in price_by_cat[cat] if x < p) + 1))
            fuera = p < lo * 0.7 or p > hi * 1.4
            posicion[str(l["id"])] = {
                "precio": p,
                "posicion_aproximada": f"{pos} de {stats['ofertas_comparables']}",
                "fuera_de_rango": fuera,
                "rango_mercado": [lo, hi],
            }
    panel["posicion_precio_propio"] = posicion

    # Evolución de precios del mercado
    price_daily = defaultdict(list)
    for l in listings:
        ts = _parse_dt(l.get("created_at"))
        if ts and l.get("price") is not None and l.get("category"):
            price_daily[l["category"]].append((ts, float(l["price"])))
    evol_precios = {}
    for cat, series in price_daily.items():
        series.sort()
        slope = _daily_slope([s[0] for s in series], [s[1] for s in series])
        if slope is not None:
            evol_precios[cat] = {"tendencia_precio_por_dia": round(slope, 4), "muestra": _sample(len(series))}
    panel["evolucion_precios"] = evol_precios

    # Competencia (agregada y anónima)
    competencia = {}
    if user_id is not None:
        sellers_by_cat = defaultdict(set)
        listings_by_cat = defaultdict(int)
        by_cat_city = defaultdict(set)
        for l in listings:
            if not l.get("category"):
                continue
            listings_by_cat[l["category"]] += 1
            if l.get("user_id") is not None:
                sellers_by_cat[l["category"]].add(str(l["user_id"]))
            if l.get("city"):
                by_cat_city[l["category"]].add(l["city"])
        for cat, n_list in listings_by_cat.items():
            n_sellers = len(sellers_by_cat.get(cat, set()))
            nivel_comp = "alta" if n_sellers >= 6 else ("media" if n_sellers >= 3 else "baja")
            competencia[cat] = {
                "ofertas_activas": n_list,
                "vendedores_activos": n_sellers,
                "nivel_competencia": nivel_comp,
                "zonas": sorted(z for z in by_cat_city.get(cat, set()) if z)[:10],
                "muestra": _sample(n_list),
            }
    panel["competencia"] = competencia

    # Demanda no cubierta
    gaps = []
    if opp_engine is not None:
        try:
            gaps = opp_engine.category_demand_gaps(needs, listings) or []
        except Exception:
            gaps = []
    uncovered = []
    for g in gaps:
        cat = g.get("category") if isinstance(g, dict) else g
        demand = demand_by_category.get(cat, 0)
        supply = len([l for l in listings if l.get("category") == cat and l.get("status") == "activa"])
        if demand > 0 and supply < demand:
            uncovered.append({
                "categoria": cat,
                "necesidades": demand,
                "ofertas_activas": supply,
                "brecha": demand - supply,
            })
    panel["demanda_no_cubierta"] = {
        "brechas": uncovered[:10],
        "muestra": _sample(len(needs)),
    }

    # Oportunidades priorizadas
    oportunidades = []
    if opp_engine is not None and user_id is not None:
        try:
            opps = opp_engine.opportunities_for_seller(my_listings, needs, listings) or []
        except Exception:
            opps = []
        for o in opps[:20]:
            if not isinstance(o, dict):
                continue
            cat = o.get("category") or o.get("categoria")
            demand = demand_by_category.get(cat, 0)
            supply = len([l for l in listings if l.get("category") == cat and l.get("status") == "activa"])
            oportunidades.append({
                **o,
                "prioridad": demand - supply,
                "porque": f"Demanda {demand} frente a {supply} ofertas activas en '{cat}'.",
                "compatible_con_tu_actividad": cat in {l.get("category") for l in my_listings},
            })
        oportunidades.sort(key=lambda o: -o.get("prioridad", 0))
    panel["oportunidades_priorizadas"] = oportunidades[:10]

    # Conversión
    conversion_pub = []
    for r in rendimiento:
        v = r["visualizaciones"]
        conversion_pub.append({
            "listing_id": r["listing_id"],
            "visitas_a_favoritos": round(r["favoritos"] / v, 3) if v else None,
            "visitas_a_contactos": round(r["contactos"] / v, 3) if v else None,
        })
    conv_by_cat = defaultdict(lambda: [0, 0, 0])
    for r in rendimiento:
        if r["categoria"]:
            conv_by_cat[r["categoria"]][0] += r["visualizaciones"]
            conv_by_cat[r["categoria"]][1] += r["favoritos"]
            conv_by_cat[r["categoria"]][2] += r["contactos"]
    conversion_cat = {c: {"visitas_a_favoritos": round(f / v, 3) if v else None,
                          "visitas_a_contactos": round(k / v, 3) if v else None}
                      for c, (v, f, k) in conv_by_cat.items() if v}
    panel["conversion"] = {
        "por_publicacion": conversion_pub,
        "por_categoria": conversion_cat,
    }

    # Recomendaciones avanzadas
    rec_avanzadas = []
    for lid, pos in posicion.items():
        if pos["fuera_de_rango"]:
            rec_avanzadas.append({
                "tipo": "precio_fuera_de_mercado",
                "listing_id": lid,
                "porque": f"Tu precio {pos['precio']} queda fuera del rango comparable {pos['rango_mercado']}.",
            })
    for cat, c in competencia.items():
        if c["nivel_competencia"] == "baja" and c["ofertas_activas"] >= 1:
            rec_avanzadas.append({
                "tipo": "competencia_baja",
                "categoria": cat,
                "porque": f"Solo {c['vendedores_activos']} vendedores activos en '{cat}'.",
            })
    for u in uncovered:
        if u["brecha"] >= MIN_SAMPLE:
            rec_avanzadas.append({
                "tipo": "demanda_creciente",
                "categoria": u["categoria"],
                "porque": f"{u['necesidades']} necesidades y solo {u['ofertas_activas']} ofertas.",
            })
    panel["recomendaciones_avanzadas"] = rec_avanzadas[:10]
    panel["privacidad_nota"] = (
        "Los datos de competencia están agregados y anonimizados; "
        "nunca se muestran datos identificables de otros vendedores.")

    if not wants_enterprise:
        return panel

    # ---------- Nivel Empresarial: panel multitienda y estrategia ----------
    shops = list(user_shops or [])
    shops_panel = []
    for s in shops:
        sid = str(s.get("id"))
        shop_listings = [l for l in listings if str(l.get("shop_id")) == sid]
        best = None
        for l in shop_listings:
            st = events_by_listing.get(str(l.get("id")), {})
            views = st.get("view", 0)
            if best is None or views > best["visualizaciones"]:
                best = {"listing_id": l.get("id"), "titulo": l.get("title"), "visualizaciones": views}
        shops_panel.append({
            "shop_id": s.get("id"),
            "nombre": s.get("name"),
            "modulo": s.get("module"),
            "publicaciones": len(shop_listings),
            "vistas": sum(events_by_listing.get(str(l.get("id")), {}).get("view", 0) for l in shop_listings),
            "mejor_publicacion": best,
        })

    por_modulo = defaultdict(lambda: {"tiendas": 0, "publicaciones": 0, "vistas": 0})
    for s in shops_panel:
        m = por_modulo[s["modulo"]]
        m["tiendas"] += 1
        m["publicaciones"] += s["publicaciones"]
        m["vistas"] += s["vistas"]
    por_ciudad = defaultdict(lambda: {"publicaciones": 0})
    for l in listings:
        if str(l.get("user_id")) == str(user_id) and l.get("city"):
            por_ciudad[l["city"]]["publicaciones"] += 1

    panel["panel_consolidado"] = {
        "tiendas": shops_panel,
        "por_modulo": dict(por_modulo),
        "por_ciudad": {k: v["publicaciones"] for k, v in por_ciudad.items()},
        "totales": {
            "tiendas": len(shops_panel),
            "publicaciones": sum(s["publicaciones"] for s in shops_panel),
            "vistas": sum(s["vistas"] for s in shops_panel),
            "contactos": sum(r["contactos"] for r in rendimiento),
        },
        "muestra": _sample(len(shops_panel)),
    }

    # Expansión
    expansion = []
    presence_cities = {l.get("city") for l in my_listings if l.get("city")}
    for city, demand in demand_by_city.items():
        if not city:
            continue
        supply = len([l for l in listings if l.get("city") == city and l.get("status") == "activa"])
        ratio = (supply / demand) if demand else None
        expansion.append({
            "ciudad": city,
            "demanda": demand,
            "ofertas": supply,
            "ratio_oferta_demanda": round(ratio, 2) if ratio is not None else None,
            "interes_para_expandir": bool(demand >= MIN_SAMPLE and ratio is not None and ratio <= 1.5
                                          and city not in presence_cities),
        })
    expansion.sort(key=lambda e: -e["demanda"])
    panel["analisis_expansion"] = expansion[:15]

    # Estrategia
    evol_oferta = defaultdict(list)
    for l in listings:
        ts = _parse_dt(l.get("created_at"))
        if ts:
            evol_oferta[l.get("module")].append(ts)
    inteligencia_estrategica = {}
    for mod, ts_list in evol_oferta.items():
        daily = defaultdict(int)
        for ts in ts_list:
            daily[ts.date().isoformat()] += 1
        slope = _daily_slope([_parse_dt(d) for d in sorted(daily)],
                             [daily[d] for d in sorted(daily)])
        inteligencia_estrategica[str(mod)] = {
            "tendencia_oferta_por_dia": round(slope, 4) if slope is not None else None,
            "muestra": _sample(len(ts_list)),
        }
    gaps_modulo = defaultdict(int)
    for u in uncovered:
        for l in listings:
            if l.get("category") == u["categoria"]:
                gaps_modulo[l.get("module")] += 1
                break
    inteligencia_estrategica["gaps_por_modulo"] = dict(gaps_modulo)
    panel["inteligencia_estrategica"] = inteligencia_estrategica

    panel["informes"] = {
        "periodo_dias": days,
        "resumen": {
            "tiendas": len(shops_panel),
            "publicaciones": sum(s["publicaciones"] for s in shops_panel),
            "vistas": sum(s["vistas"] for s in shops_panel),
            "contactos": sum(r["contactos"] for r in rendimiento),
        },
        "exportacion": {
            "csv": "/api/intelligence/report.csv",
            "formatos": ["csv", "pdf"],
            "nota": "CSV operativo; PDF requiere credenciales de render externo o librería del sistema.",
        },
    }
    panel["seguimiento_oportunidades"] = {
        "endpoints": [
            "GET /api/intelligence/opportunities",
            "POST /api/intelligence/opportunities",
            "PATCH /api/intelligence/opportunities/{id}",
        ],
        "estados": ["detectada", "en_evaluacion", "atendida", "descartada"],
        "nota": "Gestión y estados de oportunidades disponibles solo en el nivel Empresarial.",
    }
    panel["privacidad_nota"] = panel.get("privacidad_nota") + " Panel consolidado limitado a tiendas propias."

    return panel
