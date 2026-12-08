"""Pruebas de regresión del PROMPT CORRECTIVO 2.

Cada prueba corresponde a un defecto real del documento:
- §3  sync_need() con arrays de NumPy: validación sin truthiness implícito.
- §4  Separación de espacios vectoriales por proveedor (space_id / meta).
- §5  Las CUATRO estrategias de recuperación vectorial (512/512/512/1536).
- §6  /api/payments/request rechaza "Sin Tienda" y cualquier solicitud inválida.
- §7  Migraciones atómicas: interrupción → rollback → recuperación; concurrencia.
- §8  Observabilidad: los errores de motor quedan registrados y distinguibles.
- §10 Nomenclatura única de Inteligencia de Mercado (Business = "avanzada").
"""
import contextlib
import os
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["VIMARKET_DB"] = "/tmp/vimarket_test.db"
if os.path.exists("/tmp/vimarket_test.db"):
    os.remove("/tmp/vimarket_test.db")

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app import db  # noqa: E402
from app.seed import seed  # noqa: E402
from app.engine import catalog, plans, vector_store  # noqa: E402
from app.engine import observability  # noqa: E402

db.init_db()
seed()
client = TestClient(app)

PG_URL = os.environ.get("VIMARKET_DATABASE_URL_TEST", "")


def _headers(email="pc2@x.gq"):
    r = client.post("/api/auth/register", json={"email": email, "password": "secret1",
                                                "name": "PC2", "city": "Bata"})
    return {"Authorization": "Bearer " + r.json()["token"]}


def _upgrade(email, plan):
    db.execute("UPDATE users SET plan = ?, plan_expires = ? WHERE email = ?",
               (plan, "2099-01-01T00:00:00+00:00", email))


def _create_need(h, title="Necesidad PC2", **extra):
    body = {"module": "compra_venta", "category": "Electrónica", "title": title,
            "description": "busco un teléfono", "city": "Bata", "budget_max": 100_000}
    body.update(extra)
    r = client.post("/api/needs", json=body, headers=h)
    assert r.status_code == 200, r.text
    return r.json()["id"]


# ---------------------------------------------------------------- §6 Pagos: Sin Tienda no es suscripción
def test_pago_sin_tienda_rechazado():
    h = _headers("pc2_pago@x.gq")
    r = client.post("/api/payments/request", headers=h,
                    json={"kind": "suscripcion", "plan": "sin_tienda", "period": "mensual"})
    assert r.status_code == 400
    assert "modalidad" in r.json()["detail"].lower()


def test_pago_plan_gratuito_rechazado():
    h = _headers("pc2_basica@x.gq")
    r = client.post("/api/payments/request", headers=h,
                    json={"kind": "suscripcion", "plan": "basica", "period": "mensual"})
    assert r.status_code == 400
    assert "gratuito" in r.json()["detail"].lower()


def test_pago_premium_genera_importe_del_catalogo():
    """El importe sale del catálogo central: no se acepta el del cliente."""
    h = _headers("pc2_premium@x.gq")
    r = client.post("/api/payments/request", headers=h,
                    json={"kind": "suscripcion", "plan": "premium", "period": "anual"})
    assert r.status_code == 200, r.text
    assert r.json()["amount"] == catalog.PLANS["premium"]["price_annual"] == 25_000
    assert r.json()["status"] == "pendiente"


def test_pago_duplicado_pendiente_rechazado():
    h = _headers("pc2_dup@x.gq")
    body = {"kind": "suscripcion", "plan": "business", "period": "mensual"}
    r1 = client.post("/api/payments/request", headers=h, json=body)
    assert r1.status_code == 200
    r2 = client.post("/api/payments/request", headers=h, json=body)
    assert r2.status_code == 400
    assert "pendiente" in r2.json()["detail"].lower()


def test_pago_saldo_importe_invalido():
    h = _headers("pc2_saldo@x.gq")
    for amount in (0, -100, 999_999):
        r = client.post("/api/payments/request", headers=h,
                        json={"kind": "saldo", "amount": amount})
        assert r.status_code == 400, amount


def test_pago_sin_autenticacion_rechazado():
    r = client.post("/api/payments/request",
                    json={"kind": "suscripcion", "plan": "premium", "period": "mensual"})
    assert r.status_code in (401, 403)


def test_pago_metodo_y_periodo_invalidos():
    h = _headers("pc2_met@x.gq")
    r = client.post("/api/payments/request", headers=h,
                    json={"kind": "suscripcion", "plan": "premium", "period": "mensual",
                          "method": "whatsapp"})
    assert r.status_code == 400
    r = client.post("/api/payments/request", headers=h,
                    json={"kind": "suscripcion", "plan": "premium", "period": "semanal"})
    assert r.status_code == 400


# ---------------------------------------------------------------- §10 Inteligencia: nomenclatura única
def test_nomenclatura_inteligencia_oficial():
    assert catalog.PLANS["premium"]["market_intelligence"] == "basica"
    assert catalog.PLANS["business"]["market_intelligence"] == "avanzada"
    assert catalog.PLANS["empresarial"]["market_intelligence"] == "empresarial"
    assert catalog.INTELLIGENCE_LEVELS == ["basica", "avanzada", "empresarial"]
    valores = {p.get("market_intelligence") for p in catalog.PLANS.values()}
    assert "profesional" not in valores and "business" not in valores


def test_intelligence_api_nivel_real_por_plan():
    h_p = _headers("pc2_int_p@x.gq")
    _upgrade("pc2_int_p@x.gq", "premium")
    r = client.get("/api/intelligence", headers=h_p)
    assert r.status_code == 200
    assert r.json()["nivel_suscrito"] == "basica"
    assert "behavior_segments" not in r.json()

    h_b = _headers("pc2_int_b@x.gq")
    _upgrade("pc2_int_b@x.gq", "business")
    r = client.get("/api/intelligence", headers=h_b)
    assert r.status_code == 200
    assert r.json()["nivel_suscrito"] == "avanzada"
    assert "behavior_segments" in r.json()


# ---------------------------------------------------------------- §7 Migraciones atómicas
def test_migracion_interrumpida_se_recupera():
    """Interrupción entre el registro y la transformación: la transacción debe
    revertir AMBAS operaciones y el siguiente arranque aplicarla completa."""
    email = "pc2_hist@x.gq"
    client.post("/api/auth/register", json={"email": email, "password": "secret1",
                                            "name": "H", "city": "Bata"})
    db.execute("UPDATE users SET plan = 'premium' WHERE email = ?", (email,))
    db.execute("DELETE FROM migrations WHERE name = ?", (db.MIGRATION_PLAN_CATALOG,))

    class Interrumpida(Exception):
        pass

    real_atomic = db.atomic

    class _ConnProxy:
        """Delega en la conexión real pero falla en la 2ª sentencia (el UPDATE
        de transformación), simulando una caída tras el INSERT del registro."""

        def __init__(self, conn):
            self._conn = conn
            self.n = 0

        def execute(self, sql, *a, **k):
            self.n += 1
            if self.n == 2:
                raise Interrumpida("caída simulada tras el INSERT")
            return self._conn.execute(sql, *a, **k)

        def __getattr__(self, name):
            return getattr(self._conn, name)

    @contextlib.contextmanager
    def atomic_que_falla():
        with real_atomic() as conn:
            yield _ConnProxy(conn)

    db.atomic = atomic_que_falla
    try:
        try:
            db.migrate_old_plans_once()
            interrumpida = False
        except Interrumpida:
            interrumpida = True
    finally:
        db.atomic = real_atomic
    assert interrumpida
    registro = db.query_one("SELECT * FROM migrations WHERE name = ?", (db.MIGRATION_PLAN_CATALOG,))
    assert registro is None, "el registro no puede quedar sin la transformación"
    plan_tras_fallo = db.query_one("SELECT plan FROM users WHERE email = ?", (email,))["plan"]
    assert plan_tras_fallo == "premium", "los datos no pueden quedar a mitad de migración"
    # Siguiente arranque: se aplica COMPLETA y solo una vez.
    assert db.migrate_old_plans_once() is True
    assert db.query_one("SELECT plan FROM users WHERE email = ?", (email,))["plan"] == "business"
    assert db.migrate_old_plans_once() is False


def test_migracion_concurrencia_transforma_una_sola_vez():
    """Dos instancias arrancan a la vez: exactamente una aplica la migración y
    el plan histórico se transforma UNA vez (premium→business, nunca doble)."""
    email = "pc2_conc@x.gq"
    client.post("/api/auth/register", json={"email": email, "password": "secret1",
                                            "name": "C", "city": "Bata"})
    db.execute("UPDATE users SET plan = 'premium' WHERE email = ?", (email,))
    db.execute("DELETE FROM migrations WHERE name = ?", (db.MIGRATION_PLAN_CATALOG,))
    resultados = []
    barrera = threading.Barrier(2)

    def instancia():
        barrera.wait()
        try:
            resultados.append(db.migrate_old_plans_once())
        except Exception:
            resultados.append("error")

    hilos = [threading.Thread(target=instancia) for _ in range(2)]
    for t in hilos:
        t.start()
    for t in hilos:
        t.join()
    aplicadas = [r for r in resultados if r is True]
    assert len(aplicadas) == 1, resultados
    assert db.query_one("SELECT plan FROM users WHERE email = ?", (email,))["plan"] == "business"
    assert db.migrate_old_plans_once() is False


# ---------------------------------------------------------------- §8 Observabilidad
def test_observabilidad_registra_exito_y_fallo():
    e = observability.record("prueba", "op_ok", resource=1, provider="prov",
                             duration_ms=1.0, result=observability.OK)
    assert e["resultado"] == "ok" and e["motor"] == "prueba"
    f = observability.record("prueba", "op_fallo", resource=2,
                             result=observability.ERROR_PERSISTENCIA,
                             error=RuntimeError("pg caído"), retries=2)
    assert f["resultado"] == "error_persistencia"
    assert f["tipo_error"] == "RuntimeError" and f["reintentos"] == 2
    recientes = observability.recent(limit=10)
    assert any(x["operacion"] == "op_fallo" for x in recientes)
    assert any(x["resultado"] == "ok" for x in recientes)
    assert observability.error_summary()


def test_observability_timed_mide_duracion():
    with observability.timed("prueba", "con_tiempo", resource=3) as t:
        pass
    t.ok()
    evt = observability.recent(limit=1)[0]
    assert evt["operacion"] == "con_tiempo" and evt["duracion_ms"] >= 0


# ---------------------------------------------------------------- §3/§4/§5 Vectores (PostgreSQL real)
def _pg_setup_need():
    uid = db.execute(
        "INSERT INTO users (email, password_hash, name, city, balance, created_at) VALUES (?,?,?,?,?,?)",
        ("pc2_vec@x.gq", "x", "V", "Bata", 0, db.now_iso()))
    nid = db.execute(
        "INSERT INTO needs (owner_id, module, category, listing_type, title, description, "
        "budget_max, city, status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (uid, "compra_venta", "Electrónica", "venta", "Necesidad vec", "d", 100000,
         "Bata", "activa", db.now_iso()))
    return uid, nid


def _pg_cleanup_need(uid, nid):
    db.execute("DELETE FROM needs WHERE id = ?", (nid,))
    db.execute("DELETE FROM users WHERE id = ?", (uid,))


def test_sync_need_con_arrays_numpy():
    if not PG_URL:
        import pytest
        pytest.skip("Requiere VIMARKET_DATABASE_URL_TEST (pgserver)")
    old_env = os.environ.get("VIMARKET_DATABASE_URL")
    old_pg = db.POSTGRES_URL
    os.environ["VIMARKET_DATABASE_URL"] = PG_URL
    db.POSTGRES_URL = PG_URL
    db.init_db()
    try:
        import numpy as np
        uid, nid = _pg_setup_need()
        vi = np.linspace(-1, 1, 512, dtype=np.float32)
        vd = np.zeros(512, dtype=np.float32)
        vc = np.ones(512, dtype=np.float32)
        assert vector_store.sync_need(nid, {"identity": vi, "details": vd, "concepts": vc}) is True
        fila = db.query_one("SELECT embedding_state, embedding_provider FROM needs WHERE id = ?", (nid,))
        assert fila["embedding_state"] == "sincronizado"
        sid = __import__("app.engine.embedding_provider", fromlist=["space_id"]).space_id()
        assert fila["embedding_provider"] == sid
        # Datos reales almacenados, no solo el retorno True:
        dims = db.query_one(
            "SELECT vector_dims(embedding_identity) AS i, vector_dims(embedding_details) AS d, "
            "vector_dims(embedding_concepts) AS c FROM needs WHERE id = ?", (nid,))
        assert dims["i"] == 512 and dims["d"] == 512 and dims["c"] == 512
        db.execute("DELETE FROM needs WHERE id = ?", (nid,))
        db.execute("DELETE FROM users WHERE id = ?", (uid,))
    finally:
        if old_env is not None:
            os.environ["VIMARKET_DATABASE_URL"] = old_env
        else:
            os.environ.pop("VIMARKET_DATABASE_URL", None)
        db.POSTGRES_URL = old_pg


def test_sync_need_valida_vectores_invalidos():
    if not PG_URL:
        import pytest
        pytest.skip("Requiere VIMARKET_DATABASE_URL_TEST (pgserver)")
    old_env = os.environ.get("VIMARKET_DATABASE_URL")
    old_pg = db.POSTGRES_URL
    os.environ["VIMARKET_DATABASE_URL"] = PG_URL
    db.POSTGRES_URL = PG_URL
    db.init_db()
    try:
        import numpy as np
        uid, nid = _pg_setup_need()
        bien = [0.1] * 512
        casos = [
            {"identity": [0.1] * 511, "details": bien, "concepts": bien},
            {"identity": [0.1] * 513, "details": bien, "concepts": bien},
            {"identity": [float("nan")] * 512, "details": bien, "concepts": bien},
            {"identity": [float("inf")] * 512, "details": bien, "concepts": bien},
            {"details": bien, "concepts": bien},
        ]
        for vecs in casos:
            try:
                vector_store.sync_need(nid, vecs)
                raise AssertionError(f"debió rechazar {list(vecs)}")
            except vector_store.VectorSyncError:
                pass
        # Array NumPy evaluado con 'or' lanzaría ValueError: validación explícita
        try:
            vector_store.sync_need(nid, {"identity": np.zeros(511), "details": np.zeros(512),
                                         "concepts": np.zeros(512)})
            raise AssertionError("debió rechazar 511 dimensiones (NumPy)")
        except vector_store.VectorSyncError:
            pass
        estado = db.query_one("SELECT embedding_state FROM needs WHERE id = ?", (nid,))
        assert estado["embedding_state"] == "error", "el fallo debe ser observable"
        # Sincronización correcta posterior lo recupera:
        assert vector_store.sync_need(nid, {"identity": bien, "details": bien, "concepts": bien})
        estado = db.query_one("SELECT embedding_state FROM needs WHERE id = ?", (nid,))
        assert estado["embedding_state"] == "sincronizado"
        # Necesidad inexistente: False observable, no excepción silenciosa
        assert vector_store.sync_need(99999999, {"identity": bien, "details": bien, "concepts": bien}) is False
        recientes = observability.recent(limit=30)
        assert any(x["operacion"] == "sync_need" and x["resultado"] == "sin_resultados"
                   for x in recientes)
        _pg_cleanup_need(uid, nid)
    finally:
        if old_env is not None:
            os.environ["VIMARKET_DATABASE_URL"] = old_env
        else:
            os.environ.pop("VIMARKET_DATABASE_URL", None)
        db.POSTGRES_URL = old_pg


def test_cuatro_estrategias_vectoriales_y_espacios():
    if not PG_URL:
        import pytest
        pytest.skip("Requiere VIMARKET_DATABASE_URL_TEST (pgserver)")
    old_env = os.environ.get("VIMARKET_DATABASE_URL")
    old_pg = db.POSTGRES_URL
    os.environ["VIMARKET_DATABASE_URL"] = PG_URL
    db.POSTGRES_URL = PG_URL
    db.init_db()
    try:
        import numpy as np
        from app.core import _pgvector_query_orders
        from app.engine import embedding_provider
        uid = db.execute(
            "INSERT INTO users (email, password_hash, name, city, balance, created_at) VALUES (?,?,?,?,?,?)",
            ("pc2_est@x.gq", "x", "E", "Bata", 0, db.now_iso()))
        lid = db.execute(
            "INSERT INTO listings (owner_id, module, category, listing_type, title, description, "
            "price, city, status, expires_at, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (uid, "compra_venta", "Electrónica", "venta", "Coche estratégias", "d", 1000,
             "Bata", "activa", db.now_iso(), db.now_iso()))
        rng = np.random.default_rng(42)
        vi = rng.standard_normal(512).astype(np.float32)
        vd = rng.standard_normal(512).astype(np.float32)
        vc = rng.standard_normal(512).astype(np.float32)
        assert vector_store.sync_listing(lid, {"identity": vi, "details": vd, "concepts": vc})
        sid_actual = embedding_provider.space_id()
        ids, info = _pgvector_query_orders("coche")
        assert info["estrategias"].get("identity") == "ok"
        assert info["estrategias"].get("details") == "ok"
        assert info["estrategias"].get("concepts") == "ok"
        assert info["estrategias"].get("combined") == "ok"
        assert info["espacio"] == sid_actual
        assert lid in ids, "la publicación debe salir en la fusión RRF"
        # Sin padding/truncado: 512 contra la columna combinada es un ERROR, no una lista vacía
        try:
            vector_store.search_similar(vi, kind="combined")
            raise AssertionError("512 contra combined(1536) debió rechazarse")
        except ValueError:
            pass
        # Búsqueda por identidad real (512 contra 512) encuentra la fila
        hits = vector_store.search_similar(vi, kind="identity")
        assert hits and hits[0]["id"] == lid
        # Espacios distintos NUNCA se mezclan: un space_id ajeno no devuelve nada
        hits_otro = vector_store.search_similar(vi, kind="identity", space_id="otro:prov:1:esquema1:512")
        assert hits_otro == []
        # La fila con espacio ajeno aparece como pendiente de reindexar
        db.execute("UPDATE listings SET embedding_provider = 'otro:prov:1:esquema1:512' WHERE id = ?", (lid,))
        obsoletas = vector_store.stale_vector_rows()
        assert any(r["id"] == lid for r in obsoletas["listings"])
        db.execute("UPDATE listings SET embedding_provider = ? WHERE id = ?", (sid_actual, lid))
        vector_store.delete_listing_vectors(lid)
        db.execute("DELETE FROM listings WHERE id = ?", (lid,))
        db.execute("DELETE FROM users WHERE id = ?", (uid,))
    finally:
        if old_env is not None:
            os.environ["VIMARKET_DATABASE_URL"] = old_env
        else:
            os.environ.pop("VIMARKET_DATABASE_URL", None)
        db.POSTGRES_URL = old_pg
