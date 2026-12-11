"""Mejoras funcionales integradas desde la vista previa (MAIN de
Vista-Previa-de-ViMarket-) al motor real:

- Diccionario ampliado: celular/celulares/iphone/samsung, procesador, RAM,
  almacenamiento, reloj (watch/montre) y auriculares (headphones/casque).
- Matching por conceptos en ambas direcciones (consulta <-> publicación).
- Predicción de consulta (completa la palabra escrita; con espacio final
  propone frases de títulos).
- GET /api/opportunities: oportunidades del vendedor autenticado (contrato
  que consume la fila de oportunidades de la vista previa).
- Fichas obligatorias al publicar en Compra-Venta (marca, almacenamiento,
  RAM, estado; procesador también en Informática).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["VIMARKET_DB"] = "/tmp/vimarket_test_specs.db"
if os.path.exists("/tmp/vimarket_test_specs.db"):
    os.remove("/tmp/vimarket_test_specs.db")

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app import db  # noqa: E402
from app.seed import seed  # noqa: E402
from app.engine import nlp  # noqa: E402

db.init_db()
seed()
client = TestClient(app)


def _headers(email="specs@x.gq"):
    r = client.post("/api/auth/register", json={"email": email, "password": "secret1",
                                                "name": "REG", "city": "Bata"})
    return {"Authorization": "Bearer " + r.json()["token"]}


SPECS = {"almacenamiento": "128 GB", "ram": "8 GB", "procesador": "Snapdragon"}


def _publish(h, title, category="Teléfonos y accesorios", specs=None, **overrides):
    body = {"module": "compra_venta", "category": category, "listing_type": "venta",
            "title": title, "description": "en buen estado", "price": 90_000,
            "city": "Bata", "brand": "Apple", "model": "13", "condition": "Nuevo",
            "attributes": dict(SPECS)}
    if specs is not None:
        body["attributes"] = specs
    body.update(overrides)
    return client.post("/api/listings", json=body, headers=h)


# ---------------------------------------------------------------- Diccionario ampliado
def test_diccionario_ampliado_clusteres():
    assert "telefono" in nlp.expand_synonyms(nlp.tokenize("celulares"))
    assert "telefono" in nlp.expand_synonyms(nlp.tokenize("quiero un iphone"))
    assert "telefono" in nlp.expand_synonyms(nlp.tokenize("samsung barato"))
    assert "procesador" in nlp.expand_synonyms(nlp.tokenize("cpu potente"))
    assert "procesador" in nlp.expand_synonyms(nlp.tokenize("bon processeur"))
    assert "ram" in nlp.expand_synonyms(nlp.tokenize("8 GB de RAM"))
    assert "almacenamiento" in nlp.expand_synonyms(nlp.tokenize("256 GB de storage"))
    assert "almacenamiento" in nlp.expand_synonyms(nlp.tokenize("gran stockage"))
    assert "reloj" in nlp.expand_synonyms(nlp.tokenize("smartwatch nuevo"))
    assert "reloj" in nlp.expand_synonyms(nlp.tokenize("une montre"))
    assert "auricular" in nlp.expand_synonyms(nlp.tokenize("auriculares bluetooth"))
    assert "auricular" in nlp.expand_synonyms(nlp.tokenize("casque sans fil"))
    assert "auricular" in nlp.expand_synonyms(nlp.tokenize("headphones"))


def test_matching_por_conceptos_en_ambas_direcciones():
    # consulta 'celular' encuentra una publicación titulada 'iPhone 13'
    assert nlp.concepts_of_tokens(nlp.normalize("iPhone 13 128 GB").split()) == {"telefono"}
    # y la consulta 'iphone' encuentra una publicación que dice 'teléfono móvil'
    toks = nlp.normalize("teléfono móvil barato").split()
    assert nlp.concepts_of_tokens(toks) == {"telefono"}


# ---------------------------------------------------------------- Publicación + búsqueda
def test_busqueda_celular_encuentra_iphone():
    h = _headers("busca@x.gq")
    r = _publish(h, "iPhone 13 128 GB libre")
    assert r.status_code == 200, r.text
    res = client.get("/api/search", params={"q": "celular", "module": "compra_venta"}).json()
    assert any("iPhone 13" in x["title"] for x in res["results"]), res["results"]


def test_errata_en_la_busqueda():
    h = _headers("errata@x.gq")
    r = _publish(h, "iPhone 13 128 GB libre")
    assert r.status_code == 200, r.text
    res = client.get("/api/search", params={"q": "telelfono movil", "module": "compra_venta"}).json()
    assert res["corrected"], res
    assert any("iPhone 13" in x["title"] for x in res["results"]), res["results"]


# ---------------------------------------------------------------- Predicción de consulta
def test_prediccion_completa_la_palabra_escrita():
    docs = ["iPhone 13 128 GB", "iPhone 15 Pro Max", "Samsung Galaxy A54"]
    out = nlp.predict_query("iphone 1", docs)
    assert out and out["prediction"].startswith("iphone 1")
    assert out["typed_chars"] == len("iphone 1")
    out2 = nlp.predict_query("sam", docs)
    assert out2 and out2["prediction"].startswith("sam")
    assert nlp.predict_query("xyzqw", docs) is None


def test_prediccion_con_espacio_final_sugiere_frase_de_titulo():
    docs = ["iPhone 13 128 GB libre", "Casa en Bata con patio"]
    out = nlp.predict_query("iphone 13 ", docs)
    assert out and out["prediction"].startswith("iPhone 13")
    assert len(out["prediction"]) > len("iphone 13".strip())


def test_autocomplete_api_expone_prediccion():
    h = _headers("pred@x.gq")
    assert _publish(h, "iPhone 13 128 GB libre").status_code == 200
    out = client.get("/api/autocomplete", params={"q": "iphone 1"}).json()
    assert "prediction" in out
    assert out["prediction"] and out["prediction"]["prediction"].startswith("iphone 1")
    assert out["prediction"]["typed_chars"] == len("iphone 1")


# ---------------------------------------------------------------- GET /api/opportunities
def test_oportunidades_del_vendedor():
    hv = _headers("vend@x.gq")
    hc = _headers("comp@x.gq")
    assert _publish(hv, "Toyota Hilux 2020 diésel", category="Otros productos").status_code == 200
    # un comprador publica su necesidad compatible
    need = client.post("/api/needs", headers=hc, json={
        "module": "compra_venta", "title": "Busco Toyota Hilux 2020", "category": "Otros productos",
        "listing_type": "venta", "description": "diésel", "budget_max": 9_000_000,
        "city": "Bata", "wanted_offers": 3}).json()
    assert need.get("id"), need
    # el ciclo detecta la necesidad compatible y la distribuye al vendedor
    # (ENDURECIDO: el ciclo global lo ejecuta administración, no un usuario normal)
    h_admin = client.post("/api/auth/login", json={"email": "admin@vimarket.gq", "password": "admin1234"}).json()
    ha = {"Authorization": "Bearer " + h_admin["token"]}
    run = client.post("/api/opportunities/run", headers=ha)
    assert run.status_code == 200, run.text
    out = client.get("/api/opportunities", headers=hv).json()
    assert "results" in out
    tipos = {o["type"] for o in out["results"]}
    assert "necesidad_compatible" in tipos
    opps = [o for o in out["results"] if o["type"] == "necesidad_compatible"]
    assert all({"id", "seller_id", "type", "payload", "distributed_at", "claimed"} <= set(o)
               for o in opps)
    assert any(o["payload"].get("need_id") == need["id"] for o in opps), opps
    # privacidad: otro usuario no ve las oportunidades de este vendedor
    otras = client.get("/api/opportunities", headers=hc).json()["results"]
    assert all(o["seller_id"] != client.get("/api/auth/me", headers=hv).json()["user"]["id"]
               for o in otras)


def test_oportunidades_requieren_sesion():
    assert client.get("/api/opportunities").status_code in (401, 403)


# ---------------------------------------------------------------- Fichas obligatorias
def test_publicar_compra_venta_sin_specs_rechazada():
    h = _headers("nospecs@x.gq")
    r = _publish(h, "iPhone sin ficha", specs={}, brand=None, condition=None)
    assert r.status_code == 400, r.text
    msg = r.json()["detail"]
    for campo in ("marca", "almacenamiento", "RAM", "estado"):
        assert campo in msg, msg


def test_publicar_compra_venta_informatica_exige_procesador():
    h = _headers("pc@x.gq")
    specs = {"almacenamiento": "512 GB", "ram": "16 GB"}
    r = _publish(h, "Portátil ofimática", category="Informática", specs=specs)
    assert r.status_code == 400, r.text
    assert "procesador" in r.json()["detail"]
    specs["procesador"] = "Core i5"
    assert _publish(h, "Portátil ofimática i5", category="Informática", specs=specs).status_code == 200


def test_publicar_estado_invalido_rechazado():
    h = _headers("estado@x.gq")
    r = _publish(h, "iPhone estado raro", condition="medianamente nuevo")
    assert r.status_code == 400, r.text
    assert "estado" in r.json()["detail"]
    assert _publish(h, "iPhone en caja", condition="En caja").status_code == 200


def test_otros_modulos_no_exigen_fichas_de_compra_venta():
    h = _headers("casa@x.gq")
    r = client.post("/api/listings", json={
        "module": "viviendas_terrenos", "category": "Alquiler residencial",
        "listing_type": "alquiler", "title": "Apartamento en Bata",
        "description": "2 habitaciones", "price": 150_000, "city": "Bata"}, headers=h)
    assert r.status_code == 200, r.text


def test_specs_obligatorias_centralizadas_en_create_listing_internal():
    """La validación de fichas es CENTRALIZADA en create_listing_internal: la
    usa el endpoint público Y las automatizaciones; ninguna vía puede
    saltárselas. Teléfonos y accesorios exige marca, modelo, estado,
    almacenamiento y RAM (5 campos)."""
    from types import SimpleNamespace
    from app.core import required_specs_missing, create_listing_internal
    data = SimpleNamespace(module="compra_venta", category="Teléfonos y accesorios",
                           listing_type="venta", brand="Apple", model=None,
                           condition=None, attributes={})
    missing = required_specs_missing(data)
    assert len(missing) == 4, missing  # modelo, estado, almacenamiento, RAM
    assert any(m.startswith("modelo") for m in missing), missing
    assert any(m.startswith("estado") for m in missing), missing
    # la validación centralizada también rechaza (HTTPException 400)
    import pytest
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc:
        create_listing_internal({"id": 1}, vars(data))
    assert exc.value.status_code == 400
