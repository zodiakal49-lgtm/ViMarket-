-- ViMarket — Esquema PostgreSQL + pgvector
--
-- Este archivo es la fuente de verdad del esquema en PostgreSQL y está
-- alineado columna a columna con el esquema SQLite de app/db.py (SCHEMA),
-- que es el que usan todas las consultas de la aplicación. Los tipos son
-- compatibles: la app escribe timestamps como texto ISO y JSON como texto,
-- por lo que aquí se usan TEXT (no JSONB) para esos campos.
--
-- Requisitos en la base de datos de destino:
--   CREATE EXTENSION IF NOT EXISTS vector;      -- pgvector (HNSW >= 0.5.0)
--
-- Aplicación:
--   - Automática al arrancar con VIMARKET_DATABASE_URL (db.init_db()).
--   - Manual: psql "$DATABASE_URL" -f db/postgres_schema.sql
--
-- Es idempotente: seguro de re-ejecutar. Las sentencias ALTER TABLE del
-- final actualizan despliegues creados con versiones anteriores del esquema.

-- ---------------------------------------------------------------------------
-- Extensiones
-- ---------------------------------------------------------------------------
CREATE EXTENSION IF NOT EXISTS vector;
-- pg_trgm es opcional (índice de similitud de ciudades); en entornos sin la
-- extensión se continúa sin él (la búsqueda usa índices normales).
DO $$
BEGIN
    CREATE EXTENSION IF NOT EXISTS pg_trgm;
EXCEPTION WHEN OTHERS THEN
    RAISE NOTICE 'pg_trgm no disponible: se omite el índice trgm';
END $$;

-- ---------------------------------------------------------------------------
-- Usuarios y sesiones
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id            BIGSERIAL PRIMARY KEY,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    name          TEXT NOT NULL,
    phone         TEXT DEFAULT '',
    phone_verified INTEGER DEFAULT 0,
    user_type     TEXT DEFAULT 'particular',
    city          TEXT DEFAULT 'Bata',
    plan          TEXT DEFAULT 'sin_tienda',
    plan_period   TEXT,
    plan_expires  TEXT,
    balance       INTEGER DEFAULT 0,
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
    consent_campaigns     INTEGER DEFAULT 0,
    equity_score  REAL DEFAULT 1.0,
    language      TEXT DEFAULT 'es',
    is_admin      INTEGER DEFAULT 0,
    created_at    TEXT
);

CREATE TABLE IF NOT EXISTS sessions (
    token      TEXT PRIMARY KEY,
    user_id    BIGINT NOT NULL,
    created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

CREATE TABLE IF NOT EXISTS phone_codes (
    id         BIGSERIAL PRIMARY KEY,
    user_id    BIGINT NOT NULL,
    code       TEXT NOT NULL,
    created_at TEXT,
    expires_at TEXT,
    attempts   INTEGER DEFAULT 0,
    used       INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_phone_codes_user ON phone_codes(user_id, created_at DESC);

-- ---------------------------------------------------------------------------
-- Tiendas y publicaciones
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS shops (
    id          BIGSERIAL PRIMARY KEY,
    owner_id    BIGINT NOT NULL,
    name        TEXT NOT NULL,
    description TEXT DEFAULT '',
    module      TEXT NOT NULL,
    contact     TEXT DEFAULT '',
    identity    TEXT DEFAULT '',
    created_at  TEXT
);
CREATE INDEX IF NOT EXISTS idx_shops_owner ON shops(owner_id);

CREATE TABLE IF NOT EXISTS listings (
    id               BIGSERIAL PRIMARY KEY,
    owner_id         BIGINT NOT NULL,
    shop_id          BIGINT,
    module           TEXT NOT NULL,
    category         TEXT NOT NULL,
    listing_type     TEXT NOT NULL,
    title            TEXT NOT NULL,
    description      TEXT DEFAULT '',
    price            NUMERIC,
    currency         TEXT DEFAULT 'FCFA',
    city             TEXT DEFAULT 'Bata',
    photos           TEXT DEFAULT '[]',
    tags             TEXT DEFAULT '[]',
    attributes       TEXT DEFAULT '{}',
    brand            TEXT,
    model            TEXT,
    condition        TEXT,
    is_part          INTEGER DEFAULT 0,
    complete_vehicle INTEGER DEFAULT 0,
    status           TEXT DEFAULT 'activa',
    sold             INTEGER DEFAULT 0,
    featured         INTEGER DEFAULT 0,
    promoted         INTEGER DEFAULT 0,
    promoted_until   TEXT,
    expires_at       TEXT,
    views            INTEGER DEFAULT 0,
    clicks           INTEGER DEFAULT 0,
    favorites_count  INTEGER DEFAULT 0,
    created_at       TEXT,
    CONSTRAINT chk_listing_module CHECK (module IN
        ('compra_venta', 'viviendas_terrenos', 'vehiculos', 'servicios'))
);
CREATE INDEX IF NOT EXISTS idx_listings_module_status ON listings(module, status);
CREATE INDEX IF NOT EXISTS idx_listings_owner ON listings(owner_id);
CREATE INDEX IF NOT EXISTS idx_listings_city ON listings(city);
DO $$
BEGIN
    CREATE INDEX IF NOT EXISTS idx_listings_city_trgm ON listings(city gin_trgm_ops);
EXCEPTION WHEN OTHERS THEN
    RAISE NOTICE 'índice trgm omitido (extensión no disponible)';
END $$;

-- Vectores de búsqueda semántica (3 vistas de 512 dimensiones + combinado 1536).
ALTER TABLE listings
    ADD COLUMN IF NOT EXISTS embedding_identity  vector(512),
    ADD COLUMN IF NOT EXISTS embedding_details   vector(512),
    ADD COLUMN IF NOT EXISTS embedding_concepts  vector(512),
    ADD COLUMN IF NOT EXISTS embedding_combined  vector(1536),
    ADD COLUMN IF NOT EXISTS embedding_state    TEXT,
    ADD COLUMN IF NOT EXISTS embedding_provider TEXT,
    ADD COLUMN IF NOT EXISTS embedding_meta     TEXT;

-- Índices HNSW (búsqueda aproximada de vecinos; el precio se filtra aparte,
-- nunca entra en el texto de los embeddings).
CREATE INDEX IF NOT EXISTS idx_listings_emb_identity
    ON listings USING hnsw (embedding_identity vector_cosine_ops) WITH (m = 16, ef_construction = 64);
CREATE INDEX IF NOT EXISTS idx_listings_emb_details
    ON listings USING hnsw (embedding_details vector_cosine_ops) WITH (m = 16, ef_construction = 64);
CREATE INDEX IF NOT EXISTS idx_listings_emb_concepts
    ON listings USING hnsw (embedding_concepts vector_cosine_ops) WITH (m = 16, ef_construction = 64);
CREATE INDEX IF NOT EXISTS idx_listings_emb_combined
    ON listings USING hnsw (embedding_combined vector_cosine_ops) WITH (m = 16, ef_construction = 64);

-- ---------------------------------------------------------------------------
-- Necesidades (demanda, formulario «Recibir Oferta»)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS needs (
    id             BIGSERIAL PRIMARY KEY,
    owner_id       BIGINT NOT NULL,
    module         TEXT NOT NULL,
    category       TEXT,
    any_category   INTEGER DEFAULT 0,
    listing_type   TEXT DEFAULT 'venta',
    title          TEXT NOT NULL,
    description    TEXT DEFAULT '',
    budget_max     NUMERIC,
    budget_min     NUMERIC,
    city           TEXT,
    any_city       INTEGER DEFAULT 0,
    brand          TEXT,
    model          TEXT,
    condition      TEXT,
    tags           TEXT DEFAULT '[]',
    complete_vehicle INTEGER DEFAULT 0,
    status         TEXT DEFAULT 'activa',
    search_signals INTEGER DEFAULT 0,
    views          INTEGER DEFAULT 0,
    wanted_offers  INTEGER DEFAULT 3,
    created_at     TEXT
);
CREATE INDEX IF NOT EXISTS idx_needs_module_status ON needs(module, status);

ALTER TABLE needs
    ADD COLUMN IF NOT EXISTS embedding_identity vector(512),
    ADD COLUMN IF NOT EXISTS embedding_details  vector(512),
    ADD COLUMN IF NOT EXISTS embedding_concepts vector(512),
    ADD COLUMN IF NOT EXISTS embedding_combined vector(1536),
    ADD COLUMN IF NOT EXISTS embedding_state    TEXT,
    ADD COLUMN IF NOT EXISTS embedding_provider TEXT,
    ADD COLUMN IF NOT EXISTS embedding_meta     TEXT;

CREATE INDEX IF NOT EXISTS idx_needs_emb_identity
    ON needs USING hnsw (embedding_identity vector_cosine_ops) WITH (m = 16, ef_construction = 64);
CREATE INDEX IF NOT EXISTS idx_needs_emb_details
    ON needs USING hnsw (embedding_details vector_cosine_ops) WITH (m = 16, ef_construction = 64);
CREATE INDEX IF NOT EXISTS idx_needs_emb_concepts
    ON needs USING hnsw (embedding_concepts vector_cosine_ops) WITH (m = 16, ef_construction = 64);
CREATE INDEX IF NOT EXISTS idx_needs_emb_combined
    ON needs USING hnsw (embedding_combined vector_cosine_ops) WITH (m = 16, ef_construction = 64);

-- ---------------------------------------------------------------------------
-- Conversaciones y mensajes (chat de ViMarket, sin adjuntos)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS conversations (
    id              BIGSERIAL PRIMARY KEY,
    user_a          BIGINT NOT NULL,
    user_b          BIGINT NOT NULL,
    listing_id      BIGINT,
    need_id         BIGINT,
    created_at      TEXT,
    last_message_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_conversations_users ON conversations(user_a, user_b);

CREATE TABLE IF NOT EXISTS messages (
    id              BIGSERIAL PRIMARY KEY,
    conversation_id BIGINT NOT NULL,
    sender_id       BIGINT NOT NULL,
    body            TEXT NOT NULL,
    created_at      TEXT,
    read            INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id, created_at);

-- ---------------------------------------------------------------------------
-- Pagos, transacciones y servicios comerciales
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS payment_requests (
    id          BIGSERIAL PRIMARY KEY,
    reference   TEXT NOT NULL UNIQUE,
    user_id     BIGINT NOT NULL,
    kind        TEXT NOT NULL,
    plan        TEXT,
    period      TEXT,
    amount      INTEGER NOT NULL,
    method      TEXT DEFAULT 'muni_dinero',
    payer_note  TEXT DEFAULT '',
    status      TEXT DEFAULT 'pendiente',
    reviewed_by BIGINT,
    reviewed_at TEXT,
    applied     INTEGER DEFAULT 0,
    created_at  TEXT,
    CONSTRAINT chk_payment_status CHECK (status IN ('pendiente', 'confirmado', 'rechazado'))
);
CREATE INDEX IF NOT EXISTS idx_payments_user ON payment_requests(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_payments_status ON payment_requests(status);

CREATE TABLE IF NOT EXISTS transactions (
    id            BIGSERIAL PRIMARY KEY,
    user_id       BIGINT NOT NULL,
    amount        INTEGER NOT NULL,
    concept       TEXT NOT NULL,
    balance_after INTEGER,
    normal_after INTEGER,
    welcome_after INTEGER,
    enterprise_after INTEGER,
    operation_id TEXT,
    request_fingerprint TEXT,
    kind TEXT DEFAULT 'movimiento',
    balance_before INTEGER,
    expires_at TEXT,
    origin TEXT,
    confirmed     INTEGER DEFAULT 1,
    ts            TEXT
);
CREATE INDEX IF NOT EXISTS idx_tx_user ON transactions(user_id, ts DESC);
CREATE UNIQUE INDEX IF NOT EXISTS idx_transactions_operation_id ON transactions(operation_id) WHERE operation_id IS NOT NULL;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS balance_before INTEGER;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS expires_at TEXT;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS origin TEXT;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS request_fingerprint TEXT;

CREATE TABLE IF NOT EXISTS promotions (
    id         BIGSERIAL PRIMARY KEY,
    user_id    BIGINT NOT NULL,
    listing_id BIGINT NOT NULL,
    price      INTEGER NOT NULL,
    starts     TEXT,
    ends       TEXT,
    status     TEXT DEFAULT 'activa',
    kind       TEXT DEFAULT 'pagada'
);
CREATE INDEX IF NOT EXISTS idx_promotions_user ON promotions(user_id, starts);

CREATE TABLE IF NOT EXISTS banners (
    id          BIGSERIAL PRIMARY KEY,
    user_id     BIGINT NOT NULL,
    space       TEXT NOT NULL,
    module      TEXT,
    content_url TEXT,
    title       TEXT DEFAULT '',
    weeks       INTEGER DEFAULT 1,
    price       INTEGER NOT NULL,
    starts      TEXT,
    ends        TEXT,
    status      TEXT DEFAULT 'activa'
);
CREATE INDEX IF NOT EXISTS idx_banners_space ON banners(space, status);

CREATE TABLE IF NOT EXISTS sponsored (
    id         BIGSERIAL PRIMARY KEY,
    user_id    BIGINT NOT NULL,
    position   TEXT NOT NULL,
    listing_id BIGINT,
    weeks      INTEGER DEFAULT 1,
    price      INTEGER NOT NULL,
    starts     TEXT,
    ends       TEXT,
    status     TEXT DEFAULT 'activa'
);
CREATE INDEX IF NOT EXISTS idx_sponsored_position ON sponsored(position, status);
CREATE TABLE IF NOT EXISTS sponsored_slot_locks (
    position TEXT PRIMARY KEY
);
INSERT INTO sponsored_slot_locks (position)
VALUES ('q1_p1'), ('q1_p2'), ('q2_p1'), ('q2_p2')
ON CONFLICT (position) DO NOTHING;

CREATE TABLE IF NOT EXISTS campaigns (
    id            BIGSERIAL PRIMARY KEY,
    seller_id     BIGINT NOT NULL,
    products      TEXT NOT NULL,
    package_size  INTEGER NOT NULL,
    price         INTEGER NOT NULL,
    status        TEXT DEFAULT 'activa',
    results       TEXT DEFAULT '{}',
    reached       TEXT DEFAULT '[]',
    created_at    TEXT
);
CREATE INDEX IF NOT EXISTS idx_campaigns_seller ON campaigns(seller_id, created_at DESC);

-- ---------------------------------------------------------------------------
-- Oportunidades, eventos, favoritos, notificaciones, IA y operaciones
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS opportunities (
    id             BIGSERIAL PRIMARY KEY,
    seller_id      BIGINT NOT NULL,
    type           TEXT NOT NULL,
    payload        TEXT DEFAULT '{}',
    distributed_at TEXT,
    claimed        INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_opps_seller ON opportunities(seller_id, distributed_at DESC);

-- Oportunidades: clave estable de deduplicacion (necesidad+publicacion+vendedor
-- +tipo+version) con restriccion unica: el ciclo NUNCA duplica una oportunidad.
-- (DESPUES del CREATE TABLE: en una base nueva el ALTER fallaria si la tabla
-- todavia no existe.)
ALTER TABLE opportunities
    ADD COLUMN IF NOT EXISTS dedupe_key TEXT,
    ADD COLUMN IF NOT EXISTS dismissed  INTEGER DEFAULT 0;
CREATE UNIQUE INDEX IF NOT EXISTS uq_opportunities_dedupe
    ON opportunities (dedupe_key) WHERE dedupe_key IS NOT NULL;

CREATE TABLE IF NOT EXISTS events (
    id         BIGSERIAL PRIMARY KEY,
    user_id    BIGINT,
    session_id TEXT,
    event_type TEXT NOT NULL,
    target_type TEXT,
    target_id  BIGINT,
    module     TEXT,
    category   TEXT,
    meta       TEXT DEFAULT '{}',
    ts         TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_user ON events(user_id, ts DESC);
CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type, ts DESC);

CREATE TABLE IF NOT EXISTS favorites (
    user_id    BIGINT NOT NULL,
    listing_id BIGINT NOT NULL,
    created_at TEXT,
    PRIMARY KEY (user_id, listing_id)
);

CREATE TABLE IF NOT EXISTS notifications (
    id         BIGSERIAL PRIMARY KEY,
    user_id    BIGINT NOT NULL,
    type       TEXT NOT NULL,
    title      TEXT NOT NULL,
    body       TEXT DEFAULT '',
    read       INTEGER DEFAULT 0,
    created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_notif_user ON notifications(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS ai_usage (
    user_id BIGINT NOT NULL,
    module  TEXT NOT NULL,
    day     TEXT NOT NULL,
    used    INTEGER DEFAULT 0,
    PRIMARY KEY (user_id, module, day)
);

CREATE TABLE IF NOT EXISTS job_runs (
    id          BIGSERIAL PRIMARY KEY,
    job_name    TEXT NOT NULL,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    ok          INTEGER DEFAULT 0,
    result      TEXT,
    error       TEXT
);
CREATE INDEX IF NOT EXISTS idx_job_runs_name ON job_runs(job_name, started_at DESC);

CREATE TABLE IF NOT EXISTS migrations (
    id         BIGSERIAL PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE,
    applied_at TEXT NOT NULL
);

-- ---------------------------------------------------------------------------
-- Tablas de automatizaciones e inteligencia (mismo contenido que
-- PG_EXTRA_SCHEMA en app/db.py; se replican aquí para el uso manual con psql)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS scheduled_publications (
    id BIGSERIAL PRIMARY KEY,
    owner_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    shop_id BIGINT REFERENCES shops(id) ON DELETE SET NULL,
    payload TEXT NOT NULL,
    run_at TEXT NOT NULL,
    status TEXT DEFAULT 'programada',
    attempts INTEGER DEFAULT 0,
    error TEXT,
    listing_id BIGINT,
    claimed_at TEXT,
    created_at TEXT,
    executed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_schedpub_due ON scheduled_publications(status, run_at);

CREATE TABLE IF NOT EXISTS substitution_rules (
    id BIGSERIAL PRIMARY KEY,
    owner_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    shop_id BIGINT REFERENCES shops(id) ON DELETE SET NULL,
    old_listing_id BIGINT NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
    replacement_payload TEXT NOT NULL,
    condition TEXT NOT NULL DEFAULT 'caducidad',
    active INTEGER DEFAULT 1,
    created_at TEXT,
    last_run_at TEXT,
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
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS opportunity_tracking (
    id BIGSERIAL PRIMARY KEY,
    owner_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    module TEXT,
    zone TEXT,
    status TEXT DEFAULT 'detectada',
    detail TEXT,
    created_at TEXT,
    updated_at TEXT
);

-- ---------------------------------------------------------------------------
-- Migración de despliegues antiguos: columnas que faltaban en versiones
-- previas del esquema. ADD COLUMN IF NOT EXISTS es idempotente.
-- ---------------------------------------------------------------------------
ALTER TABLE shops        ADD COLUMN IF NOT EXISTS description TEXT DEFAULT '';
ALTER TABLE shops        ADD COLUMN IF NOT EXISTS contact     TEXT DEFAULT '';
ALTER TABLE shops        ADD COLUMN IF NOT EXISTS identity    TEXT DEFAULT '';
ALTER TABLE banners      ADD COLUMN IF NOT EXISTS space       TEXT;
ALTER TABLE banners      ADD COLUMN IF NOT EXISTS title       TEXT DEFAULT '';
ALTER TABLE banners      ADD COLUMN IF NOT EXISTS content_url TEXT;
ALTER TABLE banners      ADD COLUMN IF NOT EXISTS weeks       INTEGER DEFAULT 1;
ALTER TABLE banners      ADD COLUMN IF NOT EXISTS price       INTEGER;
ALTER TABLE banners      ADD COLUMN IF NOT EXISTS starts      TEXT;
ALTER TABLE banners      ADD COLUMN IF NOT EXISTS ends        TEXT;
ALTER TABLE banners      ADD COLUMN IF NOT EXISTS status      TEXT DEFAULT 'activa';
ALTER TABLE sponsored    ADD COLUMN IF NOT EXISTS position    TEXT;
ALTER TABLE sponsored    ADD COLUMN IF NOT EXISTS weeks       INTEGER DEFAULT 1;
ALTER TABLE sponsored    ADD COLUMN IF NOT EXISTS price       INTEGER;
ALTER TABLE sponsored    ADD COLUMN IF NOT EXISTS starts      TEXT;
ALTER TABLE sponsored    ADD COLUMN IF NOT EXISTS ends        TEXT;
ALTER TABLE sponsored    ADD COLUMN IF NOT EXISTS status      TEXT DEFAULT 'activa';
ALTER TABLE promotions   ADD COLUMN IF NOT EXISTS price       INTEGER;
ALTER TABLE promotions   ADD COLUMN IF NOT EXISTS starts      TEXT;
ALTER TABLE promotions   ADD COLUMN IF NOT EXISTS ends        TEXT;
ALTER TABLE promotions   ADD COLUMN IF NOT EXISTS status      TEXT DEFAULT 'activa';
ALTER TABLE promotions   ADD COLUMN IF NOT EXISTS kind        TEXT DEFAULT 'pagada';
ALTER TABLE campaigns    ADD COLUMN IF NOT EXISTS seller_id     BIGINT;
ALTER TABLE campaigns    ADD COLUMN IF NOT EXISTS products      TEXT NOT NULL DEFAULT '[]';
ALTER TABLE campaigns    ADD COLUMN IF NOT EXISTS package_size  INTEGER;
ALTER TABLE campaigns    ADD COLUMN IF NOT EXISTS results       TEXT DEFAULT '{}';
ALTER TABLE campaigns    ADD COLUMN IF NOT EXISTS reached       TEXT DEFAULT '[]';
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS user_a          BIGINT;
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS user_b          BIGINT;
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS need_id         BIGINT;
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS last_message_at TEXT;
ALTER TABLE messages     ADD COLUMN IF NOT EXISTS read        INTEGER DEFAULT 0;
ALTER TABLE notifications ADD COLUMN IF NOT EXISTS type       TEXT;
ALTER TABLE notifications ADD COLUMN IF NOT EXISTS read       INTEGER DEFAULT 0;
ALTER TABLE events       ADD COLUMN IF NOT EXISTS session_id  TEXT;
ALTER TABLE events       ADD COLUMN IF NOT EXISTS event_type  TEXT;
ALTER TABLE events       ADD COLUMN IF NOT EXISTS target_type TEXT;
ALTER TABLE events       ADD COLUMN IF NOT EXISTS target_id   BIGINT;
ALTER TABLE events       ADD COLUMN IF NOT EXISTS ts          TEXT;
ALTER TABLE opportunities ADD COLUMN IF NOT EXISTS claimed    INTEGER DEFAULT 0;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS confirmed   INTEGER DEFAULT 1;
ALTER TABLE needs        ADD COLUMN IF NOT EXISTS condition      TEXT;
ALTER TABLE needs        ADD COLUMN IF NOT EXISTS wanted_offers  INTEGER DEFAULT 3;
ALTER TABLE needs        ADD COLUMN IF NOT EXISTS any_category   INTEGER DEFAULT 0;
ALTER TABLE needs        ADD COLUMN IF NOT EXISTS search_signals INTEGER DEFAULT 0;
ALTER TABLE users        ADD COLUMN IF NOT EXISTS plan TEXT DEFAULT 'sin_tienda';
ALTER TABLE listings     ADD COLUMN IF NOT EXISTS expires_at TEXT;
ALTER TABLE scheduled_publications ADD COLUMN IF NOT EXISTS claimed_at TEXT;
