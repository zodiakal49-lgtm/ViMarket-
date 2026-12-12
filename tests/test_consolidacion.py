"""Pruebas de regresión de la consolidación (SUPERPROMPT MAESTRO).

Cada prueba corresponde a un defecto real detectado en la auditoría:
- 3.1 Migración versionada: se aplica una vez y no toca planes del catálogo nuevo.
- 3.2 Claims atómicos y transacciones de pago (idempotencia).
- 3.3 'Sin Tienda' modalidad vs plan; selector por publicación y autorización de Tienda.
- 3.4 Inteligencia de Mercado consume el contrato real de la BD (normalización).
- 3.5 Vectores: validación estricta 512/1536.
- 3.6 Matching: presupuesto mínimo con precio ausente es rechazo duro.
- 3.7 Automatizaciones: claims, sustitución coherente, recuperación de claim obsoleto.
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["VIMARKET_DB"] = "/tmp/vimarket_test.db"
if os.path.exists("/tmp/vimarket_test.db"):
    os.remove("/tmp/vimarket_test.db")

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app import db  # noqa: E402
from app.seed import seed  # noqa: E402
from app.engine import catalog, plans  # noqa: E402
from app.engine import contracts, matching  # noqa: E402

db.init_db()
seed()
client = TestClient(app)


def _headers(email="reg@x.gq"):
    r = client.post("/api/auth/register", json={"email": email, "password": "secret1",
                                                "name": "REG", "city": "Bata"})
    return {"Authorization": "Bearer " + r.json()["token"]}


def _create_listing(h, title="Producto prueba", price=50_000, module="compra_venta",
                    category="Electrónica", shop_id=None):
    body = {"module": module, "category": category, "listing_type": "venta", "title": title,
            "description": "d", "price": price, "city": "Bata", "photos": [], "tags": [],
            "brand": "Genérica", "condition": "Usado",
            "attributes": {"almacenamiento": "128 GB", "ram": "8 GB", "procesador": "Snapdragon"}}
    if shop_id:
        body["shop_id"] = shop_id
    r = client.post("/api/listings", json=body, headers=h)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _upgrade_to(h_email, plan):
    """Fuerza un plan (rutas de prueba: actualización directa del registro)."""
    db.execute("UPDATE users SET plan = ?, plan_expires = ? WHERE email = ?",
               (plan, "2099-01-01T00:00:00+00:00", h_email))


# ---------------------------------------------------------------- 3.1 Migración versionada
def test_migracion_transforma_planes_historicos_una_vez():
    """Datos históricos representativos: la cadena de migraciones versionadas
    (v1..v5) lleva los planes al catálogo APROBADO preservando su posición
    comercial: Profesional (2.500) -> Premium; Empresarial con evidencia de
    suscripción -> Empresarial; el resto conserva su plan vigente."""
    email = "hist@old.gq"
    r = client.post("/api/auth/register", json={"email": email, "password": "secret1",
                                                "name": "H", "city": "Bata"})
    h = {"Authorization": "Bearer " + r.json()["token"]}
    uid = db.query_one("SELECT id FROM users WHERE email = ?", (email,))["id"]
    # Cuenta Profesional del catálogo SUSTITUIDO (2.500 FCFA/mes)
    db.execute("UPDATE users SET plan = 'profesional' WHERE id = ?", (uid,))
    # Simular BD histórica: eliminar los registros de las migraciones versionadas
    for name in (db.MIGRATION_PLAN_CATALOG, db.MIGRATION_PLAN_CATALOG_APPROVED,
                 db.MIGRATION_CURRENT_PLAN_CATALOG, db.MIGRATION_APPROVED_CATALOG_FINAL):
        db.execute("DELETE FROM migrations WHERE name = ?", (name,))
    assert db.migrate_old_plans_once() is True
    db.migrate_approved_plans_once()
    db.migrate_current_plan_catalog_once()
    db.migrate_approved_catalog_final_once()
    row = db.query_one("SELECT plan FROM users WHERE id = ?", (uid,))
    assert row["plan"] == "premium"  # Profesional (2.500 FCFA/mes) -> Premium


def test_migracion_no_repite_transformacion_en_arranques():
    """Un usuario del catálogo NUEVO con plan 'premium' conserva su plan aunque
    el arranque vuelva a invocar la migración (regla 3.1)."""
    email = "nuevo_premium@x.gq"
    client.post("/api/auth/register", json={"email": email, "password": "secret1",
                                            "name": "N", "city": "Bata"})
    _upgrade_to(email, "premium")
    for _ in range(3):
        assert db.migrate_old_plans_once() is False  # ya registrada: una sola vez
    row = db.query_one("SELECT plan FROM users WHERE email = ?", (email,))
    assert row["plan"] == "premium"


def test_migracion_business_nuevo_no_escalado():
    email = "nuevo_business@x.gq"
    client.post("/api/auth/register", json={"email": email, "password": "secret1",
                                            "name": "N", "city": "Bata"})
    _upgrade_to(email, "business")
    db.migrate_old_plans_once()
    row = db.query_one("SELECT plan FROM users WHERE email = ?", (email,))
    assert row["plan"] == "business"  # business NUEVO no es business ANTIGUO


# ---------------------------------------------------------------- 3.2 Transacciones y claims
def test_execute_rowcount_claim_atomico():
    """Dos claims condicionales sobre el mismo estado: solo el primero aplica."""
    email = "claim@x.gq"
    client.post("/api/auth/register", json={"email": email, "password": "secret1",
                                            "name": "C", "city": "Bata"})
    uid = db.query_one("SELECT id FROM users WHERE email = ?", (email,))["id"]
    sid = db.execute(
        "INSERT INTO scheduled_publications (owner_id, payload, run_at, status, created_at) "
        "VALUES (?,?,?,?,?)",
        (uid, '{"title":"x"}', "2020-01-01T00:00:00+00:00", "programada", db.now_iso()))
    n1 = db.execute_rowcount(
        "UPDATE scheduled_publications SET status = 'ejecutando' WHERE id = ? AND status = 'programada'",
        (sid,))
    n2 = db.execute_rowcount(
        "UPDATE scheduled_publications SET status = 'ejecutando' WHERE id = ? AND status = 'programada'",
        (sid,))
    assert n1 == 1 and n2 == 0


def test_pago_duplicado_idempotente():
    """Dos confirmaciones del mismo pago no activan el plan dos veces."""
    admin = client.post("/api/auth/login", json={"email": "admin@vimarket.gq",
                                                 "password": "admin1234"}).json()
    ah = {"Authorization": "Bearer " + admin["token"]}
    email = "pago_duple@x.gq"
    r = client.post("/api/auth/register", json={"email": email, "password": "secret1",
                                                "name": "P", "city": "Bata"})
    assert r.status_code == 200
    uid = db.query_one("SELECT id FROM users WHERE email = ?", (email,))["id"]
    ref = f"REGTEST-{db.now_iso()}"
    pid = db.execute(
        "INSERT INTO payment_requests (reference, user_id, kind, plan, period, amount, "
        "status, created_at) VALUES (?,?,?,?,?,?, 'pendiente', ?)",
        (ref, uid, "suscripcion", "premium", "mensual", 2500, db.now_iso()))
    r1 = client.post(f"/api/admin/payments/{pid}/confirm", headers=ah)
    assert r1.status_code == 200, r1.text
    r2 = client.post(f"/api/admin/payments/{pid}/confirm", headers=ah)
    assert r2.status_code == 400  # idempotente: nunca doble activación
    row = db.query_one("SELECT plan FROM users WHERE email = ?", (email,))
    assert row["plan"] == "premium"
    txs = db.query_one("SELECT COUNT(*) AS c FROM transactions WHERE user_id = ? "
                       "AND amount = 0", (uid,))["c"]
    assert txs == 1


# ---------------------------------------------------------------- 3.3 Sin Tienda vs plan
def test_catalogo_sin_tienda_no_es_plan_contratable():
    r = client.get("/api/plans")
    data = r.json()
    plan_keys = [p["key"] for p in data["plans"]]
    assert "sin_tienda" not in plan_keys
    assert "sin_tienda" in [m["key"] for m in data["modalidades"]]
    h = _headers("nomode@x.gq")
    bad = client.post("/api/subscription", json={"plan": "sin_tienda", "period": "mensual"},
                      headers=h)
    assert bad.status_code == 400
    assert "modalidad" in bad.json()["detail"].lower()


def test_modalidad_elegida_por_publicacion():
    """Un usuario CON Tienda publica Sin Tienda (sin shop_id) y recibe límites
    de la modalidad; publicar En Tienda requiere elegir su Tienda."""
    email = "mode@x.gq"
    h = _headers(email)
    _upgrade_to(email, "premium")
    shop = client.post("/api/shops", json={"name": "Mi Tienda", "module": "compra_venta"},
                       headers=h).json()
    # Sin Tienda: sin shop_id -> permitido
    _create_listing(h, title="Publicación sin tienda")
    # En Tienda: con shop_id propio -> permitido
    _create_listing(h, title="Publicación en tienda", shop_id=shop["id"])
    n = db.query_one(
        "SELECT COUNT(*) AS c FROM listings WHERE owner_id = ? AND shop_id = ?",
        (db.query_one("SELECT id FROM users WHERE email = ?", (email,))["id"], shop["id"]))["c"]
    assert n == 1  # solo la segunda pertenece a la Tienda


def test_publicacion_en_tienda_ajena_rechazada():
    """No se confía del shop_id del frontend: Tienda ajena -> 403 (IDOR)."""
    email_a, email_b = "own@x.gq", "intr@x.gq"
    ha, hb = _headers(email_a), _headers(email_b)
    _upgrade_to(email_a, "premium")
    shop = client.post("/api/shops", json={"name": "T A", "module": "compra_venta"},
                       headers=ha).json()
    r = client.post("/api/listings", json={
        "module": "compra_venta", "category": "Electrónica", "listing_type": "venta",
        "title": "intrusion", "description": "d", "price": 100, "city": "Bata",
        "brand": "Genérica", "condition": "Usado",
        "attributes": {"almacenamiento": "128 GB", "ram": "8 GB", "procesador": "Snapdragon"},
        "shop_id": shop["id"]}, headers=hb)
    assert r.status_code == 403


def test_publicacion_en_tienda_otro_modulo_rechazada():
    email = "modsh@x.gq"
    h = _headers(email)
    _upgrade_to(email, "premium")
    shop = client.post("/api/shops", json={"name": "T Veh", "module": "vehiculos"},
                       headers=h).json()
    r = client.post("/api/listings", json={
        "module": "compra_venta", "category": "Electrónica", "listing_type": "venta",
        "title": "cruce de módulo", "description": "d", "price": 100, "city": "Bata",
        "brand": "Genérica", "condition": "Usado",
        "attributes": {"almacenamiento": "128 GB", "ram": "8 GB", "procesador": "Snapdragon"},
        "shop_id": shop["id"]}, headers=h)
    assert r.status_code == 400


# ---------------------------------------------------------------- 3.4 Inteligencia (contrato real)
def test_intelligence_contrato_real_bd():
    """La inteligencia debe contar eventos del esquema real (event_type/target_id/
    ts/meta) y publicaciones con owner_id, sin datos artificiales."""
    from app.core import log_event
    email = "intelreg@x.gq"
    h = _headers(email)
    _upgrade_to(email, "premium")
    lid = _create_listing(h, title="iPhone en Bata", price=150_000)
    uid = db.query_one("SELECT id FROM users WHERE email = ?", (email,))["id"]
    viewer = client.post("/api/auth/register", json={"email": "viewer@x.gq",
                                                     "password": "secret1", "name": "V",
                                                     "city": "Bata"}).json()["token"]
    for _ in range(6):
        log_event(uid + 10**9, "view", "listing", lid, "compra_venta", "Electrónica")
    log_event(uid + 10**9, "search", "search", None, "compra_venta", None,
              {"query": "iphone barato"})
    r = client.get("/api/intelligence", headers=h)
    assert r.status_code == 200
    data = r.json()
    assert data["nivel"] == "basica"  # Premium habilita el nivel Básica (aprobado)
    rp = data["rendimiento_publicaciones"]["publicaciones"]
    mine = [p for p in rp if p["listing_id"] == lid]
    assert mine and mine[0]["visualizaciones"] == 6
    assert any("iphone" in t for t, _ in data["demanda_mercado"]["top_busquedas"])


def test_intelligence_contrato_normalizacion_idempotente():
    e = {"event_type": "view", "target_type": "listing", "target_id": 7, "ts": "2025-01-01T10:00:00",
         "meta": "{\"query\": \"hilux\"}"}
    n = contracts.normalize_event(e)
    assert n["kind"] == "view" and n["listing_id"] == 7 and n["query"] == "hilux"
    n2 = contracts.normalize_event(n)
    assert n2 == n  # idempotente
    l = {"id": 1, "owner_id": 5, "status": "activa"}
    nl = contracts.normalize_listing(l)
    assert nl["user_id"] == 5


def test_intelligence_niveles_y_permisos():
    email_b = "intel_biz@x.gq"
    h = _headers(email_b)
    _upgrade_to(email_b, "business")
    lid = _create_listing(h, title="Nevera Business", price=200_000)
    r = client.get("/api/intelligence", headers=h)
    assert r.status_code == 200
    data = r.json()
    assert data["nivel"] == "avanzada"  # Business habilita el nivel Avanzada (aprobado)
    assert "comparador_precios" in data
    email_p = "intel_prem@x.gq"
    hp = _headers(email_p)
    _upgrade_to(email_p, "premium")
    rp = client.get("/api/intelligence", headers=hp).json()
    assert rp["nivel"] == "basica"  # Premium habilita el nivel Básica
    assert "behavior_segments" not in rp  # segmentación: solo nivel Avanzada o superior
    # Sin plan -> sin panel
    email_n = "intel_ninguno@x.gq"
    hn = _headers(email_n)
    rn = client.get("/api/intelligence", headers=hn).json()
    assert rn["available"] is False


# ---------------------------------------------------------------- 3.5 Vectores 512/1536
def test_validacion_vector_512_estricta():
    """511/513/NaN/infinito: rechazo, nunca truncado ni padding (3.5)."""
    import numpy as np
    from app.engine import embedding_provider
    ok = [0.1] * 512
    out = embedding_provider._validate_vector(ok, 512)
    assert out.shape == (512,)
    for bad in ([0.1] * 511, [0.1] * 513, [], [0.1] * 512 + [0.2]):
        try:
            embedding_provider._validate_vector(bad, 512)
            raised = False
        except embedding_provider.EmbeddingDimensionError:
            raised = True
        assert raised, f"dim {len(bad)} debe rechazarse"
    nan = [0.1] * 511 + [float("nan")]
    try:
        embedding_provider._validate_vector(nan, 512)
        raised = False
    except embedding_provider.EmbeddingDimensionError:
        raised = True
    assert raised
    inf = [0.1] * 511 + [float("inf")]
    try:
        embedding_provider._validate_vector(inf, 512)
        raised = False
    except embedding_provider.EmbeddingDimensionError:
        raised = True
    assert raised


def test_combined_1536_concatenacion():
    """El combinado es CONCATENACIÓN (512*3), no un segundo modelo (3.5)."""
    from app.engine import vector_store
    import numpy as np
    views = {"identity": np.random.rand(512).astype(np.float32),
             "details": np.random.rand(512).astype(np.float32),
             "concepts": np.random.rand(512).astype(np.float32)}
    combined = vector_store.combined_vector(views)
    assert combined is not None and len(combined) == 1536
    assert combined[:512] == views["identity"].tolist()
    assert combined[1024:] == views["concepts"].tolist()
    # Dimensiones incorrectas -> sin combinado
    bad = dict(views, details=np.random.rand(511).astype(np.float32))
    assert vector_store.combined_vector(bad) is None


# ---------------------------------------------------------------- 3.6 Matching presupuestos
def test_matching_presupuesto_minimo_con_precio_ausente_rechaza():
    need = {"module": "vehiculos", "budget_min": 1_000_000, "budget_max": 9_000_000,
            "listing_type": "venta", "complete_vehicle": True, "city": "Bata"}
    sin_precio = {"module": "vehiculos", "listing_type": "venta", "complete_vehicle": True,
                  "price": None, "city": "Bata", "status": "activa", "sold": 0}
    chk = matching.mandatory_checks(need, sin_precio)
    assert not chk.passed and "precio_no_verificable" in chk.failed_rules


def test_matching_presupuesto_minimo_excluye_ofertas_baratas():
    """Regresión: 'Toyota Hilux, presupuesto 10M' no recibe piezas baratas."""
    need = {"module": "vehiculos", "budget_min": 9_000_000, "budget_max": 10_000_000,
            "listing_type": "venta", "complete_vehicle": True, "city": "Bata",
            "title": "Toyota Hilux", "description": "pickup familiar"}
    pieza = {"module": "vehiculos", "listing_type": "venta", "is_part": True,
             "title": "Repuesto Toyota Hilux barato", "description": "pieza original",
             "price": 35_000, "city": "Bata", "status": "activa", "sold": 0}
    hilux_ok = {"module": "vehiculos", "listing_type": "venta", "is_part": 0,
                "title": "Toyota Hilux 2019", "description": "pickup completa",
                "price": 9_500_000, "city": "Bata", "status": "activa", "sold": 0}
    res = matching.match_need_to_listings(need, [pieza, hilux_ok])
    assert [m.listing["title"] for m in res] == ["Toyota Hilux 2019"]


def test_matching_precio_dentro_y_fuera_del_intervalo():
    need = {"module": "compra_venta", "budget_min": 100_000, "budget_max": 200_000,
            "listing_type": "venta", "city": "Bata", "title": "nevera",
            "description": "nevera dos puertas", "any_category": True}
    dentro = {"module": "compra_venta", "listing_type": "venta", "title": "Nevera dos puertas",
              "description": "nevera", "price": 150_000, "city": "Bata", "status": "activa",
              "sold": 0}
    debajo = dict(dentro, title="Nevera económica", price=50_000)
    encima = dict(dentro, title="Nevera premium", price=250_000)
    res = matching.match_need_to_listings(need, [dentro, debajo, encima])
    titles = [m.listing["title"] for m in res]
    assert "Nevera dos puertas" in titles
    assert "Nevera económica" not in titles and "Nevera premium" not in titles


# ---------------------------------------------------------------- 3.7 Automatizaciones
def _biz_user(email):
    """Usuario Tienda Business con su Tienda (las automatizaciones son una
    función de Tienda; la modalidad determina los límites de publicación)."""
    h = _headers(email)
    _upgrade_to(email, "business")
    r = client.post("/api/shops", json={"name": "Tienda " + email, "module": "compra_venta"},
                    headers=h)
    assert r.status_code == 200, r.text
    return h


def test_scheduled_reclama_y_es_idempotente():
    from app import automations
    email = "auto_claim@x.gq"
    h = _biz_user(email)
    uid = db.query_one("SELECT id FROM users WHERE email = ?", (email,))["id"]
    sid = db.execute(
        "INSERT INTO scheduled_publications (owner_id, payload, run_at, status, created_at) "
        "VALUES (?,?,?,?,?)",
        (uid, '{"module":"compra_venta","category":"Electrónica","listing_type":"venta",'
              '"title":"Auto pub","description":"d","price":1000,"city":"Bata","photos":[],"tags":[],'
              '"brand":"Genérica","condition":"Usado"}',
         "2020-01-01T00:00:00+00:00", "programada", db.now_iso()))
    r1 = automations._execute_scheduled(sid)
    assert r1["ok"] is True
    row = db.query_one("SELECT status, listing_id FROM scheduled_publications WHERE id = ?", (sid,))
    assert row["status"] == "ejecutada" and row["listing_id"]
    r2 = automations._execute_scheduled(sid)
    assert r2["ok"] is False and r2["reason"] == "no_pendiente"  # idempotente
    # La publicación creada existe una sola vez
    n = db.query_one("SELECT COUNT(*) AS c FROM listings WHERE id = ?", (row["listing_id"],))["c"]
    assert n == 1


def test_scheduled_claim_obsoleto_se_recupera():
    """Worker caído hace más de 15 min: el claim obsoleto puede recuperarse."""
    from app import automations
    from datetime import datetime, timedelta, timezone
    email = "auto_stale@x.gq"
    uid = db.query_one("SELECT id FROM users WHERE email = 'claim@x.gq'")["id"]
    stale = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
    sid = db.execute(
        "INSERT INTO scheduled_publications (owner_id, payload, run_at, status, claimed_at, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (uid, '{"title":"x"}', "2020-01-01T00:00:00+00:00", "ejecutando", stale, db.now_iso()))
    fresh = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    sid_fresh = db.execute(
        "INSERT INTO scheduled_publications (owner_id, payload, run_at, status, claimed_at, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (uid, '{"title":"y"}', "2020-01-01T00:00:00+00:00", "ejecutando", fresh, db.now_iso()))
    automations._execute_scheduled(sid)  # recupera el obsoleto
    assert db.query_one("SELECT status FROM scheduled_publications WHERE id = ?",
                        (sid,))["status"] in ("ejecutada", "fallida")
    # El claim fresco NO se toca
    assert db.query_one("SELECT status FROM scheduled_publications WHERE id = ?",
                        (sid_fresh,))["status"] == "ejecutando"


def test_sustitucion_fallida_no_cierra_la_anterior():
    """Regresión clave: si la nueva publicación falla, la anterior queda activa
    (nunca se pierden ambas)."""
    from app import automations
    email = "sub_fail@x.gq"
    h = _biz_user(email)
    uid = db.query_one("SELECT id FROM users WHERE email = ?", (email,))["id"]
    old_id = _create_listing(h, title="Publicación antigua", price=10_000)
    payload_invalido = {"module": "compra_venta", "category": "Categoría INEXISTENTE",
                        "listing_type": "venta", "title": "nueva", "description": "d",
                        "price": 1000, "city": "Bata", "photos": [], "tags": []}
    rid = db.execute(
        "INSERT INTO substitution_rules (owner_id, old_listing_id, replacement_payload, "
        "condition, active, created_at) VALUES (?,?,?,?,1,?)",
        (uid, old_id, '{"module":"compra_venta","category":"Categoría INEXISTENTE"}', "manual",
         db.now_iso()))
    # Payload completo inválido: forzar el fallo por la vía de create_listing_internal
    db.execute("UPDATE substitution_rules SET replacement_payload = ? WHERE id = ?",
               ('{"module":"compra_venta","category":"NO_EXISTE","listing_type":"venta",'
                '"title":"n","description":"d","price":1,"city":"Bata","photos":[],"tags":[]}', rid))
    res = automations._execute_substitution(rid)
    assert res["ok"] is False
    old = db.query_one("SELECT status FROM listings WHERE id = ?", (old_id,))
    assert old["status"] == "activa"  # LA ANTERIOR NO SE PERDIÓ
    assert db.query_one("SELECT last_status FROM substitution_rules WHERE id = ?",
                        (rid,))["last_status"] == "fallida"


def test_sustitucion_exitosa_coherente():
    from app import automations
    email = "sub_ok@x.gq"
    h = _biz_user(email)
    uid = db.query_one("SELECT id FROM users WHERE email = ?", (email,))["id"]
    old_id = _create_listing(h, title="Antigua sustituida", price=10_000)
    payload = {"module": "compra_venta", "category": "Electrónica", "listing_type": "venta",
               "title": "Nueva sustituta", "description": "d", "price": 12_000,
               "city": "Bata", "photos": [], "tags": []}
    rid = db.execute(
        "INSERT INTO substitution_rules (owner_id, old_listing_id, replacement_payload, "
        "condition, active, created_at) VALUES (?,?,?,?,1,?)",
        (uid, old_id, '{"module":"compra_venta","category":"Electrónica","listing_type":"venta",'
                      '"title":"Nueva sustituta","description":"d","price":12000,"city":"Bata",'
                      '"photos":[],"tags":[],"brand":"Genérica","condition":"Usado"}', "manual", db.now_iso()))
    res = automations._execute_substitution(rid)
    assert res["ok"] is True
    assert db.query_one("SELECT status FROM listings WHERE id = ?", (old_id,))["status"] == "sustituida"
    new = db.query_one("SELECT status, title FROM listings WHERE id = ?", (res["new_listing_id"],))
    assert new["status"] == "activa" and new["title"] == "Nueva sustituta"
    rule = db.query_one("SELECT active, last_status FROM substitution_rules WHERE id = ?", (rid,))
    assert rule["active"] == 0 and rule["last_status"] == "ejecutada"
    # Re-ejecución: idempotente
    res2 = automations._execute_substitution(rid)
    assert res2["ok"] is False


def test_sustitucion_concurrencia_claim():
    """Dos workers no ejecutan la misma regla simultáneamente (claim fresco)."""
    from app import automations
    email = "sub_conc@x.gq"
    h = _biz_user(email)
    uid = db.query_one("SELECT id FROM users WHERE email = ?", (email,))["id"]
    old_id = _create_listing(h, title="Para claim concurrente", price=1000)
    rid = db.execute(
        "INSERT INTO substitution_rules (owner_id, old_listing_id, replacement_payload, "
        "condition, active, created_at, last_status, last_run_at) VALUES (?,?,?,?,1,?, 'en_proceso', ?)",
        (uid, old_id, '{}', "manual", db.now_iso(), db.now_iso()))
    res = automations._execute_substitution(rid)
    assert res["ok"] is False and res["reason"] == "ejecucion_en_curso"


def test_cuotas_automatizacion_por_plan():
    """Cuotas semanales aprobadas: Business 3 y Empresarial 10; Básica y
    Premium sin automatizaciones."""
    from app.engine import plans
    base = {"plan": "business", "id": 1}
    assert plans.check_automation_quota(base, "publicaciones", 0, has_shop=True)["limit"] == 3
    assert plans.check_automation_quota(base, "sustituciones", 0, has_shop=True)["limit"] == 3
    assert plans.check_automation_quota(base, "publicaciones", 3, has_shop=True)["allowed"] is False
    emp = dict(base, plan="empresarial")
    assert plans.check_automation_quota(emp, "publicaciones", 0, has_shop=True)["limit"] == 10
    assert plans.check_automation_quota(emp, "sustituciones", 9, has_shop=True)["allowed"] is True
    assert plans.check_automation_quota(emp, "sustituciones", 10, has_shop=True)["allowed"] is False
    prem = dict(base, plan="premium")
    assert plans.check_automation_quota(prem, "publicaciones", 0, has_shop=True)["limit"] == 0
    for p in ("basica", "premium", "sin_tienda"):
        u = dict(base, plan=p)
        assert plans.check_automation_quota(u, "publicaciones", 0, has_shop=True)["limit"] == 0


def test_migracion_catalogo_comercial_aprobado_2026():
    """Migra claves antiguas del catálogo desplegado una sola vez."""
    cuentas = {}
    for suffix, plan in (("free", "basica"), ("pro", "premium"), ("legacy", "empresarial")):
        email = f"catalogo_2026_{suffix}@x.gq"
        reg = client.post("/api/auth/register", json={
            "email": email, "password": "secret1", "name": suffix, "city": "Bata"})
        assert reg.status_code == 200
        db.execute("UPDATE users SET plan = ? WHERE email = ?", (plan, email))
        cuentas[email] = {"old": plan}
    db.execute("DELETE FROM migrations WHERE name = ?", (db.MIGRATION_PLAN_CATALOG_APPROVED,))
    assert db.migrate_approved_plans_once() is True
    expected = {"basica": "gratis", "premium": "premium", "empresarial": "business"}
    for email, values in cuentas.items():
        assert db.query_one("SELECT plan FROM users WHERE email = ?", (email,))["plan"] == expected[values["old"]]
    assert db.migrate_approved_plans_once() is False


def test_migracion_catalogo_vigente_v4_y_solicitudes_pendientes():
    """El catálogo nuevo normaliza Pro y recalcula solo pagos pendientes."""
    cuentas = []
    for suffix, old_plan in (("pro", "profesional"), ("gratis", "basica"), ("business", "empresarial")):
        email = f"catalogo_v4_{suffix}@x.gq"
        reg = client.post("/api/auth/register", json={
            "email": email, "password": "secret1", "name": suffix, "city": "Bata"})
        assert reg.status_code == 200
        uid = db.query_one("SELECT id FROM users WHERE email = ?", (email,))["id"]
        db.execute("UPDATE users SET plan = ? WHERE id = ?", (old_plan, uid))
        ref = f"V4-{suffix}-{uid}"
        amount = 2500 if suffix == "pro" else (10000 if suffix == "business" else 0)
        pid = db.execute(
            "INSERT INTO payment_requests (reference, user_id, kind, plan, period, amount, status, created_at) "
            "VALUES (?,?,?,?,?,?,'pendiente',?)",
            (ref, uid, "suscripcion", old_plan, "mensual", amount, db.now_iso()))
        cuentas.append((uid, old_plan, pid))
    db.execute("DELETE FROM migrations WHERE name = ?", (db.MIGRATION_CURRENT_PLAN_CATALOG,))
    assert db.migrate_current_plan_catalog_once() is True
    expected = {"profesional": "pro", "basica": "gratis", "empresarial": "business"}
    for uid, old_plan, pid in cuentas:
        assert db.query_one("SELECT plan FROM users WHERE id = ?", (uid,))["plan"] == expected[old_plan]
        pay = db.query_one("SELECT plan, amount FROM payment_requests WHERE id = ?", (pid,))
        assert pay["plan"] == expected[old_plan]
        assert pay["amount"] == {"pro": 2500, "gratis": 0, "business": 15000}[expected[old_plan]]
    assert db.migrate_current_plan_catalog_once() is False
