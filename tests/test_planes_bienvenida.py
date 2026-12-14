"""Pruebas de los PLANES DE SUSCRIPCIÓN y del SALDO DE BIENVENIDA (decisiones
comerciales aprobadas).

- Planes exactos en MAIN: Básica gratis, Premium 2.500/25.000, Business
  10.000/150.000, Empresarial 50.000/400.000 FCFA; límites de la matriz
  aprobada (activas, nuevas/semana, fotos, Tiendas, promociones gratuitas
  semanales: Básica 1, Premium 2, Business 4, EMPRESARIAL 10).
- Saldo de bienvenida: 50.000 FCFA al crear la PRIMERA Tienda con un plan
  elegido, CADUCA A LOS 30 DÍAS (una sola vez por cuenta; el registro no
  concede saldo): los cargos consumen PRIMERO el tramo de bienvenida (solo
  caduca lo sin usar), el barrido diario lo descuenta exactamente y de forma
  idempotente, y la autenticación también lo caduca de forma perezosa.
"""
import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("VIMARKET_DB", "/tmp/vimarket_test.db")
os.environ["VIMARKET_INDEX"] = os.environ.get("VIMARKET_INDEX") or tempfile.mkdtemp(prefix="vimarket_whoosh_planes_")

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app import db  # noqa: E402
from app.seed import seed  # noqa: E402
from app.engine import catalog, monetization, plans  # noqa: E402
from app import jobs  # noqa: E402

db.init_db()
seed()
client = TestClient(app)

PG_URL = os.environ.get("VIMARKET_DATABASE_URL_TEST", "")


def _reset_como_registro(uid):
    """Deja al usuario en el estado EXACTO de un registro fresco.

    PostgreSQL conserva el estado entre ejecuciones (los emails son UNIQUE y la
    BD de servidor no se borra), asi que si el email ya existe de una corrida
    anterior se hace login y se restauran plan/saldo/bienvenida/vigencia, se
    eliminan sus Tiendas y se limpia su historial para que cada prueba arranque
    determinista.
    """
    db.execute(
        "UPDATE users SET plan = 'sin_tienda', plan_period = NULL, plan_expires = NULL, "
        "balance = 0, normal_balance = 0, welcome_balance = 0, welcome_expires_at = NULL, "
        "welcome_granted = 0, welcome_accepted = 0, enterprise_bonus_balance = 0, "
        "enterprise_bonus_expires_at = NULL, enterprise_bonus_granted = 0, "
        "welcome_offer_limit_type = NULL, welcome_offer_expires_at = NULL WHERE id = ?", (uid,))
    db.execute("DELETE FROM transactions WHERE user_id = ?", (uid,))
    db.execute("DELETE FROM events WHERE user_id = ? AND event_type = 'welcome_eligibility'", (uid,))
    db.execute("DELETE FROM shops WHERE owner_id = ?", (uid,))


def _register(email):
    r = client.post("/api/auth/register", json={"email": email, "password": "secret1",
                                                "name": "P", "city": "Bata"})
    j = r.json()
    if j.get("token") is None:
        # Email ya registrado en una ejecucion anterior (PG persistente):
        # login y reset al estado de registro fresco.
        j = client.post("/api/auth/login", json={"email": email, "password": "secret1"}).json()
        _reset_como_registro(j["user"]["id"])
    return j


def _h(email):
    return {"Authorization": "Bearer " + _register(email)["token"]}


# ----------------------------------------------------------------- Planes exactos
def test_planes_exactos_en_main():
    p = plans.plan_summary()
    por_clave = {x["key"]: x for x in p}
    assert set(por_clave) == {"basica", "premium", "business", "empresarial"}, \
        "Sin Tienda es modalidad, nunca aparece como suscripción"
    # Precios aprobados
    assert por_clave["basica"]["price_monthly"] == 0 and por_clave["basica"]["price_annual"] == 0
    assert por_clave["premium"]["price_monthly"] == 2500 and por_clave["premium"]["price_annual"] == 25000
    assert por_clave["business"]["price_monthly"] == 10000 and por_clave["business"]["price_annual"] == 150000
    assert por_clave["empresarial"]["price_monthly"] == 50000 and por_clave["empresarial"]["price_annual"] == 400000
    # Matriz de límites aprobada
    assert (por_clave["basica"]["active_listings"], por_clave["basica"]["new_listings_per_week"],
            por_clave["basica"]["photos_per_listing"], por_clave["basica"]["shops"]) == (8, 5, 2, 1)
    assert (por_clave["premium"]["active_listings"], por_clave["premium"]["new_listings_per_week"],
            por_clave["premium"]["photos_per_listing"], por_clave["premium"]["shops"]) == (30, 15, 5, 1)
    assert (por_clave["business"]["active_listings"], por_clave["business"]["new_listings_per_week"],
            por_clave["business"]["photos_per_listing"], por_clave["business"]["shops"]) == (50, 25, 8, 2)
    assert por_clave["empresarial"]["active_listings"] is None
    assert por_clave["empresarial"]["new_listings_per_week"] is None
    assert (por_clave["empresarial"]["photos_per_listing"], por_clave["empresarial"]["shops"],
            por_clave["empresarial"]["shops_max_per_module"]) == (20, 4, 2)
    # Promociones gratuitas semanales (DECISIÓN APROBADA: Empresarial = 10)
    assert por_clave["basica"]["promotions_free_per_week"] == 1
    assert por_clave["premium"]["promotions_free_per_week"] == 2
    assert por_clave["business"]["promotions_free_per_week"] == 4
    assert por_clave["empresarial"]["promotions_free_per_week"] == 10
    # Inteligencia de mercado por plan
    assert por_clave["premium"]["market_intelligence"] == "basica"
    assert por_clave["business"]["market_intelligence"] == "avanzada"
    assert por_clave["empresarial"]["market_intelligence"] == "empresarial"
    # El catálogo público expone lo mismo
    cat = client.get("/api/catalog").json()
    pub = {x["key"]: x for x in cat["plans"]}
    assert pub["empresarial"]["promotions_free_per_week"] == 10
    # Cuotas de IA por módulo (independientes del plan)
    assert catalog.AI_SEARCH_DAILY_QUOTA == {"compra_venta": 10, "vehiculos": 10,
                                             "viviendas_terrenos": 20, "servicios": 20}


def test_promocion_gratis_empresarial_limite_diez():
    """Un usuario Empresarial agota sus 10 promociones gratuitas y la 11ª es de pago."""
    r = _register("emp10_p@x.gq")
    uid = r["user"]["id"]
    # Tienda + activar Empresarial directamente en BD (la activación de pago se
    # prueba en el flujo de pagos; aquí verificamos la CUOTA del plan)
    db.execute("UPDATE users SET plan = 'empresarial', plan_expires = ? WHERE id = ?",
               ((datetime.now(timezone.utc) + timedelta(days=30)).isoformat(), uid))
    db.execute("INSERT INTO shops (owner_id, name, module, description, created_at) "
               "VALUES (?,?,?,?,?)",
               (uid, "Tienda E10", "compra_venta", "tienda", db.now_iso()))
    assert plans.free_promotions_per_week({"plan": "empresarial"}, True) == 10
    check = plans.check_promotion({"plan": "empresarial"}, 10, True, 10)
    assert check["allowed"] and not check["free"], "las 10 gratuitas ya están agotadas: la siguiente es de pago"
    check0 = plans.check_promotion({"plan": "empresarial"}, 10, True, 9)
    assert check0["free"], "con 9 usadas todavía queda cuota gratuita"


def _make_welcome_eligible(headers):
    """Registra elegibilidad al intentar publicar y superar el límite Sin Tienda."""
    response = client.post("/api/listings", headers=headers, json={
        "module": "compra_venta", "category": "Hogar", "listing_type": "venta",
        "title": "Exceso de fotos", "description": "prueba", "price": 1000, "city": "Bata",
        "brand": "Genérica", "condition": "Nuevo",
        "attributes": {"almacenamiento": "128 GB", "ram": "8 GB", "procesador": "x"},
        "photos": ["a.jpg", "b.jpg", "c.jpg"],
    })
    assert response.status_code == 400 and response.json()["detail"]["code"] == "NO_SHOP_LIMIT"


def _con_tienda(email, plan="basica"):
    """Usuario que alcanza el límite, acepta la oferta y crea su primera Tienda."""
    r = _register(email)
    h = {"Authorization": "Bearer " + r["token"]}
    uid = r["user"]["id"]
    _make_welcome_eligible(h)
    accepted = client.post("/api/wallet/welcome/accept", headers=h, json={})
    assert accepted.status_code == 200, accepted.text
    db.execute("UPDATE users SET plan = ?, plan_expires = ? WHERE id = ?",
               (plan, (datetime.now(timezone.utc) + timedelta(days=30)).isoformat(), uid))
    rc = client.post("/api/shops", headers=h,
                     json={"name": "Tienda " + email.split("@")[0], "module": "compra_venta",
                           "description": "tienda de prueba"})
    assert rc.status_code == 200, rc.text
    return {"token": r["token"], "uid": uid, "user": r["user"], "headers": h}


# ----------------------------------------------------------------- Saldo de bienvenida
def test_bienvenida_50k_al_crear_primera_tienda():
    """DECISIÓN APROBADA: los 50.000 FCFA se conceden al crear la primera Tienda
    con un plan elegido (no al registrarse ni por visualizar los planes)."""
    r = _register("wb_reg_p@x.gq")
    u = r["user"]
    assert u["balance"] == 0 and u["welcome_balance"] == 0, \
        "el registro NO concede saldo: hace falta aceptación explícita"
    w = _con_tienda("wb_reg_p@x.gq")
    fila = db.query_one("SELECT balance, welcome_balance, welcome_expires_at, welcome_granted, welcome_accepted "
                        "FROM users WHERE id = ?", (w["uid"],))
    assert fila["balance"] == catalog.WELCOME_BALANCE == 50000
    assert fila["welcome_balance"] == 50000, "el tramo de bienvenida está íntegro"
    assert fila["welcome_granted"] == 1 and fila["welcome_accepted"] == 1
    assert fila["welcome_expires_at"], "el usuario ve CUÁNDO caduca su saldo de bienvenida"
    expira = datetime.fromisoformat(fila["welcome_expires_at"].replace("Z", "+00:00"))
    dias = (expira - datetime.now(timezone.utc)).total_seconds() / 86400
    assert 28 <= dias <= 31, f"caducidad a UN MES (quedan {dias:.1f} días)"
    trans = db.query_one("SELECT amount, concept FROM transactions WHERE user_id = ? "
                         "AND length(replace(lower(concept), 'bienvenida', '')) < length(lower(concept))", (w["uid"],))
    assert trans and trans["amount"] == 50000, "la concesión queda registrada en el historial"


def test_bienvenida_solo_una_vez_por_cuenta():
    """Borrar la Tienda y crear otra NO vuelve a conceder el saldo (no hay
    reinicios indebidos), y un usuario Sin Tienda no puede crear Tienda."""
    w = _con_tienda("wb_once_p@x.gq")
    # Borrar la Tienda y recrear: welcome_granted impide la doble concesión
    db.execute("DELETE FROM shops WHERE owner_id = ?", (w["uid"],))
    rc = client.post("/api/shops", headers=w["headers"],
                     json={"name": "Tienda recreada", "module": "compra_venta",
                           "description": "segunda vez"})
    assert rc.status_code == 200, rc.text
    fila = db.query_one("SELECT balance, welcome_balance FROM users WHERE id = ?", (w["uid"],))
    assert fila["balance"] == 50000 and fila["welcome_balance"] == 50000, \
        "NO se concede el saldo una segunda vez"
    # Sin plan activo (Sin Tienda) no se puede crear Tienda ni recibir saldo
    r2 = _register("wb_sinplan_p@x.gq")
    h2 = {"Authorization": "Bearer " + r2["token"]}
    rs = client.post("/api/shops", headers=h2,
                     json={"name": "Sin plan", "module": "compra_venta", "description": "x"})
    assert rs.status_code == 400, "Sin Tienda no puede crear Tienda"
    assert db.query_one("SELECT balance FROM users WHERE id = ?",
                        (r2["user"]["id"],))["balance"] == 0


def test_cargos_consumen_primero_el_bienvenida():
    """El cobro consume primero el tramo de bienvenida: solo caduca lo sin usar."""
    w = _con_tienda("wb_charge_p@x.gq")
    h = w["headers"]
    uid = w["uid"]
    # Suscripción Premium con saldo: 2.500 FCFA salen del tramo de bienvenida
    rc = client.post("/api/subscription", headers=h, json={"plan": "premium", "period": "mensual"})
    assert rc.status_code == 200, rc.text
    fila = db.query_one("SELECT balance, welcome_balance FROM users WHERE id = ?", (uid,))
    assert fila["balance"] == 47500 and fila["welcome_balance"] == 47500
    # Segundo cargo (promoción de pago simulada con charge directo): sigue bajando el bienvenida
    user_mut = dict(db.query_one("SELECT * FROM users WHERE id = ?", (uid,)))
    res = monetization.charge(user_mut, 1000, "Promoción test", [], promo_eligible=True,
                              operation_type="publication_promotion")
    assert res["ok"] and user_mut["welcome_balance"] == 46500 and user_mut["balance"] == 46500


def test_caducidad_barrido_diario_idempotente():
    """A los 30 días expira lo SIN USAR: exactamente el tramo restante, una sola vez."""
    r = _register("wb_exp_p@x.gq")
    uid = r["user"]["id"]
    # Usuario que YA recibió el bienvenida y gastó 1.000: quedan 49.000 por caducar
    db.execute("UPDATE users SET balance = 49000, welcome_balance = 49000, welcome_granted = 1, "
               "welcome_expires_at = ? WHERE id = ?",
               ((datetime.now(timezone.utc) - timedelta(days=1)).isoformat(), uid))
    res = jobs.run_job("caducidad", jobs.expiry_cycle)
    assert res.get("ok", True)
    fila = db.query_one("SELECT balance, welcome_balance FROM users WHERE id = ?", (uid,))
    assert fila["balance"] == 0 and fila["welcome_balance"] == 0, "lo sin usar caduca entero"
    trans = db.query_one("SELECT amount FROM transactions WHERE user_id = ? AND length(replace(lower(concept), 'bienvenida', '')) < length(lower(concept))",
                         (uid,))
    assert trans and trans["amount"] == -49000, "la caducidad queda registrada en el historial"
    # IDEMPOTENTE: re-ejecutar el barrido no descuenta de nuevo
    n_antes = db.query_one("SELECT COUNT(*) AS c FROM transactions WHERE user_id = ? AND length(replace(lower(concept), 'bienvenida', '')) < length(lower(concept))",
                           (uid,))["c"]
    jobs.run_job("caducidad", jobs.expiry_cycle)
    fila2 = db.query_one("SELECT balance, welcome_balance FROM users WHERE id = ?", (uid,))
    assert fila2["balance"] == 0 and fila2["welcome_balance"] == 0
    assert db.query_one("SELECT COUNT(*) AS c FROM transactions WHERE user_id = ? AND length(replace(lower(concept), 'bienvenida', '')) < length(lower(concept))",
                        (uid,))["c"] == n_antes
    # saldo NO bienvenida nunca se toca: recarga confirmada previa permanece
    db.execute("UPDATE users SET balance = 3000 WHERE id = ?", (uid,))
    jobs.run_job("caducidad", jobs.expiry_cycle)
    assert db.query_one("SELECT balance FROM users WHERE id = ?", (uid,))["balance"] == 3000


def test_caducidad_perezosa_al_autenticarse():
    """Además del barrido diario, al autenticarse el bienvenida vencido caduca."""
    r = _register("wb_lazy_p@x.gq")
    email = r["user"]["email"]
    uid = r["user"]["id"]
    # Usuario que recibió el bienvenida y dejó vencer el mes sin usar nada
    db.execute("UPDATE users SET balance = 50000, welcome_balance = 50000, welcome_granted = 1, "
               "welcome_expires_at = ? WHERE id = ?",
               ((datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(), uid))
    rl = client.post("/api/auth/login", json={"email": email, "password": "secret1"}).json()
    assert rl["user"]["balance"] == 0 and rl["user"]["welcome_balance"] == 0
    fila = db.query_one("SELECT balance, welcome_balance FROM users WHERE id = ?", (uid,))
    assert fila["balance"] == 0 and fila["welcome_balance"] == 0, "persistido en BD"


def test_bienvenida_no_reaparece_ni_caduca_dos_veces():
    """Un saldo posterior (recarga confirmada) NO se ve afectado por la caducidad
    del bienvenida, y un usuario sin tramo de bienvenida nunca recibe descuentos."""
    r = _register("wb_nore_p@x.gq")
    uid = r["user"]["id"]
    # bienvenida ya concedida y consumida por cargos; saldo normal de 20.000 (recarga)
    db.execute("UPDATE users SET balance = 20000, welcome_balance = 0, welcome_granted = 1, "
               "welcome_expires_at = ? WHERE id = ?",
               ((datetime.now(timezone.utc) - timedelta(days=1)).isoformat(), uid))
    jobs.run_job("caducidad", jobs.expiry_cycle)
    assert db.query_one("SELECT balance FROM users WHERE id = ?", (uid,))["balance"] == 20000
    u = db.query_one("SELECT * FROM users WHERE id = ?", (uid,))
    assert monetization.apply_welcome_expiry(dict(u)) == 0



def test_saldo_promocional_no_paga_suscripcion_anual_ni_servicio_largo():
    user = {"id": 9991, "balance": 50000, "welcome_balance": 50000,
            "welcome_expires_at": (datetime.now(timezone.utc) + timedelta(days=20)).isoformat()}
    ledger = []
    annual = monetization.charge(user, 25000, "Suscripción Premium (anual)", ledger,
                                 promo_eligible=False)
    assert not annual["ok"]
    assert user["balance"] == 50000 and user["welcome_balance"] == 50000
    long_banner = monetization.contract_banner(
        user, "inicio", None, "https://example.test/banner", 5, ledger)
    assert not long_banner["ok"]
    assert user["balance"] == 50000 and user["welcome_balance"] == 50000
    assert ledger == []


def test_bonificacion_empresarial_solo_tras_gastar_50k_y_una_vez():
    future = (datetime.now(timezone.utc) + timedelta(days=20)).isoformat()
    user = {"id": 9992, "plan": "empresarial",
            "plan_expires": (datetime.now(timezone.utc) + timedelta(days=90)).isoformat(),
            "balance": 0, "welcome_balance": 0, "welcome_granted": 1,
            "welcome_expires_at": future, "enterprise_bonus_granted": 0,
            "enterprise_bonus_balance": 0}
    ledger = []
    assert monetization.maybe_grant_enterprise_bonus(user, ledger) == 15000
    assert user["balance"] == 15000 and user["enterprise_bonus_balance"] == 15000
    assert monetization.maybe_grant_enterprise_bonus(user, ledger) == 0
    assert len(ledger) == 1
    expired = dict(user, enterprise_bonus_balance=0, welcome_expires_at=
                   (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
                   enterprise_bonus_granted=0)
    assert monetization.maybe_grant_enterprise_bonus(expired, []) == 0


def test_bonificacion_empresarial_persistida_con_vencimiento_e_idempotencia():
    registered = _register("enterprise_history@x.gq")
    uid = registered["user"]["id"]
    future = (datetime.now(timezone.utc) + timedelta(days=20)).isoformat()
    db.execute(
        "UPDATE users SET balance = 1000000, normal_balance = 1000000, "
        "welcome_balance = 0, welcome_granted = 1, welcome_accepted = 1, "
        "welcome_expires_at = ?, enterprise_bonus_granted = 0, "
        "enterprise_bonus_balance = 0 WHERE id = ?", (future, uid))
    headers = {"Authorization": "Bearer " + registered["token"],
               "Idempotency-Key": "enterprise-plan-once"}
    response = client.post("/api/subscription", headers=headers,
                           json={"plan": "empresarial", "period": "mensual"})
    assert response.status_code == 200, response.text
    bonus_trigger = client.post(
        "/api/banners", headers={"Authorization": headers["Authorization"],
                                "Idempotency-Key": "enterprise-bonus-trigger"},
        json={"space": "inicio", "content_url": "https://example.test/banner",
              "title": "Campaña", "weeks": 1})
    assert bonus_trigger.status_code == 200, bonus_trigger.text
    bonus = db.query_one(
        "SELECT * FROM transactions WHERE user_id = ? AND kind = 'bonificacion_empresarial'",
        (uid,))
    assert bonus
    assert bonus["amount"] == 15000
    assert bonus["balance_before"] + 15000 == bonus["balance_after"]
    assert bonus["expires_at"] and bonus["origin"] == "banner"
    assert bonus["operation_id"] == f"enterprise-bonus:{uid}"
    repeat = client.post("/api/subscription", headers=headers,
                         json={"plan": "empresarial", "period": "mensual"})
    assert repeat.status_code == 200 and repeat.json()["already_applied"] is True
    assert db.query_one(
        "SELECT COUNT(*) AS c FROM transactions WHERE user_id = ? "
        "AND kind = 'bonificacion_empresarial'", (uid,))["c"] == 1
    conflict = client.post("/api/subscription", headers=headers,
                           json={"plan": "premium", "period": "mensual"})
    assert conflict.status_code == 409



def test_caducidad_de_un_tramo_no_elimina_el_otro():
    r = _register("wb_independent_expiry@x.gq")
    uid = r["user"]["id"]
    now = datetime.now(timezone.utc)
    db.execute(
        "UPDATE users SET balance = 17000, welcome_balance = 2000, "
        "welcome_expires_at = ?, enterprise_bonus_balance = 15000, "
        "enterprise_bonus_expires_at = ? WHERE id = ?",
        ((now - timedelta(days=1)).isoformat(),
         (now + timedelta(days=10)).isoformat(), uid))
    jobs.run_job("caducidad", jobs.expiry_cycle)
    row = db.query_one(
        "SELECT balance, welcome_balance, enterprise_bonus_balance FROM users WHERE id = ?",
        (uid,))
    assert row["balance"] == 15000
    assert row["welcome_balance"] == 0
    assert row["enterprise_bonus_balance"] == 15000


def test_wallet_expira_tramos_sin_doble_contabilidad():
    now = datetime.now(timezone.utc)
    due = (now - timedelta(seconds=2)).isoformat()
    later = (now + timedelta(days=2)).isoformat()
    user = {
        "id": 9200, "balance": 17000, "normal_balance": 0,
        "welcome_balance": 2000, "welcome_expires_at": due,
        "enterprise_bonus_balance": 15000, "enterprise_bonus_expires_at": later,
    }
    assert monetization.apply_welcome_expiry(user) == 2000
    assert (user["balance"], user["welcome_balance"], user["enterprise_bonus_balance"]) == (
        15000, 0, 15000)
    assert monetization.apply_welcome_expiry(user) == 0

    user = {
        "id": 9201, "balance": 17000, "normal_balance": 3000,
        "welcome_balance": 2000, "welcome_expires_at": due,
        "enterprise_bonus_balance": 12000,
        "enterprise_bonus_expires_at": later,
    }
    assert monetization.apply_welcome_expiry(user) == 2000
    assert (user["balance"], user["normal_balance"], user["enterprise_bonus_balance"]) == (
        15000, 3000, 12000)

    user = {
        "id": 9202, "balance": 17000, "normal_balance": 0,
        "welcome_balance": 2000, "welcome_expires_at": later,
        "enterprise_bonus_balance": 15000, "enterprise_bonus_expires_at": due,
    }
    assert monetization.apply_welcome_expiry(user) == 15000
    assert (user["balance"], user["welcome_balance"], user["enterprise_bonus_balance"]) == (
        2000, 2000, 0)

    user = {
        "id": 9203, "balance": 17000, "normal_balance": 0,
        "welcome_balance": 2000, "welcome_expires_at": due,
        "enterprise_bonus_balance": 15000, "enterprise_bonus_expires_at": due,
    }
    assert monetization.apply_welcome_expiry(user) == 17000
    assert user["balance"] == user["welcome_balance"] == user["enterprise_bonus_balance"] == 0


def test_wallet_historico_inconsistente_no_minta_al_caducar():
    user = {
        "id": 9204, "balance": 10000, "normal_balance": 0,
        "welcome_balance": 2000,
        "welcome_expires_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
        "enterprise_bonus_balance": 15000,
        "enterprise_bonus_expires_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
    }
    assert monetization.apply_welcome_expiry(user) == 2000
    assert user["balance"] == user["enterprise_bonus_balance"] == 8000
    assert user["normal_balance"] == user["welcome_balance"] == 0


def test_saldo_promocional_exige_tipo_explicito_y_clave_idempotente_es_alcanzada():
    user = {
        "id": 9205, "balance": 50000, "normal_balance": 0,
        "welcome_balance": 50000,
        "welcome_expires_at": (datetime.now(timezone.utc) + timedelta(days=10)).isoformat(),
        "enterprise_bonus_balance": 0,
    }
    result = monetization.charge(user, 1000, "Cargo sin tipo", [], promo_eligible=True)
    assert result["ok"] is False
    assert user["balance"] == 50000 and user["welcome_balance"] == 50000

    first = monetization.operation_identity(1, "banner", "same-key", {"weeks": 1})
    retry = monetization.operation_identity(1, "banner", "same-key", {"weeks": 1})
    different = monetization.operation_identity(1, "banner", "same-key", {"weeks": 2})
    other_user = monetization.operation_identity(2, "banner", "same-key", {"weeks": 1})
    assert first[0] == retry[0] and first[1] == retry[1]
    assert first[0] == different[0] and first[1] != different[1]
    assert first[0] != other_user[0]


def test_plan_expirado_aplica_limites_sin_tienda():
    expired = {
        "plan": "empresarial",
        "plan_expires": (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(),
    }
    assert plans.effective_plan(expired)["shops"] == plans.SIN_TIENDA["shops"]
    assert plans.intelligence_level(expired) == plans.SIN_TIENDA["market_intelligence"]


def test_limites_sin_tienda_responden_estructurados():
    r = _register("limit_structured@x.gq")
    h = {"Authorization": "Bearer " + r["token"]}
    resp = client.post("/api/listings", headers=h, json={
        "module": "compra_venta", "category": "Hogar",
        "listing_type": "venta", "title": "Exceso de fotos",
        "description": "prueba", "price": 1000, "city": "Bata",
        "brand": "Genérica", "condition": "Nuevo",
        "photos": ["a.jpg", "b.jpg", "c.jpg"],
    })
    assert resp.status_code == 400
    detail = resp.json()["detail"]
    assert detail["code"] == "NO_SHOP_LIMIT"
    assert detail["limit_type"] == "photos_per_listing"
    assert detail["promotion"]["amount"] == 50000


def test_aceptacion_bono_es_idempotente_y_separa_saldos():
    r = _register("limit_accept_concurrency@x.gq")
    h = {"Authorization": "Bearer " + r["token"]}
    denied = client.post("/api/wallet/welcome/accept", headers=h, json={})
    assert denied.status_code == 403 and "alcanzar un límite" in denied.text
    _make_welcome_eligible(h)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(
            lambda _: client.post("/api/wallet/welcome/accept", headers=h, json={}),
            range(2)))
    assert all(response.status_code == 200 for response in responses)
    row = db.query_one(
        "SELECT balance, normal_balance, welcome_balance, welcome_granted, welcome_accepted "
        "FROM users WHERE id = ?", (r["user"]["id"],))
    assert row["welcome_granted"] == 1 and row["welcome_accepted"] == 1
    assert row["balance"] == 50000
    assert row["normal_balance"] == 0
    assert row["welcome_balance"] == 50000
    count = db.query_one(
        "SELECT COUNT(*) AS c FROM transactions WHERE user_id = ? "
        "AND kind = 'bonificacion_inicial'", (r["user"]["id"],))["c"]
    assert count == 1


def test_creacion_concurrente_de_tiendas_respeta_limite_del_plan():
    registered = _register("shop_limit_race@x.gq")
    uid = registered["user"]["id"]
    db.execute("UPDATE users SET plan = 'basica', plan_expires = ? WHERE id = ?",
               ((datetime.now(timezone.utc) + timedelta(days=30)).isoformat(), uid))
    headers = {"Authorization": "Bearer " + registered["token"]}
    payloads = [
        {"name": "Tienda concurrente A", "module": "compra_venta"},
        {"name": "Tienda concurrente B", "module": "vehiculos"},
    ]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(
            lambda payload: client.post("/api/shops", headers=headers, json=payload),
            payloads))
    assert sorted(response.status_code for response in responses) == [200, 400]
    assert db.query_one("SELECT COUNT(*) AS c FROM shops WHERE owner_id = ?", (uid,))["c"] == 1


def test_saldo_promocional_rechaza_uso_anual_y_servicio_largo():
    user = {"id": 9999, "balance": 50000, "normal_balance": 0,
            "welcome_balance": 50000,
            "welcome_expires_at": (datetime.now(timezone.utc) + timedelta(days=20)).isoformat(),
            "enterprise_bonus_balance": 0}
    annual = monetization.charge(
        user, 25000, "Suscripción Premium anual", [], promo_eligible=False)
    assert annual["ok"] is False
    assert "saldo promocional" in annual["reason"].lower()
    assert "no se ha cobrado nada" in annual["reason"].lower()
    banner = monetization.contract_banner(
        user, "inicio", None, "https://x.gq", 5, [])
    assert banner["ok"] is False or "mes" in banner.get("reason", "").lower()


def test_caducidad_perezosa_preserva_el_bono_empresarial_vigente():
    now = datetime.now(timezone.utc)
    user = {"id": 88001, "balance": 17000, "normal_balance": 0,
            "welcome_balance": 2000, "welcome_expires_at": (now - timedelta(days=1)).isoformat(),
            "enterprise_bonus_balance": 15000,
            "enterprise_bonus_expires_at": (now + timedelta(days=10)).isoformat()}
    assert monetization.apply_welcome_expiry(user) == 2000
    assert user["normal_balance"] == 0 and user["welcome_balance"] == 0
    assert user["enterprise_bonus_balance"] == 15000 and user["balance"] == 15000


def test_cargo_promocional_exige_tipo_de_operacion_explicito():
    now = datetime.now(timezone.utc)
    user = {"id": 88002, "balance": 50000, "normal_balance": 0,
            "welcome_balance": 50000, "welcome_expires_at": (now + timedelta(days=10)).isoformat()}
    result = monetization.charge(user, 1000, "Operación sin tipo", [], promo_eligible=True)
    assert result["ok"] is False and user["balance"] == 50000 and user["welcome_balance"] == 50000


def test_webp_requiere_firma_real_y_rechaza_wav_riff():
    from app.core import valid_image_magic
    assert valid_image_magic(b"RIFF\x24\x00\x00\x00WEBPVP8 ", "image/webp")
    assert not valid_image_magic(b"RIFF\x24\x00\x00\x00WAVEfmt ", "image/webp")
    assert valid_image_magic(bytes.fromhex("89504e470d0a1a0a") + b"...", "image/png")
    assert not valid_image_magic(b"\xff\xd8\xff\xe0", "image/png")


def test_subida_mayor_de_5mb_se_rechaza_antes_de_moderacion():
    r = _register("upload_limit_5mb@x.gq")
    h = {"Authorization": "Bearer " + r["token"]}
    oversized = b"x" * (5 * 1024 * 1024 + 1)
    response = client.post("/api/uploads", headers=h,
                           files={"file": ("oversized.webp", oversized, "image/webp")})
    assert response.status_code == 413


def test_bono_empresarial_queda_en_historial_al_agotarse_bienvenida_en_banner():
    r = _register("enterprise_bonus_history@x.gq")
    uid = r["user"]["id"]
    now = datetime.now(timezone.utc)
    db.execute(
        "UPDATE users SET plan = 'empresarial', plan_expires = ?, balance = 1000, normal_balance = 0, "
        "welcome_balance = 1000, welcome_expires_at = ?, welcome_granted = 1, welcome_accepted = 1, "
        "enterprise_bonus_balance = 0, enterprise_bonus_granted = 0 WHERE id = ?",
        ((now + timedelta(days=20)).isoformat(), (now + timedelta(days=20)).isoformat(), uid))
    response = client.post("/api/banners", headers={"Authorization": "Bearer " + r["token"]},
                           json={"space": "modulo", "module": "compra_venta",
                                 "content_url": "https://x.gq/banner.png", "title": "test", "weeks": 1})
    assert response.status_code == 200, response.text
    row = db.query_one("SELECT balance, enterprise_bonus_balance FROM users WHERE id = ?", (uid,))
    assert row["balance"] == 15000 and row["enterprise_bonus_balance"] == 15000
    tx = db.query_one("SELECT amount, kind FROM transactions WHERE user_id = ? AND kind = 'bonificacion_empresarial'",
                      (uid,))
    assert tx and tx["amount"] == 15000


def test_operacion_no_autorizada_pagada_con_saldo_normal_no_activa_bono_empresarial():
    now = datetime.now(timezone.utc)
    user = {"id": 88003, "plan": "empresarial",
            "plan_expires": (now + timedelta(days=20)).isoformat(),
            "balance": 1000, "normal_balance": 1000,
            "welcome_balance": 0,
            "welcome_expires_at": (now + timedelta(days=10)).isoformat(),
            "welcome_granted": 1, "enterprise_bonus_balance": 0,
            "enterprise_bonus_granted": 0}
    ledger = []
    result = monetization.charge(user, 1000, "Operación sin tipo", ledger, promo_eligible=True)
    assert result["ok"] is True and user["normal_balance"] == 0
    assert user["enterprise_bonus_balance"] == 0
    assert not any(int(entry.get("amount", 0)) > 0 for entry in ledger)
