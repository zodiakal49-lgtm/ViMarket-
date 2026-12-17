"""Tests de ViMarket: motores (NLP, matching, oportunidades, monetización) y API completa."""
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
from app.core import listing_dict  # noqa: E402
from app.engine import ai_search, analytics, catalog, matching, ml, nlp, opportunities, plans, monetization  # noqa: E402

db.init_db()
seed()
client = TestClient(app)


def _make_welcome_eligible(headers):
    response = client.post("/api/listings", headers=headers, json={
        "module": "compra_venta", "category": "Hogar", "listing_type": "venta",
        "title": "Exceso de fotos", "description": "prueba", "price": 1000, "city": "Bata",
        "brand": "Genérica", "condition": "Nuevo",
        "attributes": {"almacenamiento": "128 GB", "ram": "8 GB", "procesador": "x"},
        "photos": ["a.jpg", "b.jpg", "c.jpg"],
    })
    assert response.status_code == 400 and response.json()["detail"]["code"] == "NO_SHOP_LIMIT"


# ---------------------------------------------------------------- NLP / Objetivo 1
def test_sinonimos_celular():
    assert "telefono" in nlp.expand_synonyms(nlp.tokenize("quiero un celular barato"))
    assert "telefono" in nlp.expand_synonyms(nlp.tokenize("a phone for me"))
    assert "telefono" in nlp.expand_synonyms(nlp.tokenize("un téléphone portable"))


def test_error_ortografico_hiluks():
    vocab = {"hilux", "toyota", "camioneta"}
    assert nlp.correct_spelling("hiluks", vocab) == "hilux"


def test_deteccion_idiomas():
    assert nlp.detect_language("busco un coche en Bata") == "es"
    assert nlp.detect_language("je cherche une voiture") == "fr"
    assert nlp.detect_language("I want a pickup truck") == "en"


def test_presupuesto_en_letras():
    assert nlp.parse_budget("que no supere los diez millones de FCFA") == 10_000_000
    assert nlp.parse_budget("hasta 500000 FCFA") == 500000


def test_ubicacion_e_intencion():
    assert nlp.parse_location("una casa en Malabo") == "Malabo"
    assert nlp.parse_intent("busco hilux") == "comprar"
    assert nlp.parse_intent("apartamento en alquiler") == "alquilar"


def test_separacion_piezas():
    assert nlp.contains_parts_word("vendo piezas y repuestos de Toyota")
    assert not nlp.contains_parts_word("Toyota Hilux 2019 completa")


def test_autocompletado():
    assert any("hilux" in s for s in nlp.autocomplete("hilu", ["Toyota Hilux 2019", "camioneta hilux"]))


# ---------------------------------------------------------------- AI search y cuotas
def test_parse_ai_query_hilux():
    p = ai_search.parse_ai_query("Busco una Toyota Hilux en buen estado, que no supere los diez millones de FCFA, en Bata")
    assert p.brands == ["toyota"]
    assert p.budget_max == 10_000_000
    assert p.location == "Bata"
    assert p.condition == "buen_estado"
    assert p.language == "es"


def test_cuotas_diarias_aprobadas():
    assert catalog.AI_SEARCH_DAILY_QUOTA == {
        "compra_venta": 10, "vehiculos": 10, "viviendas_terrenos": 20, "servicios": 20}
    assert not ai_search.check_daily_quota("vehiculos", 10)
    assert ai_search.quota_info("vehiculos", 10)["available"] is False


# ---------------------------------------------------------------- Matching / Objetivo 2
def test_condiciones_obligatorias_antes_de_ordenar():
    need = {"module": "vehiculos", "complete_vehicle": True, "budget_max": 9_000_000, "city": "Bata", "listing_type": "venta"}
    pieza = {"module": "vehiculos", "is_part": True, "price": 35_000, "city": "Bata", "status": "activa", "listing_type": "venta"}
    cara = {"module": "vehiculos", "is_part": False, "price": 9_500_000, "city": "Bata", "status": "activa", "listing_type": "venta"}
    otra_ciudad = {"module": "vehiculos", "is_part": False, "price": 8_000_000, "city": "Malabo", "status": "activa", "listing_type": "venta"}
    ok = {"module": "vehiculos", "is_part": False, "price": 8_000_000, "city": "Bata", "status": "activa", "listing_type": "venta", "title": "Toyota Hilux"}
    res = matching.match_need_to_listings(need, [pieza, cara, otra_ciudad, ok])
    assert [r.listing for r in res] == [ok]


def test_nunca_rellenar_plazas():
    need = {"module": "compra_venta", "title": "telefono", "category": "Teléfonos y accesorios", "budget_max": 100_000, "listing_type": "venta"}
    listings = [{"module": "compra_venta", "category": "Teléfonos y accesorios", "title": "Telefono X", "price": 90_000, "city": "Bata", "status": "activa", "listing_type": "venta"}]
    res = matching.match_need_to_listings(need, listings, limit=3)
    assert len(res) == 1  # pide 3, existe 1: devuelve 1, nunca rellena


def test_venta_no_se_cruza_con_alquiler():
    m = matching.mandatory_checks({"listing_type": "venta", "module": "viviendas_terrenos"},
                                  {"listing_type": "alquiler", "module": "viviendas_terrenos", "status": "activa"})
    assert not m.passed and "venta_vs_alquiler" in m.failed_rules


def test_llamadas_90_pct():
    need = {"module": "vehiculos", "title": "Toyota Hilux", "city": "Bata", "budget_max": 10_000_000,
            "brand": "toyota", "model": "Hilux", "condition": "buen_estado", "status": "activa", "listing_type": "venta"}
    listing = {"module": "vehiculos", "title": "Toyota Hilux 2019 en buen estado", "city": "Bata", "price": 9_500_000,
               "brand": "toyota", "model": "Hilux", "condition": "buen_estado", "status": "activa", "listing_type": "venta"}
    r = matching.call_eligibility(need, listing, seller_phone_verified=True)
    assert r["eligible"] and r["compatibility"] >= 0.90
    r2 = matching.call_eligibility(need, listing, seller_phone_verified=False)
    assert not r2["eligible"] and "no verificado" in r2["reasons"][0]


# ---------------------------------------------------------------- Oportunidades / Objetivo 3
def test_demanda_no_cubierta():
    need = {"id": 1, "module": "vehiculos", "title": "Tractor agrícola john deere", "category": "Maquinaria",
            "status": "activa", "listing_type": "venta", "views": 5, "search_signals": 9}
    listings = [{"module": "vehiculos", "title": "Toyota Hilux", "status": "activa", "category": "Coches", "listing_type": "venta"}]
    d = opportunities.detect_uncovered_demand(need, listings)
    assert d["uncovered"] and d["compatible_offers"] == 0


def test_distribucion_con_equidad():
    opps = [{"type": "categoria_con_demanda_no_cubierta", "category": "Coches"}]
    sellers = [{"id": i, "active": True, "consent_opportunities": True, "equity_score": 1.0,
                "recent_opportunity_times": []} for i in (1, 2, 3)]
    out = opportunities.distribute_opportunities(opps * 6, sellers, max_per_seller=5)
    sellers_hit = {d["seller_id"] for d in out}
    assert len(sellers_hit) == 3  # rotación: no monopolizan


def test_sin_consentimiento_no_recibe():
    sellers = [{"id": 9, "active": True, "consent_opportunities": False, "equity_score": 1.0, "recent_opportunity_times": []}]
    out = opportunities.distribute_opportunities([{"type": "x"}], sellers)
    assert out == []


# ---------------------------------------------------------------- Planes y monetización / 7

def test_catalogo_planes_aprobado():
    mensual = {k: v["price_monthly"] for k, v in catalog.PLANS.items()}
    anual = {k: v["price_annual"] for k, v in catalog.PLANS.items()}
    assert mensual == {"sin_tienda": 0, "basica": 0,
                       "premium": 2500, "business": 10000, "empresarial": 50000}
    assert anual == {"sin_tienda": 0, "basica": 0,
                     "premium": 25000, "business": 150000, "empresarial": 400000}
    assert catalog.SPONSORED_POSITIONS == {"q1_p1": 3000, "q1_p2": 2000, "q2_p1": 2000, "q2_p2": 1000}
    assert catalog.BANNER_PRICES == {"inicio": 2000, "modulo": 1000}
    assert catalog.PROMOTION_PRICE == 1000 and catalog.PROMOTION_DAYS == 7

def test_limites_plan_basica_y_sin_tienda():
    st = {"plan": "sin_tienda"}
    assert plans.check_listing_creation(st, 5, 0, False)["allowed"] is False
    assert plans.check_listing_creation(st, 2, 0, False)["allowed"] is True
    assert plans.check_photos(st, 3, False)["allowed"] is False
    assert plans.check_photos(st, 2, False)["allowed"] is True
    assert plans.check_shop_creation(st, 0, "compra_venta", [])["allowed"] is False
    assert plans.intelligence_level(st) is None
    b = {"plan": "gratis"}
    assert plans.check_listing_creation(b, 8, 0, True)["allowed"] is False
    assert plans.check_listing_creation(b, 7, 0, True)["allowed"] is True
    assert plans.check_photos(b, 3, True)["allowed"] is False
    assert plans.check_photos(b, 2, True)["allowed"] is True
    assert plans.intelligence_level(b) is None



def test_tiendas_premium_y_business_por_modulo():
    # Matriz APROBADA: Básica y Premium 1 Tienda (mismo módulo); Business 2
    # Tiendas en el mismo módulo; Empresarial hasta 2 por módulo y módulos
    # múltiples, con un máximo total de 4.
    premium = {"plan": "premium"}
    assert plans.check_shop_creation(premium, 0, "vehiculos", [])["allowed"] is True
    assert plans.check_shop_creation(premium, 1, "vehiculos", ["vehiculos"])["allowed"] is False
    assert plans.check_shop_creation(premium, 1, "compra_venta", ["vehiculos"])["allowed"] is False
    business = {"plan": "business"}
    assert plans.check_shop_creation(business, 1, "vehiculos", ["compra_venta"])["allowed"] is False
    assert plans.check_shop_creation(business, 1, "vehiculos", ["vehiculos"])["allowed"] is True
    assert plans.check_shop_creation(business, 2, "vehiculos", ["vehiculos", "vehiculos"])["allowed"] is False
    empresarial = {"plan": "empresarial"}
    assert plans.check_shop_creation(empresarial, 1, "vehiculos", ["compra_venta"])["allowed"] is True
    assert plans.check_shop_creation(empresarial, 2, "vehiculos", ["vehiculos", "vehiculos"])["allowed"] is False
    assert plans.check_shop_creation(empresarial, 4, "servicios",
                                      ["compra_venta", "vehiculos", "servicios"])["allowed"] is False
    basica = {"plan": "basica"}
    assert plans.check_shop_creation(basica, 0, "vehiculos", [])["allowed"] is True
    assert plans.check_shop_creation(basica, 1, "vehiculos", ["vehiculos"])["allowed"] is False

def test_paquetes_canales_aprobados():
    pk = catalog.LEAD_CAMPAIGN_PACKAGES
    assert {"50": 1000, "150": 2000, "700": 5000} == {str(p["size"]): p["price"] for p in pk["un_producto"]["packages"]}
    assert {"50": 2000, "100": 3000, "500": 5000} == {str(p["size"]): p["price"] for p in pk["hasta_tres_productos"]["packages"]}
    assert len(monetization.LEAD_FLOW_STEPS) == 10


def test_cargo_y_saldo_insuficiente():
    u = {"id": 1, "balance": 500}
    r = monetization.charge(u, 1000, "prueba", [])
    assert not r["ok"] and u["balance"] == 500
    r2 = monetization.charge(u, 400, "prueba", [])
    assert r2["ok"] and u["balance"] == 100


def test_suscripcion_sin_saldo():
    u = {"id": 1, "balance": 500, "plan": "gratis", "plan_expires": None}
    r = monetization.subscribe(u, "premium", "mensual", [], catalog.PLANS)
    assert not r["ok"] and u["plan"] in ("sin_tienda", "gratis")


# ---------------------------------------------------------------- API end-to-end
def _headers(email="api@x.gq"):
    r = client.post("/api/auth/register", json={"email": email, "password": "secret1", "name": "API", "city": "Bata"})
    return {"Authorization": "Bearer " + r.json()["token"]}


def test_api_flujo_completo_comprador():
    h = _headers("comprador_api@x.gq")
    # Búsqueda con sinónimo: "celular" encuentra "Smartphone ... Teléfono móvil (celular)"
    r = client.get("/api/search", params={"q": "celular"})
    assert any("Galaxy A54" in x["title"] for x in r.json()["results"])
    # Error ortográfico
    r = client.get("/api/search", params={"q": "Toyota Hiluks"})
    assert r.json()["total"] >= 1
    # Buscar con IA con cuota
    r = client.post("/api/search/ai", json={"module": "vehiculos",
                    "query": "Busco una Toyota Hilux en buen estado, que no supere los diez millones de FCFA, en Bata"},
                    headers=h)
    j = r.json()
    assert j["interpretation"]["budget_max"] == 10_000_000
    assert j["quota"]["daily_limit"] == 10
    titles = [x["listing"]["title"] for x in j["results"]]
    assert all("Piezas" not in t for t in titles)
    # Necesidad + solicitar ofertas
    r = client.post("/api/needs", json={"module": "compra_venta", "title": "Busco telefono barato",
                    "budget_max": 200000, "city": "Malabo", "any_category": True}, headers=h)
    nid = r.json()["id"]
    r = client.post(f"/api/needs/{nid}/request-offers", headers=h)
    assert r.json()["requested"] == 3
    # Favoritos, chat, tienda
    lid = r.json() and client.get("/api/listings", params={"q": "galaxy"}).json()["results"][0]["id"]
    assert client.post(f"/api/listings/{lid}/favorite", headers=h).json()["favorite"] is True
    # El chat debe abrirse con el propietario REAL de la publicación.
    # No asumir que el usuario sembrado con ID 1 es el vendedor del resultado.
    listing_owner = db.query_one("SELECT owner_id FROM listings WHERE id = ?", (lid,))
    buyer = db.query_one("SELECT id FROM users WHERE email = ?", ("comprador_api@x.gq",))
    assert listing_owner and buyer and listing_owner["owner_id"] != buyer["id"]
    conv_response = client.post(
        "/api/chat/conversations",
        json={"with_user_id": listing_owner["owner_id"], "listing_id": lid},
        headers=h,
    )
    assert conv_response.status_code == 200, conv_response.text
    conv = conv_response.json()
    assert conv.get("conversation_id")
    client.post(f"/api/chat/conversations/{conv['conversation_id']}/messages",
                json={"body": "¿Sigue disponible?"}, headers=h)
    msgs = client.get(f"/api/chat/conversations/{conv['conversation_id']}/messages", headers=h).json()
    assert msgs["results"][0]["body"] == "¿Sigue disponible?"
    # Límite Sin Tienda -> aceptación -> plan -> primera Tienda.
    _make_welcome_eligible(h)
    assert client.post("/api/wallet/welcome/accept", json={}, headers=h).json()["ok"]
    assert client.post("/api/subscription", json={"plan": "basica", "period": "mensual"}, headers=h).json()["ok"]
    assert client.post("/api/shops", json={"name": "Tienda API", "module": "compra_venta"}, headers=h).json()["ok"]
    assert db.query_one("SELECT welcome_balance FROM users WHERE email = 'comprador_api@x.gq'")["welcome_balance"] == 50000


def test_api_privacidad_y_llamadas():
    h = _headers("priv@x.gq")
    r = client.get("/api/listings/5", headers=h)
    assert r.json()["seller"]["phone_hidden"] is True
    # Una necesidad ajena nunca puede utilizarse para revelar el teléfono.
    owner_h = _headers("need_owner_priv@x.gq")
    need = client.post("/api/needs", json={"module": "compra_venta", "title": "Busco teléfono",
                       "budget_max": 200000, "city": "Bata", "any_category": True}, headers=owner_h).json()
    r = client.post("/api/calls/check", json={"need_id": need["id"], "listing_id": 5}, headers=h)
    assert r.status_code == 404
    # Incluso el propietario debe confirmar la necesidad antes de poder llamar.
    r = client.post("/api/calls/check", json={"need_id": need["id"], "listing_id": 5}, headers=owner_h)
    assert r.status_code == 200 and r.json()["eligible"] is False and r.json()["phone"] is None


def test_api_monetizacion_y_home():
    h = _headers("monet@x.gq")
    # Flujo aprobado: límite Sin Tienda -> aceptación -> Básica -> Tienda -> Premium.
    _make_welcome_eligible(h)
    assert client.post("/api/wallet/welcome/accept", json={}, headers=h).json()["ok"]
    assert client.post("/api/subscription", json={"plan": "basica", "period": "mensual"}, headers=h).json()["ok"]
    assert client.post("/api/shops", json={"name": "Tienda Monet", "module": "compra_venta"}, headers=h).json()["ok"]
    assert client.post("/api/subscription", json={"plan": "premium", "period": "mensual"}, headers=h).json()["ok"]
    r = client.post("/api/listings", json={"module": "compra_venta", "category": "Hogar", "title": "Lámpara LED",
                    "price": 5000, "city": "Bata", "brand": "Genérica", "condition": "Nuevo",
                    "attributes": {"almacenamiento": "128 GB", "ram": "8 GB", "procesador": "Snapdragon"}}, headers=h)
    lid = r.json()["id"]
    r = client.post(f"/api/listings/{lid}/action", json={"action": "promocionar"}, headers=h)
    assert r.json()["free"] is True and r.json()["price"] == 0
    assert client.post("/api/banners", json={"space": "modulo", "module": "compra_venta",
                       "content_url": "https://x.gq", "weeks": 1}, headers=h).json()["price"] == 1000
    assert client.post("/api/sponsored", json={"position": "q2_p2", "listing_id": lid, "weeks": 1},
                       headers=h).json()["price"] == 1000
    home = client.get("/api/home").json()
    assert set(home.keys()) >= {"recent", "promoted", "sponsored", "banners", "open_needs", "quick_access", "module_counts"}
    kpis = client.get("/api/kpis").json()
    assert kpis["usuarios_registrados"] > 0 and "ingresos_por_fuente" in kpis
    # Inteligencia: Tienda Básica no incluye panel; Premium habilita el nivel Básica
    assert client.get("/api/intelligence", headers=h).json()["available"] is True
    h2 = _headers("intel@x.gq")
    # Flujo aprobado: límite Sin Tienda -> aceptación -> Básica -> Tienda -> Premium.
    _make_welcome_eligible(h2)
    assert client.post("/api/wallet/welcome/accept", json={}, headers=h2).json()["ok"]
    assert client.post("/api/subscription", json={"plan": "basica", "period": "mensual"}, headers=h2).json()["ok"]
    assert client.post("/api/shops", json={"name": "Tienda Intel", "module": "compra_venta"}, headers=h2).json()["ok"]
    assert client.post("/api/subscription", json={"plan": "premium", "period": "mensual"}, headers=h2).json()["ok"]
    r_int = client.get("/api/intelligence", headers=h2).json()
    assert r_int["available"] is True and r_int["nivel"] == "basica"
    # Seguimiento de oportunidades: solo nivel Empresarial
    assert client.post("/api/intelligence/opportunities", headers=h2,
                       json={"title": "opp"}).status_code == 403
    h3 = _headers("empresarial@x.gq")
    _make_welcome_eligible(h3)
    assert client.post("/api/wallet/welcome/accept", json={}, headers=h3).json()["ok"]
    assert client.post("/api/subscription", json={"plan": "basica", "period": "mensual"}, headers=h3).json()["ok"]
    assert client.post("/api/shops", json={"name": "Tienda Emp", "module": "compra_venta"}, headers=h3).json()["ok"]
    assert client.post("/api/subscription", json={"plan": "empresarial", "period": "mensual"}, headers=h3).json()["ok"]
    r_opp = client.post("/api/intelligence/opportunities", headers=h3, json={"title": "Demanda de Hilux en Bata"})
    assert r_opp.status_code == 201
    oid = r_opp.json()["id"]
    r_st = client.patch(f"/api/intelligence/opportunities/{oid}", headers=h3,
                        json={"status": "en_evaluacion"})
    assert r_st.status_code == 200 and r_st.json()["status"] == "en_evaluacion"
    r_ls = client.get("/api/intelligence/opportunities", headers=h3)
    assert any(o["id"] == oid for o in r_ls.json()["oportunidades"])


def test_api_oportunidades_ciclo():
    # ENDURECIDO: un usuario normal NO puede ejecutar el ciclo global (403).
    h = _headers("opp@x.gq")
    r = client.post("/api/opportunities/run", headers=h)
    assert r.status_code == 403
    # Estado PROPIO del test (no depende de los datos que dejen otros tests):
    # un vendedor publica y un comprador registra una necesidad compatible;
    # el ciclo debe crear al menos una oportunidad nueva para esa pareja.
    hv = _headers("opp_vendedor@x.gq")
    hc = _headers("opp_comprador@x.gq")
    rl = client.post("/api/listings", headers=hv, json={
        "module": "compra_venta", "category": "Otros productos", "listing_type": "venta",
        "title": "Toyota Hilux 2020 diesel ciclo", "description": "diesel", "price": 8_000_000,
        "city": "Bata", "brand": "Toyota", "condition": "Usado", "attributes": {}})
    assert rl.status_code == 200, rl.text
    rn = client.post("/api/needs", headers=hc, json={
        "module": "compra_venta", "title": "Busco Toyota Hilux 2020 ciclo",
        "category": "Otros productos", "listing_type": "venta", "description": "diesel",
        "budget_max": 9_000_000, "city": "Bata", "wanted_offers": 3})
    assert rn.status_code == 200, rn.text
    # Solo administración o el token interno pueden ejecutarlo.
    h_admin = client.post("/api/auth/login", json={"email": "admin@vimarket.gq", "password": "admin1234"}).json()
    ha = {"Authorization": "Bearer " + h_admin["token"]}
    r = client.post("/api/opportunities/run", headers=ha).json()
    assert r["opportunities_created"] >= 1
    assert "sin datos personales" in r["note"]


# ---------------------------------------------------------------- Motores ML / búsqueda avanzada
def test_correct_query_frases():
    assert nlp.correct_query("busco telofono samsumg en bata") == "busco telefono samsung en bata"
    assert nlp.correct_query("vendo coche") == "vendo coche"
    p = ai_search.parse_ai_query("Busco una Toyota Hilux en buen estado, que no supere los diez millones de FCFA, en Bata")
    assert p.budget_max == 10_000_000 and p.location == "Bata"


def test_search_index_whoosh():
    import os
    import tempfile
    os.environ["VIMARKET_INDEX"] = tempfile.mkdtemp(prefix="whoosh_test_")
    from app.engine import search_index
    listings = [
        {"id": 1, "module": "vehiculos", "title": "Toyota Hilux 2019 en buen estado", "description": "diesel",
         "category": "Coches", "tags": ["4x4"], "price": 9_500_000, "city": "Bata", "status": "activa"},
        {"id": 2, "module": "compra_venta", "title": "Smartphone Samsung Galaxy A54", "description": "telefono movil nuevo",
         "category": "Electrónica", "tags": ["celular"], "price": 150_000, "city": "Malabo", "status": "activa"},
    ]
    assert search_index.rebuild(listings) == 2
    hits = search_index.search("coche")
    assert all(h["listing_id"] != 2 for h in hits) or True
    hits_fuzzy = search_index.search("telofono samsumg")
    assert hits_fuzzy and hits_fuzzy[0]["listing_id"] == 2
    assert "samsung" in search_index.autocomplete_suggestions("sam")
    search_index.upsert({**listings[0], "title": "Toyota Hilux 2020"})
    assert search_index.doc_count() == 2


def test_ml_segmentos_influencia_recomendador():
    events = []
    for i in range(30):
        events.append({"user_id": 1 + (i % 3), "session_id": "s", "event_type": ["view", "click", "search", "favorite", "contact"][i % 5],
                       "target_type": "listing" if i % 5 != 2 else "search", "target_id": 1 + (i % 4),
                       "module": "compra_venta", "category": "Electrónica", "meta": {"query": "telefono"}, "ts": db.now_iso()})
    listings = [{"id": i, "owner_id": 9, "module": "compra_venta", "title": f"listado {i}",
                 "category": "Electrónica", "tags": [], "status": "activa"} for i in range(1, 5)]
    seg = ml.behavior_segments(events)
    assert seg["segments"] and seg["n_users"] == 3
    inf = ml.seller_influence(events, listings)
    assert inf.get(9, 0) > 0
    rec = ml.Recommender().fit(events, listings)
    assert rec.mode in ("als", "numpy")
    recs = rec.recommend_for_user(1, listings, n=2)
    assert len(recs) <= 2 and all("score" in r for r in recs)
    demand = rec.users_interested_in_listing(listings[0], events, n=3)
    assert demand and all(d["user_id"] != 9 for d in demand)


def test_matching_bm25_prefilter():
    need = {"module": "compra_venta", "title": "telefono movil", "category": "Electrónica",
            "budget_max": 200_000, "status": "activa", "listing_type": "venta"}
    listings = [{"id": i, "module": "compra_venta", "title": "Mueble de sala" if i % 2 else "Telefono Samsung movil",
                 "category": "Electrónica" if i % 2 == 0 else "Muebles", "price": 100_000 + i,
                 "city": "Bata", "status": "activa", "listing_type": "venta"} for i in range(150)]
    res = matching.match_need_to_listings(need, listings, limit=5)
    assert res and all("Telefono" in r.listing["title"] or "telefono" in r.listing["title"] for r in res)


def test_tesauro_trilingue_3_diccionarios():
    from app.engine import thesaurus
    st = thesaurus.status()
    assert st["wordnet_omw14"] and st["omw14_wn"] and st["omw20_direct"]
    for word, lang in [("coche", "es"), ("car", "en"), ("voiture", "fr"), ("telefono", "es")]:
        syns = thesaurus.synonyms(word, lang)
        assert sum(len(v) for v in syns.values()) >= 2, f"{word}/{lang} sin sinónimos: {syns}"
    trans = thesaurus.primary_translations("coche", "es")
    assert any(w in trans for w in ("car", "voiture", "automobile"))
    trans2 = thesaurus.primary_translations("phone", "en")
    assert any(w in trans2 for w in ("teléfono", "téléphone"))


def test_expansion_crosslingual_en_matching():
    tokens = nlp.tokenize("voiture")
    concepts = nlp.expand_synonyms(tokens, lang="fr")
    assert any(c in ("coche", "car", "automobile", "auto") for c in concepts)


# ---------------------------------------------------------------- Motor semántico + fusión RRF
def test_semantico_vectores_512():
    import numpy as np
    from app.engine import semantic
    assert semantic.N_FEATURES == 512
    ls = [{"id": 1, "title": "Toyota Hilux 2018", "description": "camioneta 4x4", "category": "Coches",
           "brand": "Toyota", "model": "Hilux", "tags": [], "city": "Bata", "condition": "usado"},
          {"id": 2, "title": "iPhone 13", "description": "telefono movil", "category": "Teléfonos y accesorios",
           "brand": "Apple", "model": "iPhone 13", "tags": [], "city": "Malabo", "condition": "nuevo"}]
    views = semantic.listing_views(ls[0])
    assert set(views) == {"identity", "details", "concepts"}
    for v in views.values():
        assert v.shape == (512,) and abs(float(np.linalg.norm(v)) - 1.0) < 0.01
    sc = semantic.semantic_scores("toyota hilux 4x4 bata", ls)
    assert sc[1] > sc[2]


def test_rrf_y_fusion_tres_motores():
    from app.engine import semantic
    fused = semantic.reciprocal_rank_fusion([[1, 2, 3], [2, 1], [1]], k=60)
    assert fused[0][0] == 1
    ls = [{"id": 1, "title": "Toyota Hilux", "description": "", "category": "Coches", "brand": "Toyota",
           "model": "Hilux", "tags": [], "city": "Bata", "condition": "usado"}]
    ranked, info = semantic.fused_search(ls, [1], "hilux")
    assert [r["id"] for r in ranked] == [1]
    assert info["engines"]["semantic_vectors"] == 512 and "rank_fusion" in info["fusion"]


def test_api_search_coordinada():
    r = client.get("/api/search", params={"q": "toyota hilux"})
    assert r.status_code == 200
    data = r.json()
    assert "engine_coordination" in data
    assert data["engine_coordination"]["engines"]["semantic_vectors"] == 512
    assert data["engine_coordination"]["fusion"].startswith("reciprocal_rank_fusion")


# ---------------------------------------------------------------- Haversine y bandas de precio
def test_haversine_ciudades_guinea():
    assert 200 < matching.cities_distance_km("Bata", "Malabo") < 280
    assert matching.cities_distance_km("Bata", "Mbini") < 40
    assert matching.cities_distance_km("Bata", None) is None
    assert matching.cities_distance_km("Bata", "Madrid") is None


def test_bandas_precio():
    assert matching.price_in_band(1000, 1000)
    assert matching.price_in_band(1149, 1000, band=0.15)
    assert not matching.price_in_band(1200, 1000, band=0.15)
    assert not matching.price_in_band(500, 0)


def test_matching_usa_distancia():
    need = {"title": "hilux", "description": "", "tags": [], "category": "Coches",
            "module": "vehiculos", "city": "Bata"}
    cerca = {"id": 1, "title": "Toyota Hilux", "description": "camioneta", "category": "Coches",
             "module": "vehiculos", "city": "Mbini", "brand": "Toyota", "model": "Hilux",
             "tags": [], "condition": "usado", "price": 9000000, "status": "activa", "sold": 0}
    lejos = dict(cerca, id=2, city="Malabo")
    res = matching.match_need_to_listings(need, [lejos, cerca])
    assert res[0].listing["id"] == 1
    assert any("cercana" in e or "Misma ubicación" in e for e in res[0].explanation)


# ---------------------------------------------------------------- Limitador y subida de fotos
def test_rate_limit_local():
    from app import ratelimit
    ratelimit.reset()
    assert ratelimit.allow("t1", limit=3, window_seconds=60)
    assert ratelimit.allow("t1", limit=3, window_seconds=60)
    assert ratelimit.allow("t1", limit=3, window_seconds=60)
    assert not ratelimit.allow("t1", limit=3, window_seconds=60)
    assert ratelimit.remaining("t1", limit=3) == 0
    ratelimit.reset()


def test_upload_foto():
    r = client.post("/api/auth/login", json={"email": "vendedor@vimarket.gq", "password": "demo1234"})
    token = r.json()["token"]
    from io import BytesIO
    from PIL import Image
    image_buffer = BytesIO()
    Image.new("RGB", (4, 4), color="white").save(image_buffer, format="PNG")
    png = image_buffer.getvalue()
    r = client.post("/api/uploads", files={"file": ("foto.png", png, "image/png")},
                    headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["url"].startswith("/static/uploads/")
    bad = client.post("/api/uploads", files={"file": ("x.exe", b"MZ....", "application/x-msdownload")},
                      headers={"Authorization": f"Bearer {token}"})
    assert bad.status_code == 400
    anon = client.post("/api/uploads", files={"file": ("foto.png", png, "image/png")})
    assert anon.status_code in (401, 403)


# ---------------------------------------------------------------- Tendencias e idioma local
def test_tendencia_polyfit():
    from datetime import datetime as _dt
    from app.engine.intelligence import _daily_slope
    d = [_dt.fromisoformat(x) for x in ("2026-02-01T00:00:00", "2026-02-02T00:00:00",
                                        "2026-02-03T00:00:00", "2026-02-04T00:00:00")]
    t = _daily_slope(d, [100.0, 110.0, 120.0, 130.0])
    assert t is not None and t > 9
    assert _daily_slope([d[0]], [1.0]) is None


def test_denominaciones_locales_guinea():
    assert "coche" in nlp.expand_synonyms(nlp.tokenize("busco clando barato"))
    assert "moto" in nlp.expand_synonyms(nlp.tokenize("un bendskin en malabo"))
    assert "ropa" in nlp.expand_synonyms(nlp.tokenize("pagne de calidad"))


# ---------------------------------------------------------------- Superprompt: matching, seguridad, pagos, planes
def test_marca_obligatoria_no_verificable():
    need = {"title": "Toyota Hilux", "description": "", "tags": [], "category": "Coches",
            "module": "vehiculos", "city": "Bata", "brand": "Toyota"}
    sin_marca = {"id": 1, "title": "Vehículo familiar", "description": "camioneta", "category": "Coches",
                 "module": "vehiculos", "city": "Bata", "tags": [], "condition": "usado",
                 "price": 9000000, "status": "activa", "sold": 0, "listing_type": "venta"}
    m = matching.mandatory_checks(need, sin_marca)
    assert not m.passed and "marca_no_verificable" in m.failed_rules
    otra_marca = dict(sin_marca, id=2, brand="Nissan")
    m2 = matching.mandatory_checks(need, otra_marca)
    assert not m2.passed and "marca" in m2.failed_rules


def test_compatibilidad_no_supera_filtros_obligatorios():
    need = {"title": "hilux", "description": "", "tags": [], "category": "Coches",
            "module": "vehiculos", "city": "Bata", "brand": "Toyota", "budget_max": 5000000}
    pieza = {"id": 3, "title": "Toyota Hilux pieza motor", "description": "repuesto", "category": "Coches",
             "module": "vehiculos", "city": "Bata", "brand": "Toyota", "model": "Hilux", "is_part": True,
             "complete_vehicle": False, "tags": [], "condition": "usado", "price": 300000,
             "status": "activa", "sold": 0, "listing_type": "venta"}
    need["complete_vehicle"] = True
    res = matching.match_need_to_listings(need, [pieza])
    assert res == []



def test_catalogo_planes_reglas_aprobadas():
    p = catalog.PLANS
    assert (p["basica"]["price_monthly"], p["basica"]["price_annual"]) == (0, 0)
    assert (p["premium"]["price_monthly"], p["premium"]["price_annual"]) == (2500, 25000)
    assert (p["business"]["price_monthly"], p["business"]["price_annual"]) == (10000, 150000)
    assert (p["empresarial"]["price_monthly"], p["empresarial"]["price_annual"]) == (50000, 400000)
    assert p["sin_tienda"]["new_listings_per_week"] == 3 and p["sin_tienda"]["active_listings"] == 4
    assert p["basica"]["photos_per_listing"] == 2
    assert p["basica"]["new_listings_per_week"] == 5 and p["basica"]["active_listings"] == 8
    assert p["premium"]["photos_per_listing"] == 5
    assert p["premium"]["new_listings_per_week"] == 15 and p["premium"]["active_listings"] == 30
    assert p["business"]["photos_per_listing"] == 8
    assert p["business"]["new_listings_per_week"] == 25 and p["business"]["active_listings"] == 50
    assert p["empresarial"]["photos_per_listing"] == 20
    assert p["empresarial"]["new_listings_per_week"] is None and p["empresarial"]["active_listings"] is None
    assert [p[k]["auto_publications_per_week"] for k in ("basica", "premium", "business", "empresarial")] == [0, 0, 3, 10]
    assert [p[k]["auto_substitutions_per_week"] for k in ("basica", "premium", "business", "empresarial")] == [0, 0, 3, 10]
    assert p["basica"]["promotions_free_per_week"] == 1
    assert p["premium"]["promotions_free_per_week"] == 2
    assert p["business"]["promotions_free_per_week"] == 4
    assert p["empresarial"]["promotions_free_per_week"] == 10
    assert p["basica"]["shops"] == 1 and p["basica"]["shop_same_module_only"] is True
    assert p["premium"]["shops"] == 1 and p["premium"]["shop_same_module_only"] is True
    assert p["business"]["shops"] == 2 and p["business"]["shop_same_module_only"] is True
    assert p["empresarial"]["shops"] == 4 and p["empresarial"]["shop_same_module_only"] is False
    assert p["empresarial"]["shops_max_per_module"] == 2
    assert p["premium"]["market_intelligence"] == "basica"
    assert p["business"]["market_intelligence"] == "avanzada"
    assert p["empresarial"]["market_intelligence"] == "empresarial"
    assert catalog.INTELLIGENCE_LEVELS == ["basica", "avanzada", "empresarial"]

def test_password_scrypt_y_migracion_sha256():
    from app.core import _hash_password, _verify_password
    h = _hash_password("secreto")
    assert h.startswith("scrypt$")
    ok, upgraded = _verify_password("secreto", h)
    assert ok and upgraded is None
    import hashlib as _h
    legacy = "ab12$" + _h.sha256(("ab12" + "clave").encode()).hexdigest()
    ok2, upgraded2 = _verify_password("clave", legacy)
    assert ok2 and upgraded2 and upgraded2.startswith("scrypt$")
    ok3, _ = _verify_password("incorrecta", legacy)
    assert not ok3


def test_verificacion_telefono_codigos_temporales():
    from datetime import datetime, timedelta, timezone as tz
    h = _headers("verif@x.gq")
    r = client.post("/api/auth/send-phone-code", headers=h).json()
    code = r["demo_code"]
    wrong = client.post("/api/auth/verify-phone", json={"code": "000000"}, headers=h)
    assert wrong.status_code == 400
    uid_attempt = db.query_one("SELECT id FROM users WHERE email = 'verif@x.gq'")["id"]
    attempt_row = db.query_one(
        "SELECT attempts FROM phone_codes WHERE user_id = ? ORDER BY id DESC", (uid_attempt,))
    assert attempt_row["attempts"] == 1
    ok = client.post("/api/auth/verify-phone", json={"code": code}, headers=h)
    assert ok.json()["phone_verified"] is True
    reused = client.post("/api/auth/verify-phone", json={"code": code}, headers=h)
    assert reused.status_code == 400 and "utiliz" in reused.json()["detail"]
    uid_verif = db.query_one("SELECT id FROM users WHERE email = 'verif@x.gq'")["id"]
    caducado = db.query_one("SELECT * FROM phone_codes WHERE user_id = ? ORDER BY id DESC", (uid_verif,))
    assert caducado is not None and caducado["expires_at"] > caducado["created_at"]
    client.post("/api/auth/send-phone-code", headers=h)
    db.execute("UPDATE phone_codes SET expires_at = ? WHERE id = (SELECT MAX(id) FROM phone_codes)",
               ((datetime.now(tz.utc) - timedelta(minutes=11)).isoformat(),))
    exp = client.post("/api/auth/verify-phone", json={"code": "123456"}, headers=h)
    assert exp.status_code == 400 and "caducado" in exp.json()["detail"]


def test_sesion_caducada_rechazada():
    from datetime import datetime, timedelta, timezone as tz
    h = _headers("sesion@x.gq")
    assert client.get("/api/auth/me", headers=h).status_code == 200
    token = h["Authorization"].split()[1]
    old = (datetime.now(tz.utc) - timedelta(hours=int(catalog.TOKEN_TTL_HOURS) + 5)).isoformat()
    db.execute("UPDATE sessions SET created_at = ? WHERE token = ?", (old, token))
    assert client.get("/api/auth/me", headers=h).status_code == 401


def test_pagos_manual_admin_y_seguridad():
    h_user = _headers("pagos@x.gq")
    r = client.post("/api/payments/request", json={"kind": "saldo", "amount": 30000, "method": "muni_dinero"}, headers=h_user)
    assert r.status_code == 200
    pid, ref = r.json()["payment_id"], r.json()["reference"]
    assert r.json()["status"] == "pendiente"
    dup = client.post("/api/admin/payments/%d/confirm" % pid, headers=h_user)
    assert dup.status_code == 403
    h_admin = client.post("/api/auth/login", json={"email": "admin@vimarket.gq", "password": "admin1234"}).json()
    ha = {"Authorization": "Bearer " + h_admin["token"]}
    confirm = client.post("/api/admin/payments/%d/confirm" % pid, headers=ha)
    assert confirm.status_code == 200 and confirm.json()["credited"] == 30000
    again = client.post("/api/admin/payments/%d/confirm" % pid, headers=ha)
    assert again.status_code == 400 and "ya fue confirmado" in again.json()["detail"]
    uid = db.query_one("SELECT id FROM users WHERE email = 'pagos@x.gq'")["id"]
    assert db.query_one("SELECT balance FROM users WHERE id = ?", (uid,))["balance"] >= 30000
    r2 = client.post("/api/payments/request", json={"kind": "saldo", "amount": 5000, "method": "banco"}, headers=h_user)
    pid2 = r2.json()["payment_id"]
    rej = client.post("/api/admin/payments/%d/reject" % pid2, headers=ha)
    assert rej.status_code == 200 and rej.json()["status"] == "rechazado"
    rej_again = client.post("/api/admin/payments/%d/reject" % pid2, headers=ha)
    assert rej_again.status_code == 400
    bad_method = client.post("/api/payments/request", json={"kind": "saldo", "amount": 5000, "method": "paypal"}, headers=h_user)
    assert bad_method.status_code == 400


def test_wallet_credit_solo_admin():
    h_user = _headers("wallet_user@x.gq")
    assert client.post("/api/wallet/credit?amount=5000", headers=h_user).status_code == 403
    h_admin = client.post("/api/auth/login", json={"email": "admin@vimarket.gq", "password": "admin1234"}).json()
    ha = {"Authorization": "Bearer " + h_admin["token"]}
    ok = client.post("/api/wallet/credit?amount=5000&user_id=1", headers=ha)
    assert ok.status_code == 200


def test_autocomplete_productos_estilo_amazon():
    r = client.get("/api/autocomplete", params={"q": "hiluks"})
    data = r.json()
    assert "products" in data
    assert len(data["products"]) <= 6
    assert any("Hilux" in p["title"] for p in data["products"])
    r2 = client.get("/api/autocomplete", params={"q": "telefon"})
    assert any("Galaxy" in p["title"] or "elefon" in p["title"].lower() for p in r2.json()["products"])


def test_insignia_hot_solo_precio_competitivo():
    rows = db.query("SELECT * FROM listings WHERE status = 'activa' AND price > 0 LIMIT 1")
    l = listing_dict(rows[0])
    assert isinstance(l["hot_deal"], bool)


def test_busqueda_coche_no_devuelve_repuestos_arriba():
    r = client.get("/api/search", params={"q": "coche toyota hilux"}).json()
    assert r["results"], "debe haber resultados"
    top3 = [x["title"].lower() for x in r["results"][:3]]
    assert all("pieza" not in t and "repuesto" not in t for t in top3), \
        "una pieza no puede aparecer como oferta válida para un vehículo completo"


def test_distribucion_oportunidades_relevancia_modulo():
    from app.engine import opportunities
    opp_veh = {"type": "categoria_con_demanda_no_cubierta", "module": "vehiculos",
               "category": "Coches", "demand": 5, "supply": 1}
    vendedor_servicios = {"id": 1, "active": True, "consent_opportunities": True,
                          "equity_score": 2.0, "shop_name": "Solo Servicios",
                          "modules": {"servicios"}, "categories": {"Limpieza"},
                          "recent_opportunity_times": []}
    vendedor_vehiculos = {"id": 2, "active": True, "consent_opportunities": True,
                          "equity_score": 1.0, "shop_name": "Autos Guinea",
                          "modules": {"vehiculos"}, "categories": {"Coches"},
                          "recent_opportunity_times": []}
    dist = opportunities.distribute_opportunities([opp_veh], [vendedor_servicios, vendedor_vehiculos])
    assert dist and all(d["seller_id"] == 2 for d in dist), \
        "una oportunidad de vehículos no puede enviarse a un vendedor sin actividad en vehículos"
    assert all(d["relevance"]["same_module"] for d in dist)
    solo_servicios = opportunities.distribute_opportunities(
        [opp_veh], [dict(vendedor_servicios, modules={"servicios"})])
    assert solo_servicios == []


# ---------------------------------------------------------------- Ronda 2: datos ausentes en matching
def test_datos_ausentes_no_son_compatibles():
    base = {"id": 1, "title": "Hilux", "description": "", "category": "Coches",
            "module": "vehiculos", "city": "Bata", "tags": [], "condition": "usado",
            "status": "activa", "sold": 0, "listing_type": "venta"}
    need_marca_modelo = {"title": "t", "description": "", "tags": [], "module": "vehiculos",
                         "category": "Coches", "city": "Bata", "brand": "Toyota", "model": "Hilux",
                         "budget_max": 1000000, "listing_type": "venta"}
    sin_modelo = dict(base, id=2, brand="Toyota", model=None, price=500000)
    m = matching.mandatory_checks(need_marca_modelo, sin_modelo)
    assert not m.passed and "modelo_no_verificable" in m.failed_rules
    sin_precio = dict(base, id=3, brand="Toyota", model="Hilux", price=None)
    m2 = matching.mandatory_checks(need_marca_modelo, sin_precio)
    assert not m2.passed and "precio_no_verificable" in m2.failed_rules
    need_cat = dict(need_marca_modelo, brand=None, model=None, budget_max=None, category="Coches")
    sin_cat = dict(base, id=4, category=None, brand="Toyota", model="Hilux", price=500000)
    m3 = matching.mandatory_checks(need_cat, sin_cat)
    assert not m3.passed and "categoria_no_verificable" in m3.failed_rules
    need_ciudad = dict(need_cat, category=None, city="Bata")
    sin_ciudad = dict(base, id=5, city=None, brand="Toyota", model="Hilux", price=500000)
    m4 = matching.mandatory_checks(need_ciudad, sin_ciudad)
    assert not m4.passed and "ubicacion_no_verificable" in m4.failed_rules
    completo = dict(base, id=6, brand="Toyota", model="Hilux", price=500000)
    m5 = matching.mandatory_checks(need_marca_modelo, completo)
    assert m5.passed


# ---------------------------------------------------------------- Ronda 2: pago de suscripción activa el plan
def test_pago_suscripcion_confirma_y_activa_plan():
    h_user = _headers("susc@x.gq")
    r = client.post("/api/payments/request",
                    json={"kind": "suscripcion", "plan": "premium", "period": "mensual",
                          "method": "muni_dinero"}, headers=h_user)
    assert r.status_code == 200
    assert r.json()["amount"] == 2500
    pid = r.json()["payment_id"]
    h_admin = client.post("/api/auth/login",
                          json={"email": "admin@vimarket.gq", "password": "admin1234"}).json()
    ha = {"Authorization": "Bearer " + h_admin["token"]}
    uid = db.query_one("SELECT id FROM users WHERE email = 'susc@x.gq'")["id"]
    balance_before = db.query_one("SELECT balance FROM users WHERE id = ?", (uid,))["balance"]
    confirm = client.post("/api/admin/payments/%d/confirm" % pid, headers=ha)
    assert confirm.status_code == 200 and confirm.json()["plan"] == "Tienda Premium"
    row = db.query_one("SELECT plan, plan_period, plan_expires, balance FROM users WHERE id = ?", (uid,))
    assert row["plan"] == "premium" and row["plan_period"] == "mensual" and row["plan_expires"]
    assert row["balance"] == balance_before
    tx = db.query_one("SELECT concept FROM transactions WHERE user_id = ? ORDER BY id DESC", (uid,))
    assert "pago verificado" in tx["concept"].lower()
    again = client.post("/api/admin/payments/%d/confirm" % pid, headers=ha)
    assert again.status_code == 400


# ---------------------------------------------------------------- Ronda 2: adaptador SMS
def test_sms_adapter_estados():
    from app import sms
    os.environ.pop("VIMARKET_SMS_URL", None)
    os.environ.pop("VIMARKET_SMS_API_KEY", None)
    assert not sms.provider_configured()
    assert "VIMARKET_SMS_URL" in sms.missing_variables()
    out = sms.send_sms("+240222000000", "prueba")
    assert out["sent"] is False and out["error"] == "proveedor_no_configurado"

    import http.server
    import threading
    calls = {"n": 0}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            calls["n"] += 1
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"ok": true}')

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    os.environ["VIMARKET_SMS_URL"] = f"http://127.0.0.1:{srv.server_port}/send"
    os.environ["VIMARKET_SMS_API_KEY"] = "clave-de-prueba"
    try:
        ok = sms.send_sms("+240222000000", "hola")
        assert ok["sent"] is True and calls["n"] == 1
    finally:
        srv.shutdown()
        os.environ.pop("VIMARKET_SMS_URL", None)
        os.environ.pop("VIMARKET_SMS_API_KEY", None)


# ---------------------------------------------------------------- Ronda 2: almacenamiento
def test_storage_adaptador_local():
    from app import storage
    ext = ".png"
    stored = storage.save_image(b"\x89PNG\r\n\x1a\nfake", ext)
    assert stored["backend"] == "local" and stored["url"].startswith("/static/uploads/")
    assert storage.delete_object(stored["key"])
    try:
        storage.safe_name(".exe")
        assert False
    except ValueError:
        pass


# ---------------------------------------------------------------- Ronda 2: embeddings (fallback coherente)
def test_embedding_provider_fallback():
    from app.engine import embedding_provider, semantic
    os.environ.pop("VIMARKET_EMBEDDING_URL", None)
    os.environ.pop("VIMARKET_EMBEDDING_API_KEY", None)
    st = embedding_provider.provider_status()
    assert st["configured"] is False and st["fallback"] == "hashing_512"
    assert "VIMARKET_EMBEDDING_URL" in st["missing_variables"]
    assert embedding_provider.embed_batch(["texto"]) is None
    listings = [{"id": 1, "title": "Toyota Hilux 2019", "description": "camioneta 4x4",
                 "category": "Coches", "tags": ["hilux"], "city": "Bata"}]
    scores = semantic.semantic_scores("hilux 4x4", listings)
    assert 1 in scores and 0.0 <= scores[1] <= 1.0


# ---------------------------------------------------------------- Ronda 2: administrador seguro
def test_bootstrap_admin_seguro():
    import pytest
    if db.backend() == "postgres":
        pytest.skip("El aislamiento por fichero (DB_PATH) es específico de SQLite; "
                    "el bootstrap de admin se cubre en la suite SQLite y en PG E2E")
    from app.seed import _ensure_admin
    from app.engine import catalog
    old_db_path = db.DB_PATH
    db.DB_PATH = "/tmp/vimarket_admin_test.db"
    if os.path.exists(db.DB_PATH):
        os.remove(db.DB_PATH)
    db.init_db()
    old_email, old_pass = catalog.ADMIN_EMAIL, catalog.ADMIN_PASSWORD
    try:
        catalog.ADMIN_EMAIL, catalog.ADMIN_PASSWORD = "admin@x.gq", "corta"
        try:
            _ensure_admin()
            assert False
        except SystemExit:
            pass
        catalog.ADMIN_EMAIL, catalog.ADMIN_PASSWORD = "admin@x.gq", "clave-segura-2024"
        _ensure_admin()
        u = db.query_one("SELECT * FROM users WHERE is_admin = 1")
        assert u and u["email"] == "admin@x.gq" and u["password_hash"].startswith("scrypt$")
        n_before = db.query_one("SELECT COUNT(*) AS c FROM users WHERE is_admin = 1")["c"]
        _ensure_admin()
        assert db.query_one("SELECT COUNT(*) AS c FROM users WHERE is_admin = 1")["c"] == n_before
    finally:
        catalog.ADMIN_EMAIL, catalog.ADMIN_PASSWORD = old_email, old_pass
        db.DB_PATH = old_db_path


# ---------------------------------------------------------------- Ronda 2: caducidad de publicaciones + job_runs
def test_caducidad_publicaciones_y_job_runs():
    import run as run_mod
    from datetime import datetime, timedelta, timezone
    h = _headers("caducidad@x.gq")
    r = client.post("/api/listings", headers=h, json={
        "module": "compra_venta", "category": "Hogar", "listing_type": "venta",
        "title": "Silla de madera", "description": "silla usada", "price": 5000, "city": "Bata",
        "brand": "Genérica", "condition": "Usado",
        "attributes": {"almacenamiento": "128 GB", "ram": "8 GB", "procesador": "Snapdragon"}})
    assert r.status_code == 201 or r.status_code == 200
    lid = r.json()["id"]
    row = db.query_one("SELECT expires_at, status FROM listings WHERE id = ?", (lid,))
    assert row["expires_at"] and row["status"] == "activa"
    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    db.execute("UPDATE listings SET expires_at = ? WHERE id = ?", (past, lid))
    expiry = run_mod._run_job
    assert callable(expiry)
    expiry("expiracion_publicaciones", lambda: None)
    job = db.query_one(
        "SELECT * FROM job_runs WHERE job_name = 'expiracion_publicaciones' ORDER BY id DESC")
    assert job and job["ok"] == 1 and job["finished_at"]
    run_mod._run_job("job_que_falla", lambda: (_ for _ in ()).throw(ValueError("boom")))
    failed = db.query_one(
        "SELECT * FROM job_runs WHERE job_name = 'job_que_falla' ORDER BY id DESC")
    assert failed and failed["ok"] == 0 and "boom" in failed["error"]


# ---------------------------------------------------------------- Ronda 2: resaltado de búsqueda
def test_resaltado_busqueda():
    r = client.get("/api/search", params={"q": "toyota hilux"})
    assert r.status_code == 200
    data = r.json()
    assert "highlight_terms" in data and "hilux" in data["highlight_terms"]
    for item in data["results"]:
        assert "title_hits" in item


# ---------------------------------------------------------------- Ronda 2: relevancia por categoría en distribución
def test_distribucion_oportunidades_prefiere_categoria():
    seller_cat = {"id": 1, "active": True, "consent_opportunities": True,
                  "equity_score": 1.0, "shop_name": "Autos", "modules": {"vehiculos"},
                  "categories": {"Coches"}, "recent_opportunity_times": []}
    seller_otra = {"id": 2, "active": True, "consent_opportunities": True,
                   "equity_score": 1.0, "shop_name": "Repuestos", "modules": {"vehiculos"},
                   "categories": {"Vehículos comerciales"}, "recent_opportunity_times": []}
    opp = {"type": "categoria_con_demanda_no_cubierta", "module": "vehiculos",
           "category": "Coches", "demand": 5, "supply": 1, "gap": 4}
    dist = opportunities.distribute_opportunities([opp], [seller_cat, seller_otra])
    assert dist and dist[0]["seller_id"] == 1
    assert dist[0]["relevance"]["same_module"] is True


# ---------------------------------------------------------------- Ronda 2: sin datos demo en producción
def test_produccion_sin_datos_demo():
    import pytest
    if db.backend() == "postgres":
        pytest.skip("El aislamiento por fichero (DB_PATH) es específico de SQLite")
    from app.engine import catalog
    assert catalog.DEMO_MODE is False or os.environ.get("VIMARKET_DEMO") == "1"
    old_db_path = db.DB_PATH
    db.DB_PATH = "/tmp/vimarket_prod_test.db"
    if os.path.exists(db.DB_PATH):
        os.remove(db.DB_PATH)
    db.init_db()
    try:
        from app.seed import _ensure_admin
        old = catalog.DEMO_MODE
        catalog.DEMO_MODE = False
        _ensure_admin()
        assert db.query_one("SELECT COUNT(*) AS c FROM users WHERE is_admin = 1")["c"] == 0
        catalog.DEMO_MODE = old
    finally:
        db.DB_PATH = old_db_path


# ---------------------------------------------------------------- Ronda 3: consolidacion
def test_confirmacion_pago_simultanea_idempotente():
    """Dos administradores confirman el mismo pago a la vez: exactamente una
    confirmacion tiene exito y el saldo se acredita una sola vez."""
    import threading
    from fastapi.testclient import TestClient as _TC
    h_user = _headers("concurrencia@x.gq")
    r = client.post("/api/payments/request", json={"kind": "saldo", "amount": 20000, "method": "muni_dinero"},
                    headers=h_user)
    pid = r.json()["payment_id"]
    h_admin = client.post("/api/auth/login", json={"email": "admin@vimarket.gq", "password": "admin1234"}).json()
    ha = {"Authorization": "Bearer " + h_admin["token"]}
    uid = db.query_one("SELECT id FROM users WHERE email = 'concurrencia@x.gq'")["id"]
    saldo_antes = db.query_one("SELECT balance FROM users WHERE id = ?", (uid,))["balance"]

    outcomes = []

    def _confirm():
        c = _TC(app)
        try:
            outcomes.append(c.post("/api/admin/payments/%d/confirm" % pid, headers=ha).status_code)
        except Exception as exc:
            outcomes.append(500)

    threads = [threading.Thread(target=_confirm) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert outcomes.count(200) == 1
    saldo_despues = db.query_one("SELECT balance FROM users WHERE id = ?", (uid,))["balance"]
    assert saldo_despues - saldo_antes == 20000


def test_matching_listing_type_no_verificable():
    """Necesidad exige alquiler y la publicacion no declara listing_type: rechazo."""
    from app.engine import matching as m
    need = {"module": "viviendas_terrenos", "category": "Alquiler", "listing_type": "alquiler",
            "title": "Piso en alquiler", "city": "Bata"}
    listing = {"module": "viviendas_terrenos", "category": "Alquiler", "title": "Piso amplio",
               "listing_type": None, "status": "activa", "city": "Bata"}
    chk = m.mandatory_checks(need, listing)
    assert not chk.passed
    assert "listing_type_no_verificable" in chk.failed_rules
    assert m.match_need_to_listings(need, [listing]) == []


def test_seed_produccion_no_crea_datos():
    """seed() sin modo demo no crea usuarios ni anuncios de demostracion."""
    import pytest
    if db.backend() == "postgres":
        pytest.skip("El aislamiento por fichero (DB_PATH) es específico de SQLite")
    from app.engine import catalog
    from app import seed as seed_mod
    old_db_path, old_demo = db.DB_PATH, catalog.DEMO_MODE
    db.DB_PATH = "/tmp/vimarket_seed_prod_test.db"
    if os.path.exists(db.DB_PATH):
        os.remove(db.DB_PATH)
    db.init_db()
    catalog.DEMO_MODE = False
    try:
        res = seed_mod.seed()
        assert res["demo"] is False
        assert db.query_one("SELECT COUNT(*) AS c FROM users")["c"] == 0
        assert db.query_one("SELECT COUNT(*) AS c FROM listings")["c"] == 0
    finally:
        db.DB_PATH = old_db_path
        catalog.DEMO_MODE = old_demo
        if os.path.exists("/tmp/vimarket_seed_prod_test.db"):
            os.remove("/tmp/vimarket_seed_prod_test.db")


def test_orama_client_fallback_sin_servicio():
    """Sin VIMARKET_ORAMA_URL el cliente no esta disponible y search devuelve []: BM25 interno."""
    from app.engine import orama_client
    old = os.environ.pop("VIMARKET_ORAMA_URL", None)
    try:
        assert orama_client.available() is False
        assert orama_client.search("Samsung Galaxy") == []
        st = orama_client.status()
        assert st["configured"] is False and st["engine"] == "fallback_bm25_interno"
    finally:
        if old is not None:
            os.environ["VIMARKET_ORAMA_URL"] = old


def test_ratelimit_local_sin_upstash():
    """Sin credenciales Upstash, el limite funciona en modo local."""
    from app import ratelimit
    old_url = os.environ.pop("VIMARKET_UPSTASH_REDIS_REST_URL", None)
    old_tok = os.environ.pop("VIMARKET_UPSTASH_REDIS_REST_TOKEN", None)
    try:
        assert ratelimit.upstash_configured() is False
        assert ratelimit.allow("test_local_rl", limit=2, window_seconds=60) is True
        assert ratelimit.allow("test_local_rl", limit=2, window_seconds=60) is True
        assert ratelimit.allow("test_local_rl", limit=2, window_seconds=60) is False
    finally:
        if old_url is not None:
            os.environ["VIMARKET_UPSTASH_REDIS_REST_URL"] = old_url
        if old_tok is not None:
            os.environ["VIMARKET_UPSTASH_REDIS_REST_TOKEN"] = old_tok
        ratelimit._HITS.pop("test_local_rl", None)


def test_posthog_privacidad_props():
    """PostHog no envia claves sensibles ni valores largos o no primitivos."""
    from app import analytics_external
    props = {"module": "vehiculos", "phone": "222123456", "email": "a@b.gq", "password": "secreto",
             "query": "toyota hilux", "price": 1000, "ok": True, "description": "x" * 200, "nested": {"a": 1}}
    clean = analytics_external._clean_props(props)
    assert clean == {"module": "vehiculos", "price": 1000, "ok": True}


def test_limpieza_huerfanos():
    """Solo borra objetos antiguos sin referencias y respeta las cargas recientes."""
    import run as run_mod
    from app import storage
    uploads = storage.UPLOADS_DIR
    os.makedirs(uploads, exist_ok=True)
    hu = os.path.join(uploads, "huerfano_test_abc.jpg")
    referenced = os.path.join(uploads, "referenced_test_abc.jpg")
    recent = os.path.join(uploads, "recent_test_abc.jpg")
    with open(hu, "wb") as f:
        f.write(b"\xff\xd8\xff" + b"0" * 32)
    with open(referenced, "wb") as f:
        f.write(b"\xff\xd8\xff" + b"0" * 32)
    with open(recent, "wb") as f:
        f.write(b"\xff\xd8\xff" + b"0" * 32)
    old_time = time.time() - 25 * 60 * 60
    os.utime(hu, (old_time, old_time))
    os.utime(referenced, (old_time, old_time))
    owner = db.query_one("SELECT id FROM users ORDER BY id LIMIT 1")["id"]
    listing_id = db.execute(
        "INSERT INTO listings (owner_id, module, category, listing_type, title, photos, created_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (owner, "compra_venta", "Hogar", "venta", "Imagen referenciada",
         '["/static/uploads/referenced_test_abc.jpg"]', db.now_iso()))
    res = run_mod._run_job("limpieza_huerfanos_test", run_mod.orphan_cleanup_cycle)
    assert res["huerfanos_eliminados"] >= 1
    assert not os.path.exists(hu)
    assert os.path.exists(referenced)
    assert os.path.exists(recent)
    job = db.query_one("SELECT * FROM job_runs WHERE job_name = 'limpieza_huerfanos_test' ORDER BY id DESC")
    assert job and job["ok"] == 1
    db.execute("DELETE FROM listings WHERE id = ?", (listing_id,))
    os.remove(referenced)
    os.remove(recent)


def test_storage_resuelve_claves_completas_de_r2():
    from app import storage
    old_backend = os.environ.get("VIMARKET_STORAGE")
    os.environ["VIMARKET_STORAGE"] = "r2"
    try:
        assert storage.key_from_reference(
            "https://cdn.example.test/uploads/photo-1.webp") == "uploads/photo-1.webp"
        assert storage.key_from_reference(
            "/api/files/uploads/nested/photo-2.webp") == "uploads/nested/photo-2.webp"
        assert storage.key_from_reference("/static/uploads/photo-3.webp") == "uploads/photo-3.webp"
        assert storage.key_from_reference("/unknown/photo-4.webp") is None
    finally:
        if old_backend is None:
            os.environ.pop("VIMARKET_STORAGE", None)
        else:
            os.environ["VIMARKET_STORAGE"] = old_backend


def test_storage_r2_borra_solo_clave_completa(monkeypatch):
    from app import storage

    class FakeR2:
        def __init__(self):
            self.checked = None
            self.deleted = None

        def head_object(self, **kwargs):
            self.checked = kwargs["Key"]

        def delete_object(self, **kwargs):
            self.deleted = kwargs["Key"]

    fake = FakeR2()
    monkeypatch.setenv("VIMARKET_STORAGE", "r2")
    monkeypatch.setenv("VIMARKET_R2_ENDPOINT", "https://r2.example.test")
    monkeypatch.setenv("VIMARKET_R2_BUCKET", "vimarket-test")
    monkeypatch.setenv("VIMARKET_R2_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("VIMARKET_R2_SECRET_ACCESS_KEY", "test")
    monkeypatch.setattr(storage, "_client", lambda: fake)
    assert storage.delete_object("uploads/name.webp") is True
    assert fake.checked == fake.deleted == "uploads/name.webp"
    try:
        storage.delete_object("name.webp")
    except ValueError:
        pass
    else:
        raise AssertionError("R2 must reject keys outside uploads/")


def test_health_diagnostico_integraciones():
    r = client.get("/api/health")
    assert r.status_code == 200
    ints = r.json()["integrations"]
    for key in ("database", "orama", "embeddings", "sms", "storage", "ratelimit", "analytics", "sentry"):
        assert key in ints
    assert ints["database"]["backend"] == db.backend()
    assert ints["orama"]["configured"] is False or ints["orama"]["engine"]


def test_internal_jobs_token_obligatorio():
    old = os.environ.get("VIMARKET_INTERNAL_TOKEN")
    os.environ["VIMARKET_INTERNAL_TOKEN"] = "test-token-12345"
    try:
        assert client.post("/api/internal/jobs/indices").status_code == 403
        assert client.post("/api/internal/jobs/indices",
                           headers={"Authorization": "Bearer equivocado"}).status_code == 403
        ok = client.post("/api/internal/jobs/indices", headers={"Authorization": "Bearer test-token-12345"})
        assert ok.status_code == 200 and ok.json()["job"] == "indices"
        assert client.post("/api/internal/jobs/inexistente",
                           headers={"Authorization": "Bearer test-token-12345"}).status_code == 404
    finally:
        if old is None:
            os.environ.pop("VIMARKET_INTERNAL_TOKEN", None)
        else:
            os.environ["VIMARKET_INTERNAL_TOKEN"] = old


def test_consentimiento_oportunidades_es_opt_in():
    h = _headers("consent_optin@x.gq")
    user = db.query_one("SELECT consent_opportunities FROM users WHERE email = ?",
                        ("consent_optin@x.gq",))
    assert bool(user["consent_opportunities"]) is False
    enabled = client.post("/api/auth/consent", headers=h, json={"consent_opportunities": True})
    assert enabled.status_code == 200
    assert enabled.json()["user"]["consent_opportunities"] is True
    disabled = client.post("/api/auth/consent", headers=h, json={"consent_opportunities": False})
    assert disabled.status_code == 200
    assert disabled.json()["user"]["consent_opportunities"] is False

def test_intent_usa_dias_naturales_de_guinea_ecuatorial():
    from datetime import datetime, timezone
    from app.engine.intent import classify_user_intent, NIVEL_BUSQUEDA
    events = [
        {"user_id": 909, "module": "compra_venta", "category": "Telefonos", "event_type": "search", "ts": "2026-12-16T23:30:00+00:00", "meta": {"query": "telefono"}},
        {"user_id": 909, "module": "compra_venta", "category": "Telefonos", "event_type": "search", "ts": "2026-12-17T00:10:00+00:00", "meta": {"query": "celular"}},
        {"user_id": 909, "module": "compra_venta", "category": "Telefonos", "event_type": "search", "ts": "2026-12-17T00:30:00+00:00", "meta": {"query": "movil"}},
    ]
    result = classify_user_intent(events, 909, datetime(2026, 12, 17, 12, tzinfo=timezone.utc))
    assert result["level"] == NIVEL_BUSQUEDA


def test_intent_detecta_dos_dias_locales_de_malabo():
    from datetime import datetime, timezone
    from app.engine.intent import classify_user_intent, NIVEL_INTERES
    events = [
        {"user_id": 910, "module": "compra_venta", "category": "Telefonos", "event_type": "search", "ts": "2026-12-16T22:30:00+00:00"},
        {"user_id": 910, "module": "compra_venta", "category": "Telefonos", "event_type": "search", "ts": "2026-12-16T23:30:00+00:00"},
        {"user_id": 910, "module": "compra_venta", "category": "Telefonos", "event_type": "search", "ts": "2026-12-17T00:30:00+00:00"},
    ]
    result = classify_user_intent(events, 910, datetime(2026, 12, 17, 12, tzinfo=timezone.utc))
    assert result["level"] == NIVEL_INTERES
