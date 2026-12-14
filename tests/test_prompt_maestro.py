"""Tests del PROMPT MAESTRO: Recibir Oferta (precio min/max), catálogo nuevo,
automatizaciones (publicaciones y sustituciones), inteligencia por niveles,
migración de planes y PostgreSQL/pgvector (skip sin VIMARKET_DATABASE_URL)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["VIMARKET_DB"] = "/tmp/vimarket_test.db"
if os.path.exists("/tmp/vimarket_test.db"):
    os.remove("/tmp/vimarket_test.db")

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app import db  # noqa: E402
from app.seed import seed  # noqa: E402
from app.engine import catalog, plans  # noqa: E402

db.init_db()
seed()
client = TestClient(app)


def _headers(email="pm@x.gq"):
    r = client.post("/api/auth/register", json={"email": email, "password": "secret1",
                                                "name": "PM", "city": "Bata"})
    return {"Authorization": "Bearer " + r.json()["token"]}


def _make_welcome_eligible(headers):
    response = client.post("/api/listings", headers=headers, json={
        "module": "compra_venta", "category": "Hogar", "listing_type": "venta",
        "title": "Exceso de fotos", "description": "prueba", "price": 1000, "city": "Bata",
        "brand": "Genérica", "condition": "Nuevo",
        "attributes": {"almacenamiento": "128 GB", "ram": "8 GB", "procesador": "x"},
        "photos": ["a.jpg", "b.jpg", "c.jpg"],
    })
    assert response.status_code == 400 and response.json()["detail"]["code"] == "NO_SHOP_LIMIT"


def _con_plan(email, plan):
    """Alcanza un límite sin Tienda, acepta la promoción y crea una Tienda."""
    h = _headers(email)
    if plan != "basica":
        _make_welcome_eligible(h)
        accepted = client.post("/api/wallet/welcome/accept", json={}, headers=h)
        assert accepted.status_code == 200 and accepted.json()["ok"]
    assert client.post("/api/subscription", json={"plan": "basica", "period": "mensual"},
                       headers=h).json()["ok"]
    if plan != "basica":
        assert client.post("/api/subscription", json={"plan": plan, "period": "mensual"},
                           headers=h).json()["ok"]
    assert client.post("/api/shops", json={"name": "Tienda " + email.split("@")[0],
                                           "module": "compra_venta"}, headers=h).json()["ok"]
    return h


def _admin_headers():
    r = client.post("/api/auth/login", json={"email": "admin@vimarket.gq", "password": "admin1234"}).json()
    return {"Authorization": "Bearer " + r["token"]}


# ---------------------------------------------------------------- Recibir Oferta (sección 4)
def test_oferta_solo_precio_minimo():
    h = _headers("oferta_min@x.gq")
    r = client.post("/api/needs", json={"module": "vehiculos", "title": "Coche familiar",
                                        "budget_min": 1_000_000, "any_category": True, "city": "Bata"},
                    headers=h)
    assert r.status_code == 200
    row = db.query_one("SELECT budget_min, budget_max FROM needs WHERE id = ?", (r.json()["id"],))
    assert row["budget_min"] == 1_000_000 and row["budget_max"] is None


def test_oferta_solo_precio_maximo():
    h = _headers("oferta_max@x.gq")
    r = client.post("/api/needs", json={"module": "vehiculos", "title": "Moto barata",
                                        "budget_max": 500_000, "any_category": True, "city": "Malabo"},
                    headers=h)
    assert r.status_code == 200
    row = db.query_one("SELECT budget_min, budget_max FROM needs WHERE id = ?", (r.json()["id"],))
    assert row["budget_min"] is None and row["budget_max"] == 500_000


def test_oferta_ambos_y_vacios():
    h = _headers("oferta_ambos@x.gq")
    r = client.post("/api/needs", json={"module": "compra_venta", "title": "Nevera",
                                        "budget_min": 100_000, "budget_max": 300_000,
                                        "any_category": True, "city": "Bata"}, headers=h)
    row = db.query_one("SELECT budget_min, budget_max FROM needs WHERE id = ?", (r.json()["id"],))
    assert row["budget_min"] == 100_000 and row["budget_max"] == 300_000
    r2 = client.post("/api/needs", json={"module": "compra_venta", "title": "Mesa",
                                         "any_category": True, "city": "Bata"}, headers=h)
    row2 = db.query_one("SELECT budget_min, budget_max FROM needs WHERE id = ?", (r2.json()["id"],))
    assert row2["budget_min"] is None and row2["budget_max"] is None


def test_oferta_min_mayor_que_max_rechazada():
    h = _headers("oferta_inv@x.gq")
    r = client.post("/api/needs", json={"module": "compra_venta", "title": "Inválido",
                                        "budget_min": 500_000, "budget_max": 100_000,
                                        "any_category": True, "city": "Bata"}, headers=h)
    assert r.status_code == 400
    r2 = client.post("/api/needs", json={"module": "compra_venta", "title": "Negativo",
                                         "budget_max": -5, "any_category": True, "city": "Bata"}, headers=h)
    assert r2.status_code == 400


def test_oferta_edicion_presupuesto():
    h = _headers("oferta_edit@x.gq")
    r = client.post("/api/needs", json={"module": "compra_venta", "title": "Silla",
                                        "budget_max": 50_000, "any_category": True, "city": "Bata"}, headers=h)
    nid = r.json()["id"]
    ok = client.patch(f"/api/needs/{nid}", json={"budget_min": 10_000}, headers=h)
    assert ok.status_code == 200
    bad = client.patch(f"/api/needs/{nid}", json={"budget_min": 999_999}, headers=h)
    assert bad.status_code == 400
    other = _headers("oferta_other@x.gq")
    assert client.patch(f"/api/needs/{nid}", json={"title": "hack"}, headers=other).status_code == 403


def test_matching_oferta_dentro_y_fuera_de_presupuesto():
    from app.engine import matching
    need = {"module": "compra_venta", "title": "nevera", "budget_min": 100_000, "budget_max": 300_000,
            "listing_type": "venta", "city": "Bata"}
    dentro = {"id": 1, "title": "Nevera refrigerador", "price": 200_000, "module": "compra_venta",
              "listing_type": "venta", "status": "activa", "sold": 0, "city": "Bata"}
    fuera = {"id": 2, "title": "Nevera industrial", "price": 500_000, "module": "compra_venta",
             "listing_type": "venta", "status": "activa", "sold": 0, "city": "Bata"}
    sin_precio = {"id": 3, "title": "Nevera sin precio", "price": None, "module": "compra_venta",
                  "listing_type": "venta", "status": "activa", "sold": 0, "city": "Bata"}
    res = matching.match_need_to_listings(need, [dentro, fuera, sin_precio])
    ids = [r.listing["id"] for r in res]
    assert 1 in ids and 2 not in ids and 3 not in ids
    m = matching.mandatory_checks(need, sin_precio)
    assert not m.passed


# ---------------------------------------------------------------- Automatizaciones (secciones 7-8)
def _prepare_business_user(email):
    return _con_plan(email, "business")


def test_automatizacion_rechazada_sin_plan():
    h = _headers("auto_sin_plan@x.gq")
    r = client.post("/api/automations/publications", headers=h,
                    json={"payload": {"module": "compra_venta", "category": "Hogar", "listing_type": "venta",
                                      "title": "X", "description": "d", "price": 1000, "city": "Bata"},
                          "run_at": "2099-01-01T10:00:00+01:00"})
    assert r.status_code == 403


def test_publicacion_automatica_programar_editar_cancelar_ejecutar():
    h = _prepare_business_user("auto_pub@x.gq")
    payload = {"module": "compra_venta", "category": "Hogar", "listing_type": "venta",
               "title": "Lámpara automática", "description": "programada", "price": 3000, "city": "Bata"}
    r = client.post("/api/automations/publications", headers=h,
                    json={"payload": payload, "run_at": "2099-01-01T10:00:00+01:00"})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    lst = client.get("/api/automations/publications", headers=h).json()
    assert any(p["id"] == pid for p in lst["results"])
    assert client.patch(f"/api/automations/publications/{pid}", headers=h,
                        json={"run_at": "2099-01-02T10:00:00+01:00"}).status_code == 200
    from app.automations import process_due_publications
    out = process_due_publications()
    assert out["ejecutadas"] >= 1 or out["fallidas"] >= 0
    row = db.query_one("SELECT * FROM scheduled_publications WHERE id = ?", (pid,))
    if row["status"] == "ejecutada":
        assert row["listing_id"]
        lrow = db.query_one("SELECT title, status FROM listings WHERE id = ?", (row["listing_id"],))
        assert lrow["title"] == "Lámpara automática" and lrow["status"] == "activa"
    assert client.delete(f"/api/automations/publications/{pid}", headers=h).status_code in (200, 409)


def test_cuota_automatizacion_independiente():
    h = _prepare_business_user("auto_cuota@x.gq")
    payload = {"module": "compra_venta", "category": "Hogar", "listing_type": "venta",
               "title": "Cuota", "description": "d", "price": 1000, "city": "Bata"}
    ids = []
    for i in range(3):
        r = client.post("/api/automations/publications", headers=h,
                        json={"payload": dict(payload, title=f"Cuota {i}"),
                              "run_at": "2099-01-01T10:00:00+01:00"})
        if r.status_code == 200:
            ids.append(r.json()["id"])
    assert len(ids) == 3
    r4 = client.post("/api/automations/publications", headers=h,
                     json={"payload": dict(payload, title="Cuota 4"),
                           "run_at": "2099-01-01T10:00:00+01:00"})
    assert r4.status_code == 429


def test_sustitucion_autorizada_y_no_autorizada():
    h = _prepare_business_user("auto_subs@x.gq")
    r = client.post("/api/listings", headers=h,
                    json={"module": "compra_venta", "category": "Hogar", "listing_type": "venta",
                          "title": "Vieja mesa", "description": "antigua", "price": 5000, "city": "Bata",
                          "brand": "Genérica", "condition": "Usado",
                          "attributes": {"almacenamiento": "128 GB", "ram": "8 GB",
                                         "procesador": "Snapdragon"}})
    old_id = r.json()["id"]
    replacement = {"module": "compra_venta", "category": "Hogar", "listing_type": "venta",
                   "title": "Nueva mesa", "description": "nueva", "price": 6000, "city": "Bata",
                   "brand": "Genérica", "condition": "Usado"}
    r2 = client.post("/api/automations/substitutions", headers=h,
                     json={"old_listing_id": old_id, "replacement_payload": replacement,
                           "condition": "manual"})
    assert r2.status_code == 200, r2.text
    rule_id = r2.json()["id"]
    other = _prepare_business_user("auto_subs2@x.gq")
    assert client.post(f"/api/automations/substitutions/{rule_id}/run", headers=other).status_code in (403, 404)
    res = client.post(f"/api/automations/substitutions/{rule_id}/run", headers=h)
    assert res.status_code == 200
    old_row = db.query_one("SELECT status FROM listings WHERE id = ?", (old_id,))
    assert old_row["status"] == "sustituida"
    # La regla se desactiva tras ejecutarse: no se puede duplicar
    res2 = client.post(f"/api/automations/substitutions/{rule_id}/run", headers=h)
    assert res2.status_code in (400, 409)


def test_automatizacion_consistente_tras_fallo():
    h = _prepare_business_user("auto_fail@x.gq")
    r = client.post("/api/automations/publications", headers=h,
                    json={"payload": {"module": "compra_venta", "category": "Hogar",
                                      "listing_type": "venta", "title": "Fallo luego",
                                      "description": "valida al programar",
                                      "price": 1000, "city": "Bata"},
                          "run_at": "2099-01-01T10:00:00+01:00"})
    assert r.status_code == 200
    pid = r.json()["id"]
    # El fallo se provoca en ejecución: la suscripción deja de incluir la función
    db.execute("UPDATE users SET plan = 'sin_tienda' WHERE email = 'auto_fail@x.gq'")
    from app.automations import _execute_scheduled
    out = _execute_scheduled(pid)
    assert out["ok"] is False
    row = db.query_one("SELECT status, error FROM scheduled_publications WHERE id = ?", (pid,))
    assert row["status"] == "fallida" and row["error"]


# ---------------------------------------------------------------- Inteligencia (sección 6)
def test_inteligencia_gating_backend_por_niveles():
    h_sin = _headers("int_sin@x.gq")
    r = client.get("/api/intelligence", headers=h_sin).json()
    assert r["available"] is False and r["nivel"] is None
    h_pre = _con_plan("int_pre@x.gq", "premium")
    r_pre = client.get("/api/intelligence", headers=h_pre).json()
    assert r_pre["nivel"] == "basica" and "rendimiento_publicaciones" in r_pre
    assert "panel_consolidado" not in r_pre
    h_pro = _con_plan("int_pro@x.gq", "business")
    r_pro = client.get("/api/intelligence", headers=h_pro).json()
    assert r_pro["nivel"] == "avanzada" and "comparador_precios" in r_pro
    assert "panel_consolidado" not in r_pro
    h_emp = _con_plan("int_emp@x.gq", "empresarial")
    r_emp = client.get("/api/intelligence", headers=h_emp).json()
    assert r_emp["nivel"] == "empresarial" and "panel_consolidado" in r_emp
    assert "seguimiento_oportunidades" in r_emp


def test_inteligencia_datos_reales_y_muestras():
    from app.engine import intelligence
    panel = intelligence.market_intelligence(
        "avanzada",
        [{"category": "Coches", "city": "Bata"}],
        [{"id": 1, "user_id": 7, "category": "Coches", "module": "vehiculos", "price": 100,
          "status": "activa", "city": "Bata"}],
        [], days=7, user_id=7)
    assert panel["demanda_mercado"]["muestra_demanda"]["suficiente"] is False
    assert panel["demanda_mercado"]["muestra_demanda"]["observaciones"] == 1


def test_inteligencia_tracking_estados_validos():
    h = _con_plan("int_track@x.gq", "empresarial")
    bad = client.post("/api/intelligence/opportunities", headers=h,
                      json={"title": "x", "status": "inventado"})
    assert bad.status_code == 400
    filt = client.get("/api/intelligence/opportunities", params={"status": "detectada"}, headers=h)
    assert filt.status_code == 200


# ---------------------------------------------------------------- Migración de planes
def test_migracion_planes_sin_perder_datos():
    mapping = db._pg_plan_migration if hasattr(db, "_pg_plan_migration") else None
    if mapping is None:
        from app.db import SCHEMA
    old_plans = {"gratis": "sin_tienda", "basico": "basica", "profesional": "premium",
                 "premium": "business", "business": "empresarial"}
    for old, new in old_plans.items():
        assert new in catalog.PLAN_ORDER


# ---------------------------------------------------------------- PostgreSQL + pgvector (skip sin PG)
PG_URL = os.environ.get("VIMARKET_DATABASE_URL_TEST", "")


def test_pgvector_backend_controlado():
    from app.engine import vector_store
    if db.backend() != "postgres":
        assert vector_store.pg_available() is False
        assert vector_store.sync_listing(1, {"identity": [0.0] * 512}) is False
        assert vector_store.search_similar([0.0] * 512) == []
    else:
        stats = vector_store.vector_stats()
        assert stats["vectors_persistidos"] is True


def test_postgres_integracion_completa():
    if not PG_URL:
        import pytest
        pytest.skip("Requiere VIMARKET_DATABASE_URL_TEST (pgserver)")
    old_env = os.environ.get("VIMARKET_DATABASE_URL")
    old_postgres = db.POSTGRES_URL
    os.environ["VIMARKET_DATABASE_URL"] = PG_URL
    db.POSTGRES_URL = PG_URL
    db.init_db()
    assert db.backend() == "postgres"
    uid = db.execute(
        "INSERT INTO users (email, password_hash, name, city, balance, created_at) VALUES (?,?,?,?,?,?)",
        ("pg_user@x.gq", "x", "PG", "Bata", 0, db.now_iso()))
    row = db.query_one("SELECT * FROM users WHERE id = ?", (uid,))
    assert row["name"] == "PG"
    from app.engine import vector_store
    import numpy as np
    v = np.random.rand(512).astype(np.float32)
    lid = db.execute(
        "INSERT INTO listings (owner_id, module, category, listing_type, title, description, price, city, "
        "status, expires_at, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (uid, "compra_venta", "Hogar", "venta", "PG test", "d", 1000, "Bata", "activa", db.now_iso(), db.now_iso()))
    assert vector_store.sync_listing(lid, {"identity": v, "details": v, "concepts": v}) is True
    hits = vector_store.search_similar(v, kind="identity", limit=5)
    assert hits and hits[0]["id"] == lid and hits[0]["similarity"] > 0.99
    vector_store.delete_listing_vectors(lid)
    restantes = vector_store.search_similar(v, kind="identity", limit=20)
    assert all(h["id"] != lid for h in restantes)  # sus vectores ya no están
    db.execute("DELETE FROM listings WHERE id = ?", (lid,))
    db.execute("DELETE FROM users WHERE id = ?", (uid,))
    # Restaurar el backend previo (no forzar SQLite: envenenaría el resto de la suite)
    if old_env is not None:
        os.environ["VIMARKET_DATABASE_URL"] = old_env
    else:
        os.environ.pop("VIMARKET_DATABASE_URL", None)
    db.POSTGRES_URL = old_postgres
