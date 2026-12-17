"""ViMarket — núcleo de la API: utilidades, auth, publicaciones, búsqueda
inteligente, Buscar con IA con cuotas, necesidades de compra y llamadas elegibles."""
from __future__ import annotations

import hashlib
import io
import json
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import os
from urllib.parse import unquote, urlsplit

from . import analytics_external, db, obs, ratelimit, sms, storage
from .engine import ai_search, analytics, catalog, demand as demand_engine, embedding_provider, intent as intent_engine, matching, ml, monetization, nlp, observability, opportunities, orama_client, plans, search_index, semantic, thesaurus, vector_store

app = FastAPI(title="ViMarket", version="1.0.0",
              description="Marketplace multivendedor de intermediación inteligente")

obs.setup_logging()
obs.init_sentry()
app.add_middleware(obs.RequestIDMiddleware)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    """Cabeceras básicas de seguridad; no se impone CSP porque la interfaz actual
    utiliza manejadores inline y requiere una política específica antes de activarla."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    """Limitador de peticiones local por IP (equivalente gratuito de
    @upstash/ratelimit): 240 peticiones por minuto y ventana."""
    ip = request.client.host if request.client else "local"
    if not ratelimit.allow(ip, limit=240, window_seconds=60):
        return JSONResponse(status_code=429, content={"detail": "Demasiadas peticiones. Espera un momento."})
    return await call_next(request)

STATIC_DIR = os.path.join(os.path.dirname(__file__), "..", "static")


def jd(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def _ensure_index(force: bool = False) -> None:
    """Sincroniza Whoosh y Orama con PostgreSQL.
    Detecta reinicios de Orama por discrepancia de documentos y permite un
    refresco completo programado para reparar índices con igual cardinalidad
    pero contenido obsoleto."""
    import logging
    logger = logging.getLogger("vimarket.search_index")
    try:
        rows = db.query("SELECT * FROM listings")
        active = [listing_dict(r) for r in rows if r["status"] == "activa"]
        if search_index.doc_count() != len(rows):
            search_index.rebuild([listing_dict(r) for r in rows])
        if orama_client.base_url():
            state = orama_client.status()
            if state["online"] and (
                force or not orama_client._indexed_once[0]
                or state.get("docs") != len(active)
            ):
                if orama_client.reindex(active):
                    orama_client._indexed_once[0] = True
                else:
                    logger.error("No se pudo reindexar Orama; la búsqueda seguirá con BM25 fallback.")
    except Exception:
        logger.exception("Error al sincronizar índices de búsqueda; se conserva el fallback disponible.")


def _hash_password(password: str, salt: str | None = None) -> str:
    """Hash de contraseña con scrypt (stdlib, KDF resistente a fuerza bruta,
    equivalente seguro a Argon2id sin dependencias externas): sal individual
    de 16 bytes, N=2^14, r=8, p=1."""
    salt = salt or secrets.token_hex(16)
    h = hashlib.scrypt(password.encode(), salt=salt.encode(), n=16384, r=8, p=1, dklen=32).hex()
    return f"scrypt${salt}${h}"


def _verify_password(password: str, stored: str) -> tuple[bool, str | None]:
    """Devuelve (valida, hash_actualizado). Migración compatible: los hashes
    SHA-256 antiguos se verifican y se re-hash con scrypt al iniciar sesión."""
    if stored.startswith("scrypt$"):
        try:
            _, salt, h = stored.split("$", 2)
        except ValueError:
            return False, None
        calc = hashlib.scrypt(password.encode(), salt=salt.encode(), n=16384, r=8, p=1, dklen=32).hex()
        return secrets.compare_digest(calc, h), None
    try:
        salt, h_old = stored.split("$", 1)
    except ValueError:
        return False, None
    if secrets.compare_digest(hashlib.sha256((salt + password).encode()).hexdigest(), h_old):
        return True, _hash_password(password)
    return False, None


def require_admin(request: Request) -> dict:
    u = require_user(request)
    if not u["is_admin"]:
        raise HTTPException(403, "Operación reservada a administradores de ViMarket.")
    return u


def _public_user(u: dict) -> dict:
    wallet = monetization.wallet_components(u)
    return {
        "id": u["id"], "email": u["email"], "name": u["name"], "phone": u["phone"],
        "phone_verified": bool(u["phone_verified"]), "user_type": u["user_type"],
        "city": u["city"], "plan": u["plan"], "plan_period": u["plan_period"],
        "plan_expires": u["plan_expires"], "balance": wallet["total"],
        "normal_balance": wallet["normal"],
        "welcome_balance": wallet["welcome_available"],
        "welcome_expires_at": u.get("welcome_expires_at"),
        "welcome_granted": bool(u.get("welcome_granted")),
        "welcome_accepted": bool(u.get("welcome_accepted")),
        "enterprise_bonus_balance": wallet["enterprise_available"],
        "enterprise_bonus_expires_at": u.get("enterprise_bonus_expires_at"),
        "enterprise_bonus_granted": bool(u.get("enterprise_bonus_granted")),
        "consent_opportunities": bool(u["consent_opportunities"]),
        "consent_campaigns": bool(u["consent_campaigns"]),
        "is_admin": bool(u["is_admin"]),
        "language": u.get("language", "es"),
    }


def current_user(request: Request) -> dict | None:
    authorization = request.headers.get("Authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer":
        return None
    token = token.strip()
    if not token:
        return None
    sess = db.query_one("SELECT * FROM sessions WHERE token = ?", (token,))
    if not sess:
        return None
    try:
        created = datetime.fromisoformat(sess["created_at"])
        if datetime.now(timezone.utc) - created > timedelta(hours=catalog.TOKEN_TTL_HOURS):
            db.execute("DELETE FROM sessions WHERE token = ?", (token,))
            return None
    except (ValueError, TypeError):
        db.execute("DELETE FROM sessions WHERE token = ?", (token,))
        return None
    return _caducar_bienvenida_si_vencido(
        db.query_one("SELECT * FROM users WHERE id = ?", (sess["user_id"],)))


def _caducar_bienvenida_si_vencido(u: dict | None) -> dict | None:
    """Caducidad PEREZOSA del saldo de bienvenida (DECISIÓN APROBADA): al
    autenticarse (login o cualquier petición con token), si el bienvenida ya
    venció, lo que quede SIN usar se descuenta, se persiste y queda registrado
    en el historial (además del barrido diario en expiry_cycle). Idempotente."""
    if not u:
        return u
    expirado = monetization.apply_welcome_expiry(u)
    if expirado:
        with db.atomic() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (u["id"],)).fetchone()
            if not row:
                return u
            fresh = dict(row)
            expired_amount = monetization.apply_welcome_expiry(fresh)
            if expired_amount:
                conn.execute(
                    "UPDATE users SET balance = ?, normal_balance = ?, welcome_balance = ?, "
                    "enterprise_bonus_balance = ? WHERE id = ?",
                    (fresh["balance"], fresh.get("normal_balance", 0),
                     fresh.get("welcome_balance", 0), fresh.get("enterprise_bonus_balance", 0),
                     u["id"]))
                conn.execute(
                    "INSERT INTO transactions (user_id, amount, concept, balance_after, "
                    "normal_after, welcome_after, enterprise_after, kind, ts) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    (u["id"], -expired_amount,
                     "Caducidad del saldo de bienvenida vencido (30 días)",
                     fresh["balance"], fresh.get("normal_balance", 0),
                     fresh.get("welcome_balance", 0),
                     fresh.get("enterprise_bonus_balance", 0),
                     "caducidad", db.now_iso()))
            u = fresh
    return u


def require_user(request: Request) -> dict:
    u = current_user(request)
    if not u:
        raise HTTPException(status_code=401, detail="Inicia sesión en ViMarket.")
    return u


def _all_events() -> list[dict]:
    return db.query("SELECT * FROM events ORDER BY ts DESC LIMIT 20000")


def log_event(user_id: int | None, event_type: str, target_type: str | None = None,
              target_id: int | None = None, module: str | None = None,
              category: str | None = None, meta: dict | None = None, session_id: str | None = None,
              conn=None):
    """Inserta un evento en la tabla events (outbox). Si se pasa `conn`
    (conexion de db.atomic()), el evento se escribe en la MISMA transacción que
    la operación de negocio: patrón Outbox transaccional (PROMPT 2 §3) — nunca
    una publicación guardada con su evento perdido (ni el inverso)."""
    sql = ("""INSERT INTO events (user_id, session_id, event_type, target_type, target_id, module, category, meta, ts)
           VALUES (?,?,?,?,?,?,?,?,?)""",
           (user_id, session_id, event_type, target_type, target_id, module, category,
            jd(meta or {}), db.now_iso()))
    if conn is not None:
        conn.execute(*sql)
    else:
        db.execute(*sql)
    analytics_external.track(event_type, user_id,
                             {"target_type": target_type, "target_id": target_id,
                              "module": module, "category": category, **(meta or {})})


def notify(user_id: int, ntype: str, title: str, body: str = ""):
    """Evita notificaciones repetidas de coincidencias/oportunidades y limita
    el volumen para proteger al usuario de avisos automáticos excesivos."""
    if "coincidencia" in ntype or "oportunidad" in ntype:
        since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        duplicate = db.query_one(
            "SELECT id FROM notifications WHERE user_id = ? AND type = ? AND title = ? AND body = ? "
            "AND created_at >= ?",
            (user_id, ntype, title, body, since))
        if duplicate:
            return
        sent = db.query_one(
            "SELECT COUNT(*) AS n FROM notifications WHERE user_id = ? AND created_at >= ? "
            "AND (type LIKE ? OR type LIKE ?)",
            (user_id, since, "%coincidencia%", "%oportunidad%"))
        if sent and sent["n"] >= 30:
            return
    db.execute(
        "INSERT INTO notifications (user_id, type, title, body, created_at) VALUES (?,?,?,?,?)",
        (user_id, ntype, title, body, db.now_iso()))


def _hot_deal(l: dict) -> bool:
    """Insignia 🔥 verificada por el sistema (no por lo que declara el vendedor):
    precio activo al menos un 15% por debajo de la media de su categoría."""
    try:
        if l.get("status") != "activa" or not l.get("price") or not l.get("category"):
            return False
        row = db.query_one(
            """SELECT AVG(price) AS avg FROM listings
               WHERE category = ? AND status = 'activa' AND sold = 0 AND price > 0""",
            (l["category"],))
        if not row or not row["avg"]:
            return False
        return float(l["price"]) <= 0.85 * float(row["avg"])
    except Exception:
        return False


def listing_dict(l: dict) -> dict:
    return {
        "id": l["id"], "owner_id": l["owner_id"], "shop_id": l.get("shop_id"),
        "module": l["module"], "category": l["category"], "listing_type": l["listing_type"],
        "title": l["title"], "description": l.get("description", ""), "price": l.get("price"),
        "currency": l.get("currency", "FCFA"), "city": l.get("city", ""), "photos": l.get("photos", []),
        "tags": l.get("tags", []), "attributes": l.get("attributes", {}),
        "brand": l.get("brand"), "model": l.get("model"), "condition": l.get("condition"),
        "is_part": bool(l.get("is_part")), "complete_vehicle": bool(l.get("complete_vehicle")),
        "status": l.get("status", "activa"), "sold": bool(l.get("sold")),
        "featured": bool(l.get("featured")), "promoted": bool(l.get("promoted")),
        "promoted_until": l.get("promoted_until"), "views": l.get("views", 0),
        "clicks": l.get("clicks", 0), "favorites_count": l.get("favorites_count", 0),
        "expires_at": l.get("expires_at"),
        "created_at": l.get("created_at"),
        "is_publicidad": bool(l.get("promoted")) or bool(l.get("featured")),
        "hot_deal": _hot_deal(l),
    }


def _validate_owned_photo_urls(user_id: int, photos: list[str]) -> None:
    """Solo admite URLs de objetos subidos y moderados por el mismo usuario."""
    for raw in photos or []:
        if not isinstance(raw, str) or not raw.strip():
            raise HTTPException(400, "La referencia de una fotografía no es válida.")
        parsed = urlsplit(raw.strip())
        path = unquote(parsed.path or "")
        key = None
        if path.startswith("/static/uploads/"):
            key = path[len("/static/uploads/"):]
            if "/" in key:
                key = None
        elif path.startswith("/api/files/uploads/"):
            key = "uploads/" + path[len("/api/files/uploads/"):]
        elif parsed.scheme == "https" and parsed.netloc:
            public_base = os.environ.get("VIMARKET_R2_PUBLIC_BASE", "").rstrip("/")
            expected = urlsplit(public_base) if public_base else None
            prefix = (expected.path.rstrip("/") + "/uploads/") if expected else ""
            if expected and parsed.netloc == expected.netloc and parsed.scheme == expected.scheme and path.startswith(prefix):
                key = "uploads/" + path[len(prefix):]
        if not key or key in ("", ".", "..") or ".." in key.split("/"):
            raise HTTPException(400, "La fotografía no pertenece al almacenamiento de ViMarket.")
        owned = db.query_one(
            "SELECT id FROM image_moderations WHERE user_id = ? AND storage_key = ? "
            "AND decision IN ('ok', 'revisar', 'sin_analisis') ORDER BY id DESC LIMIT 1",
            (user_id, key))
        if not owned:
            raise HTTPException(403, "No puedes utilizar una fotografía que no hayas subido y moderado desde tu cuenta.")


def need_dict(n: dict) -> dict:
    return {
        "id": n["id"], "owner_id": n["owner_id"], "module": n["module"], "category": n.get("category"),
        "any_category": bool(n.get("any_category")), "listing_type": n.get("listing_type", "venta"),
        "title": n["title"], "description": n.get("description", ""),
        "budget_max": n.get("budget_max"), "budget_min": n.get("budget_min"),
        "city": n.get("city"), "any_city": bool(n.get("any_city")),
        "brand": n.get("brand"), "model": n.get("model"), "condition": n.get("condition"),
        "tags": n.get("tags", []), "complete_vehicle": bool(n.get("complete_vehicle")),
        "status": n.get("status", "activa"), "search_signals": n.get("search_signals", 0),
        "views": n.get("views", 0), "wanted_offers": n.get("wanted_offers", 3),
        "demand_state": n.get("demand_state") or "pendiente_confirmacion",
        "demand_version": n.get("demand_version", 1),
        "expires_at": n.get("expires_at"),
        "created_at": n.get("created_at"),
    }


class Register(BaseModel):
    email: str
    password: str
    name: str
    phone: str = ""
    user_type: str = "particular"
    city: str = "Bata"
    language: str = "es"


class Login(BaseModel):
    email: str
    password: str


class VerifyPhone(BaseModel):
    code: str


class ListingCreate(BaseModel):
    module: str
    category: str
    listing_type: str = "venta"
    title: str
    description: str = ""
    price: float | None = None
    city: str = "Bata"
    photos: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    attributes: dict = Field(default_factory=dict)
    brand: str | None = None
    model: str | None = None
    condition: str | None = None
    shop_id: int | None = None


class ListingAction(BaseModel):
    action: str


class ListingUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    price: float | None = None
    city: str | None = None
    photos: list[str] | None = None
    tags: list[str] | None = None
    attributes: dict | None = None
    status: str | None = None


class NeedCreate(BaseModel):
    module: str
    title: str
    category: str | None = None
    any_category: bool = False
    listing_type: str = "venta"
    description: str = ""
    budget_max: float | None = None
    budget_min: float | None = None
    city: str | None = None
    any_city: bool = False
    brand: str | None = None
    model: str | None = None
    condition: str | None = None
    tags: list[str] = Field(default_factory=list)
    complete_vehicle: bool = False
    wanted_offers: int = 3
    vigencia_dias: int | None = 30   # vigencia de la necesidad (§5.1); None = sin caducidad


class ConsentUpdate(BaseModel):
    consent_opportunities: bool | None = None
    consent_campaigns: bool | None = None


class IntentConfirm(BaseModel):
    """Datos que el usuario puede revisar y corregir al confirmar una intención
    detectada (PROMPT 2 §4). Todo opcional: si no se envía, se conserva el dato
    pre-estructurado desde la señal. Se valida con las MISMAS reglas que el
    formulario (módulo, categoría, presupuesto)."""
    module: str | None = None
    title: str | None = None
    description: str | None = None
    category: str | None = None
    any_category: bool | None = None
    listing_type: str | None = None
    budget_max: float | None = None
    budget_min: float | None = None
    city: str | None = None
    any_city: bool | None = None
    brand: str | None = None
    model: str | None = None
    condition: str | None = None
    tags: list[str] | None = None
    complete_vehicle: bool | None = None
    wanted_offers: int | None = None
    vigencia_dias: int | None = 30


class NeedUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    category: str | None = None
    budget_min: float | None = None
    budget_max: float | None = None
    city: str | None = None


class CallCheckIn(BaseModel):
    need_id: int
    listing_id: int


class AiSearchIn(BaseModel):
    module: str
    query: str


ALLOWED_IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
MAGIC_BYTES = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG\r\n\x1a\n": "image/png", b"RIFF": "image/webp"}

 
def valid_image_magic(data: bytes, content_type: str) -> bool:
    """Valida la firma real del formato; RIFF por sí solo no identifica WebP."""
    for magic, expected_type in MAGIC_BYTES.items():
        if expected_type == content_type and data.startswith(magic):
            return content_type != "image/webp" or data[8:12] == b"WEBP"
    return False
UPLOADS_DIR = os.path.join(STATIC_DIR, "uploads")
MAX_UPLOAD_BYTES = 5 * 1024 * 1024


@app.post("/api/uploads")
async def upload_photo(request: Request, file: UploadFile = File(...)):
    """Subida de fotografías mediante el adaptador de almacenamiento (local o
    Cloudflare R2 si VIMARKET_STORAGE=r2). Máximo 5 MB; solo JPEG/PNG/WebP
    verificados por magic bytes. Devuelve la URL para incluirla en `photos`.

    Moderación aprobada (§10): ÚNICAMENTE OCR local para detectar teléfonos
    escritos en la imagen. Un teléfono válido y de confianza alta bloquea la
    subida (400); los casos dudosos se guardan con advertencia. En producción,
    la falta de Tesseract o de persistencia de la evidencia bloquea la subida
    (503); en desarrollo se permite el modo degradado con advertencia explícita."""
    u = require_user(request)
    if (file.content_type or "") not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(400, "Formato no permitido. Usa JPEG, PNG o WebP.")
    data = await file.read(MAX_UPLOAD_BYTES + 1)  # limita memoria al máximo permitido + 1 byte
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Imagen demasiado grande (máximo 5 MB).")
    if not valid_image_magic(data, file.content_type or ""):
        raise HTTPException(400, "El contenido del archivo no es una imagen válida.")
    # Verificación real del contenedor y sus dimensiones antes del OCR.
    # Evita archivos truncados, formatos disfrazados y bombas de descompresión.
    try:
        from PIL import Image, UnidentifiedImageError
        with Image.open(io.BytesIO(data)) as image:
            expected_format = {
                "image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"
            }[file.content_type]
            if image.format != expected_format:
                raise HTTPException(400, "El formato interno de la imagen no coincide con el archivo enviado.")
            width, height = image.size
            if width < 1 or height < 1 or width > 12000 or height > 12000 or width * height > 40000000:
                raise HTTPException(413, "Las dimensiones de la imagen son demasiado grandes (máximo 40 megapíxeles y 12.000 px por lado).")
            image.verify()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(400, "La imagen está dañada o no se puede procesar. Prueba con otra fotografía.") from exc
    # OCR de teléfonos ANTES de guardar: lo bloqueado no se persiste.
    from .engine import image_moderation as ocr_mod
    mod = ocr_mod.analyze(data)
    if not mod["ocr_usado"] and os.environ.get("VIMARKET_ENV", "").lower() == "production":
        ocr_mod.record_moderation(
            u["id"], "", "sin_analisis",
            {"motivo": "tesseract_no_disponible"}, "no-ocr")
        raise HTTPException(503, "La moderación OCR no está disponible. Instala Tesseract en el servidor antes de aceptar fotografías.")
    if mod["decision"] == "bloqueada":
        ocr_mod.record_moderation(
            u["id"], "", "bloqueada",
            {"telefonos_validos": mod["evidencia"].get("telefonos_validos", []),
             "telefonos_dudosos": mod["evidencia"].get("telefonos_dudosos", [])},
            "tesseract")
        raise HTTPException(400, "La imagen contiene un número de teléfono. "
                                 "Por normativa de ViMarket el contacto se realiza por chat interno, no en las fotografías.")
    try:
        stored = storage.save_image(data, ALLOWED_IMAGE_TYPES[file.content_type])
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    # Registrar siempre el resultado vinculado a la imagen guardada.
    # 'sin_analisis' NO significa aprobada ni revisada: solo modo desarrollo
    # degradado cuando Tesseract no está instalado.
    decision_registrada = mod["decision"] if mod["ocr_usado"] else "sin_analisis"
    registrada = ocr_mod.record_moderation(
        u["id"], stored["key"], decision_registrada,
        {"telefonos_validos": mod["evidencia"].get("telefonos_validos", []),
         "telefonos_dudosos": mod["evidencia"].get("telefonos_dudosos", []),
         "n_patrones": len(mod["evidencia"].get("phones", []))},
        "tesseract" if mod["ocr_usado"] else "no-ocr")
    if not registrada:
        storage.delete_object(stored["key"])
        raise HTTPException(503, "No se pudo guardar la evidencia de moderación. La fotografía no ha sido aceptada.")
    log_event(u["id"], "upload", "photo", None, None, None,
              {"bytes": len(data), "backend": stored["backend"],
               "ocr": mod["decision"] if mod["ocr_usado"] else "no_disponible"})
    out = {"url": stored["url"], "key": stored["key"], "bytes": len(data),
           "content_type": file.content_type, "backend": stored["backend"]}
    if mod["decision"] == "revisar":
        out["advertencia"] = ("La imagen parece contener un número de teléfono. "
                              "Ha quedado guardada para revisión; el contacto debe realizarse por chat interno.")
    elif not mod["ocr_usado"]:
        out["advertencia"] = ("No se pudo analizar esta imagen porque Tesseract no está instalado. "
                              "No se considera moderada; instala Tesseract para activar la detección.")
        out["ocr"] = "sin_analisis"
    return out


@app.delete("/api/uploads/{name}")
def delete_photo(name: str, request: Request):
    """Eliminación autorizada: solo el propietario de una publicación que use la
    imagen, o un administrador, pueden borrarla."""
    u = require_user(request)
    if "/" in name or ".." in name:
        raise HTTPException(400, "Nombre de archivo no válido.")
    owner = db.query_one(
        "SELECT id FROM listings WHERE photos LIKE ? AND owner_id = ?",
        (f"%{name}%", u["id"]))
    if not owner and not u.get("is_admin"):
        raise HTTPException(403, "Solo el propietario de la imagen puede eliminarla.")
    if not storage.delete_object(name):
        raise HTTPException(404, "Archivo no encontrado.")
    return {"ok": True}


@app.post("/api/internal/jobs/{job_name}")
def internal_job(job_name: str, request: Request):
    """Ejecuta un trabajo de fondo a peticion del worker pg-boss.

    Autenticacion obligatoria: Bearer VIMARKET_INTERNAL_TOKEN. Si el token no
    esta configurado el endpoint queda desactivado (403), nunca abierto."""
    from . import jobs as jobs_mod
    if not jobs_mod.internal_token_valid(request):
        raise HTTPException(403, "Endpoint interno: token no valido o no configurado.")
    fn = jobs_mod.JOBS.get(job_name)
    if fn is None:
        raise HTTPException(404, f"Trabajo desconocido: {job_name}")
    result = jobs_mod.run_job(f"internal_{job_name}", fn)
    if result.get("ok") is False:
        raise HTTPException(500, f"Trabajo {job_name} fallo: {result.get('error', '')}")
    return {"ok": True, "job": job_name, **result}


@app.get("/api/health")
def health():
    from .engine import image_moderation
    production = os.environ.get("VIMARKET_ENV", "").lower() == "production"
    ocr_available = image_moderation.ocr_available()
    admin_ready = bool(db.query_one("SELECT id FROM users WHERE is_admin = 1 LIMIT 1"))
    integrations = {
        "database": {"backend": db.backend(), "ok": True},
        "admin": {"configured": admin_ready, "required": production},
        "ocr_telefonos": {
            "available": ocr_available,
            "required": production,
            "ready": ocr_available or not production,
            "engine": "tesseract" if ocr_available else "no-ocr",
        },
        "jobs": {
            "backend": os.environ.get(
                "VIMARKET_JOBS_BACKEND",
                "pg-boss" if db.backend() == "postgres" else "apscheduler"),
            "worker_required": db.backend() == "postgres",
            "internal_token_configured": bool(os.environ.get("VIMARKET_INTERNAL_TOKEN", "").strip()),
        },
        "orama": orama_client.status(),
        "embeddings": embedding_provider.provider_status(),
        "sms": {"configured": sms.provider_configured()},
        "storage": {"backend": storage.backend(), "r2_configured": storage.r2_configured()},
        "ratelimit": {"distributed": ratelimit.upstash_configured(),
                      "mode": "upstash" if ratelimit.upstash_configured() else "local"},
        "analytics": analytics_external.status(),
        "sentry": {"configured": bool(os.environ.get("VIMARKET_SENTRY_DSN", "").strip())},
    }
    ready = integrations["ocr_telefonos"]["ready"]
    if integrations["jobs"]["backend"] == "pg-boss":
        ready = (ready and db.backend() == "postgres"
                 and integrations["jobs"]["internal_token_configured"])
    if production:
        ready = ready and admin_ready
    return {"ok": True, "ready": ready, "service": "ViMarket", "time": db.now_iso(),
            "integrations": integrations}


@app.get("/api/catalog")
def get_catalog():
    return {
        "modules": catalog.MODULE_NAMES,
        "categories": catalog.CATEGORIES,
        "listing_types": catalog.LISTING_TYPES,
        "cities": sorted(set(catalog.CITIES)),
        "plans": plans.plan_summary(),
        "modalidades": plans.modality_summary(),
        "ai_quotas": catalog.AI_SEARCH_DAILY_QUOTA,
        "promotion": {"price": catalog.PROMOTION_PRICE, "days": catalog.PROMOTION_DAYS},
        "banners": catalog.BANNER_PRICES,
        "sponsored_positions": catalog.SPONSORED_POSITIONS,
        "lead_packages": catalog.LEAD_CAMPAIGN_PACKAGES,
        "intelligence_levels": catalog.INTELLIGENCE_LEVELS,
        "call_threshold": catalog.CALL_COMPATIBILITY_THRESHOLD,
        "saldo_bienvenida": {"amount": catalog.WELCOME_BALANCE,
                             "dias": catalog.WELCOME_BALANCE_DAYS,
                             "nota": "Se concede al crear tu primera Tienda con un plan elegido; sirve para contratar servicios de ViMarket y lo que quede sin usar caduca pasados esos días."},
    }


@app.post("/api/auth/register")
def register(data: Register):
    if not re.match(r"[^@\s]+@[^@\s]+\.[^@\s]+", data.email):
        raise HTTPException(400, "Email no válido.")
    if len(data.password) < 6:
        raise HTTPException(400, "La contraseña debe tener al menos 6 caracteres.")
    if db.query_one("SELECT id FROM users WHERE email = ?", (data.email.lower(),)):
        raise HTTPException(400, "Ya existe una cuenta con este email.")
    # El saldo de bienvenida (DECISIÓN APROBADA: 50.000 FCFA, caduca a los 30
    # días) NO se concede al registrarse: se concede al crear la primera Tienda
    # con un plan elegido (ver create_shop en commercial.py). Un registro
    # empieza con saldo 0 y sin tramo de bienvenida.
    uid = db.execute(
        """INSERT INTO users (email, password_hash, name, phone, user_type, city, balance,
                               welcome_balance, welcome_expires_at, language,
                               consent_opportunities, consent_campaigns, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (data.email.lower(), _hash_password(data.password), data.name, data.phone,
         data.user_type, data.city, 0, 0, None, data.language, 0, 0, db.now_iso()),
    )
    token = secrets.token_hex(24)
    db.execute("INSERT INTO sessions (token, user_id, created_at) VALUES (?,?,?)", (token, uid, db.now_iso()))
    notify(uid, "bienvenida", "Bienvenido a ViMarket",
           "Encuentra lo que necesitas, conecta con quien lo ofrece y descubre nuevas oportunidades.")
    u = db.query_one("SELECT * FROM users WHERE id = ?", (uid,))
    return {"token": token, "user": _public_user(u)}


@app.post("/api/auth/login")
def login(data: Login):
    u = db.query_one("SELECT * FROM users WHERE email = ?", (data.email.lower(),))
    ok, upgraded = (False, None)
    if u:
        ok, upgraded = _verify_password(data.password, u["password_hash"])
    if not u or not ok:
        raise HTTPException(401, "Email o contraseña incorrectos.")
    if upgraded:
        db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (upgraded, u["id"]))
    token = secrets.token_hex(24)
    db.execute("INSERT INTO sessions (token, user_id, created_at) VALUES (?,?,?)", (token, u["id"], db.now_iso()))
    return {"token": token, "user": _public_user(_caducar_bienvenida_si_vencido(dict(u)))}


@app.post("/api/auth/logout")
def logout(request: Request):
    token = request.headers.get("Authorization", "").replace("Bearer ", "")
    db.execute("DELETE FROM sessions WHERE token = ?", (token,))
    return {"ok": True}


@app.get("/api/auth/me")
def me(request: Request):
    u = require_user(request)
    return _public_user(u)


@app.post("/api/auth/send-phone-code")
def send_phone_code(request: Request):
    """Genera un código temporal de verificación: caduca en 10 minutos,
    es de un solo uso y admite máximo 5 intentos. Sin proveedor SMS
    configurado, en modo demo el código se devuelve en la respuesta; en
    producción la verificación queda pendiente de configurar el proveedor."""
    u = require_user(request)
    sms_ready = sms.provider_configured() and bool(u.get("phone"))
    if not sms_ready and not catalog.DEMO_MODE:
        return {"ok": True, "pending_provider": True,
                "missing_variables": sms.missing_variables(),
                "note": "Verificación no disponible: no se ha enviado ni activado ningún código."}
    code = f"{secrets.randbelow(1000000):06d}"
    now = datetime.now(timezone.utc)
    created_at = now.isoformat()
    expires_at = (now + timedelta(minutes=10)).isoformat()
    with db.atomic() as conn:
        suffix = " FOR UPDATE" if db.POSTGRES_URL else ""
        conn.execute("SELECT id FROM users WHERE id = ?" + suffix, (u["id"],)).fetchone()
        recent = conn.execute(
            """SELECT id FROM phone_codes WHERE user_id = ? AND used = 0
               AND created_at >= ? ORDER BY id DESC LIMIT 1""",
            (u["id"], (now - timedelta(minutes=1)).isoformat())).fetchone()
        if recent:
            raise HTTPException(429, "Ya se ha enviado un código hace menos de un minuto. Espera un momento.")
        conn.execute("UPDATE phone_codes SET used = 1 WHERE user_id = ? AND used = 0", (u["id"],))
        cur = conn.execute(
            """INSERT INTO phone_codes (user_id, code, created_at, expires_at, attempts, used)
               VALUES (?,?,?,?,0,0)""", (u["id"], code, created_at, expires_at))
        code_id = getattr(cur, "lastrowid", 0) or 0
    if sms_ready:
        result = sms.send_sms(u["phone"],
            f"ViMarket: tu código de verificación es {code}. Caduca en 10 minutos. No lo compartas.")
        if not result.get("sent"):
            with db.atomic() as conn:
                conn.execute("UPDATE phone_codes SET used = 1 WHERE id = ?", (code_id,))
            raise HTTPException(503, "El proveedor de SMS no pudo enviar el código. Inténtalo de nuevo en unos minutos.")
        return {"ok": True, "sent": True, "expires_in_minutes": 10,
                "note": "Código enviado por SMS al teléfono de tu cuenta."}
    return {"ok": True, "expires_in_minutes": 10, "demo_code": code,
            "note": "MODO DEMO: código mostrado en la respuesta (sin proveedor SMS)."}


@app.post("/api/auth/verify-phone")
def verify_phone(data: VerifyPhone, request: Request):
    u = require_user(request)
    error = None
    verified = False
    with db.atomic() as conn:
        rec = conn.execute(
            "SELECT * FROM phone_codes WHERE user_id = ? ORDER BY id DESC LIMIT 1",
            (u["id"],)).fetchone()
        if not rec:
            error = (400, "No hay ningún código activo. Solicita uno nuevo.")
        elif rec["used"]:
            error = (400, "Ese código ya se ha utilizado. Solicita uno nuevo.")
        elif datetime.fromisoformat(rec["expires_at"]) < datetime.now(timezone.utc):
            error = (400, "El código ha caducado. Solicita uno nuevo.")
        elif rec["attempts"] >= 5:
            error = (429, "Demasiados intentos. Solicita un código nuevo.")
        else:
            changed = conn.execute(
                "UPDATE phone_codes SET attempts = attempts + 1 WHERE id = ? AND used = 0 AND attempts < 5",
                (rec["id"],))
            if changed.rowcount != 1:
                error = (429, "Demasiados intentos. Solicita un código nuevo.")
            elif not secrets.compare_digest(str(data.code).strip(), str(rec["code"])):
                error = (400, "Código de verificación incorrecto.")
            else:
                consumed = conn.execute(
                    "UPDATE phone_codes SET used = 1 WHERE id = ? AND used = 0",
                    (rec["id"],))
                if consumed.rowcount != 1:
                    error = (400, "Ese código ya se ha utilizado. Solicita uno nuevo.")
                else:
                    conn.execute("UPDATE users SET phone_verified = 1 WHERE id = ?", (u["id"],))
                    verified = True
    if error:
        raise HTTPException(error[0], error[1])
    return {"ok": True, "phone_verified": verified}


@app.post("/api/auth/consent")
def set_consent(request: Request, data: ConsentUpdate):
    """Actualiza permisos desde el cuerpo JSON usado por la PWA."""
    u = require_user(request)
    if data.consent_opportunities is not None:
        db.execute("UPDATE users SET consent_opportunities = ? WHERE id = ?",
                   (int(data.consent_opportunities), u["id"]))
    if data.consent_campaigns is not None:
        db.execute("UPDATE users SET consent_campaigns = ? WHERE id = ?",
                   (int(data.consent_campaigns), u["id"]))
    updated = db.query_one("SELECT * FROM users WHERE id = ?", (u["id"],))
    return {"ok": True, "user": _public_user(updated)}


def _resolve_listing_modality(u: dict, data) -> bool:
    """Modalidad de la publicación (PROMPT MAESTRO 3.3): el propietario elige
    Sin Tienda (shop_id ausente) o En Tienda (shop_id de una Tienda PROPIA del
    módulo de la publicación). Nunca se confía del shop_id del frontend sin
    validar propiedad, existencia y módulo."""
    shop_id = getattr(data, "shop_id", None)
    if not shop_id:
        return False
    shop = db.query_one("SELECT * FROM shops WHERE id = ?", (shop_id,))
    if not shop or shop["owner_id"] != u["id"]:
        raise HTTPException(403, "La Tienda indicada no existe o no es tuya.")
    if shop["module"] != data.module:
        raise HTTPException(400, "La Tienda pertenece a otro módulo; elige una Tienda del módulo de la publicación.")
    return True


# Estados de ficha admitidos en Compra-Venta (regla comercial de la vista
# previa: Estado* = Nuevo / En caja / Usado / Como nuevo).
CV_ITEM_STATES = {"nuevo", "en caja", "usado", "como nuevo"}


def _attr_text(attributes: dict, key: str) -> str:
    """Valor de un atributo de ficha, tolerando mayúsculas y acentos en la clave."""
    for k, v in (attributes or {}).items():
        if nlp.normalize(str(k)) == nlp.normalize(key):
            return str(v).strip() if v is not None else ""
    return ""


def required_specs_missing(data) -> list[str]:
    """Fichas obligatorias al publicar, POR CATEGORÍA (catálogo oficial: la
    única fuente de verdad). Solo se exigen los atributos pertinentes a cada
    tipo de producto (Informática exige specs técnicas; Muebles material;
    Moda talla...); nunca se inventan requisitos que no correspondan. Los
    demás módulos no exigen fichas de compra-venta. Devuelve los campos que
    faltan."""
    module = getattr(data, "module", None)
    category = getattr(data, "category", None)
    required = catalog.REQUIRED_LISTING_SPECS.get(module, {}).get(category)
    if not required:
        return []
    missing: list[str] = []
    attrs = getattr(data, "attributes", None) or {}
    for field in required:
        if field == "marca":
            if not (getattr(data, "brand", None) or "").strip():
                missing.append(field)
            continue
        if field == "modelo":
            if not (getattr(data, "model", None) or "").strip():
                missing.append(field)
            continue
        if field == "estado":
            condition = getattr(data, "condition", None)
            if not condition or nlp.normalize(condition) not in CV_ITEM_STATES:
                missing.append(field)
            continue
        if not _attr_text(attrs, field):
            missing.append(field)
    return [catalog.SPEC_LABELS.get(f, f) for f in missing]


def no_shop_limit_error(user: dict, limit_type: str, message: str, conn=None) -> HTTPException:
    """Create a short-lived, backend-verified offer only for eligible accounts."""
    if conn is not None:
        shops = conn.execute(
            "SELECT COUNT(*) AS c FROM shops WHERE owner_id = ?", (user["id"],)).fetchone()["c"]
        prior_grant = conn.execute(
            "SELECT id FROM transactions WHERE user_id = ? AND "
            "(kind = 'bonificacion_inicial' OR operation_id = ?)",
            (user["id"], f"welcome:{user['id']}")).fetchone()
    else:
        shops = db.query_one(
            "SELECT COUNT(*) AS c FROM shops WHERE owner_id = ?", (user["id"],))["c"]
        prior_grant = db.query_one(
            "SELECT id FROM transactions WHERE user_id = ? AND "
            "(kind = 'bonificacion_inicial' OR operation_id = ?)",
            (user["id"], f"welcome:{user['id']}"))
    eligible = not shops and not user.get("welcome_granted") and not prior_grant
    promotion = None
    if eligible:
        expires_at = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
        execute = conn.execute if conn is not None else db.execute
        execute(
            "UPDATE users SET welcome_offer_limit_type = ?, welcome_offer_expires_at = ? WHERE id = ?",
            (limit_type, expires_at, user["id"]))
        if conn is not None:
            previous_offer = conn.execute(
                "SELECT id FROM events WHERE user_id = ? AND event_type = 'welcome_eligibility' LIMIT 1",
                (user["id"],)).fetchone()
            if not previous_offer:
                log_event(user["id"], "welcome_eligibility", "wallet", user["id"],
                          meta={"limit_type": limit_type, "source": "listing_limit"}, conn=conn)
        promotion = {
            "eligible": True, "amount": catalog.WELCOME_BALANCE,
            "expires_days": catalog.WELCOME_BALANCE_DAYS,
            "usage": "Solo para suscripciones mensuales y herramientas autorizadas de ViMarket; no retirable ni transferible.",
        }
    return HTTPException(400, detail={
        "code": "NO_SHOP_LIMIT", "limit_type": limit_type,
        "message": message, "promotion": promotion,
    })


def create_listing_internal(u: dict, data, publish_event: bool = False) -> dict:
    """Crea una publicación aplicando TODAS las validaciones del catálogo.
    Reutilizable por el endpoint público y por las automatizaciones.
    Con publish_event=True (endpoint público), el INSERT de la publicación y su
    evento `publish` se ejecutan en UNA transacción (outbox atómico, PROMPT 2)."""
    from types import SimpleNamespace
    if not isinstance(data, dict):
        data = vars(data)
    data = SimpleNamespace(**data)
    if data.module not in catalog.MODULES:
        raise HTTPException(400, "Módulo no válido.")
    if data.category not in catalog.CATEGORIES.get(data.module, []):
        raise HTTPException(400, "Categoría no válida para este módulo.")
    if data.listing_type not in catalog.LISTING_TYPES.get(data.module, []):
        raise HTTPException(400, "Tipo de publicación no válido para este módulo.")
    # Fichas obligatorias por categoría: validación CENTRALIZADA aquí, de modo
    # que NINGUNA vía (endpoint público, automatizaciones, sustituciones)
    # pueda saltárselas.
    missing_specs = required_specs_missing(data)
    if missing_specs:
        raise HTTPException(400, "Faltan datos obligatorios de la ficha: " + ", ".join(missing_specs) + ".")
    en_tienda = _resolve_listing_modality(u, data)
    if data.module == "vehiculos":
        is_part = nlp.contains_parts_word(data.title + " " + data.description + " " + " ".join(data.tags))
    else:
        is_part = False
    complete_vehicle = data.module == "vehiculos" and not is_part
    expires_at = (datetime.now(timezone.utc)
                  + timedelta(days=catalog.LISTING_DAYS)).isoformat()
    insert_sql = """INSERT INTO listings (owner_id, shop_id, module, category, listing_type, title, description, price,
               city, photos, tags, attributes, brand, model, condition, is_part, complete_vehicle,
               expires_at, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"""
    insert_params = (u["id"], getattr(data, "shop_id", None), data.module, data.category, data.listing_type, data.title,
                     data.description, data.price, data.city, jd(getattr(data, "photos", [])),
                     jd(getattr(data, "tags", [])), jd(getattr(data, "attributes", {})),
                     getattr(data, "brand", None), getattr(data, "model", None), getattr(data, "condition", None),
                     int(is_part), int(complete_vehicle), expires_at, db.now_iso())
    limit_error = None
    with db.atomic() as conn:
        suffix = " FOR UPDATE" if db.POSTGRES_URL else ""
        row = conn.execute("SELECT * FROM users WHERE id = ?" + suffix, (u["id"],)).fetchone()
        if not row:
            raise HTTPException(404, "Usuario no encontrado.")
        fresh_user = dict(row)
        active = conn.execute(
            "SELECT COUNT(*) AS c FROM listings WHERE owner_id = ? AND status = 'activa'",
            (u["id"],)).fetchone()["c"]
        week_start = plans.week_window_start().astimezone(timezone.utc).isoformat()
        week_new = conn.execute(
            "SELECT COUNT(*) AS c FROM listings WHERE owner_id = ? AND created_at >= ?",
            (u["id"], week_start)).fetchone()["c"]
        ph = plans.check_photos(fresh_user, len(getattr(data, "photos", [])), en_tienda)
        if not ph["allowed"]:
            limit_error = (no_shop_limit_error(
                fresh_user, ph["limit_type"], ph["reason"], conn)
                if not en_tienda else HTTPException(400, ph["reason"]))
        else:
            limit_check = plans.check_listing_creation(
                fresh_user, active, week_new, en_tienda)
            if not limit_check["allowed"]:
                limit_error = (no_shop_limit_error(
                    fresh_user, limit_check["limit_type"],
                    " ".join(limit_check["reasons"]), conn)
                    if not en_tienda else HTTPException(400, " ".join(limit_check["reasons"])))
            else:
                _validate_owned_photo_urls(u["id"], getattr(data, "photos", []))
                cur = conn.execute(insert_sql, insert_params)
                lid = getattr(cur, "lastrowid", 0) or 0
                if publish_event:
                    log_event(u["id"], "publish", "listing", lid,
                              data.module, data.category, conn=conn)
    if limit_error:
        raise limit_error
    return {"id": lid, "plan": limit_check["plan"]}


@app.post("/api/listings")
def create_listing(data: ListingCreate, request: Request):
    u = require_user(request)
    # Las fichas obligatorias se validan dentro de create_listing_internal
    # (centralizado): el endpoint y las automatizaciones comparten la regla.
    # publish_event=True: la publicación y su evento `publish` se guardan
    # atómicamente (outbox transaccional, PROMPT 2 §3).
    result = create_listing_internal(u, data, publish_event=True)
    lid = result["id"]
    needs_rows = db.query("SELECT * FROM needs WHERE status = 'activa'")
    new_listing = listing_dict(db.query_one("SELECT * FROM listings WHERE id = ?", (lid,)))
    search_index.upsert(new_listing)
    orama_client.upsert_listing(new_listing)
    _sync_listing_vectors(new_listing)
    matches = opportunities.instant_opportunities_on_publish(
        new_listing, [need_dict(n) for n in needs_rows if n["owner_id"] != u["id"]])
    for m in matches[:5]:
        need = db.query_one("SELECT * FROM needs WHERE id = ?", (m["need_id"],))
        if need and need["owner_id"] != u["id"]:
            buyer = db.query_one("SELECT consent_opportunities FROM users WHERE id = ?",
                                 (need["owner_id"],))
            if buyer and bool(buyer.get("consent_opportunities")):
                notify(need["owner_id"], "nueva_coincidencia", "Nueva oferta compatible con tu búsqueda",
                       f"{data.title} — compatibilidad {int(m['score']*100)}%")
    events = _all_events()
    rec = ml.get_recommender(events, [listing_dict(r) for r in db.query("SELECT * FROM listings")])
    interested = rec.users_interested_in_listing(new_listing, events, n=10)
    for cand in interested:
        buyer = db.query_one("SELECT * FROM users WHERE id = ?", (cand["user_id"],))
        if buyer and buyer.get("consent_opportunities") and cand["user_id"] != u["id"]:
            notify(buyer["id"], "nueva_coincidencia", "Nueva oferta que encaja contigo",
                   f"{data.title} en {data.city} — " + (f"{int(data.price)} FCFA" if data.price is not None else "precio a consultar"))
    notify(u["id"], "publicacion", "Publicación creada",
           f"{len(matches)} necesidad(es) y {len(interested)} comprador(es) potencial(es) detectados al instante.")
    return {"ok": True, "id": lid, "instant_matches": matches,
            "instant_demand": interested, "plan": result["plan"]}


def _sync_listing_vectors(listing: dict) -> bool:
    """Genera y persiste los 3 vectores (512) + combinado (1536) en pgvector.
    Solo con backend PostgreSQL; con SQLite el fallback semántico en memoria
    sigue funcionando. Los textos nunca incluyen el precio. Un fallo queda
    registrado y la publicación se marca como 'error' para reindexación: nunca
    se informa como sincronizado un vector que no se guardó."""
    if not listing or not listing.get("id") or not vector_store.pg_available():
        return False
    try:
        views = semantic.listing_views(listing)
        return vector_store.sync_listing(listing["id"], views)
    except Exception as exc:
        db.execute("UPDATE listings SET embedding_state = 'error' WHERE id = ?", (listing["id"],))
        observability.record("core", "sync_listing_vectors", resource=listing["id"],
                             result=observability.ERROR_SINCRONIZACION, error=exc)
        return False


def _sync_need_vectors(need: dict) -> bool:
    """Sincroniza los 3 vectores (512) de una necesidad en pgvector.
    Los text-builders usan title/description/tags/category/city/brand/model,
    que son exactamente los campos de una necesidad. Un fallo de persistencia
    se registra y la necesidad queda marcada 'error' (reindexación posterior)."""
    if not need or not need.get("id") or not vector_store.pg_available():
        return False
    try:
        views = semantic.listing_views(need)
        return vector_store.sync_need(need["id"], views)
    except Exception as exc:
        db.execute("UPDATE needs SET embedding_state = 'error' WHERE id = ?", (need["id"],))
        observability.record("core", "sync_need_vectors", resource=need["id"],
                             result=observability.ERROR_SINCRONIZACION, error=exc)
        return False


def _pgvector_query_orders(q: str, module: str | None = None) -> tuple[list[int], dict]:
    """Las CUATRO estrategias vectoriales aprobadas (HNSW cosine, pgvector),
    fusionadas con RRF (ranking por posición: sin sesgo de escalas):

    1. Identidad: consulta tal cual contra embedding_identity (512).
    2. Características: consulta ampliada contra embedding_details (512).
    3. Intención: conceptos expandidos contra embedding_concepts (512).
    4. Combinado: concatenación de las tres representaciones de la consulta
       (1536) contra embedding_combined (1536). Nunca tres copias del mismo
       embedding: cada representación de la consulta tiene contenido propio.

    Dimensiones: un vector de 512 SOLO se compara con su columna de 512; el
    combinado de 1536 solo con la columna combinada. Sin padding ni truncado.
    Todas las búsquedas filtran por el espacio vectorial actual, de modo que
    nunca se mezclan embeddings de proveedores distintos.

    Devuelve (ids fusionados, info por estrategia). Un fallo de una estrategia
    queda registrado y NO contamina a las demás; los filtros duros del matching
    se siguen aplicando después (la recuperación vectorial solo propone
    candidatos)."""
    from .engine import embedding_provider
    info: dict = {"estrategias": {}, "espacio": embedding_provider.space_id()}
    if not vector_store.pg_available():
        info["estrategias"]["backend"] = observability.NO_DISPONIBLE
        return [], info
    try:
        views = semantic.query_views(q)
    except Exception as exc:
        observability.record("busqueda", "query_views", result=observability.ERROR_CONSULTA,
                             error=exc)
        info["estrategias"]["consulta"] = f"error:{type(exc).__name__}"
        return [], info
    rankings: list[list[int]] = []
    for kind in ("identity", "details", "concepts"):
        try:
            hits = vector_store.search_similar(views[kind], kind=kind, module=module,
                                               limit=50, space_id=info["espacio"])
            rankings.append([h["id"] for h in hits])
            info["estrategias"][kind] = "ok"
        except Exception as exc:
            info["estrategias"][kind] = f"error:{type(exc).__name__}"
            observability.record("busqueda", f"vector_{kind}", provider=info["espacio"],
                                 result=observability.ERROR_CONSULTA, error=exc)
    try:
        combined = vector_store.combined_vector(views)
        if combined is None:
            raise vector_store.VectorSyncError("Consulta combinada inválida.")
        hits = vector_store.search_similar(combined, kind="combined", module=module,
                                           limit=50, space_id=info["espacio"])
        rankings.append([h["id"] for h in hits])
        info["estrategias"]["combined"] = "ok"
    except Exception as exc:
        info["estrategias"]["combined"] = f"error:{type(exc).__name__}"
        observability.record("busqueda", "vector_combined", provider=info["espacio"],
                             result=observability.ERROR_CONSULTA, error=exc)
    fused = semantic.reciprocal_rank_fusion(rankings)
    return [lid for lid, _ in fused], info


def _pgvector_query_order(q: str, module: str | None = None) -> list[int]:
    orders, _ = _pgvector_query_orders(q, module)
    return orders


def _query_wants_complete_vehicle(q: str) -> bool:
    """Regla de separación del documento (3.3): una pieza no puede aparecer como
    oferta válida para comprar un vehículo completo. La consulta menciona un
    vehículo completo (coche, moto, camión…) y no habla de piezas/repuestos."""
    ql = nlp.normalize(q)
    if nlp.contains_parts_word(ql):
        return False
    concepts = nlp.expand_synonyms(nlp.tokenize(ql))
    return bool(concepts & {"coche", "moto", "camion"})


def _enforce_vehicle_part_separation(results: list[dict], q: str) -> list[dict]:
    """Tras fusionar rankings, los vehículos completos preceden siempre a piezas
    cuando la consulta pide un vehículo completo. Mantiene el orden interno."""
    if not _query_wants_complete_vehicle(q):
        return results
    return [r for r in results if not r.get("is_part")] + [r for r in results if r.get("is_part")]


def smart_filter(results: list[dict], q: str) -> list[dict]:
    """Búsqueda convencional con equivalencias, sinónimos, errores ortográficos y relevancia."""
    tokens = nlp.tokenize(q)
    concepts = nlp.expand_synonyms(tokens)
    q_brands = set(nlp.extract_brands(q))
    scored = []
    for r in results:
        text = " ".join([r["title"], r.get("description", ""), r.get("category", ""),
                         (r.get("brand") or ""), (r.get("model") or ""), " ".join(r.get("tags", []))])
        text_n = nlp.normalize(text)
        toks = set(nlp.normalize(text).split())
        score = 0.0
        matched_terms = []
        for t in tokens:
            if t in toks:
                score += 1.0
                matched_terms.append(t)
            else:
                corrected = nlp.correct_spelling(t, toks)
                if corrected != t and corrected in toks:
                    score += 0.9
                    matched_terms.append(f"{t}→{corrected}")
        for c in concepts:
            if c in text_n:
                score += 1.2
                matched_terms.append(c)
        # Matching por conceptos en ambas direcciones (diccionario de la vista
        # previa integrado al motor real): los conceptos de la publicación
        # también cuentan, así 'telefono' encuentra 'iPhone 13' y viceversa.
        for c in sorted(concepts & nlp.concepts_of_tokens(toks)):
            if c in matched_terms:
                continue
            score += 1.2
            matched_terms.append(c)
        if q_brands and q_brands & set(nlp.extract_brands(text)):
            score += 1.0
            matched_terms.append("marca")
        if _query_wants_complete_vehicle(q) and r.get("is_part"):
            score *= 0.15
        if score > 0:
            r2 = dict(r)
            r2["_relevance"] = round(score, 3)
            r2["_matched"] = matched_terms
            scored.append(r2)
    scored.sort(key=lambda x: -x["_relevance"])
    return scored


@app.get("/api/listings")
def list_listings(request: Request, module: str | None = None, category: str | None = None,
                  listing_type: str | None = None, city: str | None = None,
                  q: str | None = None, price_max: float | None = None, price_min: float | None = None,
                  promoted_only: bool = False, owner_id: int | None = None,
                  shop_id: int | None = None, sort: str = "recientes", limit: int = 40, offset: int = 0):
    sql = "SELECT * FROM listings WHERE status = 'activa' AND sold = 0"
    params: list = []
    if module:
        sql += " AND module = ?"
        params.append(module)
    if category:
        sql += " AND category = ?"
        params.append(category)
    if listing_type:
        sql += " AND listing_type = ?"
        params.append(listing_type)
    if city:
        sql += " AND city = ?"
        params.append(city)
    if promoted_only:
        sql += " AND promoted = 1"
    if owner_id:
        sql += " AND owner_id = ?"
        params.append(owner_id)
    if shop_id:
        sql += " AND shop_id = ?"
        params.append(shop_id)
    if price_max is not None:
        sql += " AND price <= ?"
        params.append(price_max)
    if price_min is not None:
        sql += " AND price >= ?"
        params.append(price_min)
    rows = db.query(sql, tuple(params))
    results = [listing_dict(r) for r in rows]
    if q:
        results = smart_filter(results, q)
    if sort == "precio_asc":
        results.sort(key=lambda x: (x["price"] is None, x["price"] or 0))
    elif sort == "precio_desc":
        results.sort(key=lambda x: -(x["price"] or 0))
    else:
        results.sort(key=lambda x: x["created_at"] or "", reverse=True)
        results.sort(key=lambda x: not x["promoted"])
    return {"total": len(results), "results": results[offset: offset + limit]}


@app.get("/api/listings/{listing_id}")
def get_listing(listing_id: int, request: Request):
    l = db.query_one("SELECT * FROM listings WHERE id = ?", (listing_id,))
    if not l:
        raise HTTPException(404, "Publicación no encontrada.")
    u = current_user(request)
    is_owner = bool(u and u["id"] == l["owner_id"])
    is_admin = bool(u and u.get("is_admin"))
    if not is_owner and not is_admin:
        # No revelar publicaciones pausadas, eliminadas, vendidas o caducadas.
        if l.get("status") != "activa" or bool(l.get("sold")):
            raise HTTPException(404, "Publicación no encontrada.")
        expires_at = l.get("expires_at")
        if expires_at:
            try:
                expiry = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
                if expiry.tzinfo is None:
                    expiry = expiry.replace(tzinfo=timezone.utc)
                if expiry <= datetime.now(timezone.utc):
                    raise HTTPException(404, "Publicación no encontrada.")
            except (TypeError, ValueError):
                raise HTTPException(404, "Publicación no encontrada.")
        db.execute("UPDATE listings SET views = views + 1 WHERE id = ?", (listing_id,))
        log_event(u["id"] if u else None, "view", "listing", listing_id, l["module"], l["category"],
                  {"seller_id": l["owner_id"]})
    owner = db.query_one("SELECT name, phone, phone_verified, city FROM users WHERE id = ?", (l["owner_id"],))
    shop = None
    if l.get("shop_id"):
        srow = db.query_one("SELECT * FROM shops WHERE id = ?", (l["shop_id"],))
        shop = {"id": srow["id"], "name": srow["name"], "module": srow["module"]} if srow else None
    d = listing_dict(l)
    d["seller"] = {"name": owner["name"], "city": owner["city"], "phone_hidden": True}
    d["shop"] = shop
    return d


@app.patch("/api/listings/{listing_id}")
def update_listing(listing_id: int, data: ListingUpdate, request: Request):
    u = require_user(request)
    l = db.query_one("SELECT * FROM listings WHERE id = ?", (listing_id,))
    if not l or l["owner_id"] != u["id"]:
        raise HTTPException(404, "Publicación no encontrada o sin permiso.")
    fields = []
    params: list = []
    for f in ("title", "description", "price", "city"):
        if getattr(data, f) is not None:
            fields.append(f"{f} = ?")
            params.append(getattr(data, f))
    if data.photos is not None:
        _validate_owned_photo_urls(u["id"], data.photos)
        has_shop_edit = bool(db.query_one("SELECT id FROM shops WHERE owner_id = ?", (u["id"],)))
        ph = plans.check_photos(u, len(data.photos), has_shop_edit)
        if not ph["allowed"]:
            raise HTTPException(400, ph["reason"])
        fields.append("photos = ?")
        params.append(jd(data.photos))
    if data.tags is not None:
        fields.append("tags = ?")
        params.append(jd(data.tags))
    if data.attributes is not None:
        fields.append("attributes = ?")
        params.append(jd(data.attributes))
    if data.status is not None:
        if data.status not in ("activa", "pausada", "eliminada"):
            raise HTTPException(400, "Estado no válido.")
        fields.append("status = ?")
        params.append(data.status)
    if fields:
        params.append(listing_id)
        db.execute(f"UPDATE listings SET {', '.join(fields)} WHERE id = ?", tuple(params))
        updated = db.query_one("SELECT * FROM listings WHERE id = ?", (listing_id,))
        if updated:
            indexed = listing_dict(updated)
            search_index.upsert(indexed)
            if indexed.get("status") == "activa":
                orama_client.upsert_listing(indexed)
                _sync_listing_vectors(indexed)
            else:
                orama_client.remove_listing(listing_id)
                vector_store.delete_listing_vectors(listing_id)
    return {"ok": True}


@app.post("/api/listings/{listing_id}/action")
def listing_action(listing_id: int, data: ListingAction, request: Request):
    """Editar / Pausar / Reactivar / Eliminar / Promocionar (5.2, 9.2)."""
    u = require_user(request)
    l = db.query_one("SELECT * FROM listings WHERE id = ?", (listing_id,))
    if not l or l["owner_id"] != u["id"]:
        raise HTTPException(404, "Publicación no encontrada o sin permiso.")
    action = data.action
    if action == "pausar":
        db.execute("UPDATE listings SET status = 'pausada' WHERE id = ?", (listing_id,))
        paused = listing_dict(db.query_one("SELECT * FROM listings WHERE id = ?", (listing_id,)))
        search_index.upsert(paused)
        orama_client.remove_listing(listing_id)
        vector_store.delete_listing_vectors(listing_id)
        return {"ok": True, "status": "pausada"}
    if action == "reactivar":
        db.execute("UPDATE listings SET status = 'activa' WHERE id = ?", (listing_id,))
        active = listing_dict(db.query_one("SELECT * FROM listings WHERE id = ?", (listing_id,)))
        search_index.upsert(active)
        orama_client.upsert_listing(active)
        _sync_listing_vectors(active)
        return {"ok": True, "status": "activa"}
    if action == "eliminar":
        db.execute("UPDATE listings SET status = 'eliminada' WHERE id = ?", (listing_id,))
        search_index.remove(listing_id)
        orama_client.remove_listing(listing_id)
        vector_store.delete_listing_vectors(listing_id)
        return {"ok": True, "status": "eliminada"}
    if action == "promocionar":
        week_start = plans.week_window_start().astimezone(timezone.utc).isoformat()
        week_promos = db.query_one(
            "SELECT COUNT(*) AS c FROM promotions WHERE user_id = ? AND starts >= ?", (u["id"], week_start))["c"]
        week_free = db.query_one(
            "SELECT COUNT(*) AS c FROM promotions WHERE user_id = ? AND starts >= ? AND kind = 'gratuita'",
            (u["id"], week_start))["c"]
        has_shop_promo = bool(db.query_one("SELECT id FROM shops WHERE owner_id = ?", (u["id"],)))
        check = plans.check_promotion(u, week_promos, has_shop_promo, week_free)
        if not check["allowed"]:
            raise HTTPException(400, check["reason"])
        if check.get("free"):
            # Promoción gratuita incluida en el plan: sin cargo. Misma regla que
            # la de pago: una publicación YA promocionada no se re-promociona
            # (evita extender la vigencia consumiendo otra cuota gratuita).
            if l.get("promoted_until") and l["promoted_until"] > db.now_iso():
                raise HTTPException(400, "Esta publicación ya está promocionada.")
            promoted_until = (datetime.now(timezone.utc)
                              + timedelta(days=check["days"])).isoformat()
            db.execute("UPDATE listings SET promoted = 1, promoted_until = ? WHERE id = ?",
                       (promoted_until, listing_id))
            db.execute(
                "INSERT INTO promotions (user_id, listing_id, price, starts, ends, kind) VALUES (?,?,?,?,?,'gratuita')",
                (u["id"], listing_id, 0, db.now_iso(), promoted_until))
            return {"ok": True, "free": True, "price": 0, "promoted_until": promoted_until,
                    "free_used": check["free_used"] + 1, "free_limit": check["free_limit"]}
        user_mut = dict(u)
        listing_mut = dict(l)
        from .engine import monetization
        try:
            op, fingerprint = monetization.operation_identity(
                u["id"], "publication_promotion", request.headers.get("Idempotency-Key"),
                {"listing_id": listing_id, "action": action})
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        with db.atomic() as conn:
            existing = conn.execute("SELECT * FROM transactions WHERE operation_id = ?", (op,)).fetchone()
            if existing:
                result = monetization.idempotent_result(existing, fingerprint)
                if result.get("conflict"):
                    raise HTTPException(409, result["reason"])
                return result
            row = conn.execute("SELECT * FROM users WHERE id = ?", (u["id"],)).fetchone()
            listing_row = conn.execute("SELECT * FROM listings WHERE id = ?", (listing_id,)).fetchone()
            user_mut = dict(row)
            monetization.prepare_enterprise_bonus(conn, user_mut)
            listing_mut = dict(listing_row)
            ledger = []
            res = monetization.contract_promotion(user_mut, listing_mut, ledger, week_promos)
            if not res.get("ok"):
                raise HTTPException(400, res.get("reason", "No se pudo promocionar."))
            conn.execute("UPDATE users SET balance = ?, normal_balance = ?, welcome_balance = ?, "
                         "enterprise_bonus_balance = ?, enterprise_bonus_expires_at = ?, "
                         "enterprise_bonus_granted = ? WHERE id = ?",
                         (user_mut["balance"], user_mut.get("normal_balance", 0),
                          user_mut.get("welcome_balance", 0),
                          user_mut.get("enterprise_bonus_balance", 0),
                          user_mut.get("enterprise_bonus_expires_at"),
                          user_mut.get("enterprise_bonus_granted", 0), u["id"]))
            conn.execute("UPDATE listings SET promoted = 1, promoted_until = ? WHERE id = ?",
                         (res["promoted_until"], listing_id))
            conn.execute(
                "INSERT INTO promotions (user_id, listing_id, price, starts, ends, kind) VALUES (?,?,?,?,?,'pagada')",
                (u["id"], listing_id, res["price"], db.now_iso(), res["promoted_until"]))
            tx_state = monetization.transaction_wallet_state(user_mut, ledger)
            conn.execute(
                "INSERT INTO transactions (user_id, amount, concept, balance_after, "
                "normal_after, welcome_after, enterprise_after, operation_id, "
                "request_fingerprint, kind, ts) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (u["id"], -res["price"], f"Promoción publicación #{listing_id} ({res['days']} días)",
                 tx_state["balance"], tx_state["normal"], tx_state["welcome"],
                 tx_state["enterprise"],
                 op, fingerprint, "publication_promotion", db.now_iso()))
            monetization.persist_enterprise_bonus(conn, u["id"], ledger)
        log_event(u["id"], "click", "promotion", listing_id, l["module"], l["category"], {"price": res["price"]})
        return res
    if action == "editar":
        return {"ok": True, "note": "Usa PATCH /api/listings/{id} para editar los campos."}
    raise HTTPException(400, "Acción no válida: editar, pausar, reactivar, eliminar o promocionar.")


@app.get("/api/listings/{listing_id}/stats")
def listing_stats_endpoint(listing_id: int, request: Request):
    u = require_user(request)
    l = db.query_one("SELECT * FROM listings WHERE id = ?", (listing_id,))
    if not l or l["owner_id"] != u["id"]:
        raise HTTPException(404, "Publicación no encontrada o sin permiso.")
    stats = analytics.listing_stats(_all_events(), listing_id)
    return {**stats, "views_db": l["views"], "favorites_db": l["favorites_count"]}


@app.post("/api/listings/{listing_id}/favorite")
def toggle_favorite(listing_id: int, request: Request):
    u = require_user(request)
    l = db.query_one("SELECT * FROM listings WHERE id = ?", (listing_id,))
    if not l:
        raise HTTPException(404, "Publicación no encontrada.")
    existing = db.query_one("SELECT * FROM favorites WHERE user_id = ? AND listing_id = ?", (u["id"], listing_id))
    if existing:
        db.execute("DELETE FROM favorites WHERE user_id = ? AND listing_id = ?", (u["id"], listing_id))
        db.execute("UPDATE listings SET favorites_count = MAX(0, favorites_count - 1) WHERE id = ?", (listing_id,))
        return {"ok": True, "favorite": False}
    db.execute("INSERT INTO favorites (user_id, listing_id, created_at) VALUES (?,?,?)",
               (u["id"], listing_id, db.now_iso()))
    db.execute("UPDATE listings SET favorites_count = favorites_count + 1 WHERE id = ?", (listing_id,))
    log_event(u["id"], "favorite", "listing", listing_id, l["module"], l["category"])
    return {"ok": True, "favorite": True}


@app.get("/api/favorites")
def my_favorites(request: Request):
    u = require_user(request)
    favs = db.query("SELECT listing_id FROM favorites WHERE user_id = ?", (u["id"],))
    out = []
    for f in favs:
        l = db.query_one("SELECT * FROM listings WHERE id = ?", (f["listing_id"],))
        if l:
            out.append(listing_dict(l))
    return {"results": out}


def _catalog_documents(module: str | None = None) -> list[str]:
    docs: list[str] = []
    sql = "SELECT title, description, category, brand, model, tags FROM listings WHERE status = 'activa'"
    params: tuple = ()
    if module:
        sql += " AND module = ?"
        params = (module,)
    for r in db.query(sql, params):
        docs.append(r["title"])
        docs.append(r["description"])
        docs.append(r["category"])
        if r.get("brand"):
            docs.append(r["brand"])
        if r.get("model"):
            docs.append(r["model"])
        docs.extend(r.get("tags", []))
    return docs


@app.get("/api/search")
def search(request: Request, q: str = Query(..., min_length=1), module: str | None = None,
           city: str | None = None, price_max: float | None = None, limit: int = 30):
    u = current_user(request)
    _ensure_index()
    nlp.ensure_seeded(_catalog_documents(module))
    q_corrected = nlp.correct_query(q)
    sql = "SELECT * FROM listings WHERE status = 'activa' AND sold = 0"
    params: list = []
    if module:
        sql += " AND module = ?"
        params.append(module)
    if city:
        sql += " AND city = ?"
        params.append(city)
    if price_max is not None:
        sql += " AND price <= ?"
        params.append(price_max)
    rows = db.query(sql, tuple(params))
    results = smart_filter([listing_dict(r) for r in rows], q_corrected or q)
    if not results and q_corrected and q_corrected != q:
        results = smart_filter([listing_dict(r) for r in rows], q)
    ranked = search_index.search(q_corrected or q, module=module)
    whoosh_order = [hit["listing_id"] for hit in ranked]
    extra: list[list[int]] = []
    if orama_client.base_url():
        orama_order = orama_client.search(q_corrected or q, module=module)
        if orama_order:
            extra.append(orama_order)
    if vector_store.pg_available():
        vec_order, vec_info = _pgvector_query_orders(q_corrected or q, module=module)
        if vec_order:
            extra.append(vec_order)
    results, engine_info = semantic.fused_search(results, whoosh_order, q_corrected or q,
                                                 extra_rankings=extra or None)
    results = _enforce_vehicle_part_separation(results, q_corrected or q)
    if u:
        log_event(u["id"], "search", "search", None, module, None,
                  {"query": q, "results": len(results[:limit])})
        for need in db.query("SELECT * FROM needs WHERE owner_id = ?", (u["id"],)):
            db.execute("UPDATE needs SET search_signals = search_signals + 1 WHERE id = ?", (need["id"],))
    engine_info["vector_pg"] = {"estrategias": vec_info["estrategias"],
                                "espacio": vec_info["espacio"]} if vector_store.pg_available() else {"estrategias": {"backend": "sqlite"}}
    return {
        "query": q,
        "corrected": q_corrected if q_corrected != q else None,
        "engine_coordination": engine_info,
        "interpreted": {
            "language": nlp.detect_language(q),
            "concepts": sorted(nlp.expand_synonyms(nlp.tokenize(q))),
            "intent": nlp.parse_intent(q),
            "brands": nlp.extract_brands(q),
            "budget": nlp.parse_budget(q),
            "location": nlp.parse_location(q),
        },
        "total": len(results),
        "highlight_terms": _highlight_terms(q_corrected or q),
        "results": _with_highlights(results[:limit], q_corrected or q),
    }


def _highlight_terms(q: str) -> list[str]:
    """Términos relevantes de la consulta (sin palabras vacías) para resaltado."""
    tokens = nlp.tokenize(q)
    stop = set().union(*nlp.STOPWORDS.values())
    return sorted(set(tokens) - stop)[:10]


def _with_highlights(results: list[dict], q: str) -> list[dict]:
    terms = _highlight_terms(q)
    if not terms:
        return results
    out = []
    for r in results:
        title_n = nlp.normalize(r.get("title", ""))
        hit = [t for t in terms if t in title_n]
        out.append({**r, "title_hits": hit})
    return out


def _guard_autocomplete_correction(q: str, corrected: str, suggestions: list[str]) -> str:
    """No sustituye una palabra por una errata si ya existe una sugerencia que
    continúa literalmente el prefijo escrito."""
    is_valid_prefix = any(nlp.normalize(s).startswith(nlp.normalize(q)) for s in suggestions)
    if corrected and corrected != nlp.normalize(q) and not is_valid_prefix and corrected not in suggestions:
        suggestions.insert(0, corrected)
    elif is_valid_prefix:
        corrected = q
    return corrected


@app.get("/api/autocomplete")
def autocomplete(q: str = Query(..., min_length=1), module: str | None = None):
    _ensure_index()
    sql = "SELECT title, description, category, brand, model, tags FROM listings WHERE status = 'activa'"
    params: tuple = ()
    if module:
        sql += " AND module = ?"
        params = (module,)
    rows = db.query(sql, params)
    nlp.ensure_seeded(_catalog_documents(module))
    docs = []
    for r in rows:
        docs.append(r["title"])
        docs.append(r["category"])
        if r.get("brand"):
            docs.append(r["brand"])
        if r.get("model"):
            docs.append(r["model"])
        docs.extend(r.get("tags", []))
    suggestions = nlp.autocomplete(q, docs)
    for s in search_index.autocomplete_suggestions(q):
        if s not in suggestions:
            suggestions.append(s)
    corrected = _guard_autocomplete_correction(q, nlp.correct_query(q), suggestions)
    products: list[dict] = []
    try:
        sql = "SELECT * FROM listings WHERE status = 'activa' AND sold = 0"
        rows = db.query(sql)
        results = smart_filter([listing_dict(r) for r in rows], corrected or q)
        if not results and corrected and corrected != q:
            results = smart_filter([listing_dict(r) for r in rows], q)
        whoosh_order = [hit["listing_id"]
                        for hit in search_index.search(corrected or q, module=module)]
        results, _ = semantic.fused_search(results, whoosh_order, corrected or q)
        results = _enforce_vehicle_part_separation(results, corrected or q)
        products = results[:6]
    except Exception:
        products = []
    return {"suggestions": suggestions[:8], "corrected": corrected if corrected != q else None,
            "prediction": nlp.predict_query(q, docs),
            "products": products}


def guinea_today() -> str:
    """Fecha (YYYY-MM-DD) en la hora de Guinea Ecuatorial (Africa/Malabo, UTC+1).
    El reinicio diario de cuotas sigue la hora local del mercado (la misma zona
    del planificador en run.py); si zoneinfo no está disponible, se degrada a
    UTC de forma explícita, nunca se inventa una zona."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Africa/Malabo")).strftime("%Y-%m-%d")
    except Exception:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def guinea_next_reset() -> str:
    """Siguiente reinicio diario de Buscar con IA en hora local de Guinea Ecuatorial."""
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("Africa/Malabo")
    except Exception:
        tz = timezone(timedelta(hours=1))
    now = datetime.now(tz)
    return (now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)).isoformat()


def _ai_used_today(user_id: int, module: str) -> int:
    day = guinea_today()
    row = db.query_one("SELECT used FROM ai_usage WHERE user_id = ? AND module = ? AND day = ?",
                       (user_id, module, day))
    return row["used"] if row else 0


@app.get("/api/search/ai/quota")
def ai_quota(request: Request, module: str):
    u = require_user(request)
    used = _ai_used_today(u["id"], module)
    return {**ai_search.quota_info(module, used), "resets_at": guinea_next_reset(),
            "timezone": "Africa/Malabo (UTC+1)"}


@app.post("/api/search/ai")
def ai_search_endpoint(data: AiSearchIn, request: Request):
    """«Buscar con IA»: gris desactivada, verde activada, rojo no disponible (9.1).
    Cuotas diarias: Compra-Venta 10, Vehículos 10, Viviendas y Terrenos 20, Servicios 20."""
    u = require_user(request)
    if data.module not in catalog.AI_SEARCH_DAILY_QUOTA:
        raise HTTPException(400, "Módulo no válido para Buscar con IA.")
    used = _ai_used_today(u["id"], data.module)
    if not ai_search.check_daily_quota(data.module, used):
        info = ai_search.quota_info(data.module, used)
        raise HTTPException(429, f"Cuota diaria de Buscar con IA agotada ({info['daily_limit']}/día). Se renueva cada día.")
    parsed = ai_search.parse_ai_query(data.query)
    need_like = {
        "id": None, "module": data.module,
        "title": parsed.raw_query, "description": parsed.raw_query,
        "listing_type": "alquiler" if parsed.rental else "venta",
        "budget_max": parsed.budget_max, "city": parsed.location,
        "brand": parsed.brands[0] if parsed.brands else None,
        "model": " ".join(parsed.model_terms) if parsed.model_terms else None,
        "condition": parsed.condition, "tags": parsed.keywords,
        "complete_vehicle": data.module == "vehiculos" and parsed.exclude_parts,
        "status": "activa", "any_category": True, "any_city": False,
    }
    rows = db.query("SELECT * FROM listings WHERE status = 'activa' AND sold = 0 AND module = ?", (data.module,))
    listings = [listing_dict(r) for r in rows]
    matches = matching.match_need_to_listings(need_like, listings, limit=30)
    relaxed = False
    if not matches:
        # Fallback semántico: SOLO publicaciones que superan las condiciones obligatorias.
        # Nunca se completan plazas con publicaciones irrelevantes (documento, Objetivo 2).
        relaxed = True
        candidates = smart_filter(listings, data.query)
        matches = [c for c in candidates if matching.mandatory_checks(need_like, c).passed]
    db.execute(
        """INSERT INTO ai_usage (user_id, module, day, used) VALUES (?,?,?,1)
           ON CONFLICT(user_id, module, day) DO UPDATE SET used = ai_usage.used + 1""",
        (u["id"], data.module, guinea_today()))
    used += 1
    log_event(u["id"], "ai_search", "search", None, data.module, None,
              {"query": data.query, "budget": parsed.budget_max, "location": parsed.location,
               "results": len(matches)})
    results = [m.to_dict() for m in matches] if (matches and hasattr(matches[0], "to_dict")) else matches
    return {
        "state": "verde",
        "interpretation": parsed.to_dict(),
        "quota": ai_search.quota_info(data.module, used),
        "total": len(results),
        "results": results,
        "relaxed": relaxed,
        "note": ("No hay ofertas que cumplan todas las condiciones obligatorias; se muestran solo las que respetan tus condiciones estructuradas, ordenadas por relevancia semántica."
                 if relaxed else
                 "Las condiciones obligatorias se aplicaron antes de ordenar. Nunca se completan plazas con publicaciones irrelevantes."),
    }


@app.get("/api/synonyms")
def synonyms_endpoint(q: str = Query(..., min_length=2), lang: str | None = None):
    """Sinónimos y traducciones ES/EN/FR fusionados de los 3 diccionarios."""
    code = lang if lang in ("es", "en", "fr") else nlp.detect_language(q)
    by_source = thesaurus.synonyms(q, code)
    return {"query": q, "language": code, "sources": by_source,
            "merged": thesaurus.merged_synonyms(q, code), "translations": thesaurus.primary_translations(q, code),
            "dictionaries": thesaurus.status()}


@app.get("/api/recommendations")
def recommendations(request: Request, limit: int = 8):
    """Recomendaciones personalizadas (ALS implícito + contenido) para el usuario."""
    u = require_user(request)
    _ensure_index()
    listings = [listing_dict(r) for r in db.query("SELECT * FROM listings WHERE status = 'activa' AND sold = 0")]
    rec = ml.get_recommender(_all_events(), listings)
    recs = rec.recommend_for_user(u["id"], listings, n=limit)
    out = []
    for r in recs:
        l = next((x for x in listings if x["id"] == r["listing_id"]), None)
        if l:
            out.append({"listing": l, "score": r["score"], "source": r["source"]})
    return {"mode": rec.mode, "recommendations": out}


def _validate_budget(budget_min: float | None, budget_max: float | None) -> None:
    """Presupuesto del comprador en 'Recibir Oferta': mínimo y máximo
    independientes (FCFA). Ambos opcionales; nunca negativos ni inválidos;
    el mínimo no puede superar al máximo."""
    for label, val in (("precio mínimo", budget_min), ("precio máximo", budget_max)):
        if val is not None and (val < 0 or val != val):
            raise HTTPException(400, f"El {label} no puede ser negativo ni inválido.")
    if budget_min is not None and budget_max is not None and budget_min > budget_max:
        raise HTTPException(400, "El precio mínimo no puede superar al precio máximo.")


def _expires_at_from(vigencia_dias: int | None) -> str | None:
    """Fecha de caducidad de la necesidad según su vigencia declarada (§5.1).
    None = sin caducidad. Máximo razonable: 180 días."""
    if vigencia_dias is None:
        return None
    dias = max(1, min(180, int(vigencia_dias)))
    return (datetime.now(timezone.utc) + timedelta(days=dias)).isoformat()


def _evaluar_demanda(need_row: dict) -> dict:
    """Clasificación A/B/C de una necesidad frente al catálogo ACTIVO real
    (§5.2). Si la búsqueda falla por un problema técnico, se devuelve
    'fallo_tecnico' en lugar de fingir una inexistencia de ofertas."""
    try:
        rows = db.query("SELECT * FROM listings WHERE status = 'activa' AND sold = 0")
        return demand_engine.evaluate_demand(need_dict(need_row),
                                             [listing_dict(r) for r in rows])
    except Exception:
        return {"estado": "fallo_tecnico", "mensaje": "La evaluación de tu demanda no pudo completarse; se reintentará automáticamente.",
                "coincidencias": [], "alternativas": [], "demanda_no_cubierta": False}


def _demanda_no_cubierta_a_referentes(need_row: dict) -> int:
    """
§5.2 escenario C, paso 8: notifica a los vendedores REFERENTES de la
    categoría que existe demanda no cubierta, con datos AGREGADOS y SIN datos
    personales del comprador (ni identidad, ni contacto, ni señales privadas).
    PROMPT 2 §5-§6: solo especialistas (exacto/compatible) reciben la
    notificación; 'compradores_confirmados' cuenta SOLO necesidades confirmadas,
    vigentes y de personas distintas. Idempotente por dedupe_key semanal."""
    # La demanda solo se distribuye a vendedores si el comprador ha
    # autorizado expresamente las oportunidades. La confirmación de una
    # necesidad NO sustituye este consentimiento independiente.
    propietario = db.query_one(
        "SELECT consent_opportunities FROM users WHERE id = ?",
        (need_row.get("owner_id"),))
    if not propietario or not bool(propietario.get("consent_opportunities")):
        return 0
    try:
        rows = db.query("SELECT * FROM listings WHERE status = 'activa' AND sold = 0")
        users = db.query("SELECT * FROM users")
        users_by_id = {x["id"]: x for x in users}
        # PROMPT 2 §5: la necesidad completa permite clasificar por
        # especialización real (producto/marca/modelo), no por categoría amplia.
        referentes = demand_engine.referent_sellers(need_row["module"], need_row.get("category"),
                                                    [listing_dict(r) for r in rows], users_by_id,
                                                    need=need_dict(need_row))
        # Agrupación de demandas equivalentes: SOLO confirmadas y VIGENTES
        # (PROMPT 2 §6: pendientes/caducadas/canceladas jamás son compradores
        # confirmados; la misma persona se cuenta una sola vez).
        ahora = db.now_iso()
        misma_cat = [dict(n) for n in db.query(
            "SELECT * FROM needs WHERE module = ?", (need_row["module"],))
            if (n.get("category") or None) == (need_row.get("category") or None)
            and n.get("demand_state") in demand_engine.ESTADOS_DEMANDA_CONFIRMADA
            and not (n.get("expires_at") and str(n["expires_at"]) < ahora)]
        equivalentes = demand_engine.group_equivalent_needs(misma_cat)
        grupo = next((g for g in equivalentes if need_row["id"] in g["need_ids"]), None)
        semana = datetime.now(timezone.utc).isocalendar()
        # La necesidad origen, si está confirmada y vigente, cuenta como 1.
        confirmada_vigente = (need_row.get("demand_state") in demand_engine.ESTADOS_DEMANDA_CONFIRMADA
                              and not (need_row.get("expires_at") and str(need_row["expires_at"]) < ahora))
        compradores = (grupo or {}).get("compradores_confirmados", 0) or (1 if confirmada_vigente else 0)
        notificados = 0
        for ref in referentes:
            # PROMPT 2 §5: solo especialistas (exacto/compatible) reciben la
            # notificación comercial; 'vendedor_relacionado' queda para análisis.
            if ref.get("nivel") not in demand_engine.NIVELES_NOTIFICABLES:
                continue
            dedupe = f"dnc:{need_row['id']}:{ref['seller_id']}:{semana[0]}-W{semana[1]:02d}"
            payload = {
                "tipo": "demanda_no_cubierta",
                "module": need_row["module"],
                "category": need_row.get("category"),
                "requisitos_generales": {
                    "titulo_generico": (need_row.get("category") or need_row.get("module")),
                    "presupuesto_max": bool(need_row.get("budget_max")),
                    "ciudades": sorted({c for c in ([need_row.get("city")] if need_row.get("city") else []) if c}),
                },
                # DATOS AGREGADOS del grupo de demanda equivalente, sin identidad:
                "compradores_confirmados": compradores,
                "presupuestos_rango": {
                    "min": min((grupo or {}).get("presupuestos", []) or [0]) or None,
                    "max": max((grupo or {}).get("presupuestos", []) or [0]) or None,
                },
                "no_lleva_datos_personales": True,
            }
            insertada = False
            if db.backend() == "postgres":
                sql = ("INSERT INTO opportunities (seller_id, type, payload, distributed_at, dedupe_key) "
                       "VALUES (?,?,?,?,?) ON CONFLICT (dedupe_key) WHERE dedupe_key IS NOT NULL DO NOTHING")
            else:
                sql = ("INSERT OR IGNORE INTO opportunities (seller_id, type, payload, distributed_at, dedupe_key) "
                       "VALUES (?,?,?,?,?)")
            try:
                insertada = db.execute_rowcount(sql, (ref["seller_id"], "demanda_no_cubierta",
                                                      jd(payload), db.now_iso(), dedupe)) > 0
            except Exception:
                insertada = False
            if insertada:
                # Privacidad: nunca identidad ni contacto; el número de
                # compradores confirmados SOLO se cifra cuando hay confirmación.
                detalle = (f" (datos agregados, compradores confirmados: {compradores})"
                           if compradores >= 1 else
                           " (demanda reciente de la categoría; aún sin confirmaciones suficientes para cifrarla)")
                notify(ref["seller_id"], "demanda_no_cubierta",
                       "Hay demanda de mercado en tu especialidad",
                       f"Se detectó demanda sin oferta suficiente en «{need_row.get('category') or need_row['module']}» "
                       + detalle)
                notificados += 1
        return notificados
    except Exception:
        return 0

@app.post("/api/needs")
def create_need(data: NeedCreate, request: Request):
    u = require_user(request)
    if data.module not in catalog.MODULES:
        raise HTTPException(400, "Módulo no válido.")
    if data.category and data.category not in catalog.CATEGORIES.get(data.module, []):
        raise HTTPException(400, "Categoría no válida para este módulo.")
    _validate_budget(data.budget_min, data.budget_max)
    nid_sql = """INSERT INTO needs (owner_id, module, category, any_category, listing_type, title, description,
               budget_max, budget_min, city, any_city, brand, model, condition, tags, complete_vehicle,
               wanted_offers, demand_state, demand_origin, expires_at, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"""
    nid_params = (u["id"], data.module, data.category, int(data.any_category), data.listing_type, data.title,
                  data.description, data.budget_max, data.budget_min, data.city, int(data.any_city), data.brand,
                  data.model, data.condition, jd(data.tags), int(data.complete_vehicle),
                  max(1, min(10, data.wanted_offers)), "pendiente_confirmacion", "formulario",
                  _expires_at_from(data.vigencia_dias), db.now_iso())
    # Outbox atómico (PROMPT 2 §3): necesidad + evento need_created en la MISMA
    # transacción; una no existe sin la otra.
    with db.atomic() as conn:
        cur = conn.execute(nid_sql, nid_params)
        nid = getattr(cur, "lastrowid", 0) or 0
        log_event(u["id"], "need_created", "need", nid, data.module, data.category,
                  {"title": data.title}, conn=conn)
    need = db.query_one("SELECT * FROM needs WHERE id = ?", (nid,))
    _sync_need_vectors(need_dict(need))
    rows = db.query("SELECT * FROM listings WHERE status = 'activa' AND sold = 0")
    matches = matching.match_need_to_listings(need_dict(need), [listing_dict(r) for r in rows],
                                              limit=data.wanted_offers)
    if bool(u.get("consent_opportunities")):
        for m in matches:
            lrow = db.query_one("SELECT * FROM listings WHERE id = ?", (m.listing["id"],))
            notify(lrow["owner_id"], "nueva_coincidencia", "Un comprador necesita lo que ofreces",
                   f"«{data.title}» — compatibilidad {int(m.score*100)}%")
            notify(u["id"], "nueva_coincidencia", "Oferta compatible con tu necesidad",
                   f"«{m.listing['title']}» — compatibilidad {int(m.score*100)}%")
    uncovered = opportunities.detect_uncovered_demand(need_dict(need), [listing_dict(r) for r in rows])
    # Escenarios A/B/C (§5.2): resultado explicado para el comprador desde el
    # primer momento, con estado de la máquina de estados de la demanda (§6.2).
    resultado = _evaluar_demanda(need)
    return {"ok": True, "id": nid, "instant_matches": [m.to_dict() for m in matches],
            "uncovered_demand": uncovered, "resultado": resultado,
            "demand_state": need_dict(need)["demand_state"]}


@app.get("/api/needs")
def my_needs(request: Request):
    u = require_user(request)
    rows = db.query("SELECT * FROM needs WHERE owner_id = ? ORDER BY created_at DESC", (u["id"],))
    return {"results": [need_dict(n) for n in rows]}


@app.post("/api/needs/{need_id}/request-offers")
def request_offers(need_id: int, request: Request):
    """Solicitar ofertas: busca exclusivamente ofertas compatibles; si se piden 3
    y solo hay 2 compatibles, presenta 2 (nunca rellena con irrelevantes)."""
    u = require_user(request)
    need = db.query_one("SELECT * FROM needs WHERE id = ?", (need_id,))
    if not need or need["owner_id"] != u["id"]:
        raise HTTPException(404, "Necesidad no encontrada.")
    rows = db.query("SELECT * FROM listings WHERE status = 'activa' AND sold = 0")
    matches = matching.match_need_to_listings(need_dict(need), [listing_dict(r) for r in rows],
                                              limit=need["wanted_offers"])
    db.execute("UPDATE needs SET search_signals = search_signals + 1 WHERE id = ?", (need_id,))
    log_event(u["id"], "click", "request_offers", need_id, need["module"], need["category"])
    return {
        "requested": need["wanted_offers"],
        "found": len(matches),
        "note": (f"Se solicitaban {need['wanted_offers']} propuestas; se presentan {len(matches)} coincidencias válidas."
                 if len(matches) < need["wanted_offers"]
                 else "Todas las plazas cubiertas con coincidencias válidas."),
        "offers": [m.to_dict() for m in matches],
    }


@app.get("/api/needs/{need_id}/matches")
def need_matches(need_id: int, request: Request):
    u = require_user(request)
    need = db.query_one("SELECT * FROM needs WHERE id = ?", (need_id,))
    if not need or need["owner_id"] != u["id"]:
        raise HTTPException(404, "Necesidad no encontrada.")
    rows = db.query("SELECT * FROM listings WHERE status = 'activa' AND sold = 0")
    matches = matching.match_need_to_listings(need_dict(need), [listing_dict(r) for r in rows], limit=10)
    return {"results": [m.to_dict() for m in matches],
            "demand_state": need_dict(need)["demand_state"]}


# ---------------------------------------------------------------- §6 DEMANDA CONFIRMADA: máquina de estados
# Estados persistentes en needs.demand_state (§6.2): pendiente_confirmacion →
# confirmada/en_busqueda → con_coincidencias | con_alternativas | no_resuelta →
# pausada | cancelada | satisfecha | caducada. Los estados reflejan la situación
# real; nunca son etiquetas decorativas.


def _get_need_propio(need_id: int, u: dict) -> dict:
    need = db.query_one("SELECT * FROM needs WHERE id = ?", (need_id,))
    if not need or need["owner_id"] != u["id"]:
        raise HTTPException(404, "Necesidad no encontrada.")
    return need


def _actualizar_estado_demanda(need_id: int, estado: str) -> None:
    db.execute("UPDATE needs SET demand_state = ?, demand_updated_at = ? WHERE id = ?",
               (estado, db.now_iso(), need_id))


@app.get("/api/needs/{need_id}/resultado")
def need_resultado(need_id: int, request: Request):
    """Resultado A/B/C actual de la necesidad, con estado de la máquina (§6.2)."""
    u = require_user(request)
    need = _get_need_propio(need_id, u)
    resultado = _evaluar_demanda(need)
    # El estado persistido se sincroniza con la evaluación actual (salvo
    # estados finales administrativos: pausada/cancelada/satisfecha/caducada).
    estado_actual = need.get("demand_state") or "pendiente_confirmacion"
    if estado_actual not in ("pausada", "cancelada", "satisfecha", "caducada"):
        mapa = {"con_coincidencias": "con_coincidencias",
                "con_alternativas": "con_alternativas",
                "no_resuelta": "no_resuelta"}
        nuevo = mapa.get(resultado["estado"], estado_actual)
        if need.get("demand_confirmed_at") and nuevo == estado_actual and estado_actual == "confirmada":
            nuevo = "en_busqueda"
        if nuevo != estado_actual:
            _actualizar_estado_demanda(need_id, nuevo)
            estado_actual = nuevo
    return {"id": need_id, "demand_state": estado_actual,
            "demand_version": need.get("demand_version", 1),
            "expires_at": need.get("expires_at"), "resultado": resultado}


@app.post("/api/needs/{need_id}/confirmar")
def confirm_need(need_id: int, request: Request):
    """Confirmación de la demanda (§6.3): fija fecha/hora, versión, y guarda un
    SNAPSHOT inmutable de las condiciones con las que se confirmó. Ejecuta la
    evaluación A/B/C y fija el estado real. Si queda NO RESUELTA, activa el
    escenario C: vendedores referentes informados con datos agregados."""
    u = require_user(request)
    need = _get_need_propio(need_id, u)
    if (need.get("demand_state") or "") in ("cancelada", "satisfecha", "caducada"):
        raise HTTPException(400, "Esta necesidad ya está cerrada; crea una nueva si la necesitas.")
    snapshot = {
        "titulo": need.get("title"), "module": need.get("module"), "category": need.get("category"),
        "listing_type": need.get("listing_type"), "budget_min": need.get("budget_min"),
        "budget_max": need.get("budget_max"), "city": need.get("city"), "any_city": bool(need.get("any_city")),
        "brand": need.get("brand"), "model": need.get("model"), "condition": need.get("condition"),
        "tags": need.get("tags"), "wanted_offers": need.get("wanted_offers"),
        "expires_at": need.get("expires_at"),
        "consentimientos": {"oportunidades": bool(u.get("consent_opportunities"))},
    }
    # Outbox atómico (PROMPT 2 §3): la confirmación (operación de negocio) y su
    # evento need_confirmed se guardan en la MISMA transacción.
    with db.atomic() as conn:
        conn.execute(
            "UPDATE needs SET demand_state = 'confirmada', demand_confirmed_at = ?, demand_snapshot = ?, "
            "demand_updated_at = ?, demand_origin = COALESCE(demand_origin, 'formulario') WHERE id = ?",
            (db.now_iso(), jd(snapshot), db.now_iso(), need_id))
        log_event(u["id"], "need_confirmed", "need", need_id, need["module"], need["category"],
                  {"version": need.get("demand_version", 1)}, conn=conn)
    # Evaluación A/B/C al confirmar + estado real resultante
    need = db.query_one("SELECT * FROM needs WHERE id = ?", (need_id,))
    resultado = _evaluar_demanda(need)
    if resultado["estado"] == "con_coincidencias":
        _actualizar_estado_demanda(need_id, "con_coincidencias")
    elif resultado["estado"] == "con_alternativas":
        _actualizar_estado_demanda(need_id, "con_alternativas")
    elif resultado["estado"] == "no_resuelta":
        _actualizar_estado_demanda(need_id, "no_resuelta")
        _demanda_no_cubierta_a_referentes(need)
    else:
        _actualizar_estado_demanda(need_id, "en_busqueda")
    return {"ok": True, "id": need_id, "demand_state": db.query_one(
        "SELECT demand_state FROM needs WHERE id = ?", (need_id,))["demand_state"],
        "resultado": resultado}


@app.post("/api/needs/{need_id}/pausar")
def pause_need(need_id: int, request: Request):
    """Pausa: deja de distribuirse y reevaluarse sin perder sus condiciones."""
    u = require_user(request)
    _get_need_propio(need_id, u)
    _actualizar_estado_demanda(need_id, "pausada")
    return {"ok": True, "id": need_id, "demand_state": "pausada"}


@app.post("/api/needs/{need_id}/reactivar")
def resume_need(need_id: int, request: Request):
    """Reactiva una necesidad pausada (vuelve a evaluación real)."""
    u = require_user(request)
    need = _get_need_propio(need_id, u)
    if (need.get("demand_state") or "") != "pausada":
        raise HTTPException(400, "Solo puede reactivarse una necesidad pausada.")
    resultado = _evaluar_demanda(need)
    mapa = {"con_coincidencias": "con_coincidencias", "con_alternativas": "con_alternativas",
            "no_resuelta": "no_resuelta"}
    nuevo = mapa.get(resultado["estado"], "en_busqueda")
    _actualizar_estado_demanda(need_id, nuevo)
    return {"ok": True, "id": need_id, "demand_state": nuevo, "resultado": resultado}


@app.post("/api/needs/{need_id}/cancelar")
def cancel_need(need_id: int, request: Request):
    u = require_user(request)
    need = _get_need_propio(need_id, u)
    # Outbox atómico (PROMPT 2 §3): estado + evento en la misma transacción.
    with db.atomic() as conn:
        conn.execute("UPDATE needs SET demand_state = 'cancelada', demand_updated_at = ? WHERE id = ?",
                     (db.now_iso(), need_id))
        log_event(u["id"], "need_cancelled", "need", need_id, need["module"], need["category"], conn=conn)
    return {"ok": True, "id": need_id, "demand_state": "cancelada"}


@app.post("/api/needs/{need_id}/satisfecha")
def satisfy_need(need_id: int, request: Request):
    """El comprador cierra su necesidad como satisfecha: etiqueta FIABLE de
    aprendizaje para el sistema (§7.5)."""
    u = require_user(request)
    need = _get_need_propio(need_id, u)
    # Outbox atómico (PROMPT 2 §3): estado + evento en la misma transacción.
    with db.atomic() as conn:
        conn.execute("UPDATE needs SET demand_state = 'satisfecha', demand_updated_at = ? WHERE id = ?",
                     (db.now_iso(), need_id))
        log_event(u["id"], "need_satisfied", "need", need_id, need["module"], need["category"], conn=conn)
    return {"ok": True, "id": need_id, "demand_state": "satisfecha"}


# ---------------------------------------------------------------- §7 DETECCIÓN DE INTENCIÓN
# Determinista y explicable. NUNCA convierte una predicción en demanda:
# la confirmación humana es obligatoria (§7.4) y su respuesta se registra
# como etiqueta de aprendizaje (§7.5).


def _detectar_demanda_intencionada(u: dict) -> dict | None:
    """Clasifica la intención del usuario con sus eventos permitidos y persiste
    (upsert idempotente) la demanda detectada en detected_demands. Privacidad:
    detected_demands NO se expone a vendedores; solo alimentan métricas
    agregadas y la confirmación AL PROPIO usuario."""
    nivel = intent_engine.classify_user_intent(_all_events(), u["id"])
    if not nivel:
        return None
    dedupe = f"dd:{u['id']}:{nivel['module']}:{nivel.get('category') or '(sin)'}"
    previa = db.query_one("SELECT * FROM detected_demands WHERE dedupe_key = ?", (dedupe,))
    signals_json = json.dumps(nivel["signals"], ensure_ascii=False)
    if previa:
        db.execute("UPDATE detected_demands SET level = ?, confidence = ?, signals = ?, summary = ?, updated_at = ? WHERE id = ?",
                   (nivel["level"], nivel["confidence"], signals_json, nivel["summary"], db.now_iso(), previa["id"]))
        nivel["id"] = previa["id"]
        nivel["feedback"] = previa.get("feedback")
    else:
        nid = db.execute(
            "INSERT INTO detected_demands (user_id, module, category, summary, level, confidence, signals, need_id, dedupe_key, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (u["id"], nivel["module"], nivel.get("category"), nivel["summary"], nivel["level"],
             nivel["confidence"], signals_json, None, dedupe, db.now_iso(), db.now_iso()))
        nivel["id"] = nid
        nivel["feedback"] = None
    nivel["pide_confirmacion"] = False
    nivel["pregunta"] = None
    if intent_engine.pide_confirmacion(nivel["level"], nivel["confidence"]) and nivel["feedback"] is None:
        nivel["pide_confirmacion"] = True
        nivel["pregunta"] = intent_engine.CONFIRMACION_PREGUNTA.format(
            categoria=(nivel.get("category") or "productos de tu interés"),
            modulo=nivel["module"])
    return nivel


@app.get("/api/intent/mi-estado")
def intent_mi_estado(request: Request):
    """Estado de intención del PROPIO usuario (§7.2-§7.4). Niveles: busqueda /
    interes / intencion / demanda_confirmada. Solo con intención acreditada
    (≥0.6) se ofrece la confirmación humana. Una búsqueda aislada JAMÁS genera
    una demanda ni un lead: devuelve nivel 'busqueda' de baja confianza."""
    u = require_user(request)
    nivel = _detectar_demanda_intencionada(u)
    if not nivel:
        return {"level": None, "summary": "Sin actividad reciente suficiente para estimar intención.",
                "signals": [], "pide_confirmacion": False}
    return nivel


@app.post("/api/intent/{detected_id}/confirmar")
def intent_confirmar(detected_id: int, data: IntentConfirm | None = None, request: Request = None):
    """El usuario CONFIRMA la necesidad detectada (§7.4). UNIFICACIÓN (PROMPT 2
    §4): exactamente el mismo servicio de dominio y las mismas garantías que el
    formulario — validación de módulo/categoría/presupuesto, snapshot de
    confirmación, versión, demand_confirmed_at, vigencia, consentimientos y
    registro del ORIGEN ('intencion_detectada'). El usuario puede revisar y
    corregir los datos antes de confirmar (cuerpo opcional). NUNCA se crea una
    confirmación automática por detectar una intención."""
    u = require_user(request)
    dd = db.query_one("SELECT * FROM detected_demands WHERE id = ?", (detected_id,))
    if not dd or dd["user_id"] != u["id"]:
        raise HTTPException(404, "Señal de intención no encontrada.")
    if dd.get("feedback") == "rechazada":
        raise HTTPException(400, "Esta señal fue rechazada por ti; ya no se ofrece.")
    corr = data or IntentConfirm()

    # Recuperar las consultas observadas y analizarlas con NLP local. Esto solo
    # prellena el formulario: NUNCA confirma ni crea demanda por sí solo.
    signals = dd.get("signals") or []
    if isinstance(signals, str):
        try:
            signals = json.loads(signals)
        except (json.JSONDecodeError, ValueError):
            signals = []
    query = next((q for signal in signals if isinstance(signal, dict)
                  and signal.get("tipo") == "consultas_recientes"
                  for q in signal.get("consultas", []) if q), None)
    parsed_query = None
    if query:
        try:
            from .engine.ai_search import parse_ai_query
            parsed_query = parse_ai_query(query)
        except Exception:
            parsed_query = None

    # Datos inferidos de la consulta + correcciones explícitas del usuario.
    def _valor(campo, por_defecto=None):
        v = getattr(corr, campo, None)
        return v if v is not None else por_defecto

    module = _valor("module", dd["module"])
    categoria = _valor("category", dd.get("category"))
    titulo = _valor("title") or query or (f"{categoria or 'Producto'} que busco ({module})")
    if module not in catalog.MODULES:
        raise HTTPException(400, "Módulo no válido.")
    if categoria and categoria not in catalog.CATEGORIES.get(module, []):
        raise HTTPException(400, "Categoría no válida para este módulo.")
    inferred_budget_min = getattr(parsed_query, "budget_min", None) if parsed_query else None
    inferred_budget_max = getattr(parsed_query, "budget_max", None) if parsed_query else None
    budget_min = _valor("budget_min", inferred_budget_min)
    budget_max = _valor("budget_max", inferred_budget_max)
    _validate_budget(budget_min, budget_max)
    inferred_listing_type = ("alquiler" if module == "viviendas_terrenos" and parsed_query and parsed_query.rental
                             else catalog.LISTING_TYPES[module][0])
    listing_type = _valor("listing_type", inferred_listing_type)
    if listing_type not in catalog.LISTING_TYPES.get(module, []):
        raise HTTPException(400, "Tipo de publicación no válido para este módulo.")
    inferred_brand = parsed_query.brands[0] if parsed_query and len(parsed_query.brands) == 1 else None
    inferred_model = " ".join(parsed_query.model_terms) if parsed_query and parsed_query.model_terms else None
    inferred_city = parsed_query.location if parsed_query else None
    inferred_condition = parsed_query.condition if parsed_query else None

    # Snapshot de lo que el usuario revisará y confirmará.
    now = db.now_iso()
    snapshot = {
        "titulo": titulo, "module": module, "category": categoria,
        "listing_type": listing_type, "budget_min": budget_min, "budget_max": budget_max,
        "city": _valor("city", inferred_city), "any_city": bool(_valor("any_city", False)),
        "brand": _valor("brand", inferred_brand), "model": _valor("model", inferred_model),
        "condition": _valor("condition", inferred_condition),
        "tags": _valor("tags", []),
        "complete_vehicle": bool(_valor("complete_vehicle", bool(parsed_query and parsed_query.exclude_parts))),
        "wanted_offers": max(1, min(10, _valor("wanted_offers", 3) or 3)),
        "expires_at": _expires_at_from(_valor("vigencia_dias", 30)),
        "consentimientos": {"oportunidades": bool(u.get("consent_opportunities"))},
        "consulta_origen": query,
        "senales_origen": signals,
        "origen": "intencion_detectada",
    }
    # Outbox atómico (PROMPT 2 §3 y §4): la necesidad confirmada, el feedback de
    # la intención y su evento need_confirmed se guardan en UNA transacción.
    with db.atomic() as conn:
        cur = conn.execute(
            """INSERT INTO needs (owner_id, module, category, any_category, listing_type, title, description,
                   budget_max, budget_min, city, any_city, brand, model, condition, tags, complete_vehicle,
                   wanted_offers, demand_state, demand_confirmed_at, demand_version, demand_snapshot,
                   demand_updated_at, demand_origin, expires_at, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (u["id"], module, categoria, int(bool(_valor("any_category", False))), listing_type, titulo,
             _valor("description", "Necesidad confirmada a partir de tu interés detectado."), budget_max,
             budget_min,  snapshot["city"], int(bool(snapshot["any_city"])), snapshot["brand"],
             snapshot["model"], snapshot["condition"], jd(snapshot["tags"] or []), int(snapshot["complete_vehicle"]),
             snapshot["wanted_offers"], "confirmada", now, 1, jd(snapshot), now,
             "intencion_detectada", snapshot["expires_at"], now))
        nid = getattr(cur, "lastrowid", 0) or 0
        conn.execute("UPDATE detected_demands SET feedback = 'confirmada', need_id = ?, level = 'demanda_confirmada', updated_at = ? WHERE id = ?",
                     (nid, now, detected_id))
        log_event(u["id"], "need_confirmed", "need", nid, module, categoria,
                  {"origen": "intencion_confirmada", "version": 1}, conn=conn)
    # 3) Evaluación A/B/C inmediata (idéntica a la del formulario)
    need = db.query_one("SELECT * FROM needs WHERE id = ?", (nid,))
    resultado = _evaluar_demanda(need)
    if resultado["estado"] == "no_resuelta":
        _actualizar_estado_demanda(nid, "no_resuelta")
        _demanda_no_cubierta_a_referentes(need)
    else:
        _actualizar_estado_demanda(nid, "con_coincidencias" if resultado["estado"] == "con_coincidencias" else "con_alternativas")
    return {"ok": True, "need_id": nid, "origen": "intencion_detectada",
            "demand_version": 1, "resultado": resultado}


@app.post("/api/intent/{detected_id}/rechazar")
def intent_rechazar(detected_id: int, request: Request):
    """El usuario rechaza la sugerencia (§7.5): etiqueta FIABLE de aprendizaje.
    No se vuelve a pedir confirmación de esta señal y NUNCA se presenta su
    actividad como demanda real."""
    u = require_user(request)
    dd = db.query_one("SELECT * FROM detected_demands WHERE id = ?", (detected_id,))
    if not dd or dd["user_id"] != u["id"]:
        raise HTTPException(404, "Señal de intención no encontrada.")
    db.execute("UPDATE detected_demands SET feedback = 'rechazada', updated_at = ? WHERE id = ?",
               (db.now_iso(), detected_id))
    log_event(u["id"], "intent_rechazada", "detected_demand", detected_id, dd["module"], dd.get("category"))
    return {"ok": True, "id": detected_id, "feedback": "rechazada"}


@app.patch("/api/needs/{need_id}")
def update_need(need_id: int, data: NeedUpdate, request: Request):
    u = require_user(request)
    need = db.query_one("SELECT * FROM needs WHERE id = ?", (need_id,))
    if not need:
        raise HTTPException(404, "Necesidad no encontrada.")
    if need["owner_id"] != u["id"]:
        raise HTTPException(403, "Solo el propietario puede editar su necesidad.")
    fields, params = [], []
    if data.title is not None:
        fields.append("title = ?"); params.append(data.title)
    if data.description is not None:
        fields.append("description = ?"); params.append(data.description)
    if data.category is not None:
        if data.category not in catalog.CATEGORIES.get(need["module"], []):
            raise HTTPException(400, "Categoría no válida para este módulo.")
        fields.append("category = ?"); params.append(data.category)
        fields.append("any_category = ?"); params.append(0)
    new_min = data.budget_min if data.budget_min is not None else need["budget_min"]
    new_max = data.budget_max if data.budget_max is not None else need["budget_max"]
    _validate_budget(new_min, new_max)
    if data.budget_min is not None:
        fields.append("budget_min = ?"); params.append(data.budget_min)
    if data.budget_max is not None:
        fields.append("budget_max = ?"); params.append(data.budget_max)
    if data.city is not None:
        fields.append("city = ?"); params.append(data.city)
    if not fields:
        raise HTTPException(400, "Nada que actualizar.")
    params.append(need_id)
    db.execute(f"UPDATE needs SET {', '.join(fields)} WHERE id = ?", tuple(params))
    need = db.query_one("SELECT * FROM needs WHERE id = ?", (need_id,))
    _sync_need_vectors(need_dict(need))
    # §6.3: si la necesidad CONFIRMADA se modifica sustancialmente (título,
    # categoría, marca, modelo, o presupuesto ±20%), su significado cambió:
    # nueva versión y nueva confirmación antes de volver a distribuirse.
    sustancial = False
    if need.get("demand_confirmed_at"):
        snap = need.get("demand_snapshot") or {}
        if isinstance(snap, str):
            try:
                snap = json.loads(snap)
            except (json.JSONDecodeError, ValueError):
                snap = {}
        cambios = []
        if data.title is not None and data.title != snap.get("titulo"):
            cambios.append("titulo")
        if data.category is not None and data.category != snap.get("category"):
            cambios.append("categoria")
        if data.city is not None and data.city != snap.get("city"):
            cambios.append("ubicacion")
        for campo, previo in (("budget_max", snap.get("budget_max")), ("budget_min", snap.get("budget_min"))):
            nuevo = {"budget_max": data.budget_max, "budget_min": data.budget_min}[campo]
            if nuevo is not None and previo:
                if abs(nuevo - float(previo)) > 0.2 * abs(float(previo)):
                    cambios.append(campo)
        if cambios:
            sustancial = True
            db.execute("UPDATE needs SET demand_version = COALESCE(demand_version, 1) + 1, "
                       "demand_state = 'pendiente_confirmacion', demand_confirmed_at = NULL, demand_updated_at = ? WHERE id = ?",
                       (db.now_iso(), need_id))
            notify(u["id"], "reconfirmacion",
                   "Tu necesidad cambió sustancialmente",
                   "Cambios: " + ", ".join(sorted(set(cambios))) + ". Confírmala de nuevo para seguir distribuyéndola.")
    return {"ok": True, "id": need_id,
            "cambio_sustancial": sustancial,
            "demand_state": need_dict(need)["demand_state"] if not sustancial else "pendiente_confirmacion"}


@app.delete("/api/needs/{need_id}")
def delete_need(need_id: int, request: Request):
    u = require_user(request)
    need = db.query_one("SELECT * FROM needs WHERE id = ?", (need_id,))
    if not need or need["owner_id"] != u["id"]:
        raise HTTPException(404, "Necesidad no encontrada.")
    db.execute("UPDATE needs SET status = 'cerrada' WHERE id = ?", (need_id,))
    vector_store.delete_need_vectors(need_id)
    return {"ok": True}


@app.post("/api/calls/check")
def call_check(data: CallCheckIn, request: Request):
    """Revela el teléfono SOLO con oferta activa, necesidad activa, compatibilidad
    >= 90%, condiciones obligatorias cumplidas, sin incompatibilidades y teléfono
    verificado (Objetivo 2)."""
    u = require_user(request)
    need = db.query_one("SELECT * FROM needs WHERE id = ?", (data.need_id,))
    listing = db.query_one("SELECT * FROM listings WHERE id = ?", (data.listing_id,))
    if not need or not listing:
        raise HTTPException(404, "Necesidad o publicación no encontrada.")
    # Una llamada solo puede solicitarla el propietario de la necesidad confirmada.
    if need["owner_id"] != u["id"]:
        raise HTTPException(404, "Necesidad o publicación no encontrada.")
    if need.get("status") != "activa" or need.get("demand_state") != "confirmada":
        return {"eligible": False, "reasons": ["La necesidad debe estar activa y confirmada."], "phone": None}
    if listing.get("status") != "activa" or bool(listing.get("sold")):
        return {"eligible": False, "reasons": ["La publicación no está disponible."], "phone": None}
    expires_at = listing.get("expires_at")
    if expires_at:
        try:
            expiry = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=timezone.utc)
            if expiry <= datetime.now(timezone.utc):
                return {"eligible": False, "reasons": ["La publicación ha caducado."], "phone": None}
        except (TypeError, ValueError):
            return {"eligible": False, "reasons": ["No se pudo validar la caducidad de la publicación."], "phone": None}
    seller = db.query_one("SELECT * FROM users WHERE id = ?", (listing["owner_id"],))
    if not seller:
        raise HTTPException(404, "Vendedor no encontrado.")
    eligibility = matching.call_eligibility(need_dict(need), listing_dict(listing), bool(seller["phone_verified"]))
    if not eligibility["eligible"]:
        return {"eligible": False, **eligibility, "phone": None}
    log_event(u["id"], "contact", "listing", listing["id"], listing["module"], listing["category"],
              {"channel": "llamada"})
    return {"eligible": True, **eligibility, "phone": seller["phone"]}
