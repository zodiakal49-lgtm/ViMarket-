-- ViMarket — Vistas de negocio para Metabase (PostgreSQL).
--
-- Aplicar SOLO despues de db/postgres_schema.sql, con un usuario de solo
-- lectura dedicado para Metabase (ver docker-compose.yml).
--
--   psql "$DATABASE_URL" -f deploy/metabase/analytics_views.sql
--
-- Todas las vistas son SELECT-only: Metabase nunca escribe en los datos
-- comerciales de ViMarket. Los nombres de columnas corresponden exactamente
-- a db/postgres_schema.sql (events.action, payment_requests.reviewed_at,
-- campaigns.leads, etc.).

-- ---------------------------------------------------------------------------
-- 1. Conversion de busquedas en contactos
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_conversion_busquedas AS
SELECT
    date_trunc('day', e.created_at)                                 AS dia,
    count(*) FILTER (WHERE e.action = 'search')                     AS busquedas,
    count(*) FILTER (WHERE e.action = 'view')                       AS vistas,
    count(*) FILTER (WHERE e.action = 'click')                      AS clicks,
    count(*) FILTER (WHERE e.action = 'contact')                    AS contactos_iniciados,
    count(DISTINCT e.user_id) FILTER (WHERE e.action = 'search')    AS buscadores,
    count(DISTINCT e.user_id) FILTER (WHERE e.action = 'contact')   AS contactantes,
    round(
        count(DISTINCT e.user_id) FILTER (WHERE e.action = 'contact')::numeric
        / NULLIF(count(DISTINCT e.user_id) FILTER (WHERE e.action = 'search'), 0) * 100,
        2)                                                          AS tasa_conversion_pct
FROM events e
GROUP BY 1
ORDER BY 1 DESC;

-- ---------------------------------------------------------------------------
-- 2. Ingresos por suscripciones (pagos confirmados y aplicados)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_ingresos_suscripciones AS
SELECT
    date_trunc('month', p.reviewed_at)          AS mes,
    p.plan,
    p.period,
    count(*)                                    AS suscripciones_confirmadas,
    sum(p.amount)                               AS ingresos_fcfa
FROM payment_requests p
WHERE p.kind = 'subscription'
  AND p.status = 'confirmado'
  AND p.applied = 1
GROUP BY 1, 2, 3
ORDER BY 1 DESC;

-- ---------------------------------------------------------------------------
-- 3. Ingresos por publicidad, promociones y campanas
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_ingresos_publicidad AS
SELECT
    date_trunc('month', p.reviewed_at)          AS mes,
    p.kind,
    count(*)                                    AS operaciones,
    sum(p.amount)                               AS ingresos_fcfa
FROM payment_requests p
WHERE p.kind IN ('banner', 'sponsored', 'promotion', 'campaign')
  AND p.status = 'confirmado'
  AND p.applied = 1
GROUP BY 1, 2
ORDER BY 1 DESC, 2;

-- ---------------------------------------------------------------------------
-- 4. Rendimiento por modulo
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_rendimiento_modulos AS
SELECT
    l.module,
    count(*)                                            AS publicaciones_totales,
    count(*) FILTER (WHERE l.status = 'activa')         AS publicaciones_activas,
    count(*) FILTER (WHERE l.promoted = 1)              AS promocionadas,
    round(avg(l.price), 0)                              AS precio_medio_fcfa,
    sum(l.views)                                        AS vistas_totales,
    sum(l.clicks)                                       AS clicks_totales
FROM listings l
GROUP BY 1
ORDER BY 2 DESC;

-- ---------------------------------------------------------------------------
-- 5. Actividad de vendedores (ranking de tiendas)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_actividad_vendedores AS
SELECT
    u.id                                     AS vendedor_id,
    u.name                                   AS vendedor,
    u.plan,
    count(l.id)                              AS publicaciones,
    count(l.id) FILTER (WHERE l.status = 'activa') AS publicaciones_activas,
    coalesce(sum(l.views), 0)                AS vistas_totales,
    coalesce(sum(l.clicks), 0)               AS clicks_totales,
    (SELECT count(*) FROM conversations c WHERE c.seller_id = u.id) AS conversaciones_recibidas
FROM users u
LEFT JOIN listings l ON l.owner_id = u.id
WHERE l.id IS NOT NULL
GROUP BY 1, 2, 3
ORDER BY 4 DESC;

-- ---------------------------------------------------------------------------
-- 6. Rendimiento de campanas de clientes potenciales
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_rendimiento_campanas AS
SELECT
    c.id,
    c.owner_id,
    c.name,
    c.status,
    c.leads                                  AS leads_comprados,
    c.price                                  AS precio_fcfa,
    c.created_at,
    jsonb_array_length(c.product_ids)        AS productos_incluidos
FROM campaigns c
ORDER BY 1 DESC;

-- ---------------------------------------------------------------------------
-- 7. Demanda no cubierta (necesidades activas por modulo y categoria)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_demanda_no_cubierta AS
SELECT
    n.module,
    n.category,
    count(*)                                          AS necesidades_totales,
    count(*) FILTER (WHERE n.status = 'activa')       AS necesidades_activas,
    round(avg(n.search_signals), 1)                   AS senales_busqueda_media
FROM needs n
GROUP BY 1, 2
ORDER BY 3 DESC;

-- ---------------------------------------------------------------------------
-- 8. Crecimiento de usuarios
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_crecimiento_usuarios AS
SELECT
    date_trunc('week', created_at)             AS semana,
    count(*)                                   AS registros,
    count(*) FILTER (WHERE plan <> 'gratis')   AS planes_de_pago,
    count(*) FILTER (WHERE phone_verified = 1) AS telefonos_verificados
FROM users
GROUP BY 1
ORDER BY 1 DESC;

-- ---------------------------------------------------------------------------
-- 9. Trazabilidad de tareas automaticas (motor de relaciones, caducidad, IA)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_estado_tareas AS
SELECT
    r.job_name,
    date_trunc('day', r.started_at)            AS dia,
    count(*)                                   AS ejecuciones,
    count(*) FILTER (WHERE r.ok = 1)           AS ejecuciones_ok,
    count(*) FILTER (WHERE r.ok = 0)           AS ejecuciones_fallidas,
    max(r.finished_at)                         AS ultima_ejecucion_ok
FROM job_runs r
GROUP BY 1, 2
ORDER BY 1, 2 DESC;
