"""Capa de datos de ViMarket: SQLite (sin dependencias externas de pago)."""
from __future__ import annotations

import json
import os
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
    plan TEXT DEFAULT 'gratis',
    plan_period TEXT,
    plan_expires TEXT,
    balance INTEGER DEFAULT 0,
    consent_opportunities INTEGER DEFAULT 1,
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
    claimed INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS ai_usage (
    user_id INTEGER NOT NULL,
    module TEXT NOT NULL,
    day TEXT NOT NULL,
    used INTEGER DEFAULT 0,
    PRIMARY KEY (user_id, module, day)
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
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    conn = connect()
    conn.executescript(SCHEMA)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "is_admin" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN is_admin INTEGER DEFAULT 0")
    lcols = {r[1] for r in conn.execute("PRAGMA table_info(listings)").fetchall()}
    if "expires_at" not in lcols:
        conn.execute("ALTER TABLE listings ADD COLUMN expires_at TEXT")
    conn.commit()
    conn.close()


from contextlib import contextmanager


@contextmanager
def atomic():
    """Transacción atómica (BEGIN IMMEDIATE en SQLite): bloquea la escritura
    desde el inicio, garantizando que lecturas y escrituras dentro del bloque
    ven un estado consistente y que confirmaciones simultáneas se serialicen.
    Uso:
        with db.atomic() as conn:
            row = conn.execute("SELECT ...", (...)).fetchone()
            ...
    Cualquier excepción hace ROLLBACK."""
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def record_migration(name: str) -> bool:
    """Registra una migración aplicada (idempotente). Devuelve True si se aplicó."""
    conn = connect()
    try:
        conn.execute("INSERT INTO migrations (name, applied_at) VALUES (?,?)",
                     (name, now_iso()))
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def row_to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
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
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [row_to_dict(r) for r in rows]


def query_one(sql: str, params: tuple = ()) -> dict | None:
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params: tuple = ()) -> int:
    conn = connect()
    cur = conn.execute(sql, params)
    conn.commit()
    lastid = cur.lastrowid
    conn.close()
    return lastid
