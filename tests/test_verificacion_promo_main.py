"""Verificación de saldo promocional, concurrencia, atomicidad y seguridad."""
import threading
from contextlib import contextmanager
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import db, ratelimit
from app.main import app

db.init_db()


@pytest.fixture(autouse=True)
def _sin_limite_de_peticiones():
    ratelimit.reset()
    yield
    ratelimit.reset()


c = TestClient(app, raise_server_exceptions=False)
_n = [0]
BANNER = {"space": "modulo", "module": "compra_venta", "content_url": "https://x/y.png", "title": "t", "weeks": 1}


def _user(tag="v"):
    _n[0] += 1
    email = f"{tag}{_n[0]}-{uuid4().hex[:12]}@vp.gq"
    r = c.post("/api/auth/register", json={"email": email, "password": "secret1", "name": tag, "city": "Bata"})
    assert r.status_code == 200, r.text
    data = r.json()
    return {"Authorization": "Bearer " + data["token"]}, data["user"]


def _admin():
    h, u = _user("adm")
    db.execute("UPDATE users SET is_admin = 1 WHERE id = ?", (u["id"],))
    return h


def _credit(adm, uid, amount):
    r = c.post(f"/api/wallet/credit?amount={amount}&user_id={uid}", headers=adm)
    assert r.status_code == 200, r.text


def _bal(h):
    w = c.get("/api/wallet", headers=h)
    assert w.status_code == 200, w.text
    w = w.json()
    return w["balance"], w["normal_balance"], w["welcome_balance"], w["enterprise_bonus_balance"]


def _sub(h, plan, period="mensual"):
    return c.post("/api/subscription", json={"plan": plan, "period": period}, headers=h)


def test_registro_y_visualizacion_no_conceden_y_aceptar_concede_una_vez():
    h, _ = _user()
    assert _bal(h) == (0, 0, 0, 0)
    assert c.get("/api/plans").status_code == 200 and _bal(h)[0] == 0
    first = c.post("/api/wallet/welcome/accept", headers=h)
    second = c.post("/api/wallet/welcome/accept", headers=h)
    assert first.status_code == 200 and first.json()["balance"] == 50000
    assert second.status_code == 200 and second.json()["already_granted"] is True
    assert _bal(h) == (50000, 0, 50000, 0)


def test_aceptacion_concurrente_concede_una_sola_vez():
    h, u = _user()
    out = []
    ts = [threading.Thread(target=lambda: out.append(c.post("/api/wallet/welcome/accept", headers=h).status_code))
          for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(out) == 8 and all(code == 200 for code in out), out
    assert _bal(h) == (50000, 0, 50000, 0)
    n = db.query_one("SELECT COUNT(*) AS n FROM transactions WHERE user_id = ? AND amount = 50000", (u["id"],))
    assert n["n"] == 1


def test_planes_mensuales_con_bono_y_anual_solo_con_saldo_normal_con_mensaje_claro():
    adm = _admin()
    h, _ = _user()
    assert c.post("/api/wallet/welcome/accept", headers=h).status_code == 200
    assert _sub(h, "basica").status_code == 200 and _bal(h)[0] == 50000
    assert _sub(h, "premium").status_code == 200 and _bal(h)[2] == 47500

    h2, _ = _user()
    c.post("/api/wallet/welcome/accept", headers=h2)
    r = _sub(h2, "premium", "anual")
    assert r.status_code == 400 and "modalidad mensual" in str(r.json()["detail"])
    assert _bal(h2)[0] == 50000

    h3, u3 = _user()
    _credit(adm, u3["id"], 30000)
    assert _sub(h3, "premium", "anual").status_code == 200 and _bal(h3)[0] == 5000
    assert _sub(h3, "premium", "trimestral").status_code in (400, 422)


def test_bono_empresarial_condiciones_y_unica_concesion():
    adm = _admin()
    h, _ = _user()
    c.post("/api/wallet/welcome/accept", headers=h)
    assert _sub(h, "empresarial").status_code == 200
    assert _bal(h) == (15000, 0, 0, 15000)
    r = _sub(h, "premium")
    assert r.status_code == 400 and "herramientas" in str(r.json()["detail"])
    assert c.post("/api/banners", json=BANNER, headers=h).status_code == 200
    assert _bal(h)[3] == 14000
    _sub(h, "empresarial")
    assert _bal(h)[3] == 14000

    hb, _ = _user()
    c.post("/api/wallet/welcome/accept", headers=hb)
    _sub(hb, "business")
    assert _bal(hb)[3] == 0

    hs, us = _user()
    _credit(adm, us["id"], 50000)
    assert _sub(hs, "empresarial").status_code == 200
    assert _bal(hs)[3] == 0


def test_duracion_superior_a_un_mes_rechazada_con_bono_y_aceptada_con_saldo_normal():
    adm = _admin()
    h, _ = _user()
    c.post("/api/wallet/welcome/accept", headers=h)
    r = c.post("/api/banners", json={**BANNER, "weeks": 5}, headers=h)
    assert r.status_code == 400 and "un mes" in str(r.json()["detail"])
    assert _bal(h)[0] == 50000

    h2, u2 = _user()
    _credit(adm, u2["id"], 6000)
    assert c.post("/api/banners", json={**BANNER, "weeks": 5}, headers=h2).status_code == 200


def test_saldo_promocional_caducado_no_se_gasta_y_caduca_una_sola_vez():
    h, u = _user()
    c.post("/api/wallet/welcome/accept", headers=h)
    db.execute("UPDATE users SET welcome_expires_at = ? WHERE id = ?",
               ("2020-01-01T00:00:00+00:00", u["id"]))
    assert _bal(h)[0] == 0 and _bal(h)[0] == 0
    assert c.post("/api/banners", json=BANNER, headers=h).status_code == 400
    n = db.query_one("SELECT COUNT(*) AS n FROM transactions WHERE user_id = ? AND amount < 0 AND lower(concept) LIKE ?",
                     (u["id"], "%caduc%"))
    assert n["n"] <= 1


def test_doble_clic_no_duplica_servicio_ni_cobro():
    adm = _admin()
    h, u = _user()
    _credit(adm, u["id"], 5000)
    idem = f"k-{u['id']}-{uuid4().hex}"
    headers = {**h, "Idempotency-Key": idem}
    a = c.post("/api/banners", json=BANNER, headers=headers)
    b = c.post("/api/banners", json=BANNER, headers=headers)
    assert a.status_code == b.status_code == 200 and b.json().get("already_applied") is True
    n = db.query_one("SELECT COUNT(*) AS n FROM banners WHERE user_id = ?", (u["id"],))
    assert n["n"] == 1
    assert _bal(h)[1] == 4000


def test_fallo_al_crear_el_servicio_revierte_el_cobro(monkeypatch):
    adm = _admin()
    h, u = _user()
    _credit(adm, u["id"], 5000)
    original_atomic = db.atomic

    @contextmanager
    def atomic_con_fallo_de_banner():
        with original_atomic() as conn:
            class ConnProxy:
                def execute(self, sql, params=()):
                    if "INSERT INTO BANNERS" in sql.upper():
                        raise RuntimeError("fallo simulado")
                    return conn.execute(sql, params)

                def __getattr__(self, name):
                    return getattr(conn, name)

            yield ConnProxy()

    monkeypatch.setattr(db, "atomic", atomic_con_fallo_de_banner)
    r = c.post("/api/banners", json=BANNER, headers=h)
    assert r.status_code == 500
    assert _bal(h)[0] == 5000, "nunca se cobra sin entregar el servicio"


def test_seguridad_saldo_no_manipulable_ni_acceso_anonimo():
    h, u = _user()
    assert c.post("/api/wallet/welcome/accept").status_code == 401
    assert c.post(f"/api/wallet/credit?amount=1000&user_id={u['id']}", headers=h).status_code == 403
    assert c.get("/api/wallet").status_code == 401


def test_limites_sin_tienda_devuelven_codigo_estructurado():
    h, _ = _user()
    d = dict(module="compra_venta", category="Hogar", title="L", price=1000, city="Bata",
             brand="G", condition="Nuevo",
             attributes={"almacenamiento": "128 GB", "ram": "8 GB", "procesador": "x"},
             photos=["a", "b", "c"])
    r = c.post("/api/listings", json=d, headers=h)
    assert r.status_code == 400
    det = r.json()["detail"]
    assert det["code"] == "NO_SHOP_LIMIT"
    assert det["limit_type"] == "photos_per_listing"
    assert det["promotion"]["amount"] == 50000


def test_webp_exige_firma_real_y_subida_limitada():
    from app.core import valid_image_magic

    assert valid_image_magic(b"RIFF\\x24\\x00\\x00\\x00WEBPVP8 ", "image/webp") is True
    assert valid_image_magic(b"RIFF\\x24\\x00\\x00\\x00WAVEfmt ", "image/webp") is False
    assert valid_image_magic(b"\\x89PNG\\r\\n\\x1a\\n....", "image/png") is True
    assert valid_image_magic(b"\\xff\\xd8\\xff\\xe0", "image/png") is False

    h, _ = _user("upload")
    oversized = b"x" * (5 * 1024 * 1024 + 1)
    r = c.post("/api/uploads", headers=h,
               files={"file": ("limite.webp", oversized, "image/webp")})
    assert r.status_code == 413, r.text
