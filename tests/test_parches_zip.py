"""Regresiones seleccionadas del ZIP de parches, adaptadas al MAIN vigente."""
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.core import app, _enforce_vehicle_part_separation, _guard_autocomplete_correction
from app.engine import matching, nlp, plans


def test_tesauro_no_inyecta_acepciones_ruidosas_ni_falsos_positivos():
    celular = nlp.expand_synonyms(["celular"])
    assert "telefono" in celular
    assert "citologico" not in celular
    assert "casa" not in nlp.expand_synonyms(["caja"])
    assert {"camion", "transporte"} <= nlp.expand_synonyms(["camion"])


def test_autocompletado_prioriza_prefijo_frecuente_y_tolera_erratas():
    docs = ["Samsung Galaxy S24 nuevo", "Samsung A54", "Toyota Hilux 4x4"]
    assert nlp.autocomplete("sams", docs)[0] == "samsung"
    assert "samsung" in nlp.autocomplete("samsumg", docs)


def test_prefijo_valido_no_se_sustituye_por_una_errata():
    suggestions = ["samsung galaxy s24", "samsung a54"]
    corrected = _guard_autocomplete_correction("sams", "sans", suggestions)
    assert corrected == "sams"
    assert "sans" not in suggestions


def test_marca_escrita_en_necesidad_se_considera_aunque_no_este_estructurada():
    need = {"module": "compra_venta", "title": "Necesito Samsung Galaxy",
            "category": "Teléfonos y accesorios", "city": "Bata", "budget_max": 400000}
    base = {"module": "compra_venta", "category": "Teléfonos y accesorios",
            "price": 350000, "city": "Bata", "status": "activa", "sold": False,
            "is_part": False, "tags": ["celular"], "description": "Teléfono móvil nuevo"}
    samsung = dict(base, id=1, title="Samsung Galaxy S24 nuevo",
                   brand="samsung", model="galaxy s24")
    apple = dict(base, id=2, title="iPhone 15 nuevo", brand="apple", model="iphone 15")
    assert matching.compatibility_score(need, samsung)[0] > matching.compatibility_score(need, apple)[0]


def test_vehiculos_completos_preceden_a_piezas_tras_fusion_de_rankings():
    rows = [{"id": 1, "is_part": True}, {"id": 2, "is_part": False}, {"id": 3, "is_part": True}]
    assert [r["id"] for r in _enforce_vehicle_part_separation(rows, "busco coche")] == [2, 1, 3]
    assert [r["id"] for r in _enforce_vehicle_part_separation(rows, "busco piezas de coche")] == [1, 2, 3]


def test_cuota_semanal_utc_no_rompe_en_medianoche_de_guinea():
    monday_malabo = datetime(2026, 12, 14, 0, 30, tzinfo=plans.MALABO_TZ)
    week_start_utc = plans.week_window_start(monday_malabo).astimezone(timezone.utc)
    created_at_utc = datetime(2026, 12, 13, 23, 32, tzinfo=timezone.utc)
    assert created_at_utc >= week_start_utc
    assert week_start_utc.isoformat() == "2026-12-13T23:00:00+00:00"


def test_cabeceras_de_seguridad_basicas():
    headers = TestClient(app).get("/api/health").headers
    assert headers.get("x-content-type-options") == "nosniff"
    assert headers.get("x-frame-options") == "SAMEORIGIN"
    assert headers.get("referrer-policy") == "strict-origin-when-cross-origin"



def test_cuota_ia_expone_proximo_reinicio_en_hora_de_guinea():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.core import guinea_next_reset

    reset = datetime.fromisoformat(guinea_next_reset())
    assert reset.tzinfo is not None
    assert reset.hour == 0 and reset.minute == 0
    assert reset.utcoffset().total_seconds() == 3600



def test_notificacion_de_coincidencia_duplicada_se_omite():
    from fastapi.testclient import TestClient
    from app import db
    from app.core import notify

    client = TestClient(app)
    reg = client.post("/api/auth/register", json={
        "email": "zip-notify-regression@vimarket.test",
        "password": "secret123", "name": "ZIP test", "city": "Bata"
    })
    if reg.status_code == 200:
        user_id = reg.json()["user"]["id"]
    else:
        login = client.post("/api/auth/login", json={
            "email": "zip-notify-regression@vimarket.test", "password": "secret123"
        })
        user_id = login.json()["user"]["id"]
    from uuid import uuid4
    title, body = "Nueva coincidencia ZIP " + uuid4().hex, "Oferta compatible"
    before = db.query_one("SELECT COUNT(*) AS n FROM notifications WHERE user_id = ? AND type = ? AND title = ? AND body = ?",
                          (user_id, "nueva_coincidencia", title, body))["n"]
    notify(user_id, "nueva_coincidencia", title, body)
    notify(user_id, "nueva_coincidencia", title, body)
    after = db.query_one("SELECT COUNT(*) AS n FROM notifications WHERE user_id = ? AND type = ? AND title = ? AND body = ?",
                         (user_id, "nueva_coincidencia", title, body))["n"]
    assert after - before == 1
