-- ViMarket — Esquema PostgreSQL + pgvector (preparado para migración desde SQLite)
--
-- ESTADO: esquema aprobado y listo para aplicar; la aplicación sigue usando
-- SQLite (VIMARKET_DB) hasta que se aprovisione PostgreSQL/Supabase y se
-- ejecute la migración de datos. Ver docs/EXTERNAL_SERVICES_SETUP.md.
--
-- Requisitos en la base de datos de destino:
--   CREATE EXTENSION IF NOT EXISTS vector;      -- pgvector
--   (HNSW requiere pgvector >= 0.5.0)
--
-- Uso:
--   psql "$DATABASE_URL" -f db/postgres_schema.sql

-- ---------------------------------------------------------------------------
-- Extensiones
-- ---------------------------------------------------------------------------
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ---------------------------------------------------------------------------
-- Usuarios y sesiones
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id            BIGSERIAL PRIMARY KEY,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    name          TEXT NOT NULL,
    phone         TEXT,
    phone_verified INTEGER DEFAULT 0,
    user_type     TEXT DEFAULT 'particular',
    city          TEXT,
    language      TEXT DEFAULT 'es',
    balance       INTEGER DEFAULT 0,
    plan          TEXT DEFAULT 'gratis',
    plan_period   TEXT,
    plan_expires   TEXT,
    equity_score  REAL DEFAULT 1.0,
    consent_opportunities INTEGER DEFAULT 1,
    consent_campaigns     INTEGER DEFAULT 0,
    is_admin      INTEGER DEFAULT 0,
    created_at    TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sessions (
    token      TEXT PRIMARY KEY,
    user_id    BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

CREATE TABLE IF NOT EXISTS phone_codes (
    id         BIGSERIAL PRIMARY KEY,
    user_id    BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    code       TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    attempts   INTEGER DEFAULT 0,
    used       INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_phone_codes_user ON phone_codes(user_id, created_at DESC);

-- ---------------------------------------------------------------------------
-- Tiendas y publicaciones
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS shops (
    id         BIGSERIAL PRIMARY KEY,
    owner_id   BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    module     TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS listings (
    id               BIGSERIAL PRIMARY KEY,
    owner_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    shop_id          BIGINT REFERENCES shops(id) ON DELETE SET NULL,
    module           TEXT NOT NULL,
    category         TEXT NOT NULL,
    listing_type     TEXT NOT NULL,
    title            TEXT NOT NULL,
    description      TEXT DEFAULT '',
    price            NUMERIC,
    currency         TEXT DEFAULT 'FCFA',
    city             TEXT DEFAULT 'Bata',
    photos           JSONB DEFAULT '[]',
    tags             JSONB DEFAULT '[]',
    attributes       JSONB DEFAULT '{}',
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
    created_at       TIMESTAMPTZ DEFAULT now(),
    CONSTRAINT chk_listing_module CHECK (module IN
        ('compra_venta', 'viviendas_terrenos', 'vehiculos', 'servicios'))
);
CREATE INDEX IF NOT EXISTS idx_listings_module_status ON listings(module, status);
CREATE INDEX IF NOT EXISTS idx_listings_owner ON listings(owner_id);
CREATE INDEX IF NOT EXISTS idx_listings_city_trgm ON listings(city gin_trgm_ops);

-- Vectores de búsqueda semántica (3 vistas de 512 dimensiones + combinado 1536).
ALTER TABLE listings
    ADD COLUMN IF NOT EXISTS embedding_identity  vector(512),
    ADD COLUMN IF NOT EXISTS embedding_details   vector(512),
    ADD COLUMN IF NOT EXISTS embedding_concepts  vector(512),
    ADD COLUMN IF NOT EXISTS embedding_combined  vector(1536);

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
-- Necesidades (demanda)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS needs (
    id             BIGSERIAL PRIMARY KEY,
    owner_id       BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    module         TEXT NOT NULL,
    category       TEXT,
    listing_type   TEXT,
    title          TEXT NOT NULL,
    description    TEXT DEFAULT '',
    budget_min     NUMERIC,
    budget_max     NUMERIC,
    brand          TEXT,
    model          TEXT,
    complete_vehicle INTEGER DEFAULT 0,
    tags           JSONB DEFAULT '[]',
    attributes     JSONB DEFAULT '{}',
    city           TEXT,
    any_city       INTEGER DEFAULT 0,
    any_category   INTEGER DEFAULT 0,
    status         TEXT DEFAULT 'activa',
    views          INTEGER DEFAULT 0,
    search_signals INTEGER DEFAULT 0,
    created_at     TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_needs_module_status ON needs(module, status);

ALTER TABLE needs
    ADD COLUMN IF NOT EXISTS embedding_identity vector(512),
    ADD COLUMN IF NOT EXISTS embedding_details  vector(512),
    ADD COLUMN IF NOT EXISTS embedding_concepts vector(512);

CREATE INDEX IF NOT EXISTS idx_needs_emb_identity
    ON needs USING hnsw (embedding_identity vector_cosine_ops) WITH (m = 16, ef_construction = 64);
CREATE INDEX IF NOT EXISTS idx_needs_emb_concepts
    ON needs USING hnsw (embedding_concepts vector_cosine_ops) WITH (m = 16, ef_construction = 64);

-- ---------------------------------------------------------------------------
-- Conversaciones y mensajes (chat de ViMarket, sin adjuntos)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS conversations (
    id          BIGSERIAL PRIMARY KEY,
    listing_id  BIGINT REFERENCES listings(id) ON DELETE CASCADE,
    buyer_id    BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    seller_id   BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at  TIMESTAMPTZ DEFAULT now(),
    UNIQUE (listing_id, buyer_id)
);

CREATE TABLE IF NOT EXISTS messages (
    id              BIGSERIAL PRIMARY KEY,
    conversation_id BIGINT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    sender_id       BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    body            TEXT NOT NULL,
    read_at         TIMESTAMPTZ,
    created_at      TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id, created_at);

-- ---------------------------------------------------------------------------
-- Pagos, transacciones y servicios comerciales
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS payment_requests (
    id          BIGSERIAL PRIMARY KEY,
    reference   TEXT NOT NULL UNIQUE,
    user_id     BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL,
    plan        TEXT,
    period      TEXT,
    amount      INTEGER NOT NULL,
    method      TEXT NOT NULL,
    payer_note  TEXT DEFAULT '',
    status      TEXT DEFAULT 'pendiente',
    reviewed_by BIGINT REFERENCES users(id),
    reviewed_at TIMESTAMPTZ,
    applied     INTEGER DEFAULT 0,
    created_at  TIMESTAMPTZ DEFAULT now(),
    CONSTRAINT chk_payment_status CHECK (status IN ('pendiente', 'confirmado', 'rechazado'))
);
CREATE INDEX IF NOT EXISTS idx_payments_user ON payment_requests(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_payments_status ON payment_requests(status);

CREATE TABLE IF NOT EXISTS transactions (
    id            BIGSERIAL PRIMARY KEY,
    user_id       BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    amount        INTEGER NOT NULL,
    concept       TEXT NOT NULL,
    balance_after INTEGER,
    ts            TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_tx_user ON transactions(user_id, ts DESC);

CREATE TABLE IF NOT EXISTS promotions (
    id          BIGSERIAL PRIMARY KEY,
    user_id     BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    listing_id  BIGINT NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
    week_start  TEXT NOT NULL,
    created_at  TIMESTAMPTZ DEFAULT now(),
    UNIQUE (user_id, listing_id, week_start)
);

CREATE TABLE IF NOT EXISTS banners (
    id         BIGSERIAL PRIMARY KEY,
    user_id    BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    placement  TEXT NOT NULL,
    module     TEXT,
    image      TEXT,
    link       TEXT,
    week_start TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sponsored (
    id         BIGSERIAL PRIMARY KEY,
    user_id    BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    slot       TEXT NOT NULL,
    listing_id BIGINT REFERENCES listings(id) ON DELETE CASCADE,
    week_start TEXT NOT NULL,
    UNIQUE (slot, week_start)
);

CREATE TABLE IF NOT EXISTS campaigns (
    id          BIGSERIAL PRIMARY KEY,
    owner_id    BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    product_ids JSONB NOT NULL DEFAULT '[]',
    leads       INTEGER NOT NULL,
    price       INTEGER NOT NULL,
    status      TEXT DEFAULT 'activa',
    created_at  TIMESTAMPTZ DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- Oportunidades, eventos, favoritos, notificaciones, IA y operaciones
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS opportunities (
    id             BIGSERIAL PRIMARY KEY,
    seller_id      BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    type           TEXT NOT NULL,
    payload        JSONB NOT NULL,
    distributed_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_opps_seller ON opportunities(seller_id, distributed_at DESC);

CREATE TABLE IF NOT EXISTS events (
    id         BIGSERIAL PRIMARY KEY,
    user_id    BIGINT REFERENCES users(id) ON DELETE SET NULL,
    action     TEXT NOT NULL,
    object     TEXT,
    object_id  BIGINT,
    module     TEXT,
    category   TEXT,
    meta       JSONB,
    created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_events_user ON events(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS favorites (
    user_id    BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    listing_id BIGINT NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ DEFAULT now(),
    PRIMARY KEY (user_id, listing_id)
);

CREATE TABLE IF NOT EXISTS notifications (
    id         BIGSERIAL PRIMARY KEY,
    user_id    BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,
    title      TEXT NOT NULL,
    body       TEXT,
    read_at    TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_notif_user ON notifications(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS ai_usage (
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    module  TEXT NOT NULL,
    day     TEXT NOT NULL,
    used    INTEGER DEFAULT 0,
    PRIMARY KEY (user_id, module, day)
);

CREATE TABLE IF NOT EXISTS job_runs (
    id          BIGSERIAL PRIMARY KEY,
    job_name    TEXT NOT NULL,
    started_at  TIMESTAMPTZ NOT NULL,
    finished_at TIMESTAMPTZ,
    ok          INTEGER DEFAULT 0,
    result      TEXT,
    error       TEXT
);
CREATE INDEX IF NOT EXISTS idx_job_runs_name ON job_runs(job_name, started_at DESC);

CREATE TABLE IF NOT EXISTS migrations (
    id         BIGSERIAL PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE,
    applied_at TIMESTAMPTZ DEFAULT now()
);
