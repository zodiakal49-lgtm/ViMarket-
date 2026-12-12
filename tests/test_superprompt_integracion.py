"""Pruebas de regresión del SUPERPROMPT MAESTRO (auditoría, corrección e
integración definitiva de ViMarket).

Cada prueba corresponde a un defecto confirmado y corregido:
- Fase 2.3  prediction renderizado y conectado en static/app.js (grep estructural).
- Fase 3.1  sync_need() guarda el COMBINADO de 1536; 4 estrategias de
            recuperación de necesidades; filas legacy detectadas por
            stale_vector_rows(); delete_need_vectors() limpia el combinado.
- Fase 4.3  POST /api/opportunities/run solo para administración o token interno.
- Fase 4.5  Idempotencia del ciclo: dedupe_key evita duplicados (2 ejecuciones
            no duplican oportunidades).
- Fase 4.7  claim/dismiss de oportunidades: atómicos, con propiedad y estado.
- Fase 5.1  Validación de fichas CENTRALIZADA en create_listing_internal, con
            requisitos POR CATEGORÍA (Informática/Muebles/Moda).
- Fase 6.1  Precio anual Business = 150.000 FCFA (catálogo aprobado).
- Fase 6.4  Campañas de leads: sin recortes silenciosos (>3, vacío, duplicados
            o productos ajenos RECHAZAN); sin elegibles NO se cobra nada.
- Fase 8    Migración idempotente de planes (sin duplicate-key repetido).
"""
import contextlib
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["VIMARKET_DB"] = "/tmp/vimarket_test.db"
# Índice Whoosh PROPIO de este módulo: evita interferencias con el índice
# compartido /tmp/vimarket_whoosh que otros módulos de prueba escriben.
import tempfile  # noqa: E402
os.environ["VIMARKET_INDEX"] = tempfile.mkdtemp(prefix="vimarket_whoosh_sp_")
if os.path.exists("/tmp/vimarket_test.db"):
    os.remove("/tmp/vimarket_test.db")

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app import db  # noqa: E402
from app.seed import seed  # noqa: E402
from app.engine import catalog, monetization, vector_store  # noqa: E402

db.init_db()
seed()
client = TestClient(app)

PG_URL = os.environ.get("VIMARKET_DATABASE_URL_TEST", "")


def _headers(email="sp@x.gq"):
    r = client.post("/api/auth/register", json={"email": email, "password": "secret1",
                                                "name": "SP", "city": "Bata"})
    return {"Authorization": "Bearer " + r.json()["token"]}


def _admin():
    r = client.post("/api/auth/login", json={"email": "admin@vimarket.gq", "password": "admin1234"}).json()
    return {"Authorization": "Bearer " + r["token"]}


def _need(owner_id: int, title="Busco iPhone usado", **kw) -> int:
    return db.execute(
        "INSERT INTO needs (owner_id, module, category, listing_type, title, description, "
        "budget_max, city, status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (owner_id, kw.get("module", "compra_venta"), kw.get("category", "Teléfonos y accesorios"),
         "venta", title, "d", kw.get("budget_max", 200_000), kw.get("city", "Bata"),
         "activa", db.now_iso()))


# ---------------------------------------------------------------- Fase 2.3: interfaz
def test_frontend_renderiza_prediccion_y_teclado():
    """El autocompletado del frontend representa prediction, navega con
    teclado y ofrece ayuda con 0 resultados (Fase 2.3 del SUPERPROMPT)."""
    js = open("static/app.js", encoding="utf-8").read()
    assert "acPredictionHtml" in js and "acKeydown" in js and "acMove" in js
    assert "ac.prediction.prediction" in js          # prediction en el dropdown
    assert "zeroSuggest" in js and "/api/autocomplete" in js  # ayuda con 0 resultados
    html = open("static/index.html", encoding="utf-8").read()
    assert 'onkeydown="acKeydown(event)"' in html    # teclado cableado en el input
    css = open("static/style.css", encoding="utf-8").read()
    for clase in (".ac-item", ".ac-active", ".ac-pred"):
        assert clase in css, clase


# ---------------------------------------------------------------- Fase 3.1: vectores de necesidades
def test_sync_need_guarda_combinado_1536():
    if not PG_URL:
        import pytest
        pytest.skip("Requiere VIMARKET_DATABASE_URL_TEST (pgserver)")
    import numpy as np
    old_env = os.environ.get("VIMARKET_DATABASE_URL")
    old_pg = db.POSTGRES_URL
    os.environ["VIMARKET_DATABASE_URL"] = PG_URL
    db.POSTGRES_URL = PG_URL
    db.init_db()
    try:
        uid = db.execute("INSERT INTO users (email, password_hash, name, city, created_at) VALUES (?,?,?,?,?)",
                         ("vec_sp@x.gq", "hash", "V", "Bata", db.now_iso()))
        nid = _need(uid)
        vi = np.linspace(-1, 1, 512, dtype=np.float32)
        vd = np.zeros(512, dtype=np.float32)
        vc = np.ones(512, dtype=np.float32)
        assert vector_store.sync_need(nid, {"identity": vi, "details": vd, "concepts": vc}) is True
        fila = db.query_one(
            "SELECT vector_dims(embedding_identity) AS i, vector_dims(embedding_details) AS d, "
            "vector_dims(embedding_concepts) AS c, vector_dims(embedding_combined) AS comb "
            "FROM needs WHERE id = ?", (nid,))
        assert fila["i"] == 512 and fila["d"] == 512 and fila["c"] == 512
        assert fila["comb"] == 1536, "El combinado de la necesidad debe ser 1536 (sin truncar ni rellenar)"
    finally:
        with contextlib.suppress(Exception):
            db.execute("DELETE FROM needs WHERE id = ?", (nid,))
            db.execute("DELETE FROM users WHERE id = ?", (uid,))
        if old_env is not None:
            os.environ["VIMARKET_DATABASE_URL"] = old_env
        else:
            os.environ.pop("VIMARKET_DATABASE_URL", None)
        db.POSTGRES_URL = old_pg


def test_search_needs_similar_cuatro_estrategias():
    if not PG_URL:
        import pytest
        pytest.skip("Requiere VIMARKET_DATABASE_URL_TEST (pgserver)")
    import numpy as np
    old_env = os.environ.get("VIMARKET_DATABASE_URL")
    old_pg = db.POSTGRES_URL
    os.environ["VIMARKET_DATABASE_URL"] = PG_URL
    db.POSTGRES_URL = PG_URL
    db.init_db()
    try:
        uid = db.execute("INSERT INTO users (email, password_hash, name, city, created_at) VALUES (?,?,?,?,?)",
                         ("vec_sp2@x.gq", "hash", "V", "Bata", db.now_iso()))
        nid = _need(uid)
        vi = np.linspace(-1, 1, 512, dtype=np.float32)
        vd = np.linspace(0.5, 2.0, 512, dtype=np.float32)  # no nulo: coseno definido
        vc = np.ones(512, dtype=np.float32)
        assert vector_store.sync_need(nid, {"identity": vi, "details": vd, "concepts": vc}) is True
        combinado = list(vi) + list(vd) + list(vc)
        assert len(combinado) == 1536
        for kind, qv in (("identity", vi), ("details", vd), ("concepts", vc), ("combined", combinado)):
            res = vector_store.search_needs_similar(qv, limit=5, kind=kind)
            assert any(r["id"] == nid for r in res), f"estrategia {kind} no recupera la necesidad"
            # similitud coseno: la propia necesidad siempre se recupera con la
            # similitud máxima; otras filas pueden tener similitud negativa.
            propia = [r for r in res if r["id"] == nid][0]
            assert propia["similarity"] > 0.99, propia
        # una estrategia inválida se rechaza (nunca mezclar espacios)
        import pytest
        from app.engine.vector_store import VectorSyncError
        with pytest.raises(VectorSyncError):
            vector_store.search_needs_similar(vi, kind="noexiste")
    finally:
        with contextlib.suppress(Exception):
            db.execute("DELETE FROM needs WHERE id = ?", (nid,))
            db.execute("DELETE FROM users WHERE id = ?", (uid,))
        if old_env is not None:
            os.environ["VIMARKET_DATABASE_URL"] = old_env
        else:
            os.environ.pop("VIMARKET_DATABASE_URL", None)
        db.POSTGRES_URL = old_pg


def test_delete_need_vectors_limpia_combinado_y_stale_detecta_legacy():
    if not PG_URL:
        import pytest
        pytest.skip("Requiere VIMARKET_DATABASE_URL_TEST (pgserver)")
    import numpy as np
    old_env = os.environ.get("VIMARKET_DATABASE_URL")
    old_pg = db.POSTGRES_URL
    os.environ["VIMARKET_DATABASE_URL"] = PG_URL
    db.POSTGRES_URL = PG_URL
    db.init_db()
    try:
        uid = db.execute("INSERT INTO users (email, password_hash, name, city, created_at) VALUES (?,?,?,?,?)",
                         ("vec_sp3@x.gq", "hash", "V", "Bata", db.now_iso()))
        nid = _need(uid)
        assert vector_store.sync_need(nid, {"identity": [0.1] * 512, "details": [0.2] * 512,
                                            "concepts": [0.3] * 512}) is True
        # filas legacy: identity presente SIN combinado (necesidades del esquema antiguo)
        db.execute("UPDATE needs SET embedding_combined = NULL WHERE id = ?", (nid,))
        stale = vector_store.stale_vector_rows()
        assert any(r["id"] == nid for r in stale["needs"]), \
            "stale_vector_rows debe detectar necesidades legacy sin combinado"
        # delete limpia TODAS las columnas, incluido el combinado
        vector_store.delete_need_vectors(nid)
        fila = db.query_one(
            "SELECT embedding_identity, embedding_combined, embedding_state FROM needs WHERE id = ?", (nid,))
        assert fila["embedding_identity"] is None and fila["embedding_combined"] is None
        assert fila["embedding_state"] != "sincronizado"
    finally:
        with contextlib.suppress(Exception):
            db.execute("DELETE FROM needs WHERE id = ?", (nid,))
            db.execute("DELETE FROM users WHERE id = ?", (uid,))
        if old_env is not None:
            os.environ["VIMARKET_DATABASE_URL"] = old_env
        else:
            os.environ.pop("VIMARKET_DATABASE_URL", None)
        db.POSTGRES_URL = old_pg


# ---------------------------------------------------------------- Fase 4.3/4.5/4.7: oportunidades
def test_ciclo_oportunidades_idempotente_sin_duplicados():
    """Dos ejecuciones del ciclo NO duplican la misma oportunidad (dedupe_key)."""
    hv = _headers("sp_vend@x.gq")
    hc = _headers("sp_comp@x.gq")
    assert client.post("/api/listings", headers=hv, json={
        "module": "compra_venta", "category": "Teléfonos y accesorios", "listing_type": "venta",
        "title": "iPhone 13 SuperPrompt", "description": "telefono movil", "price": 180_000,
        "city": "Bata", "brand": "Apple", "model": "13", "condition": "Usado",
        "attributes": {"almacenamiento": "128 GB", "ram": "8 GB"}}).status_code == 200
    need = client.post("/api/needs", headers=hc, json={
        "module": "compra_venta", "title": "Busco iPhone 13", "category": "Teléfonos y accesorios",
        "listing_type": "venta", "description": "telefono", "budget_max": 200_000,
        "city": "Bata", "wanted_offers": 3}).json()
    assert need.get("id"), need
    ha = _admin()
    r1 = client.post("/api/opportunities/run", headers=ha).json()
    assert r1["opportunities_created"] >= 1
    antes = client.get("/api/opportunities", headers=hv).json()["results"]
    r2 = client.post("/api/opportunities/run", headers=ha).json()
    despues = client.get("/api/opportunities", headers=hv).json()["results"]
    nuevas = [o for o in despues if o["id"] not in {x["id"] for x in antes}]
    compatibles_antes = [o for o in antes if o["type"] == "necesidad_compatible"
                         and o["payload"].get("need_id") == need["id"]]
    compatibles_despues = [o for o in despues if o["type"] == "necesidad_compatible"
                           and o["payload"].get("need_id") == need["id"]]
    assert len(compatibles_antes) == 1, compatibles_antes
    assert len(compatibles_despues) == 1, "la misma necesidad-publicación NO debe duplicarse"
    assert not nuevas, "la segunda ejecución no debe crear nuevas oportunidades idénticas"


def test_claim_y_dismiss_de_oportunidades():
    hv = _headers("sp_vend2@x.gq")
    hc = _headers("sp_comp2@x.gq")
    client.post("/api/listings", headers=hv, json={
        "module": "compra_venta", "category": "Teléfonos y accesorios", "listing_type": "venta",
        "title": "iPhone 14 claim", "description": "telefono movil", "price": 250_000,
        "city": "Bata", "brand": "Apple", "model": "14", "condition": "Usado",
        "attributes": {"almacenamiento": "256 GB", "ram": "8 GB"}})
    need = client.post("/api/needs", headers=hc, json={
        "module": "compra_venta", "title": "Busco iPhone 14", "category": "Teléfonos y accesorios",
        "listing_type": "venta", "description": "telefono", "budget_max": 300_000,
        "city": "Bata", "wanted_offers": 3}).json()
    ha = _admin()
    client.post("/api/opportunities/run", headers=ha)
    opps = [o for o in client.get("/api/opportunities", headers=hv).json()["results"]
            if o["type"] == "necesidad_compatible" and o["payload"].get("need_id") == need["id"]]
    assert opps, "el vendedor debe recibir la oportunidad"
    oid = opps[0]["id"]
    # reclamar: primera vez OK, segunda 409, otro usuario 404
    assert client.post(f"/api/opportunities/{oid}/claim", headers=hv).json()["claimed"] is True
    assert client.post(f"/api/opportunities/{oid}/claim", headers=hv).status_code == 409
    assert client.post(f"/api/opportunities/{oid}/claim", headers=hc).status_code == 404
    fila = client.get("/api/opportunities", headers=hv).json()["results"]
    estado = [o["estado"] for o in fila if o["id"] == oid][0]
    assert estado == "reclamada"
    # dismiss persistente
    oid2 = [o["id"] for o in fila if o["id"] != oid and o["type"] == "necesidad_compatible"][0] \
        if any(o["id"] != oid and o["type"] == "necesidad_compatible" for o in fila) else None
    if oid2 is None:
        # usar dismiss sobre una oportunidad recién creada (otra necesidad)
        need2 = client.post("/api/needs", headers=hc, json={
            "module": "compra_venta", "title": "Busco iPhone 14 Pro", "category": "Teléfonos y accesorios",
            "listing_type": "venta", "description": "telefono", "budget_max": 400_000,
            "city": "Bata", "wanted_offers": 3}).json()
        client.post("/api/opportunities/run", headers=ha)
        oid2 = [o["id"] for o in client.get("/api/opportunities", headers=hv).json()["results"]
                if o["payload"].get("need_id") == need2["id"]][0]
    assert client.post(f"/api/opportunities/{oid2}/dismiss", headers=hv).json()["dismissed"] is True
    fila = client.get("/api/opportunities", headers=hv).json()["results"]
    assert [o["estado"] for o in fila if o["id"] == oid2][0] == "descartada"


def test_run_protegido_token_interno_valido():
    """El token interno (el mismo de los trabajos programados) SÍ puede
    ejecutar el ciclo: así lo lanza APScheduler sin usuario humano."""
    import app.jobs as jobs_mod
    old = os.environ.get("VIMARKET_INTERNAL_TOKEN")
    os.environ["VIMARKET_INTERNAL_TOKEN"] = "token-superprompt-test"
    try:
        h = {"Authorization": "Bearer token-superprompt-test"}
        r = client.post("/api/opportunities/run", headers=h)
        assert r.status_code == 200, r.text
        assert "opportunities_created" in r.json()
    finally:
        if old is not None:
            os.environ["VIMARKET_INTERNAL_TOKEN"] = old
        else:
            os.environ.pop("VIMARKET_INTERNAL_TOKEN", None)


# ---------------------------------------------------------------- Fase 5.1: fichas por categoría
def test_fichas_obligatorias_por_categoria():
    from types import SimpleNamespace
    from app.core import required_specs_missing, create_listing_internal
    import pytest
    from fastapi import HTTPException

    def ns(cat, brand=None, model=None, condition=None, attrs=None):
        return SimpleNamespace(module="compra_venta", category=cat, listing_type="venta",
                               brand=brand, model=model, condition=condition, attributes=attrs or {})

    # Informática exige las specs técnicas completas
    m = required_specs_missing(ns("Informática", brand="Dell"))
    assert any(x.startswith("modelo") for x in m) and any("procesador" in x.lower() for x in m)
    assert any(x.startswith("RAM") or "ram" in x.lower() for x in m)
    # Muebles: material y estado (nunca RAM ni procesador)
    m = required_specs_missing(ns("Muebles", condition="Usado"))
    assert any("material" in x.lower() for x in m), m
    assert not any("ram" in x.lower() or "procesador" in x.lower() for x in m)
    # Moda: talla, material y estado
    m = required_specs_missing(ns("Moda y complementos", condition="Nuevo"))
    assert any("talla" in x.lower() for x in m) and any("material" in x.lower() for x in m)
    # Válida: todo presente -> sin faltantes
    assert required_specs_missing(ns("Informática", brand="Dell", model="XPS",
                                     condition="Usado",
                                     attrs={"procesador": "i7", "ram": "16 GB",
                                            "almacenamiento": "512 GB"})) == []
    # La validación centralizada aplica también en create_listing_internal
    with pytest.raises(HTTPException) as exc:
        create_listing_internal({"id": 1}, vars(ns("Muebles", condition="Usado")))
    assert exc.value.status_code == 400


def test_precio_anual_business_150000():
    assert catalog.PLANS["business"]["price_annual"] == 150_000
    assert catalog.PLANS["business"]["price_monthly"] == 10_000
    assert catalog.PLANS["premium"]["price_annual"] == 25_000
    assert catalog.PLANS["empresarial"]["price_annual"] == 400_000


# ---------------------------------------------------------------- Fase 6.4: campañas de leads
def test_campaign_valida_productos_sin_recortes():
    h = _headers("sp_lead@x.gq")
    # Tienda del módulo compra-venta: sin ella, Sin Tienda limita a 3
    # publicaciones/semana y no podríamos probar el rechazo de 4 productos.
    db.execute("UPDATE users SET plan = 'business' WHERE email = 'sp_lead@x.gq'")
    uid = db.query_one("SELECT id FROM users WHERE email = 'sp_lead@x.gq'")["id"]
    db.execute("INSERT INTO shops (owner_id, name, description, module, contact, identity, created_at) VALUES (?,?,?,?,?,?,?)",
               (uid, "Tienda SP", "t", "compra_venta", "sp@x.gq", "verificada", db.now_iso()))
    sid = db.query_one("SELECT id FROM shops WHERE owner_id = ?", (uid,))["id"]
    ids = []
    for t in ("Prod A", "Prod B", "Prod C", "Prod D"):
        ids.append(client.post("/api/listings", headers=h, json={
            "module": "compra_venta", "category": "Hogar", "listing_type": "venta",
            "title": t, "description": "d", "price": 5000, "city": "Bata",
            "brand": "Genérica", "condition": "Nuevo", "shop_id": sid}).json()["id"])
    # 4 productos -> 400 (antes se recortaban en silencio a 3)
    r = client.post("/api/leads/preview", headers=h, json={"product_ids": ids, "package_size": 5})
    assert r.status_code == 400 and "3" in r.json()["detail"]
    # vacío -> 400
    assert client.post("/api/leads/preview", headers=h, json={"product_ids": [], "package_size": 5}).status_code == 400
    # duplicados -> 400
    r = client.post("/api/leads/preview", headers=h, json={"product_ids": [ids[0], ids[0]], "package_size": 5})
    assert r.status_code == 400 and "duplic" in r.json()["detail"].lower()
    # producto ajeno -> 404
    otro = _headers("sp_otro@x.gq")
    ajeno = client.post("/api/listings", headers=otro, json={
        "module": "compra_venta", "category": "Hogar", "listing_type": "venta",
        "title": "Ajeno", "description": "d", "price": 5000, "city": "Bata",
        "brand": "Genérica", "condition": "Nuevo"}).json()["id"]
    assert client.post("/api/leads/preview", headers=h,
                       json={"product_ids": [ajeno], "package_size": 5}).status_code == 404


def test_campaign_sin_elegibles_no_cobra():
    u = {"id": 77, "balance": 50_000, "plan": "premium"}
    products = [{"id": 1, "title": "X", "module": "compra_venta", "category": "Hogar",
                 "brand": None, "model": None}]
    # sin candidatos elegibles: ok False, saldo intacto y nada en el ledger
    ledger: list = []
    res = monetization.execute_lead_campaign(u, products, 5, [], [], ledger, [])
    assert res["ok"] is False
    assert u["balance"] == 50_000, "no se puede cobrar por 0 contactos entregados"
    assert ledger == []


def test_campaign_cobro_prorrateado_por_entregados():
    """Si solo se entregan 2 de 5 contactos del paquete, se cobra el prorrateo
    del paquete, nunca más que el precio completo."""
    users = [{"id": i, "consent_campaigns": True} for i in (1, 2, 3)]
    # 3 candidatos con actividad REAL y consentimiento; paquete 50 -> entregados 3
    # (entrega PARCIAL: se cobra el prorrateo, no el paquete completo).
    # Actividad exigida por la regla aprobada: búsqueda en el último día y
    # visitas a MÁS de 5 vendedores (analytics.lead_candidates).
    events = []
    for uid in (1, 2, 3):
        events.append({"user_id": uid, "event_type": "search", "target_type": None, "target_id": None,
                       "module": "compra_venta", "category": "Hogar", "meta": {"query": "mueble"},
                       "ts": db.now_iso()})
        for vendedor in range(1, 8):  # 7 vendedores (> 5)
            events.append({"user_id": uid, "event_type": "view", "target_type": "listing",
                           "target_id": vendedor, "module": "compra_venta", "category": "Hogar",
                           "meta": {"seller_id": vendedor}, "ts": db.now_iso()})
    u = {"id": 77, "balance": 500_000, "plan": "premium"}
    products = [{"id": 1, "title": "X", "module": "compra_venta", "category": "Hogar",
                 "brand": None, "model": None}]
    ledger: list = []
    paquete = 50
    price_full = monetization.lead_campaign_preview(products, paquete)["price"]
    res = monetization.execute_lead_campaign(u, products, paquete, events, users, ledger, [])
    assert res["ok"] is True, res
    assert res["campaign"]["status"] == "parcial"
    assert len(res["campaign"]["reached"]) == 3
    resultados = res["campaign"]["results"]
    assert resultados["precio_paquete_completo"] == price_full
    assert resultados["importe_cobrado"] <= price_full
    assert resultados["importe_cobrado"] < price_full, "3 de 50 entregados: nunca se cobra el paquete completo"
    assert u["balance"] == 500_000 - resultados["importe_cobrado"]


# ---------------------------------------------------------------- Fase 8: migración idempotente
def test_migracion_planes_idempotente():
    """Dos arranques seguidos NO repiten la migración (sin duplicate-key en
    PostgreSQL) y un segundo registro no transforma planes ya migrados."""
    primera = db.migrate_old_plans_once()
    segunda = db.migrate_old_plans_once()
    assert isinstance(primera, bool) and isinstance(segunda, bool)
    if primera:
        assert segunda is False, "la segunda ejecución NO debe volver a transformar planes"
    # sin excepción y sin duplicados en el registro de migraciones
    n = db.query_one("SELECT COUNT(*) AS n FROM migrations WHERE name = ?",
                     ("v1_catalogo_planes_2025",))["n"]
    assert n <= 1
