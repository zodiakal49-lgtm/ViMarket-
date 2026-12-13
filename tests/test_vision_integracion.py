"""Pruebas del PROMPT 1 — INTEGRACIÓN COMPLETA DE LA VISIÓN (§20).

Áreas cubiertas (cada prueba se ejecuta de verdad; nada se marca aprobado
sin ejecución):
1.  Escenarios A/B/C de la demanda (exacta / alternativas explicadas / no resuelta).
2.  Máquina de estados de la demanda confirmada (§6.2-§6.3).
3.  Detección de intención con niveles (§7) + confirmación humana + privacidad.
4.  Conexión bidireccional: nueva oferta frente a demandas registradas (§5.3).
5.  Motor transversal de seguridad: duplicados, cuentas relacionadas, precio
    anómalo, acciones graduales, revisión administrativa, falsos positivos (§9).
6.  OCR limitado a teléfonos (§10) — funciones puras + end-to-end si hay tesseract.
7.  Eventos idempotentes con dead-letter y recuperación (§13).
8.  Métricas administrativas con datos reales (§18).
9.  Auto-recuperación del índice Whoosh.
10. Vendedores referentes y demanda no cubierta con datos agregados (§5.2-C).
"""
import contextlib
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["VIMARKET_DB"] = "/tmp/vimarket_test.db"
os.environ["VIMARKET_INDEX"] = tempfile.mkdtemp(prefix="vimarket_whoosh_vision_")
if os.path.exists("/tmp/vimarket_test.db"):
    os.remove("/tmp/vimarket_test.db")

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app import db  # noqa: E402
from app.seed import seed  # noqa: E402
from app.core import listing_dict, need_dict  # noqa: E402
from app.engine import demand as demand_engine, intent as intent_engine, matching  # noqa: E402
from app.engine import image_moderation as ocr_mod, risk  # noqa: E402

db.init_db()
seed()
client = TestClient(app)

PG_URL = os.environ.get("VIMARKET_DATABASE_URL_TEST", "")


def _headers(email="vision@x.gq"):
    r = client.post("/api/auth/register", json={"email": email, "password": "secret1",
                                                "name": "Vision", "city": "Bata"})
    return {"Authorization": "Bearer " + r.json()["token"]}


def _admin():
    r = client.post("/api/auth/login", json={"email": "admin@vimarket.gq", "password": "admin1234"}).json()
    return {"Authorization": "Bearer " + r["token"]}


def _listing(owner_id: int, title="Toyota Hilux 2019 diesel", **kw) -> int:
    return db.execute(
        "INSERT INTO listings (owner_id, module, category, listing_type, title, description, price, "
        "city, photos, tags, attributes, brand, model, condition, is_part, complete_vehicle, "
        "status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (owner_id, kw.get("module", "vehiculos"), kw.get("category", "Coches"),
         kw.get("listing_type", "venta"), title, kw.get("description", "en buen estado"),
         kw.get("price", 15_000_000), kw.get("city", "Bata"), "[]", "[]", "{}",
         kw.get("brand", "Toyota"), kw.get("model", "Hilux"), kw.get("condition", "Usado"),
         0, 0, "activa", db.now_iso()))


# ================================================================ 1. Escenarios A/B/C
def test_escenario_a_coincidencias_exactas():
    h = _headers("esc_a@x.gq")
    r = client.post("/api/needs", headers=h, json={
        "module": "vehiculos", "title": "Toyota Hilux 2019 diesel", "category": "Coches",
        "brand": "Toyota", "model": "Hilux", "budget_max": 16_000_000, "city": "Bata",
        "listing_type": "venta"}).json()
    res = r["resultado"]
    assert res["estado"] == "con_coincidencias"
    assert res["coincidencias"], "Debe haber al menos la Hilux del seed"


def test_escenario_b_alternativas_explicadas_sin_innegociables():
    """Presupuesto bajo: no hay exactas, pero SÍ alternativas explicadas;
    NINGUNA alternativa incumple marca/modelo (innegociables) y cada una
    explica qué cumple y qué no cumple."""
    need = {"module": "vehiculos", "category": "Coches", "brand": "Toyota", "model": "Hilux",
            "budget_max": 100_000, "city": "Bata", "listing_type": "venta",
            "title": "Toyota Hilux 2019 diesel"}
    listings = [listing_dict(r) for r in db.query("SELECT * FROM listings WHERE status = 'activa' AND sold = 0")]
    res = demand_engine.evaluate_demand(need, listings)
    assert res["estado"] == "con_alternativas"
    alts = res["alternativas"]
    assert alts and len(alts) <= 5, "máximo 5 alternativas"
    for a in alts:
        # nunca incumple innegociables (marca/modelo declarados)
        assert all(d["requisito"] != "marca" and d["requisito"] != "modelo" for d in a["no_cumple"])
        assert a["no_cumple"], "cada alternativa explica sus diferencias"
        assert a["por_que_util"]


def test_escenario_b_alternativas_nunca_relleno_irrelevante():
    need = {"module": "vehiculos", "category": "Coches", "brand": "Toyota", "model": "Hilux",
            "budget_max": 10_000, "listing_type": "venta", "title": "Toyota Hilux 2019 diesel"}
    # una publicación que comparte marca/modelo (afinidad) y otra totalmente ajena
    l_afin = listing_dict({"id": 9001, "owner_id": 1, "module": "vehiculos", "category": "Coches",
                           "listing_type": "venta", "title": "Toyota Hilux 2015",
                           "description": "diesel", "price": 9_000_000, "city": "Malabo",
                           "brand": "Toyota", "model": "Hilux", "tags": [], "status": "activa",
                           "attributes": {}, "sold": 0})
    l_ajena = listing_dict({"id": 9002, "owner_id": 2, "module": "compra_venta",
                            "category": "Moda y complementos", "listing_type": "venta",
                            "title": "Zapatos de fiesta talla 42", "description": "nuevos",
                            "price": 9_000, "city": "Bata", "brand": None, "model": None,
                            "tags": [], "status": "activa", "attributes": {}, "sold": 0})
    alts = demand_engine.useful_alternatives(need, [l_afin, l_ajena])
    ids = [a["listing"]["id"] for a in alts]
    assert 9001 in ids and 9002 not in ids, "no se rellena con irrelevantes"


def test_escenario_c_no_resuelta():
    need = {"module": "vehiculos", "category": "Coches", "brand": "Ferrari", "model": "F40",
            "budget_max": 50_000, "listing_type": "venta", "title": "Ferrari F40 nueva"}
    listings = [listing_dict(r) for r in db.query("SELECT * FROM listings WHERE status = 'activa' AND sold = 0")]
    res = demand_engine.evaluate_demand(need, listings)
    assert res["estado"] == "no_resuelta" and res["demanda_no_cubierta"] is True
    assert "No hemos encontrado" in res["mensaje"] or "Todavía" in res["mensaje"]
    # nunca dice que el producto no existe
    assert "no existe" not in res["mensaje"].lower()


# ================================================================ 2. Máquina de estados
def test_maquina_de_estados_completa():
    h = _headers("estados@x.gq")
    r = client.post("/api/needs", headers=h, json={
        "module": "vehiculos", "title": "Toyota Hilux 2019 diesel", "category": "Coches",
        "brand": "Toyota", "model": "Hilux", "budget_max": 16_000_000, "city": "Bata",
        "vigencia_dias": 30}).json()
    nid = r["id"]
    assert r["demand_state"] == "pendiente_confirmacion"
    # confirmar → snapshot y estado real
    r2 = client.post(f"/api/needs/{nid}/confirmar", headers=h).json()
    assert r2["demand_state"] in ("con_coincidencias", "con_alternativas", "no_resuelta", "en_busqueda")
    need = db.query_one("SELECT * FROM needs WHERE id = ?", (nid,))
    assert need["demand_confirmed_at"] and need["demand_snapshot"]
    snap = need["demand_snapshot"]
    if isinstance(snap, str):
        snap = json.loads(snap)
    assert snap["titulo"] == "Toyota Hilux 2019 diesel" and snap["budget_max"] == 16_000_000
    # modificación sustancial (presupuesto +50%) → reconfirmación exigida
    r3 = client.patch(f"/api/needs/{nid}", headers=h, json={"budget_max": 24_000_000}).json()
    assert r3["cambio_sustancial"] is True
    need = db.query_one("SELECT * FROM needs WHERE id = ?", (nid,))
    assert need["demand_state"] == "pendiente_confirmacion"
    assert need["demand_version"] == 2
    assert need["demand_confirmed_at"] is None  # confirmación anterior invalidada
    # re-confirmación
    r4 = client.post(f"/api/needs/{nid}/confirmar", headers=h).json()
    assert r4["ok"]
    # pausa y reactivación
    assert client.post(f"/api/needs/{nid}/pausar", headers=h).json()["demand_state"] == "pausada"
    assert client.post(f"/api/needs/{nid}/reactivar", headers=h).json()["ok"]
    # cancelación
    assert client.post(f"/api/needs/{nid}/cancelar", headers=h).json()["demand_state"] == "cancelada"
    # una cancelada no se reconfirma
    assert client.post(f"/api/needs/{nid}/confirmar", headers=h).status_code == 400


def test_caducidad_por_vigencia():
    h = _headers("caducidad_vision@x.gq")
    r = client.post("/api/needs", headers=h, json={
        "module": "vehiculos", "title": "Moto Honda", "category": "Motocicletas",
        "vigencia_dias": 1}).json()
    nid = r["id"]
    client.post(f"/api/needs/{nid}/confirmar", headers=h)
    # forzar expires_at en el pasado y ejecutar el ciclo de demanda
    db.execute("UPDATE needs SET expires_at = ? WHERE id = ?",
               ((datetime.now(timezone.utc) - timedelta(days=1)).isoformat(), nid))
    import app.jobs as jobs
    res = jobs.run_job("demanda", jobs.demand_cycle)
    assert res.get("ok", True)
    assert db.query_one("SELECT demand_state FROM needs WHERE id = ?", (nid,))["demand_state"] == "caducada"


# ================================================================ 3. Intención (§7)
def _eventos_para(user_id: int, tipo: str, categoria: str, modulo: str, ts_list):
    for ts in ts_list:
        db.execute("INSERT INTO events (user_id, event_type, target_type, target_id, module, category, meta, ts) "
                   "VALUES (?,?,?,?,?,?,?,?)",
                   (user_id, tipo, "listing", None, modulo, categoria, "{}", ts))


def test_intencion_búsqueda_aislada_nunca_es_demanda():
    uid = db.execute("INSERT INTO users (email, password_hash, name, city, created_at) VALUES (?,?,?,?,?)",
                     ("aislada@x.gq", "hash", "A", "Bata", db.now_iso()))
    ahora = datetime.now(timezone.utc)
    _eventos_para(uid, "search", "Coches", "vehiculos", [(ahora - timedelta(hours=1)).isoformat()])
    nivel = intent_engine.classify_user_intent(db.query("SELECT * FROM events"), uid)
    assert nivel is not None and nivel["level"] == "busqueda"
    assert nivel["confidence"] < 0.4
    assert intent_engine.pide_confirmacion(nivel["level"], nivel["confidence"]) is False


def test_intencion_repetida_dos_dias_es_interes():
    uid = db.execute("INSERT INTO users (email, password_hash, name, city, created_at) VALUES (?,?,?,?,?)",
                     ("interes@x.gq", "hash", "I", "Bata", db.now_iso()))
    ahora = datetime.now(timezone.utc)
    _eventos_para(uid, "search", "Coches", "vehiculos", [
        (ahora - timedelta(days=2)).isoformat(), (ahora - timedelta(days=1, hours=2)).isoformat(),
        (ahora - timedelta(days=1, hours=1)).isoformat()])
    nivel = intent_engine.classify_user_intent(db.query("SELECT * FROM events"), uid)
    assert nivel["level"] == "interes"


def test_intencion_con_accion_explicita_y_confirmacion_humana():
    h = _headers("intencion_api@x.gq")
    email = "intencion_api@x.gq"
    uid = db.query_one("SELECT id FROM users WHERE email = ?", (email,))["id"]
    ahora = datetime.now(timezone.utc)
    # interés repetido + acción explícita de acercamiento
    _eventos_para(uid, "search", "Coches", "vehiculos", [
        (ahora - timedelta(days=2)).isoformat(), (ahora - timedelta(days=1, hours=3)).isoformat(),
        (ahora - timedelta(days=1, hours=2)).isoformat()])
    _eventos_para(uid, "favorite", "Coches", "vehiculos", [(ahora - timedelta(hours=2)).isoformat()])
    r = client.get("/api/intent/mi-estado", headers=h).json()
    assert r["level"] == "intencion"
    assert r["confidence"] >= 0.6
    assert r["pide_confirmacion"] is True and r["pregunta"], "§7.4: se pide confirmación al usuario"
    did = r["id"]
    # CONFIRMAR: crea una demanda REAL (need) confirmada
    rc = client.post(f"/api/intent/{did}/confirmar", headers=h).json()
    assert rc["ok"] and rc["need_id"]
    need = db.query_one("SELECT * FROM needs WHERE id = ?", (rc["need_id"],))
    assert need["owner_id"] == uid and need["demand_state"] in ("con_coincidencias", "con_alternativas", "no_resuelta", "en_busqueda")
    dd = db.query_one("SELECT * FROM detected_demands WHERE id = ?", (did,))
    assert dd["feedback"] == "confirmada" and dd["need_id"] == rc["need_id"]
    # el nivel pasa a demanda_confirmada (solo por necesidad formal)
    r2 = client.get("/api/intent/mi-estado", headers=h).json()
    assert r2["level"] == "demanda_confirmada"


def test_intencion_rechazo_registrado():
    h = _headers("rechazo@x.gq")
    uid = db.query_one("SELECT id FROM users WHERE email = ?", ("rechazo@x.gq",))["id"]
    ahora = datetime.now(timezone.utc)
    _eventos_para(uid, "search", "Electrónica", "compra_venta", [
        (ahora - timedelta(days=2)).isoformat(), (ahora - timedelta(days=1, hours=3)).isoformat(),
        (ahora - timedelta(days=1, hours=2)).isoformat()])
    _eventos_para(uid, "contact", "Electrónica", "compra_venta", [(ahora - timedelta(hours=2)).isoformat()])
    r = client.get("/api/intent/mi-estado", headers=h).json()
    assert r["level"] == "intencion" and r["pide_confirmacion"]
    did = r["id"]
    rr = client.post(f"/api/intent/{did}/rechazar", headers=h).json()
    assert rr["feedback"] == "rechazada"
    # tras rechazar, ya no se vuelve a pedir confirmación de esta señal
    r2 = client.get("/api/intent/mi-estado", headers=h).json()
    assert r2.get("pide_confirmacion") is False
    # y NUNCA se presenta su actividad como demanda real
    assert r2["level"] != "demanda_confirmada"


def test_privacidad_detected_demands_no_expuesta_a_vendedores():
    """Los vendedores nunca ven señales privadas de intención de terceros:
    ni /api/opportunities ni el payload de demanda_no_cubierta contienen
    identidad ni contacto de compradores."""
    h_vendedor = _headers("privvendedor@x.gq")
    r = client.get("/api/opportunities", headers=h_vendedor)
    body = json.dumps(r.json()).lower() if r.status_code == 200 else ""
    for dato_prohibido in ("detected_demand", "signals", "email"):
        assert dato_prohibido not in body, f"exposición prohibida: {dato_prohibido}"


# ================================================================ 4. Conexión bidireccional (§5.3)
def test_nueva_oferta_notifica_demandas_compatibles():
    h = _headers("bidi_comprador@x.gq")
    r = client.post("/api/needs", headers=h, json={
        "module": "vehiculos", "title": "Toyota Hilux 2019 diesel", "category": "Coches",
        "brand": "Toyota", "model": "Hilux", "budget_max": 16_000_000, "city": "Bata"}).json()
    nid, comprador_id = r["id"], db.query_one("SELECT id FROM users WHERE email = 'bidi_comprador@x.gq'")["id"]
    client.post(f"/api/needs/{nid}/confirmar", headers=h)
    antes = db.query_one("SELECT COUNT(*) AS c FROM notifications WHERE user_id = ?", (comprador_id,))["c"]
    # un vendedor publica EXACTAMENTE lo que busca (evento persistido)
    vendedor = db.execute("INSERT INTO users (email, password_hash, name, city, created_at) VALUES (?,?,?,?,?)",
                          ("bidi_vendedor@x.gq", "hash", "V", "Bata", db.now_iso()))
    lid = _listing(vendedor, title="Toyota Hilux 2019 diesel 4x4", price=14_500_000)
    from app.core import log_event
    log_event(vendedor, "publish", "listing", lid, "vehiculos", "Coches")
    import app.jobs as jobs
    res = jobs.run_job("eventos", jobs.events_cycle)
    assert res.get("ok", True)
    despues = db.query_one("SELECT COUNT(*) AS c FROM notifications WHERE user_id = ?", (comprador_id,))["c"]
    assert despues > antes, "el comprador debe recibir el aviso de la nueva oferta compatible"
    # idempotencia: re-procesar el mismo evento NO duplica la notificación
    db.execute("UPDATE events SET processed = 2, process_error = 'reintento' WHERE target_id = ? AND event_type = 'publish'", (lid,))
    jobs.run_job("eventos", jobs.events_cycle)
    final = db.query_one("SELECT COUNT(*) AS c FROM notifications WHERE user_id = ?", (comprador_id,))["c"]
    assert final == despues, "la re-entrega no duplica avisos (consumidor idempotente)"


def test_referentes_y_demanda_no_cubierta_sin_datos_personales():
    """Escenario C completo (PROMPT 2 §5-§6): demanda confirmada sin ofertas →
    la categoría amplia descubre candidatos pero NO autoriza notificar: un
    vendedor de Toyota Corolla NO se convierte en referente de una Ferrari F40.
    La señal con datos AGREGADOS y sin datos personales solo llega a
    especialistas reales del producto solicitado."""
    vendedor = db.execute("INSERT INTO users (email, password_hash, name, city, created_at) VALUES (?,?,?,?,?)",
                          ("referente@x.gq", "hash", "R", "Bata", db.now_iso()))
    # vendedor RELACIONADO: categoría coincidente, producto distinto
    _listing(vendedor, title="Toyota Corolla 2018 usado", category="Coches", brand="Toyota",
             model="Corolla", price=6_500_000, module="vehiculos")
    h = _headers("c_no_resuelta@x.gq")
    r = client.post("/api/needs", headers=h, json={
        "module": "vehiculos", "title": "Ferrari F40 nueva sellada", "category": "Coches",
        "brand": "Ferrari", "model": "F40", "budget_max": 60_000_000, "city": "Bata"}).json()
    nid = r["id"]
    rc = client.post(f"/api/needs/{nid}/confirmar", headers=h).json()
    assert rc["demand_state"] == "no_resuelta"
    # el vendedor de producto distinto NO recibe la demanda ajena
    opp_mal = db.query_one(
        "SELECT * FROM opportunities WHERE seller_id = ? AND type = 'demanda_no_cubierta'", (vendedor,))
    assert not opp_mal, "un vendedor de Toyota Corolla no debe recibir la demanda de Ferrari F40"

    # Clasificación de niveles del motor (PROMPT 2 §5) sobre catálogo sintético:
    # especialista exacto con especialización demostrada frente a relacionado.
    from app.engine import demand as dem
    esp, rel = 901, 902
    users_by_id = {esp: {"id": esp, "equity_score": 1.2, "last_seen": "hoy"},
                   rel: {"id": rel, "equity_score": 1.0, "last_seen": "hoy"}}
    catalogo = [
        {"id": 1, "owner_id": esp, "module": "vehiculos", "category": "Coches", "status": "activa",
         "sold": 0, "title": "Ferrari F40 1990", "brand": "Ferrari", "model": "F40", "tags": []},
        {"id": 2, "owner_id": esp, "module": "vehiculos", "category": "Coches", "status": "activa",
         "sold": 0, "title": "Ferrari F40 colección", "brand": "Ferrari", "model": "F40", "tags": []},
        {"id": 3, "owner_id": rel, "module": "vehiculos", "category": "Coches", "status": "activa",
         "sold": 0, "title": "Toyota Corolla 2018", "brand": "Toyota", "model": "Corolla", "tags": []},
    ]
    need = {"title": "Ferrari F40 nueva sellada", "brand": "Ferrari", "model": "F40"}
    refs = dem.referent_sellers("vehiculos", "Coches", catalogo, users_by_id, need=need)
    niveles = {r_["seller_id"]: r_["nivel"] for r_ in refs}
    assert niveles.get(esp) == dem.NIVEL_EXACTO, "el especialista del producto se selecciona"
    assert niveles.get(rel, dem.NIVEL_NO_RELEVANTE) in (dem.NIVEL_RELACIONADO, dem.NIVEL_NO_RELEVANTE), \
        "un vendedor de categoría amplia con otro producto no es especialista"
    # sin need (solo categoría) nadie alcanza nivel especialista: la categoría
    # general nunca basta para notificar
    refs_sin = dem.referent_sellers("vehiculos", "Coches", catalogo, users_by_id, need=None)
    assert all(r_["nivel"] != dem.NIVEL_EXACTO for r_ in refs_sin)

    # compradores estrictos (PROMPT 2 §6): pendiente/caducada/cancelada no cuentan
    grupos = dem.group_equivalent_needs([
        {"id": 1, "owner_id": 7, "module": "vehiculos", "category": "Coches",
         "title": "Ferrari F40", "budget_max": 1000, "city": "Bata", "demand_state": "pendiente_confirmacion"},
        {"id": 2, "owner_id": 8, "module": "vehiculos", "category": "Coches",
         "title": "Ferrari F40", "budget_max": 2000, "city": "Bata", "demand_state": "cancelada"},
        {"id": 3, "owner_id": 9, "module": "vehiculos", "category": "Coches",
         "title": "Ferrari F40", "budget_max": 3000, "city": "Bata", "demand_state": "no_resuelta"},
    ])
    assert grupos and grupos[0]["compradores_confirmados"] == 1, \
        "solo la necesidad confirmada cuenta como comprador confirmado"
    assert grupos[0]["necesidades"] == 3, "las necesidades se cuentan aparte de las personas"


# ================================================================ 5. Seguridad (§9)
def test_duplicados_entre_vendedores_distintos():
    ls = [{"id": 1, "owner_id": 10, "module": "compra_venta", "category": "Electrónica",
           "title": "iPhone 13 Pro 256GB nuevo sellado", "description": "caja original",
           "status": "activa", "price": 400_000},
          {"id": 2, "owner_id": 20, "module": "compra_venta", "category": "Electrónica",
           "title": "iPhone 13 Pro 256GB nuevo sellado", "description": "caja original",
           "status": "activa", "price": 410_000},
          {"id": 3, "owner_id": 10, "module": "compra_venta", "category": "Electrónica",
           "title": "iPhone 13 Pro 256GB nuevo sellado", "description": "caja original",
           "status": "activa", "price": 400_000}]
    pares = risk.detect_duplicate_listings(ls)
    assert pares, "detecta los duplicados entre vendedores distintos"
    # nunca señala al mismo propietario republicando lo suyo
    assert all((p["a"]["owner_id"] != p["b"]["owner_id"]) for p in pares)


def test_cuentas_relacionadas_telefono_verificado():
    us = [{"id": 1, "name": "A", "email": "a@x.gq", "phone": "222123456", "phone_verified": 1,
           "city": "Malabo", "user_type": "particular", "created_at": db.now_iso()},
          {"id": 2, "name": "B", "email": "b@x.gq", "phone": "222123456", "phone_verified": 1,
           "city": "Bata", "user_type": "particular", "created_at": db.now_iso()},
          {"id": 3, "name": "C", "email": "c@x.gq", "phone": "333987654", "phone_verified": 1,
           "city": "Bata", "user_type": "particular", "created_at": db.now_iso()}]
    grupos = risk.related_accounts(us, [])
    assert len(grupos) == 1 and {1, 2} == {c["id"] for c in grupos[0]["cuentas"]}
    # una sola señal débil no sanciona: acción graduada
    a = risk.assess_risk(["cuenta_relacionada"])
    assert a["accion"] in ("observacion", "revision")


def test_precio_anomalo_y_acciones_graduales():
    precios = [100_000, 110_000, 95_000, 105_000]
    assert risk.price_anomaly({"price": 900_000}, precios)       # ×8
    assert risk.price_anomaly({"price": 5_000}, precios)         # ÷8
    assert not risk.price_anomaly({"price": 120_000}, precios)   # normal
    assert not risk.price_anomaly({"price": 900_000}, [1, 2, 3]), "sin datos suficientes no señala"
    # gradación §9.4
    assert risk.assess_risk(["precio_anomalo"])["accion"] == "observacion"
    assert risk.assess_risk(["publicacion_duplicada"])["accion"] == "revision"
    a3 = risk.assess_risk(["publicacion_duplicada", "cuenta_relacionada", "precio_anomalo"])
    assert a3["accion"] == "suspension_sugerida" and a3["score"] >= 80


def test_ciclo_riesgos_persiste_y_admin_revisa():
    # dos cuentas con el MISMO teléfono verificado
    t = db.now_iso()
    u1 = db.execute("INSERT INTO users (email, password_hash, name, phone, phone_verified, city, created_at) VALUES (?,?,?,?,?,?,?)",
                    ("riesgo1@x.gq", "hash", "R1", "222555111", 1, "Bata", t))
    u2 = db.execute("INSERT INTO users (email, password_hash, name, phone, phone_verified, city, created_at) VALUES (?,?,?,?,?,?,?)",
                    ("riesgo2@x.gq", "hash", "R2", "222555111", 1, "Bata", t))
    import app.jobs as jobs
    res = jobs.run_job("riesgos", jobs.risk_cycle)
    assert res.get("ok", True)
    ev = db.query_one("SELECT * FROM risk_events WHERE user_id = ? AND tipo = 'cuenta_relacionada'", (u1,))
    assert ev, "el detector persiste el evento de riesgo"
    # idempotencia semanal: re-ejecutar no duplica
    jobs.run_job("riesgos", jobs.risk_cycle)
    n = db.query_one("SELECT COUNT(*) AS c FROM risk_events WHERE user_id = ? AND tipo = 'cuenta_relacionada'", (u1,))["c"]
    assert n == 1
    # revisión administrativa (§9.4): apelación como falso positivo
    ha = _admin()
    r = client.get("/api/admin/risks", headers=ha).json()
    assert any(x["id"] == ev["id"] for x in r["results"])
    rr = client.post(f"/api/admin/risks/{ev['id']}/revisar", headers=ha,
                     json={"accion": "descartado", "resultado": "hermanos con teléfono familiar"}).json()
    assert rr["ok"]
    ev = db.query_one("SELECT * FROM risk_events WHERE id = ?", (ev["id"],))
    assert ev["accion"] == "descartado" and ev["revisado"] == 1
    # falso positivo NO sanciona: el usuario sigue activo
    assert db.query_one("SELECT id FROM users WHERE id = ?", (u1,))["id"] == u1
    # acción no válida rechazada
    assert client.post(f"/api/admin/risks/{ev['id']}/revisar", headers=ha,
                       json={"accion": "expulsar"}).status_code == 400


# ================================================================ 6. OCR teléfonos (§10)
def test_ocr_find_phones_formatos_locales():
    # formato internacional de Guinea Ecuatorial
    res = ocr_mod.find_phones("Llama al +240 222 123 456")
    assert res and res[0]["e164"] == "+240222123456" and res[0]["confianza"] == "alta"
    # formato local de 9 dígitos con prefijo válido (55x móvil GQ)
    res2 = ocr_mod.find_phones("telefono 555123456")
    assert res2 and res2[0]["e164"] == "+240555123456"
    # falso positivo típico: precio/fecha no es un teléfono
    assert ocr_mod.find_phones("Precio 1500000 FCFA, año 2019") == []
    # texto sin números
    assert ocr_mod.find_phones("vendo en Malabo centro, negociable") == []


def test_ocr_detect_contact_content_y_decisiones():
    ev = ocr_mod.detect_contact_content("WhatsApp +240 555 987 654")
    assert ev["telefonos_validos"] == ["+240555987654"]
    assert ocr_mod.detect_contact_content("sin contacto")["phones"] == []
    # sin binario tesseract → modo degradado honesto: ok + ocr_usado False
    if not ocr_mod.ocr_available():
        out = ocr_mod.analyze(b"imagen-sin-ocr-disponible")
        assert out["decision"] == "ok" and out["ocr_usado"] is False


def test_ocr_end_to_end_con_tesseract():
    """Genera una imagen real con un teléfono escrito y la sube a la API.
    Requiere el binario tesseract (CI lo instala; sandbox lo omite)."""
    if not ocr_mod.ocr_available():
        import pytest
        pytest.skip("tesseract no disponible en este entorno (CI lo instala)")
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (900, 200), "white")
    d = ImageDraw.Draw(img)
    texto = "+240 222 123 456"
    fuente = None
    for ruta in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if os.path.exists(ruta):
            fuente = ImageFont.truetype(ruta, 64)
            break
    if fuente is None:
        try:
            fuente = ImageFont.load_default(size=64)
        except TypeError:
            fuente = ImageFont.load_default()
    d.text((30, 60), texto, fill="black", font=fuente)
    import io
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    h = _headers("ocr_up@x.gq")
    r = client.post("/api/uploads", headers=h,
                    files={"file": ("f.png", buf.getvalue(), "image/png")})
    # El teléfono detectado aplica las reglas: bloqueo (confianza alta) o
    # advertencia con revisión (OCR imperfecto). NUNCA pasa sin señalar.
    assert r.status_code == 400 or (r.status_code == 200 and "advertencia" in r.json()), \
        "una foto con un teléfono legible debe bloquearse o marcarse para revisión"
    # imagen limpia pasa
    img2 = Image.new("RGB", (200, 100), "white")
    buf2 = io.BytesIO(); img2.save(buf2, format="PNG")
    r2 = client.post("/api/uploads", headers=h,
                     files={"file": ("ok.png", buf2.getvalue(), "image/png")})
    assert r2.status_code == 200 and "advertencia" not in r2.json()
    # la decisión quedó registrada (evidencia, no texto OCR completo);
    # se busca directamente la moderación de la imagen con teléfono en toda la tabla:
    # las últimas filas pueden pertenecer a la imagen limpia subida después
    evidencia = db.query_one(
        "SELECT id FROM image_moderations WHERE decision IN ('bloqueada', 'revisar')")
    assert evidencia, "la moderación de la imagen con teléfono quedó registrada"


# ================================================================ 7. Eventos idempotentes (§13)
def test_eventos_idempotencia_marca_de_agua_y_dead_letter():
    import app.jobs as jobs
    uid = db.execute("INSERT INTO users (email, password_hash, name, city, created_at) VALUES (?,?,?,?,?)",
                     ("eventos@x.gq", "hash", "E", "Bata", db.now_iso()))
    lid = _listing(uid, title="Coche de eventos")
    from app.core import log_event
    log_event(uid, "publish", "listing", lid, "vehiculos", "Coches")
    ev = db.query_one("SELECT id FROM events WHERE target_id = ? AND event_type = 'publish'", (lid,))
    r1 = jobs.events_cycle()
    assert r1["procesados"] >= 1
    wm1 = jobs._watermark()
    assert wm1 >= ev["id"], "la marca de agua avanza"
    r2 = jobs.events_cycle()
    assert r2["procesados"] == 0, "segunda ejecución: nada nuevo que procesar"
    dups = db.query(
        "SELECT user_id, COUNT(*) AS c FROM notifications WHERE body LIKE ? GROUP BY user_id HAVING COUNT(*) > 1",
        (f"oferta #{lid}%",))
    assert not dups, "nunca hay notificaciones duplicadas por re-consumo (por comprador)"
    # dead-letter: un evento que falla queda registrado y se RECUPERA después
    original = jobs._procesar_evento
    try:
        def _fallo(evx):
            raise RuntimeError("fallo simulado de dependencia")
        jobs._procesar_evento = _fallo
        log_event(uid, "publish", "listing", lid, "vehiculos", "Coches")
        ev2 = db.query_one(
            "SELECT id FROM events WHERE target_id = ? AND event_type = 'publish' AND id > ?",
            (lid, ev["id"]))
        jobs.events_cycle()
        fallido = db.query_one("SELECT * FROM events WHERE id = ?", (ev2["id"],))
        assert fallido["processed"] == 2 and fallido["process_error"], "dead-letter registrada"
    finally:
        jobs._procesar_evento = original
    r3 = jobs.events_cycle()
    recuperado = db.query_one(
        "SELECT processed FROM events WHERE id = ?", (ev2["id"],))
    assert recuperado["processed"] == 1, "el evento dead-letter debe recuperarse"
    assert r3.get("recuperados", 0) >= 1, "el ciclo debe contar al menos una recuperación"


# ================================================================ 8. Métricas reales (§18)
def test_metricas_admin_datos_reales():
    ha = _admin()
    r = client.get("/api/admin/metrics", headers=ha)
    assert r.status_code == 200
    m = r.json()
    # provenientes de tablas reales; None = sin observaciones suficientes
    assert set(m["busqueda"]) >= {"consultas", "sin_resultados"}
    assert set(m["oportunidades"]) >= {"total", "aceptadas", "descartadas"}
    assert set(m["seguridad"]) >= {"eventos_detectados", "pendientes_revision"}
    assert m["busqueda"]["consultas"] >= 0 and isinstance(m["demandas"]["por_estado"], dict)
    # un usuario normal NO puede verlas
    h = _headers("noadmin_metrics@x.gq")
    assert client.get("/api/admin/metrics", headers=h).status_code in (401, 403)


# ================================================================ 9. Whoosh self-healing
def test_whoosh_auto_recuperacion():
    from app.engine import search_index
    uid = db.execute("INSERT INTO users (email, password_hash, name, city, created_at) VALUES (?,?,?,?,?)",
                     ("heal@x.gq", "hash", "H", "Bata", db.now_iso()))
    lid = _listing(uid, title="Toyota Hilux Heal 2020")
    search_index.rebuild([listing_dict(db.query_one("SELECT * FROM listings WHERE id = ?", (lid,)))])
    assert search_index.search("hilux heal") is not None
    # corromper TODOS los ficheros del índice
    import glob
    base = os.environ["VIMARKET_INDEX"]
    for f in glob.glob(os.path.join(base, "*")):
        with open(f, "wb") as fh:
            fh.write(b"CORRUPTED")
    # search/upsert se auto-reparan reconstruyendo desde la BD (fuente de verdad)
    res = search_index.search("hilux heal")
    assert search_index.doc_count() >= 1, "el índice se reconstruyó desde la BD"
    search_index.remove(lid)  # remove también funciona tras la reparación


# ================================================================ 10. PG: esquema nuevo en PostgreSQL
def test_tablas_nuevas_en_postgresql():
    if not PG_URL:
        import pytest
        pytest.skip("Requiere VIMARKET_DATABASE_URL_TEST (pgserver)")
    old_env = os.environ.get("VIMARKET_DATABASE_URL")
    old_pg = db.POSTGRES_URL
    os.environ["VIMARKET_DATABASE_URL"] = PG_URL
    db.POSTGRES_URL = PG_URL
    db.init_db()
    try:
        for tabla in ("detected_demands", "risk_events", "image_moderations", "system_state"):
            assert db.query_one(
                "SELECT COUNT(*) AS c FROM information_schema.tables WHERE table_name = %s" if db.backend() == "postgres"
                else f"SELECT COUNT(*) AS c FROM information_schema.tables WHERE table_name = '{tabla}'",
                (tabla,) if db.backend() == "postgres" else ())["c"] == 1, tabla
        # columnas de la máquina de estados en needs y de consumo en events
        cols = {r["column_name"] for r in db.query(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'needs'")}
        assert {"demand_state", "demand_confirmed_at", "demand_version", "demand_snapshot",
                "expires_at"} <= cols
        cols_ev = {r["column_name"] for r in db.query(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'events'")}
        assert {"processed", "process_error"} <= cols_ev
    finally:
        if old_env is not None:
            os.environ["VIMARKET_DATABASE_URL"] = old_env
        else:
            os.environ.pop("VIMARKET_DATABASE_URL", None)
        db.POSTGRES_URL = old_pg


# ================================================================ 11. Regresión de especialización y agrupación de demanda
def test_referentes_exigen_marca_y_modelo_compatibles():
    from app.engine import demand as dem
    need = {"title": "Toyota Hilux 2.8", "brand": "Toyota", "model": "Hilux"}
    corolla = {"title": "Toyota Corolla 2020", "brand": "Toyota", "model": "Corolla", "tags": []}
    hilux = {"title": "Toyota Hilux 2.8 2022", "brand": "Toyota", "model": "Hilux", "tags": []}
    hilux_sin_campo = {"title": "Toyota Hilux 2.8 2022", "brand": "Toyota", "model": None, "tags": []}
    assert not dem._listing_coincide_concepts(corolla, need), \
        "compartir marca no convierte otro modelo en especialista"
    assert dem._listing_coincide_concepts(hilux, need)
    assert dem._listing_coincide_concepts(hilux_sin_campo, need), \
        "si falta el campo modelo, el título debe acreditar la frase exacta"


def test_agrupacion_no_mezcla_modelos_y_solo_cuenta_confirmados_vigentes():
    from datetime import datetime, timedelta, timezone
    from app.engine import demand as dem
    ahora = datetime.now(timezone.utc)
    confirmada = (ahora - timedelta(minutes=1)).isoformat()
    futura = (ahora + timedelta(days=7)).isoformat()
    needs = [
        {"id": 1, "owner_id": 10, "module": "vehiculos", "category": "Coches",
         "listing_type": "venta", "title": "Toyota Hilux", "brand": "Toyota", "model": "Hilux",
         "city": "Bata", "demand_state": "no_resuelta", "demand_confirmed_at": confirmada,
         "expires_at": futura, "budget_max": 10000000},
        {"id": 2, "owner_id": 10, "module": "vehiculos", "category": "Coches",
         "listing_type": "venta", "title": "Toyota Hilux", "brand": "Toyota", "model": "Hilux",
         "city": "Bata", "demand_state": "con_alternativas", "demand_confirmed_at": confirmada,
         "expires_at": futura, "budget_max": 12000000},
        {"id": 3, "owner_id": 11, "module": "vehiculos", "category": "Coches",
         "listing_type": "venta", "title": "Toyota Hilux", "brand": "Toyota", "model": "Hilux",
         "city": "Bata", "demand_state": "pendiente_confirmacion", "demand_confirmed_at": None,
         "expires_at": futura, "budget_max": 11000000},
        {"id": 4, "owner_id": 12, "module": "vehiculos", "category": "Coches",
         "listing_type": "venta", "title": "Toyota Corolla", "brand": "Toyota", "model": "Corolla",
         "city": "Bata", "demand_state": "no_resuelta", "demand_confirmed_at": confirmada,
         "expires_at": futura, "budget_max": 6000000},
    ]
    grupos = dem.group_equivalent_needs(needs)
    assert len(grupos) == 2, "Hilux y Corolla deben pertenecer a oportunidades diferentes"
    hilux = next(g for g in grupos if g["model"] == "hilux")
    assert hilux["compradores_confirmados"] == 1, \
        "dos necesidades de una persona cuentan como un solo comprador y la pendiente no cuenta"
    assert hilux["necesidades"] == 3


def test_ocr_no_disponible_en_produccion_no_acepta_fotos(monkeypatch):
    """En producción, ausencia de Tesseract es un error de readiness, no una aprobación implícita."""
    from PIL import Image
    import io
    monkeypatch.setenv("VIMARKET_ENV", "production")
    monkeypatch.setattr(ocr_mod, "analyze", lambda _data: {
        "decision": "ok",
        "evidencia": {"phones": [], "telefonos_validos": [], "telefonos_dudosos": []},
        "ocr_usado": False,
    })
    image = Image.new("RGB", (120, 80), "white")
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    h = _headers("ocr_sin_motor_prod@x.gq")
    response = client.post("/api/uploads", headers=h,
                           files={"file": ("sin_ocr.png", buf.getvalue(), "image/png")})
    assert response.status_code == 503
    assert "Tesseract" in response.json()["detail"]


def test_cola_admin_y_revision_manual_de_ocr():
    uid = db.execute(
        "INSERT INTO users (email, password_hash, name, created_at) VALUES (?,?,?,?)",
        ("ocr_review_owner@x.gq", "hash", "OCR", db.now_iso()))
    mid = db.execute(
        "INSERT INTO image_moderations (user_id, storage_key, decision, evidencia, engine, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (uid, "uploads/review.png", "revisar",
         '{"telefonos_dudosos":["222 123 456"]}', "tesseract", db.now_iso()))
    normal = _headers("ocr_review_normal@x.gq")
    assert client.get("/api/admin/image-moderations", headers=normal).status_code in (401, 403)
    admin = _admin()
    queue = client.get("/api/admin/image-moderations", headers=admin)
    assert queue.status_code == 200
    assert any(x["id"] == mid for x in queue.json()["results"])
    reviewed = client.post(
        f"/api/admin/image-moderations/{mid}/revisar", headers=admin,
        json={"decision": "aprobada", "notes": "Número OCR falso positivo"})
    assert reviewed.status_code == 200 and reviewed.json()["decision"] == "aprobada_manual"
    row = db.query_one("SELECT * FROM image_moderations WHERE id = ?", (mid,))
    assert row["reviewed_by"] is not None and row["reviewed_at"] and row["review_result"]
    again = client.post(
        f"/api/admin/image-moderations/{mid}/revisar", headers=admin,
        json={"decision": "rechazada"})
    assert again.status_code == 409


def test_intencion_conserva_consultas_y_prefill_de_necesidad():
    from datetime import datetime, timedelta, timezone
    from app.engine import intent as intent_engine
    uid = 987654
    now = datetime.now(timezone.utc)
    events = []
    for offset in (2, 1, 0):
        events.append({
            "user_id": uid, "module": "vehiculos", "category": "Coches",
            "event_type": "search",
            "ts": (now - timedelta(days=offset)).isoformat(),
            "meta": {"query": "Toyota Hilux 10 millones FCFA en Bata"},
        })
    events.append({
        "user_id": uid, "module": "vehiculos", "category": "Coches",
        "event_type": "contact", "ts": now.isoformat(), "meta": {},
    })
    classified = intent_engine.classify_user_intent(events, uid, now=now)
    assert classified and classified["level"] == intent_engine.NIVEL_INTENCION
    query_signal = next(x for x in classified["signals"] if x["tipo"] == "consultas_recientes")
    assert query_signal["consultas"] == ["Toyota Hilux 10 millones FCFA en Bata"]

    h = _headers("intent_prefill@x.gq")
    user = db.query_one("SELECT id FROM users WHERE email = ?", ("intent_prefill@x.gq",))
    did = db.execute(
        "INSERT INTO detected_demands (user_id, module, category, summary, level, confidence, signals, "
        "need_id, dedupe_key, created_at, updated_at, feedback) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (user["id"], "vehiculos", "Coches", "Interés en Hilux", "intencion", 0.8,
         json.dumps(query_signal and [query_signal], ensure_ascii=False), None,
         f"test-intent-prefill:{user['id']}", db.now_iso(), db.now_iso(), None))
    confirmed = client.post(f"/api/intent/{did}/confirmar", headers=h)
    assert confirmed.status_code == 200, confirmed.text
    need = db.query_one("SELECT * FROM needs WHERE id = ?", (confirmed.json()["need_id"],))
    assert need["title"] == "Toyota Hilux 10 millones FCFA en Bata"
    snapshot = need["demand_snapshot"]
    if isinstance(snapshot, str):
        snapshot = json.loads(snapshot)
    assert snapshot["consulta_origen"] == "Toyota Hilux 10 millones FCFA en Bata"


def test_intencion_no_se_activa_por_contacto_en_otro_modulo():
    from datetime import datetime, timedelta, timezone
    from app.engine import intent as intent_engine
    now = datetime.now(timezone.utc)
    events = [
        {"user_id": 88, "module": "vehiculos", "event_type": "search",
         "ts": (now - timedelta(days=d)).isoformat(), "meta": {"query": "Toyota Hilux"}}
        for d in (2, 1, 0)
    ]
    events.append({"user_id": 88, "module": "compra_venta", "event_type": "contact",
                   "ts": now.isoformat(), "meta": {}})
    result = intent_engine.classify_user_intent(events, 88, now=now)
    assert result and result["level"] == intent_engine.NIVEL_INTERES


def test_almacenamiento_local_coincide_con_directorio_publico():
    from app import storage
    from app.core import STATIC_DIR
    assert os.path.abspath(storage.UPLOADS_DIR) == os.path.abspath(os.path.join(STATIC_DIR, "uploads"))


def test_orama_se_reindexa_si_el_servicio_reinicia_y_pierde_documentos(monkeypatch):
    from app import core
    from app.engine import orama_client, search_index
    active_count = len(db.query("SELECT * FROM listings WHERE status = 'activa'"))
    all_count = len(db.query("SELECT * FROM listings"))
    monkeypatch.setattr(search_index, "doc_count", lambda: all_count)
    monkeypatch.setattr(orama_client, "base_url", lambda: "http://orama-test")
    monkeypatch.setattr(orama_client, "status", lambda: {
        "configured": True, "online": True, "docs": -1, "engine": "orama_v3_node"})
    calls = []
    monkeypatch.setattr(orama_client, "reindex", lambda rows: calls.append(len(rows)) or True)
    monkeypatch.setattr(orama_client, "_indexed_once", [True])
    core._ensure_index()
    assert calls == [active_count], "si Orama reinicia y queda vacío, se reconstruye desde la BD"
