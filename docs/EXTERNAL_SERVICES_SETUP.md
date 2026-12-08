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
| Embeddings (EmbeddingGemma 2) | `VIMARKET_EMBEDDING_URL`, `VIMARKET_EMBEDDING_API_KEY`, opcional `VIMARKET_EMBEDDING_MODEL`, `VIMARKET_EMBEDDING_DIM`, `VIMARKET_EMBEDDING_TIMEOUT` | PREPARADA — PENDIENTE DE CLAVE (fallback textual activo) |
| Cloudflare R2 (fotografías) | `VIMARKET_STORAGE=r2`, `VIMARKET_R2_ENDPOINT`, `VIMARKET_R2_BUCKET`, `VIMARKET_R2_ACCESS_KEY_ID`, `VIMARKET_R2_SECRET_ACCESS_KEY`, opcional `VIMARKET_R2_PUBLIC_BASE` | PREPARADA — PENDIENTE DE CLAVE (backend local activo) |
| Sentry (errores) | `VIMARKET_SENTRY_DSN`, opcional `VIMARKET_SENTRY_TRACES_RATE`, `VIMARKET_ENV` | PREPARADA — PENDIENTE DE CLAVE |
| PostHog (analítica) | Requiere decisión de privacidad/consentimiento y cliente HTTP con su API oficial | PENDIENTE (con motivo: no se simulan analíticas de terceros) |
| Metabase (análisis comercial) | Servicio aparte; se conecta a PostgreSQL cuando exista | PENDIENTE (depende de PostgreSQL) |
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

**Para activarlo:**

1. Crea la base (Supabase: Settings > Database > Connection string, o un
   PostgreSQL propio con `pgvector` instalado).
2. Aplica el esquema:
   ```
   psql "$DATABASE_URL" -f db/postgres_schema.sql
   ```
3. Migra los datos de SQLite (`VIMARKET_DB`) con un script de volcado
   (pendiente de escribir cuando la base destino exista; las tablas ya tienen
   correspondencia 1:1).
4. Cambia la capa `app/db.py` a PostgreSQL (psycopg) en un solo punto cuando se
   apruebe el entorno definitivo.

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
3. Reinicia. Si el proveedor devuelve más de 512 dimensiones, el adaptador trunca
   (estilo MRL); si falla, se desactiva para todo el proceso, se limpian las
   cachés de vectores y el sistema cae de forma coherente al fallback textual
   (nunca mezcla espacios vectoriales).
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
