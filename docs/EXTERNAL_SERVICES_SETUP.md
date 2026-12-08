# Configuración de servicios externos de ViMarket

Estado de cada integración: **IMPLEMENTADA Y VERIFICADA** (funciona sin credenciales
o probada con mock), **PREPARADA — PENDIENTE DE CLAVE** (código completo; solo falta
introducir credenciales y probar la conexión real), **PENDIENTE** (requiere decisión
externa). Este documento NO contiene secretos reales.

| Servicio | Variables necesarias | Estado |
|----------|---------------------|--------|
| SMS (verificación telefónica) | `VIMARKET_SMS_URL`, `VIMARKET_SMS_API_KEY`, opcional `VIMARKET_SMS_SENDER`, `VIMARKET_SMS_AUTH_HEADER`, `VIMARKET_SMS_AUTH_PREFIX`, `VIMARKET_SMS_TIMEOUT` | PREPARADA — PENDIENTE DE CLAVE |
| Muni Dinero | Confirmación manual por administración (`/api/admin/payments`). Automatización pendiente de documentación oficial del proveedor | MANUAL OPERATIVO (sin API) |
| Bancos | Confirmación manual por administración. Igual que Muni Dinero | MANUAL OPERATIVO (sin API) |
| PostgreSQL / Supabase | `DATABASE_URL` (psql/Supabase) + esquema `db/postgres_schema.sql` | PREPARADA — PENDIENTE DE BASE DE DATOS |
| pgvector + HNSW | Incluidos en `db/postgres_schema.sql` (extensión `vector`) | PREPARADA — PENDIENTE DE BASE DE DATOS |
| Orama v3 (microservicio Node) | Arrancar `services/orama-search/server.js` con `VIMARKET_INTERNAL_TOKEN`; en la app: `VIMARKET_ORAMA_URL` (+ opcional `VIMARKET_ORAMA_PORT`, `VIMARKET_ORAMA_TIMEOUT`) | IMPLEMENTADA Y VERIFICADA (probada en vivo; sin URL se usa el BM25 interno) |
| Upstash Redis (rate limiting) | `VIMARKET_UPSTASH_REDIS_REST_URL`, `VIMARKET_UPSTASH_REDIS_REST_TOKEN` | IMPLEMENTADA (API REST oficial; sin credenciales funciona el limitador local) |
| pg-boss (colas) | `services/jobs-worker/` con `VIMARKET_DATABASE_URL` + `VIMARKET_INTERNAL_TOKEN` + `VIMARKET_API_URL` | IMPLEMENTADA — REQUIERE POSTGRESQL (sin esa variable el worker se detiene con error claro) |
| Token interno (`VIMARKET_INTERNAL_TOKEN`) | Variable compartida por Orama y el worker; autoriza `/api/internal/jobs/*` | IMPLEMENTADA Y VERIFICADA (sin token los endpoints internos quedan desactivados, 403) |
| Embeddings (EmbeddingGemma 2) | `VIMARKET_EMBEDDING_URL`, `VIMARKET_EMBEDDING_API_KEY`, opcional `VIMARKET_EMBEDDING_MODEL`, `VIMARKET_EMBEDDING_DIM`, `VIMARKET_EMBEDDING_TIMEOUT` | PREPARADA — PENDIENTE DE CLAVE (fallback textual activo) |
| Cloudflare R2 (fotografías) | `VIMARKET_STORAGE=r2`, `VIMARKET_R2_ENDPOINT`, `VIMARKET_R2_BUCKET`, `VIMARKET_R2_ACCESS_KEY_ID`, `VIMARKET_R2_SECRET_ACCESS_KEY`, opcional `VIMARKET_R2_PUBLIC_BASE` | PREPARADA — PENDIENTE DE CLAVE (backend local activo) |
| Sentry (errores) | `VIMARKET_SENTRY_DSN`, opcional `VIMARKET_SENTRY_TRACES_RATE`, `VIMARKET_ENV` | PREPARADA — PENDIENTE DE CLAVE |
| PostHog (analítica) | `VIMARKET_POSTHOG_API_KEY`, opcional `VIMARKET_POSTHOG_HOST` (default https://eu.i.posthog.com) | PREPARADA — PENDIENTE DE CLAVE (SDK oficial posthog instalado; sin clave no se envía ningún evento) |
| Metabase (análisis comercial) | Despliegue reproducible en `deploy/metabase/` (docker-compose + `analytics_views.sql`), conexión SOLO LECTURA a PostgreSQL | PREPARADA — PENDIENTE DE POSTGRESQL |
| Resend (correo) | Requiere cuenta con remitente verificado; sin caso de uso activo aún (notificaciones son internas del chat) | PENDIENTE (con motivo) |

---

## 1. SMS — verificación telefónica real

**Qué hace hoy sin credenciales:** genera códigos de 6 dígitos con caducidad de
10 minutos, un solo uso, máximo 5 intentos, invalidación de códigos anteriores y
protección anti-abuso. Con `VIMARKET_DEMO=1` el código se muestra en la respuesta
(solo demo). En producción responde HTTP 200 con `pending_provider: true` y la
lista de variables que faltan: **nunca** marca un teléfono como verificado.

**Para activarlo:**

1. Contrata un proveedor SMS con cobertura en Guinea Ecuatorial y obtén su URL de
   envío HTTP y su API key.
2. Define en el entorno:
   ```
   VIMARKET_SMS_URL=https://<proveedor>/endpoint-de-envio
   VIMARKET_SMS_API_KEY=<tu-clave>
   VIMARKET_SMS_SENDER=ViMarket
   ```
   Si el proveedor usa otra cabecera de autenticación (p. ej. `x-api-key`),
   ajústala con `VIMARKET_SMS_AUTH_HEADER` y `VIMARKET_SMS_AUTH_PREFIX`.
3. Reinicia el servicio (`python run.py`).
4. Verifica: `POST /api/auth/send-phone-code` con token válido debe responder
   `"sent": true`. Si el proveedor rechaza la llamada verás HTTP 503 con el error.
5. Diagnóstico: el adaptador (`app/sms.py`) reintenta 3 veces con espera
   progresiva; los errores HTTP 4xx (salvo 429) cortan los reintentos.

**Nota:** el cuerpo enviado es `{"to", "from", "message"}` (formato común de
pasarelas SMS). Si tu proveedor usa otro esquema, solo hay que ajustar
`build_payload()` en `app/sms.py`.

## 2. Muni Dinero y bancos — flujo manual aprobado

El modelo aprobado es manual/semiautomático y está completo: el usuario solicita
(`POST /api/payments/request`), recibe referencia única `VM-XXXXXXXXXX`, paga por
el canal externo, y la administración verifica y confirma
(`POST /api/admin/payments/{id}/confirm`) o rechaza. Confirmaciones dobles
bloqueadas (HTTP 400), saldo acreditado solo con confirmación, historial en
`transactions`.

**Automatización (futura):** requiere documentación oficial de Muni Dinero o del
banco (API de consulta de movimientos). No se han inventado endpoints. Cuando
exista, se añadirá un adaptador equivalente a `app/sms.py` que precargue los
ingresos detectados en `/api/admin/payments` para que el admin solo confirme.

## 3. PostgreSQL / Supabase + pgvector + HNSW

La aplicación sigue usando SQLite (por defecto `VIMARKET_DB`). El esquema de
producción está completo en `db/postgres_schema.sql` (tablas, restricciones,
índices, índices HNSW de pgvector para los 3 vectores de 512 dimensiones y el
combinado de 1536).

**Estado:** IMPLEMENTADA Y VERIFICADA. `app/db.py` contiene un adaptador
PostgreSQL real (psycopg2) que se activa solo con `VIMARKET_DATABASE_URL`: la
aplicación completa (registro, tiendas, publicaciones, pagos, búsqueda,
pgvector) ejecuta sobre PostgreSQL, no sobre SQLite. El esquema se aplica
ejecutando `db.init_db()` en el arranque (o manualmente con `psql`).

**Verificación:** suite completa `pytest tests/ -q` con
`VIMARKET_DATABASE_URL_TEST=postgresql://...` — 90/90 pruebas en verde,
incluida la prueba E2E que inserta los 3 vectores de 512 dimensiones + el
combinado de 1536 en pgvector y busca por similitud coseno con índice HNSW.

**Para activarlo:**

1. Crea la base (Supabase: Settings > Database > Connection string, o un
   PostgreSQL propio con `pgvector` instalado).
2. Define `VIMARKET_DATABASE_URL`; el arranque aplica `db/postgres_schema.sql`
   automáticamente (idempotente; también puedes hacerlo con:
   ```
   psql "$DATABASE_URL" -f db/postgres_schema.sql
   ```
3. Migra los datos de SQLite (`VIMARKET_DB`) si hay datos históricos que
   conservar (PENDIENTE: script de volcado; las tablas tienen correspondencia
   1:1 de columnas entre `app/db.py SCHEMA` y `db/postgres_schema.sql`).
4. La migración de planes antiguos ya es automática y reproducible
   (`_pg_plan_migration`, se ejecuta en cada arranque): la correspondencia
   preserva la jerarquía sin pérdida de datos:

   | Plan antiguo | Plan nuevo (catálogo PROMPT MAESTRO) |
   |---|---|
   | gratis | sin_tienda |
   | basico | basica |
   | profesional | premium |
   | premium | business |
   | business | empresarial |

**Pruebas de integración:** define `VIMARKET_DATABASE_URL_TEST` para que la
suite pytest ejecute las pruebas E2E contra PostgreSQL real (sin esa variable
se saltan, nunca se simulan). Los datos lingüísticos de los diccionarios se
configuran con `VIMARKET_NLTK_DATA` y `VIMARKET_WN_DATA` (ver `.env.example`).

## 4. Embeddings — EmbeddingGemma 2 (512 dimensiones)

**Qué hace hoy sin credenciales:** la búsqueda semántica funciona con el
fallback textual (HashingVectorizer de 512 dimensiones, 3 vistas: Identidad,
Características, Intención + RRF). El estado se consulta en
`GET /api/health`-adjacentes vía `app.engine.embedding_provider.provider_status()`.

**Para activarlo con un proveedor HTTP:**

1. Obtén un endpoint de embeddings que acepte POST JSON
   `{"model": "...", "texts": [...]}` y devuelva `{"embeddings": [[...]]}`
   (por ejemplo un Cloudflare Worker propio que sirva EmbeddingGemma 2; el
   adaptador está en `app/engine/embedding_provider.py`).
2. Define:
   ```
   VIMARKET_EMBEDDING_URL=https://<tu-servicio>/embed
   VIMARKET_EMBEDDING_API_KEY=<tu-clave>
   VIMARKET_EMBEDDING_MODEL=<id-del-modelo-en-tu-proveedor>
   VIMARKET_EMBEDDING_DIM=512
   ```
3. Reinicia. El adaptador EXIGE exactamente 512 dimensiones por representación:
   si el proveedor devuelve 511, 513 o cualquier otra dimensión, el embedding se
   RECHAZA (nunca se trunca ni se rellena). Si el proveedor falla, se desactiva
   para todo el proceso, se limpian las cachés de vectores y el sistema cae de
   forma coherente al fallback textual (nunca mezcla espacios vectoriales:
   cada fila persistida guarda su `space_id` — proveedor:modelo:versión:esquema:dim —
   y las búsquedas solo comparan vectores del mismo espacio).

**Arquitectura vectorial aprobada (PROMPT CORRECTIVO 2):** tres representaciones
independientes de 512 dimensiones (Identidad, Características, Intención) y un
vector COMBINADO de 1.536 dimensiones obtenido por CONCATENACIÓN (512+512+512);
no es un segundo modelo. Un vector de consulta de 512 solo se compara con su
columna de 512; el combinado de 1.536 solo con `embedding_combined`. La
recuperación usa las CUATRO estrategias (identidad, características, intención y
combinada) fusionadas por RRF (`app/core.py::_pgvector_query_orders`), y una
dimensión incompatible lanza error — nunca una lista vacía silenciosa.
Los fallos de sincronización/búsqueda quedan registrados en el sistema de
observabilidad (`app/engine/observability.py`, eventos en memoria y log
`vimarket.motores`), distinguiendo éxito, sin resultados, servicio no disponible,
error de configuración/credenciales, error dimensional y error de persistencia.
El estado por fila (`embedding_state`: sincronizado/pendiente/error) permite
reindexar solo lo necesario (`vector_store.stale_vector_rows()` / `reindex_stale()`).
4. **Precio excluido de los embeddings:** los textos vectorizados
   (`semantic.py`) no incluyen `price`; el precio se aplica con filtros y
   reglas (presupuesto obligatorio en matching y búsqueda).

## 5. Cloudflare R2 — fotografías

**Qué hace hoy sin credenciales:** backend local (`static/uploads`) con
validación por magic bytes, límite de 5 MB y borrado autorizado.

**Para activarlo:**

1. Crea un bucket en Cloudflare R2 y una API token con permisos de objeto.
2. Define:
   ```
   VIMARKET_STORAGE=r2
   VIMARKET_R2_ENDPOINT=https://<account_id>.r2.cloudflarestorage.com
   VIMARKET_R2_BUCKET=<bucket>
   VIMARKET_R2_ACCESS_KEY_ID=<access-key>
   VIMARKET_R2_SECRET_ACCESS_KEY=<secret>
   VIMARKET_R2_PUBLIC_BASE=https://<tu-dominio-cdn>   # opcional
   ```
3. Reinicia. `POST /api/uploads` devolverá `"backend": "r2"` y la URL pública o
   firmada. Diagnóstico: si falta una variable, la subida responde 503 con la
   lista exacta de lo que falta (`app/storage.py`).

## 6. Sentry

1. Crea el proyecto en sentry.io (plataforma Python/FastAPI) y copia el DSN.
2. `VIMARKET_SENTRY_DSN=https://...@oXXXX.ingest.sentry.io/XXXX`
3. Reinicia. Al activarse, la app registra `sentry_activado`; si el SDK no
   pudiera inicializarse, el arranque continúa en local sin interrumpir el
   servicio.

## 7. Lista exacta de credenciales que debes introducir

1. `VIMARKET_SMS_URL` + `VIMARKET_SMS_API_KEY` (verificación telefónica real).
2. `VIMARKET_ADMIN_EMAIL` + `VIMARKET_ADMIN_PASSWORD` (primer administrador).
3. `VIMARKET_R2_*` (fotografías en R2) — opcional, el backend local funciona.
4. `VIMARKET_EMBEDDING_URL` + `VIMARKET_EMBEDDING_API_KEY` (semántica con
   EmbeddingGemma 2) — opcional, el fallback textual funciona.
5. `VIMARKET_SENTRY_DSN` — opcional.
6. `DATABASE_URL` de PostgreSQL/Supabase — para la migración de producción.

---

## Orama v3 — microservicio de búsqueda (implementado y verificado)

Función: motor de búsqueda textual BM25 + tolerancia a erratas sobre las cuatro
módulos, integrado al RRF (Reciprocal Rank Fusion) de la app.

- Código: `services/orama-search/server.js` (Node 22, `@orama/orama ^3`).
- Arranque: `VIMARKET_INTERNAL_TOKEN=<token> node services/orama-search/server.js`
  (escucha SOLO en 127.0.0.1:8710; autenticación Bearer obligatoria).
- En la app: `VIMARKET_ORAMA_URL=http://127.0.0.1:8710` y el mismo
  `VIMARKET_INTERNAL_TOKEN`.
- Verificación: `GET /api/health` → `integrations.orama.engine == "orama_v3_node"`;
  en una búsqueda, `engine_coordination.engines.orama == true`.
- Sin URL o con el servicio caído: fallback automático al BM25 interno
  (`engine == "fallback_bm25_interno"`). Verificado en pruebas E2E.

## Upstash Redis — rate limiting distribuido (implementado)

Función: límite de peticiones compartido entre instancias vía API REST oficial
de Upstash (pipeline INCR + EXPIRE NX, ventana fija). Incluye circuit breaker
(30 s) y fallback local por proceso si Upstash no responde.

- Variables: `VIMARKET_UPSTASH_REDIS_REST_URL`, `VIMARKET_UPSTASH_REDIS_REST_TOKEN`
  (Upstash Console → tu base de datos → REST API).
- Sin credenciales: limitador local (ventana deslizante), mismo comportamiento.
- Verificación: `GET /api/health` → `integrations.ratelimit.mode`:
  `upstash` (distribuido) o `local`.

## PostHog — analítica de producto (implementada, pendiente de clave)

Función: eventos de producto (registro, login, búsqueda, búsqueda IA, vistas,
clics, publicación, favoritos, mensajes, suscripciones, pagos, promociones,
campañas, contacto) SIN datos personales.

- Privacidad garantizada en código (`app/analytics_external.py`): lista blanca
  de 17 tipos de evento; se eliminan claves sensibles (teléfono, email,
  contraseña, consultas, textos, referencias…); solo valores numéricos/bool o
  strings ≤ 64 caracteres; identificadores pseudonimizados (`user-<id>`).
- Variables: `VIMARKET_POSTHOG_API_KEY` (PostHog → Settings → Project API keys,
  clave `phc_...`), opcional `VIMARKET_POSTHOG_HOST` (EU por defecto).
- Sin clave: no se envía NINGÚN evento (verificado).

## pg-boss — colas persistentes (implementado, requiere PostgreSQL)

Función: trabajos programados de larga duración con persistencia, reintentos e
idempotencia (recordatorios de caducidad, expiración de publicaciones, motor de
relaciones, distribución de oportunidades, refresco de índices, re-embeddings).

- Código: `services/jobs-worker/` (Node 22, `pg-boss ^10`).
- Requiere: `VIMARKET_DATABASE_URL` (PostgreSQL/Supabase), `VIMARKET_API_URL`
  (URL de la API ViMarket) y `VIMARKET_INTERNAL_TOKEN`.
- Sin `VIMARKET_DATABASE_URL` el worker se detiene con un error claro: nunca
  simula ejecuciones.
- Los trabajos llaman a `POST /api/internal/jobs/<nombre>` de la API, que exige
  `Authorization: Bearer <VIMARKET_INTERNAL_TOKEN>` y registra cada ejecución en
  la tabla `job_runs` (trazabilidad e idempotencia).
- Nota: en un solo servidor, el scheduler interno (APScheduler) ya ejecuta estos
  ciclos; pg-boss es la vía de escalado con varias instancias.

## Metabase — análisis comercial (preparado, requiere PostgreSQL)

- Despliegue: `deploy/metabase/docker-compose.yml` (imagen oficial `metabase/metabase`,
  puerto solo local 127.0.0.1:3030, credenciales de la BD de aplicación por variables).
- Vistas de negocio listas: `deploy/metabase/analytics_views.sql`
  (conversión búsqueda→contacto, ingresos por suscripciones/publicidad,
  rendimiento de módulos, actividad de vendedores, campañas, demanda no
  cubierta, crecimiento, trazabilidad de tareas).
- Seguridad: crear un usuario PostgreSQL de SOLO LECTURA para Metabase
  (instrucciones en el propio docker-compose.yml). Nunca exponer públicamente
  sin autenticación.
- Verificación: tras `docker compose up -d`, `GET http://127.0.0.1:3030/api/health`
  debe responder `{"status":"ok"}`.
