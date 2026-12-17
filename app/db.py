"""Capa de datos de ViMarket: SQLite (sin dependencias externas de pago)."""
from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import datetime, timezone

DB_PATH = os.environ.get("VIMARKET_DB", os.path.join(os.path.dirname(__file__), "..", "vimarket.db"))
POSTGRES_URL = os.environ.get("VIMARKET_DATABASE_URL", "").strip()


def backend() -> str:
    return "postgres" if POSTGRES_URL else "sqlite"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    name TEXT NOT NULL,
    phone TEXT DEFAULT '',
    phone_verified INTEGER DEFAULT 0,
    user_type TEXT DEFAULT 'particular',
    city TEXT DEFAULT 'Bata',
    plan TEXT DEFAULT 'sin_tienda',
    plan_period TEXT,
    plan_expires TEXT,
    balance INTEGER DEFAULT 0,
    normal_balance INTEGER DEFAULT 0,
    welcome_balance INTEGER DEFAULT 0,
    welcome_expires_at TEXT,
    welcome_granted INTEGER DEFAULT 0,
    welcome_accepted INTEGER DEFAULT 0,
    welcome_offer_limit_type TEXT,
    welcome_offer_expires_at TEXT,
    enterprise_bonus_balance INTEGER DEFAULT 0,
    enterprise_bonus_expires_at TEXT,
    enterprise_bonus_granted INTEGER DEFAULT 0,
    consent_opportunities INTEGER DEFAULT 0,
    consent_campaigns INTEGER DEFAULT 0,
    equity_score REAL DEFAULT 1.0,
    language TEXT DEFAULT 'es',
    is_admin INTEGER DEFAULT 0,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS phone_codes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    code TEXT NOT NULL,
    created_at TEXT,
    expires_at TEXT,
    attempts INTEGER DEFAULT 0,
    used INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS payment_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reference TEXT UNIQUE NOT NULL,
    user_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    plan TEXT,
    period TEXT,
    amount INTEGER NOT NULL,
    method TEXT DEFAULT 'muni_dinero',
    payer_note TEXT DEFAULT '',
    status TEXT DEFAULT 'pendiente',
    reviewed_by INTEGER,
    reviewed_at TEXT,
    applied INTEGER DEFAULT 0,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS shops (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    module TEXT NOT NULL,
    contact TEXT DEFAULT '',
    identity TEXT DEFAULT '',
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS listings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL,
    shop_id INTEGER,
    module TEXT NOT NULL,
    category TEXT NOT NULL,
    listing_type TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT DEFAULT '',
    price REAL,
    currency TEXT DEFAULT 'FCFA',
    city TEXT DEFAULT 'Bata',
    photos TEXT DEFAULT '[]',
    tags TEXT DEFAULT '[]',
    attributes TEXT DEFAULT '{}',
    brand TEXT,
    model TEXT,
    condition TEXT,
    is_part INTEGER DEFAULT 0,
    complete_vehicle INTEGER DEFAULT 0,
    status TEXT DEFAULT 'activa',
    sold INTEGER DEFAULT 0,
    featured INTEGER DEFAULT 0,
    promoted INTEGER DEFAULT 0,
    promoted_until TEXT,
    views INTEGER DEFAULT 0,
    clicks INTEGER DEFAULT 0,
    favorites_count INTEGER DEFAULT 0,
    embedding_state TEXT,
    embedding_provider TEXT,
    embedding_meta TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS needs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL,
    module TEXT NOT NULL,
    category TEXT,
    any_category INTEGER DEFAULT 0,
    listing_type TEXT DEFAULT 'venta',
    title TEXT NOT NULL,
    description TEXT DEFAULT '',
    budget_max REAL,
    budget_min REAL,
    city TEXT,
    any_city INTEGER DEFAULT 0,
    brand TEXT,
    model TEXT,
    condition TEXT,
    tags TEXT DEFAULT '[]',
    complete_vehicle INTEGER DEFAULT 0,
    status TEXT DEFAULT 'activa',
    search_signals INTEGER DEFAULT 0,
    views INTEGER DEFAULT 0,
    wanted_offers INTEGER DEFAULT 3,
    embedding_state TEXT,
    embedding_provider TEXT,
    embedding_meta TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_a INTEGER NOT NULL,
    user_b INTEGER NOT NULL,
    listing_id INTEGER,
    need_id INTEGER,
    created_at TEXT,
    last_message_at TEXT
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL,
    sender_id INTEGER NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT,
    read INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS favorites (
    user_id INTEGER NOT NULL,
    listing_id INTEGER NOT NULL,
    created_at TEXT,
    PRIMARY KEY (user_id, listing_id)
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    session_id TEXT,
    event_type TEXT NOT NULL,
    target_type TEXT,
    target_id INTEGER,
    module TEXT,
    category TEXT,
    meta TEXT DEFAULT '{}',
    ts TEXT
);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    type TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT DEFAULT '',
    read INTEGER DEFAULT 0,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    amount INTEGER NOT NULL,
    concept TEXT NOT NULL,
    balance_after INTEGER,
    normal_after INTEGER,
    welcome_after INTEGER,
    enterprise_after INTEGER,
    operation_id TEXT UNIQUE,
    request_fingerprint TEXT,
    kind TEXT DEFAULT 'movimiento',
    balance_before INTEGER,
    expires_at TEXT,
    origin TEXT,
    confirmed INTEGER DEFAULT 1,
    ts TEXT
);
CREATE TABLE IF NOT EXISTS promotions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    listing_id INTEGER NOT NULL,
    price INTEGER NOT NULL,
    starts TEXT,
    ends TEXT,
    status TEXT DEFAULT 'activa'
);
CREATE TABLE IF NOT EXISTS banners (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    space TEXT NOT NULL,
    module TEXT,
    content_url TEXT,
    title TEXT DEFAULT '',
    weeks INTEGER DEFAULT 1,
    price INTEGER NOT NULL,
    starts TEXT,
    ends TEXT,
    status TEXT DEFAULT 'activa'
);
CREATE TABLE IF NOT EXISTS sponsored (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    position TEXT NOT NULL,
    listing_id INTEGER NOT NULL,
    weeks INTEGER DEFAULT 1,
    price INTEGER NOT NULL,
    starts TEXT,
    ends TEXT,
    status TEXT DEFAULT 'activa'
);
CREATE TABLE IF NOT EXISTS sponsored_slot_locks (
    position TEXT PRIMARY KEY
);
INSERT OR IGNORE INTO sponsored_slot_locks (position)
VALUES ('q1_p1'), ('q1_p2'), ('q2_p1'), ('q2_p2');
CREATE TABLE IF NOT EXISTS campaigns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    seller_id INTEGER NOT NULL,
    products TEXT NOT NULL,
    package_size INTEGER NOT NULL,
    price INTEGER NOT NULL,
    status TEXT DEFAULT 'activa',
    results TEXT DEFAULT '{}',
    reached TEXT DEFAULT '[]',
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS opportunities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    seller_id INTEGER NOT NULL,
    type TEXT NOT NULL,
    payload TEXT DEFAULT '{}',
    distributed_at TEXT,
    claimed INTEGER DEFAULT 0,
    dedupe_key TEXT UNIQUE,
    dismissed INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS ai_usage (
    user_id INTEGER NOT NULL,
    module TEXT NOT NULL,
    day TEXT NOT NULL,
    used INTEGER DEFAULT 0,
    PRIMARY KEY (user_id, module, day)
);

-- Demanda detectada proactivamente (PROMPT 1 §7): niveles de comportamiento
-- (busqueda/interes/intencion/demanda_confirmada) con confianza, procedencia
-- de las senales y registro de aprendizaje (confirmacion/rechazo del usuario).
-- NUNCA se expone a vendedores: solo agregados sin identidad.
CREATE TABLE IF NOT EXISTS detected_demands (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    module TEXT NOT NULL,
    category TEXT,
    summary TEXT DEFAULT '',
    level TEXT NOT NULL DEFAULT 'busqueda',
    confidence REAL DEFAULT 0.0,
    signals TEXT DEFAULT '[]',
    feedback TEXT,
    need_id INTEGER,
    dedupe_key TEXT UNIQUE,
    created_at TEXT,
    updated_at TEXT
);

-- Seguridad transversal (PROMPT 1 §9): senales de riesgo con puntuacion,
-- motivo, version de reglas, accion gradual y revision administrativa.
CREATE TABLE IF NOT EXISTS risk_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    tipo TEXT NOT NULL,
    senales TEXT DEFAULT '[]',
    score REAL DEFAULT 0.0,
    motivo TEXT DEFAULT '',
    version TEXT DEFAULT '',
    accion TEXT DEFAULT 'observacion',
    revisado INTEGER DEFAULT 0,
    resultado TEXT,
    dedupe_key TEXT UNIQUE,
    created_at TEXT
);

-- Moderacion de imagenes: SOLO OCR de numeros de telefono (PROMPT 1 §10).
CREATE TABLE IF NOT EXISTS image_moderations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    storage_key TEXT,
    decision TEXT NOT NULL,
    evidencia TEXT DEFAULT '{}',
    engine TEXT DEFAULT '',
    created_at TEXT,
    reviewed_by INTEGER,
    reviewed_at TEXT,
    review_result TEXT
);

-- Estado del sistema (marca de agua de procesamiento de eventos, etc.):
-- consumidores idempotentes y reanudables.
CREATE TABLE IF NOT EXISTS system_state (
    key TEXT PRIMARY KEY,
    value TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS job_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_name TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    ok INTEGER DEFAULT 0,
    result TEXT,
    error TEXT
);

CREATE TABLE IF NOT EXISTS migrations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    applied_at TEXT NOT NULL
);

-- Publicaciones automáticas (Tienda Premium 3/semana, Business 10/semana)
CREATE TABLE IF NOT EXISTS scheduled_publications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL,
    shop_id INTEGER,
    payload TEXT NOT NULL,
    run_at TEXT NOT NULL,
    status TEXT DEFAULT 'programada',
    attempts INTEGER DEFAULT 0,
    error TEXT,
    listing_id INTEGER,
    claimed_at TEXT,
    created_at TEXT,
    executed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_schedpub_due ON scheduled_publications(status, run_at);

-- Reglas de sustitución automática (mismas cuotas)
CREATE TABLE IF NOT EXISTS substitution_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL,
    shop_id INTEGER,
    old_listing_id INTEGER NOT NULL,
    replacement_payload TEXT NOT NULL,
    condition TEXT NOT NULL DEFAULT 'caducidad',
    active INTEGER DEFAULT 1,
    created_at TEXT,
    last_run_at TEXT,
    last_status TEXT,
    last_error TEXT
);
CREATE INDEX IF NOT EXISTS idx_subrule_old ON substitution_rules(old_listing_id, active);

-- Historial de ejecuciones de automatizaciones (trazabilidad)
CREATE TABLE IF NOT EXISTS automation_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    ref_id INTEGER,
    status TEXT NOT NULL,
    detail TEXT,
    created_at TEXT
);

-- Seguimiento de oportunidades (Inteligencia Business)
CREATE TABLE IF NOT EXISTS opportunity_tracking (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    module TEXT,
    zone TEXT,
    status TEXT DEFAULT 'detectada',
    detail TEXT,
    created_at TEXT,
    updated_at TEXT
);
"""


def connect():
    """Devuelve una conexión del backend activo (SQLite por defecto,
    PostgreSQL cuando VIMARKET_DATABASE_URL está configurada)."""
    if POSTGRES_URL:
        return _PGConn(_pg_raw_connect())
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _pg_raw_connect():
    import psycopg2
    conn = psycopg2.connect(POSTGRES_URL)
    conn.autocommit = False
    return conn


# --- Adaptador PostgreSQL -------------------------------------------------
# Traduce el dialecto usado por la aplicación (? placeholders, lastrowid,
# filas tipo dict, BEGIN IMMEDIATE) a psycopg2, manteniendo intactas todas
# las consultas del resto del código. Solo activo con VIMARKET_DATABASE_URL.

_pg_tables_without_id: set[str] = set()
_pg_tables_with_id: set[str] = set()


def _pg_dec(row):
    """PostgreSQL devuelve Decimal para NUMERIC (price, budget_min/max);
    la aplicación trabaja con float como en SQLite."""
    from decimal import Decimal
    if isinstance(row, dict):
        return {k: float(v) if isinstance(v, Decimal) else v for k, v in row.items()}
    return row


def _pg_table_has_id(table: str) -> bool:
    """True si la tabla tiene columna id (para saber si RETURNING id es válido).
    sessions, favorites y ai_usage usan claves sin id, como en SQLite.

    Importante: la comprobación se hace sobre una CONEXIÓN SEPARADA y se
    cachea; nunca toca la transacción del llamador (un rollback accidental
    aquí revertiría operaciones previas de un bloque atómico, p. ej. la
    confirmación de un pago)."""
    if table in _pg_tables_without_id:
        return False
    if table in _pg_tables_with_id:
        return True
    conn = _pg_raw_connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_schema = current_schema() AND table_name = %s AND column_name = 'id'",
            (table,),
        )
        has = cur.fetchone() is not None
    finally:
        conn.close()
    (_pg_tables_with_id if has else _pg_tables_without_id).add(table)
    return has


_PG_TRANSLATE_CACHE: dict[str, tuple[str, bool]] = {}


def _pg_translate(sql: str) -> tuple[str, bool]:
    cached = _PG_TRANSLATE_CACHE.get(sql)
    if cached:
        return cached
    out = sql.replace("?", "%s")
    upper = out.upper().lstrip()
    is_insert = upper.startswith("INSERT INTO")
    result = (out, is_insert)
    _PG_TRANSLATE_CACHE[sql] = result
    return result


class _PGConn:
    """Envoltorio con la misma superficie que sqlite3.Connection tal como la
    usa la aplicación (execute -> cursor con fetchone/fetchall/lastrowid,
    commit, rollback, close)."""

    def __init__(self, raw):
        self._raw = raw
        self._in_atomic = False

    # -- cursor simulado ----------------------------------------------------
    class _Cur:
        def __init__(self, cur, conn, is_insert):
            self._cur = cur
            self._conn = conn
            self.lastrowid = 0
            if is_insert:
                try:
                    row = cur.fetchone()
                    if row and "id" in row:
                        self.lastrowid = row["id"]
                except Exception:
                    pass

        def fetchone(self):
            try:
                return _pg_dec(self._cur.fetchone())
            except Exception:
                return None

        def fetchall(self):
            try:
                return [_pg_dec(r) for r in (self._cur.fetchall() or [])]
            except Exception:
                return []

        def __getattr__(self, name):
            return getattr(self._cur, name)

    def execute(self, sql, params=()):
        import psycopg2
        from psycopg2.extras import RealDictCursor
        pg_sql, is_insert = _pg_translate(sql)
        if is_insert and "RETURNING" not in pg_sql.upper():
            m = re.match(r"\s*INSERT\s+INTO\s+[\"`]?([A-Za-z_][A-Za-z0-9_]*)", sql, re.IGNORECASE)
            if m and _pg_table_has_id(m.group(1)):
                pg_sql = pg_sql.rstrip().rstrip(";") + " RETURNING id"
        upper = pg_sql.upper().lstrip()
        # En transacciones, las SELECT simples por fila bloquean la fila
        # (FOR UPDATE): garantiza la serialización de confirmaciones de pago
        # simultáneas, equivalente al BEGIN IMMEDIATE de SQLite.
        if (self._in_atomic and upper.startswith("SELECT *")
                and " JOIN " not in upper and " FOR " not in upper
                and "COUNT(" not in upper and not upper.rstrip().endswith(";")):
            pg_sql = pg_sql.rstrip().rstrip(";") + " FOR UPDATE"
        cur = self._raw.cursor(cursor_factory=RealDictCursor)
        try:
            cur.execute(pg_sql, params)
        except psycopg2.errors.UndefinedTable:
            self._raw.rollback()
            init_db()
            cur = self._raw.cursor(cursor_factory=RealDictCursor)
            cur.execute(pg_sql, params)
        return self._Cur(cur, self, is_insert)

    def commit(self):
        self._raw.commit()

    def rollback(self):
        self._raw.rollback()

    def close(self):
        try:
            self._raw.close()
        except Exception:
            pass

    def executescript(self, script):
        cur = self._raw.cursor()
        cur.execute(script)
        self._raw.commit()

    # compatibilidad con usos directo del cursor sqlite
    def cursor(self, *a, **k):
        return self.execute("SELECT 1") and None


PG_SCHEMA_FILE = os.path.join(os.path.dirname(__file__), "..", "db", "postgres_schema.sql")

# Tablas adicionales creadas por la app (automatizaciones e inteligencia),
# en dialecto PostgreSQL, para ambos backends.
PG_EXTRA_SCHEMA = """
CREATE TABLE IF NOT EXISTS scheduled_publications (
    id BIGSERIAL PRIMARY KEY,
    owner_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    shop_id BIGINT REFERENCES shops(id) ON DELETE SET NULL,
    payload JSONB NOT NULL,
    run_at TIMESTAMPTZ NOT NULL,
    status TEXT DEFAULT 'programada',
    attempts INTEGER DEFAULT 0,
    error TEXT,
    listing_id BIGINT,
    claimed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT now(),
    executed_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_schedpub_due ON scheduled_publications(status, run_at);
CREATE TABLE IF NOT EXISTS substitution_rules (
    id BIGSERIAL PRIMARY KEY,
    owner_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    shop_id BIGINT REFERENCES shops(id) ON DELETE SET NULL,
    old_listing_id BIGINT NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
    replacement_payload JSONB NOT NULL,
    condition TEXT NOT NULL DEFAULT 'caducidad',
    active INTEGER DEFAULT 1,
    created_at TIMESTAMPTZ DEFAULT now(),
    last_run_at TIMESTAMPTZ,
    last_status TEXT,
    last_error TEXT
);
CREATE INDEX IF NOT EXISTS idx_subrule_old ON substitution_rules(old_listing_id, active);
CREATE TABLE IF NOT EXISTS automation_log (
    id BIGSERIAL PRIMARY KEY,
    owner_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    ref_id BIGINT,
    status TEXT NOT NULL,
    detail TEXT,
    created_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE IF NOT EXISTS opportunity_tracking (
    id BIGSERIAL PRIMARY KEY,
    owner_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    module TEXT,
    zone TEXT,
    status TEXT DEFAULT 'detectada',
    detail TEXT,
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now()
);
ALTER TABLE promotions ADD COLUMN IF NOT EXISTS kind TEXT DEFAULT 'pagada';
ALTER TABLE scheduled_publications ADD COLUMN IF NOT EXISTS claimed_at TIMESTAMPTZ;

-- Demanda detectada proactivamente (PROMPT 1 §7): niveles, confianza,
-- procedencia y registro de aprendizaje. Nunca se expone a vendedores.
CREATE TABLE IF NOT EXISTS detected_demands (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL,
    module TEXT NOT NULL,
    category TEXT,
    summary TEXT DEFAULT '',
    level TEXT NOT NULL DEFAULT 'busqueda',
    confidence REAL DEFAULT 0.0,
    signals JSONB DEFAULT '[]',
    feedback TEXT,
    need_id BIGINT,
    dedupe_key TEXT UNIQUE,
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now()
);

-- Seguridad transversal (PROMPT 1 §9): senales, puntuacion, accion gradual,
-- version de reglas y revision administrativa.
CREATE TABLE IF NOT EXISTS risk_events (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT,
    tipo TEXT NOT NULL,
    senales JSONB DEFAULT '[]',
    score REAL DEFAULT 0.0,
    motivo TEXT DEFAULT '',
    version TEXT DEFAULT '',
    accion TEXT DEFAULT 'observacion',
    revisado INTEGER DEFAULT 0,
    resultado TEXT,
    dedupe_key TEXT UNIQUE,
    created_at TIMESTAMPTZ DEFAULT now()
);

-- Moderacion de imagenes: SOLO OCR de numeros de telefono (PROMPT 1 §10).
CREATE TABLE IF NOT EXISTS image_moderations (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT,
    storage_key TEXT,
    decision TEXT NOT NULL,
    evidencia JSONB DEFAULT '{}',
    engine TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT now()
);

-- Estado del sistema: marca de agua del procesamiento de eventos (idempotencia).
CREATE TABLE IF NOT EXISTS system_state (
    key TEXT PRIMARY KEY,
    value TEXT,
    updated_at TIMESTAMPTZ DEFAULT now()
);

-- Maquina de estados de la demanda (PROMPT 1 §6.2) y vigencia de necesidades
ALTER TABLE needs ADD COLUMN IF NOT EXISTS demand_state TEXT DEFAULT 'pendiente_confirmacion';
ALTER TABLE needs ADD COLUMN IF NOT EXISTS demand_confirmed_at TIMESTAMPTZ;
ALTER TABLE needs ADD COLUMN IF NOT EXISTS demand_version INTEGER DEFAULT 1;
ALTER TABLE needs ADD COLUMN IF NOT EXISTS demand_snapshot JSONB;
ALTER TABLE needs ADD COLUMN IF NOT EXISTS demand_updated_at TIMESTAMPTZ;
ALTER TABLE needs ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ;
-- Origen de la necesidad (PROMPT 2 §4): 'formulario' o 'intencion_detectada'
ALTER TABLE needs ADD COLUMN IF NOT EXISTS demand_origin TEXT;
-- Historial de revisiones administrativas del motor de riesgo (PROMPT 2 §9.4)
ALTER TABLE risk_events ADD COLUMN IF NOT EXISTS revisiones JSONB DEFAULT '[]';
-- Revisión manual de OCR dudoso / sin análisis (solo teléfono).
ALTER TABLE image_moderations ADD COLUMN IF NOT EXISTS reviewed_by INTEGER;
ALTER TABLE image_moderations ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMPTZ;
ALTER TABLE image_moderations ADD COLUMN IF NOT EXISTS review_result TEXT;
ALTER TABLE users ALTER COLUMN consent_opportunities SET DEFAULT 0;
-- Saldo de bienvenida (DECISIÓN APROBADA): 50.000 FCFA al crear la primera
-- Tienda con un plan elegido; caduca a los 30 días; lo que quede sin usar
-- expira (los cargos consumen primero el bienvenida). welcome_granted evita
-- dobles concesiones por borrar/recrear Tiendas.
ALTER TABLE users ADD COLUMN IF NOT EXISTS welcome_balance INTEGER DEFAULT 0;
ALTER TABLE users ADD COLUMN IF NOT EXISTS welcome_expires_at TIMESTAMPTZ;
ALTER TABLE users ADD COLUMN IF NOT EXISTS welcome_granted INTEGER DEFAULT 0;
ALTER TABLE users ADD COLUMN IF NOT EXISTS normal_balance INTEGER DEFAULT 0;
-- Aceptación explícita de la promoción y segunda bonificación Empresarial.
ALTER TABLE users ADD COLUMN IF NOT EXISTS welcome_accepted INTEGER DEFAULT 0;
ALTER TABLE users ADD COLUMN IF NOT EXISTS welcome_offer_limit_type TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS welcome_offer_expires_at TIMESTAMPTZ;
ALTER TABLE users ADD COLUMN IF NOT EXISTS enterprise_bonus_balance INTEGER DEFAULT 0;
ALTER TABLE users ADD COLUMN IF NOT EXISTS enterprise_bonus_expires_at TIMESTAMPTZ;
ALTER TABLE users ADD COLUMN IF NOT EXISTS enterprise_bonus_granted INTEGER DEFAULT 0;
UPDATE users SET normal_balance = GREATEST(0,
    COALESCE(balance, 0) - COALESCE(welcome_balance, 0) - COALESCE(enterprise_bonus_balance, 0));
-- Consumo idempotente de eventos (PROMPT 1 §13)
ALTER TABLE events ADD COLUMN IF NOT EXISTS processed INTEGER DEFAULT 0;
ALTER TABLE events ADD COLUMN IF NOT EXISTS process_error TEXT;
"""


def _init_postgres() -> None:
    """Aplica el esquema PostgreSQL versionado + tablas de la app + migración
    de planes antiguos. Idempotente."""
    with open(PG_SCHEMA_FILE, encoding="utf-8") as f:
        schema_sql = f.read()
    conn = _pg_raw_connect()
    try:
        cur = conn.cursor()
        cur.execute(schema_sql)
        cur.execute(PG_EXTRA_SCHEMA)
        conn.commit()
    finally:
        conn.close()
    migrate_old_plans_once()
    migrate_approved_plans_once()
    migrate_current_plan_catalog_once()
    migrate_opportunities_consent_once()
    migrate_approved_catalog_final_once()


MIGRATION_PLAN_CATALOG = "v1_catalogo_planes_2025"
MIGRATION_PLAN_CATALOG_APPROVED = "v2_catalogo_planes_aprobado_2026"
MIGRATION_CURRENT_PLAN_CATALOG = "v4_catalogo_planes_vigente_2026"
MIGRATION_OPPORTUNITIES_CONSENT = "v3_consent_oportunidades_optin_2026"
MIGRATION_APPROVED_CATALOG_FINAL = "v5_catalogo_aprobado_definitivo_2026"


def migrate_old_plans_once() -> bool:
    """Migración VERSIONADA, ATÓMICA y de una sola ejecución: sustituye los
    planes del catálogo ANTIGUO por el catálogo oficial (PROMPT MAESTRO)
    preservando la identidad comercial actual: gratis->sin_tienda,
    profesional->pro; Básico, Premium y Business conservan su identidad.

    El registro en `migrations` y la transformación de planes se ejecutan en la
    MISMA transacción: si el proceso se interrumpe a mitad, todo se revierte y
    el siguiente arranque la aplica completa. Con dos instancias simultáneas,
    la segunda obtiene una violación UNIQUE sobre `migrations` y aborta sin
    transformar nada (BEGIN IMMEDIATE en SQLite; INSERT en PostgreSQL).
    Los arranques posteriores NO vuelven a transformar planes: un usuario con
    'premium' o 'business' del catálogo NUEVO conserva su plan."""
    try:
        with atomic() as conn:
            # Registro IDEMPOTENTE: se comprueba primero si la migración ya fue
            # aplicada ANTES de insertar (evita los errores repetidos de clave
            # duplicada en migrations_name_key en los logs de PostgreSQL en cada
            # arranque). El INSERT + UNIQUE sigue como salvaguarda contra dos
            # instancias simultáneas: la segunda aborta SIN transformar nada y
            # la transacción completa (registro + transformación) se revierte.
            already = conn.execute(
                "SELECT 1 FROM migrations WHERE name = ?", (MIGRATION_PLAN_CATALOG,)).fetchone()
            if already:
                return False
            inserted = conn.execute(
                "INSERT INTO migrations (name, applied_at) VALUES (?,?) ON CONFLICT(name) DO NOTHING",
                (MIGRATION_PLAN_CATALOG, now_iso()))
            if inserted.rowcount != 1:
                return False
            conn.execute("""UPDATE users SET plan = CASE plan
                WHEN 'gratis' THEN 'sin_tienda'
                WHEN 'basico' THEN 'basico'
                WHEN 'profesional' THEN 'pro'
                WHEN 'premium' THEN 'premium'
                WHEN 'business' THEN 'business'
                ELSE plan END
                WHERE plan IN ('gratis','basico','profesional','premium','business')""")
        return True
    except Exception as exc:
        msg = str(exc).upper()
        if "UNIQUE" in msg or "DUPLICATE" in msg:
            return False
        raise



def migrate_approved_plans_once() -> bool:
    """Migra el catálogo desplegado al catálogo comercial aprobado en 2026.
    Solo transforma claves antiguas; conserva solicitudes de pago históricas.
    Las solicitudes aún pendientes sí se actualizan para que puedan confirmarse."""
    try:
        with atomic() as conn:
            already = conn.execute(
                "SELECT 1 FROM migrations WHERE name = ?",
                (MIGRATION_PLAN_CATALOG_APPROVED,)).fetchone()
            if already:
                return False
            inserted = conn.execute(
                "INSERT INTO migrations (name, applied_at) VALUES (?,?) ON CONFLICT(name) DO NOTHING",
                (MIGRATION_PLAN_CATALOG_APPROVED, now_iso()))
            if inserted.rowcount != 1:
                return False
            conn.execute("""UPDATE users SET plan = CASE plan
                WHEN 'basica' THEN 'gratis'
                WHEN 'empresarial' THEN 'business'
                ELSE plan END
                WHERE plan IN ('basica','empresarial')""")
            conn.execute("""UPDATE payment_requests SET
                amount = CASE plan
                    WHEN 'basica' THEN 0
                    WHEN 'empresarial' THEN CASE WHEN period IN ('anual','annual') THEN 150000 ELSE 15000 END
                    ELSE amount END,
                plan = CASE plan
                    WHEN 'basica' THEN 'gratis'
                    WHEN 'empresarial' THEN 'business'
                    ELSE plan END
                WHERE status = 'pendiente'
                  AND plan IN ('basica','empresarial')""")
        return True
    except Exception as exc:
        msg = str(exc).upper()
        if "UNIQUE" in msg or "DUPLICATE" in msg:
            return False
        raise



def migrate_current_plan_catalog_once() -> bool:
    """Migra el catálogo comercial sustituido al vigente, una sola vez.
    Solo actualiza planes de usuario y solicitudes pendientes. Pagos confirmados
    e historial financiero permanecen intactos."""
    try:
        with atomic() as conn:
            already = conn.execute("SELECT 1 FROM migrations WHERE name = ?",
                                   (MIGRATION_CURRENT_PLAN_CATALOG,)).fetchone()
            if already:
                return False
            inserted = conn.execute(
                "INSERT INTO migrations (name, applied_at) VALUES (?,?) ON CONFLICT(name) DO NOTHING",
                (MIGRATION_CURRENT_PLAN_CATALOG, now_iso()))
            if inserted.rowcount != 1:
                return False
            # v2 pudo haber convertido cuentas Premium a la clave Profesional.
            # Se conserva Premium cuando la última activación registrada dice
            # Premium; las demás cuentas Profesional pasan a Pro.
            # SQL portable SQLite/PostgreSQL: substr() para prefijo y el truco
            # length(replace(...)) para contención (position() solo existe en PG
            # e instr() solo en SQLite; además LIKE con '%' pelado rompe psycopg2).
            conn.execute("""UPDATE users SET plan = CASE plan
                WHEN 'profesional' THEN CASE WHEN EXISTS (
                    SELECT 1 FROM transactions t
                    WHERE t.user_id = users.id
                      AND substr(t.concept, 1, 11) = 'Suscripción'
                      AND length(replace(lower(t.concept), 'premium', '')) < length(lower(t.concept))
                      AND t.id = (SELECT MAX(t2.id) FROM transactions t2
                                  WHERE t2.user_id = users.id
                                    AND substr(t2.concept, 1, 11) = 'Suscripción')
                ) THEN 'premium' ELSE 'pro' END
                WHEN 'basica' THEN 'gratis'
                WHEN 'empresarial' THEN 'business'
                ELSE plan END
                WHERE plan IN ('profesional','basica','empresarial')""")
            conn.execute("""UPDATE payment_requests SET
                amount = CASE plan
                    WHEN 'basica' THEN 0
                    WHEN 'profesional' THEN CASE WHEN period IN ('anual','annual') THEN 25000 ELSE 2500 END
                    WHEN 'empresarial' THEN CASE WHEN period IN ('anual','annual') THEN 150000 ELSE 15000 END
                    WHEN 'business' THEN CASE WHEN period IN ('anual','annual') THEN 150000 ELSE 15000 END
                    ELSE amount END,
                plan = CASE plan
                    WHEN 'basica' THEN 'gratis'
                    WHEN 'profesional' THEN 'pro'
                    WHEN 'empresarial' THEN 'business'
                    ELSE plan END
                WHERE status = 'pendiente'
                  AND plan IN ('basica','profesional','empresarial','business')""")
        return True
    except Exception as exc:
        msg = str(exc).upper()
        if "UNIQUE" in msg or "DUPLICATE" in msg:
            return False
        raise


def migrate_approved_catalog_final_once() -> bool:
    """Migración VERSIONADA final hacia el catálogo COMERCIAL APROBADO
    (docs/VIMARKET_BUSINESS_RULES.md): Básica, Premium, Business y Empresarial.

    Corrige en una sola pasada las conversiones hacia el catálogo SUSTITUIDO
    hechas por v2/v4 (basica->gratis, empresarial->business, premium->pro):
    - gratis/basico -> basica (ambos gratuitos en su catálogo de origen).
    - profesional/pro -> premium (2.500 FCFA/mes, el mismo precio de
      Profesional; las cuentas Premium desplazadas a 'pro' recuperan Premium).
    - business -> empresarial SOLO cuando el historial de suscripciones del
      usuario acredita una suscripción Empresarial (misma técnica basada en
      evidencia que usa v4); el resto conserva Business.
    Las solicitudes de pago pendientes se actualizan a los importes aprobados
    para que puedan confirmarse; el historial financiero confirmado no se toca.
    """
    try:
        with atomic() as conn:
            already = conn.execute(
                "SELECT 1 FROM migrations WHERE name = ?",
                (MIGRATION_APPROVED_CATALOG_FINAL,)).fetchone()
            if already:
                return False
            inserted = conn.execute(
                "INSERT INTO migrations (name, applied_at) VALUES (?,?) ON CONFLICT(name) DO NOTHING",
                (MIGRATION_APPROVED_CATALOG_FINAL, now_iso()))
            if inserted.rowcount != 1:
                return False
            conn.execute("""UPDATE users SET plan = CASE plan
                WHEN 'gratis' THEN 'basica'
                WHEN 'basico' THEN 'basica'
                WHEN 'profesional' THEN 'premium'
                WHEN 'pro' THEN 'premium'
                WHEN 'business' THEN CASE WHEN EXISTS (
                    SELECT 1 FROM transactions t
                    WHERE t.user_id = users.id
                      AND substr(t.concept, 1, 11) = 'Suscripción'
                      AND length(replace(lower(t.concept), 'empresarial', '')) < length(lower(t.concept))
                      AND t.id = (SELECT MAX(t2.id) FROM transactions t2
                                  WHERE t2.user_id = users.id
                                    AND substr(t2.concept, 1, 11) = 'Suscripción')
                ) THEN 'empresarial' ELSE 'business' END
                ELSE plan END
                WHERE plan IN ('gratis','basico','profesional','pro','business')""")
            conn.execute("""UPDATE payment_requests SET
                amount = CASE plan
                    WHEN 'gratis' THEN 0
                    WHEN 'basico' THEN 0
                    WHEN 'profesional' THEN CASE WHEN period IN ('anual','annual') THEN 25000 ELSE 2500 END
                    WHEN 'pro' THEN CASE WHEN period IN ('anual','annual') THEN 25000 ELSE 2500 END
                    WHEN 'business' THEN CASE WHEN period IN ('anual','annual') THEN 150000 ELSE 10000 END
                    ELSE amount END,
                plan = CASE plan
                    WHEN 'gratis' THEN 'basica'
                    WHEN 'basico' THEN 'basica'
                    WHEN 'profesional' THEN 'premium'
                    WHEN 'pro' THEN 'premium'
                    WHEN 'business' THEN 'business'
                    ELSE plan END
                WHERE status = 'pendiente'
                  AND plan IN ('gratis','basico','profesional','pro','business')""")
        return True
    except Exception as exc:
        msg = str(exc).upper()
        if "UNIQUE" in msg or "DUPLICATE" in msg:
            return False
        raise


def migrate_opportunities_consent_once() -> bool:
    """El consentimiento para recibir/distribuir oportunidades pasa a opt-in.
    Se reinician los valores heredados por defecto para no tratar el silencio
    histórico como autorización; cada usuario puede volver a activarlo."""
    try:
        with atomic() as conn:
            already = conn.execute(
                "SELECT 1 FROM migrations WHERE name = ?",
                (MIGRATION_OPPORTUNITIES_CONSENT,)).fetchone()
            if already:
                return False
            inserted = conn.execute(
                "INSERT INTO migrations (name, applied_at) VALUES (?,?) ON CONFLICT(name) DO NOTHING",
                (MIGRATION_OPPORTUNITIES_CONSENT, now_iso()))
            if inserted.rowcount != 1:
                return False
            conn.execute("UPDATE users SET consent_opportunities = 0")
        return True
    except Exception as exc:
        msg = str(exc).upper()
        if "UNIQUE" in msg or "DUPLICATE" in msg:
            return False
        raise


def init_db() -> None:
    if POSTGRES_URL:
        _init_postgres()
        return
    conn = connect()
    conn.executescript(SCHEMA)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "is_admin" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN is_admin INTEGER DEFAULT 0")
    lcols = {r[1] for r in conn.execute("PRAGMA table_info(listings)").fetchall()}
    if "expires_at" not in lcols:
        conn.execute("ALTER TABLE listings ADD COLUMN expires_at TEXT")
    pcols = {r[1] for r in conn.execute("PRAGMA table_info(promotions)").fetchall()}
    if "kind" not in pcols:
        conn.execute("ALTER TABLE promotions ADD COLUMN kind TEXT DEFAULT 'pagada'")
    scols = {r[1] for r in conn.execute("PRAGMA table_info(scheduled_publications)").fetchall()}
    if "claimed_at" not in scols:
        conn.execute("ALTER TABLE scheduled_publications ADD COLUMN claimed_at TEXT")
    for table in ("listings", "needs"):
        vcols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        for col in ("embedding_state", "embedding_provider", "embedding_meta"):
            if col not in vcols:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} TEXT")
    ocols = {r[1] for r in conn.execute("PRAGMA table_info(opportunities)").fetchall()}
    if "dedupe_key" not in ocols:
        conn.execute("ALTER TABLE opportunities ADD COLUMN dedupe_key TEXT UNIQUE")
    if "dismissed" not in ocols:
        conn.execute("ALTER TABLE opportunities ADD COLUMN dismissed INTEGER DEFAULT 0")
    # Maquina de estados de la demanda (PROMPT 1 §6.2) y vigencia de necesidades
    ncols = {r[1] for r in conn.execute("PRAGMA table_info(needs)").fetchall()}
    for col, ddl in (("demand_state", "TEXT DEFAULT 'pendiente_confirmacion'"),
                     ("demand_confirmed_at", "TEXT"),
                     ("demand_version", "INTEGER DEFAULT 1"),
                     ("demand_snapshot", "TEXT"),
                     ("demand_updated_at", "TEXT"),
                     ("expires_at", "TEXT"),
                     ("demand_origin", "TEXT")):
        if col not in ncols:
            conn.execute(f"ALTER TABLE needs ADD COLUMN {col} {ddl}")
    # Revisión manual de moderación OCR (solo números de teléfono).
    imcols = {r[1] for r in conn.execute("PRAGMA table_info(image_moderations)").fetchall()}
    for col, ddl in (("reviewed_by", "INTEGER"), ("reviewed_at", "TEXT"), ("review_result", "TEXT")):
        if col not in imcols:
            conn.execute(f"ALTER TABLE image_moderations ADD COLUMN {col} {ddl}")
    # Historial de revisiones administrativas del motor de riesgo (PROMPT 2 §9.4)
    rcols = {r[1] for r in conn.execute("PRAGMA table_info(risk_events)").fetchall()}
    if "revisiones" not in rcols:
        conn.execute("ALTER TABLE risk_events ADD COLUMN revisiones TEXT DEFAULT '[]'")
    # Saldo de bienvenida (DECISIÓN APROBADA): 50.000 FCFA, caducidad a 30 días
    ucols = {r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "welcome_balance" not in ucols:
        conn.execute("ALTER TABLE users ADD COLUMN welcome_balance INTEGER DEFAULT 0")
    if "welcome_expires_at" not in ucols:
        conn.execute("ALTER TABLE users ADD COLUMN welcome_expires_at TEXT")
    if "welcome_granted" not in ucols:
        conn.execute("ALTER TABLE users ADD COLUMN welcome_granted INTEGER DEFAULT 0")
    if "welcome_accepted" not in ucols:
        conn.execute("ALTER TABLE users ADD COLUMN welcome_accepted INTEGER DEFAULT 0")
    if "welcome_offer_limit_type" not in ucols:
        conn.execute("ALTER TABLE users ADD COLUMN welcome_offer_limit_type TEXT")
    if "welcome_offer_expires_at" not in ucols:
        conn.execute("ALTER TABLE users ADD COLUMN welcome_offer_expires_at TEXT")
    if "enterprise_bonus_balance" not in ucols:
        conn.execute("ALTER TABLE users ADD COLUMN enterprise_bonus_balance INTEGER DEFAULT 0")
    if "enterprise_bonus_expires_at" not in ucols:
        conn.execute("ALTER TABLE users ADD COLUMN enterprise_bonus_expires_at TEXT")
    if "enterprise_bonus_granted" not in ucols:
        conn.execute("ALTER TABLE users ADD COLUMN enterprise_bonus_granted INTEGER DEFAULT 0")
    if "normal_balance" not in ucols:
        conn.execute("ALTER TABLE users ADD COLUMN normal_balance INTEGER DEFAULT 0")
        conn.execute("UPDATE users SET normal_balance = CASE "
                     "WHEN balance IS NULL THEN 0 "
                     "ELSE balance - COALESCE(welcome_balance,0) "
                     "- COALESCE(enterprise_bonus_balance,0) END")
    # Consumo idempotente de eventos (PROMPT 1 §13): marca de agua + errores
    ecols = {r[1] for r in conn.execute("PRAGMA table_info(events)").fetchall()}
    if "processed" not in ecols:
        conn.execute("ALTER TABLE events ADD COLUMN processed INTEGER DEFAULT 0")
    if "process_error" not in ecols:
        conn.execute("ALTER TABLE events ADD COLUMN process_error TEXT")
    tcols = {r[1] for r in conn.execute("PRAGMA table_info(transactions)").fetchall()}
    for col, ddl in (
        ("normal_after", "INTEGER"),
        ("welcome_after", "INTEGER"),
        ("enterprise_after", "INTEGER"),
        ("operation_id", "TEXT"),
        ("request_fingerprint", "TEXT"),
        ("kind", "TEXT DEFAULT 'movimiento'"),
        ("balance_before", "INTEGER"),
        ("expires_at", "TEXT"),
        ("origin", "TEXT"),
    ):
        if col not in tcols:
            conn.execute(f"ALTER TABLE transactions ADD COLUMN {col} {ddl}")
    if "operation_id" in tcols or "operation_id" not in tcols:
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_transactions_operation_id "
                     "ON transactions(operation_id) WHERE operation_id IS NOT NULL")
    conn.commit()
    conn.close()
    # Migración de planes antiguos -> catálogo oficial (VERSIONADA: una sola vez)
    migrate_old_plans_once()
    migrate_approved_plans_once()
    migrate_current_plan_catalog_once()
    migrate_opportunities_consent_once()
    migrate_approved_catalog_final_once()


from contextlib import contextmanager


@contextmanager
def atomic():
    """Transacción atómica: BEGIN IMMEDIATE en SQLite (bloquea la escritura
    desde el inicio); en PostgreSQL, transacción con SELECT ... FOR UPDATE en
    las lecturas de fila para garantizar la misma serialización. Cualquier
    excepción hace ROLLBACK."""
    conn = connect()
    try:
        if POSTGRES_URL:
            conn._in_atomic = True
        else:
            conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        if hasattr(conn, "_in_atomic"):
            conn._in_atomic = False
        conn.close()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def row_to_dict(row) -> dict:
    d = dict(row)
    for key, val in list(d.items()):
        if isinstance(val, datetime):
            d[key] = val.isoformat()
    for key in ("photos", "tags", "attributes", "meta", "products", "results", "reached", "payload"):
        if key in d and isinstance(d[key], str):
            try:
                d[key] = json.loads(d[key])
            except (json.JSONDecodeError, ValueError):
                d[key] = [] if key in ("photos", "tags", "reached") else ({} if key in ("attributes", "meta", "results", "payload") else d[key])
    for key in ("phone_verified", "consent_opportunities", "consent_campaigns", "sold", "featured", "promoted", "is_part", "complete_vehicle", "any_category", "any_city", "read", "claimed", "is_admin", "used", "applied"):
        if key in d and isinstance(d[key], int):
            d[key] = bool(d[key])
    return d


def query(sql: str, params: tuple = ()) -> list[dict]:
    conn = connect()
    try:
        rows = conn.execute(sql, params).fetchall()
    finally:
        conn.close()
    return [row_to_dict(r) for r in rows]


def query_one(sql: str, params: tuple = ()) -> dict | None:
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params: tuple = ()) -> int:
    conn = connect()
    try:
        cur = conn.execute(sql, params)
        conn.commit()
        lastid = getattr(cur, "lastrowid", 0)
    finally:
        conn.close()
    return lastid


def execute_rowcount(sql: str, params: tuple = ()) -> int:
    """Ejecuta y devuelve rowcount: permite claims atómicos condicionales
    (UPDATE ... WHERE estado_previo) idénticos en SQLite y PostgreSQL."""
    conn = connect()
    try:
        cur = conn.execute(sql, params)
        conn.commit()
        n = getattr(cur, "rowcount", 0) or 0
    finally:
        conn.close()
    return n
