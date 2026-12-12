# ViMarket

Marketplace multivendedor de intermediación inteligente de Guinea Ecuatorial.
Implementación del plan de empresa: búsqueda inteligente
trilingüe (ES/FR/EN), matching bidireccional con condiciones obligatorias y
generación y distribución automática de oportunidades comerciales.

## Ejecutar

```bash
pip install -r requirements.txt
python3 setup_dictionaries.py   # primera vez: descarga los 3 diccionarios trilingües (opcional)
python3 run.py                  # http://127.0.0.1:8000
```

Configuración por variables de entorno: copia `.env.example` a `.env` y ajusta.

### Modo demo vs producción

- **Modo demo** (`VIMARKET_DEMO=1`): crea los datos de ejemplo, permite ver el
código de verificación telefónica en la respuesta y aplica el saldo de
bienvenida. Con `python3 run.py --seed` se cargan los datos también en otro
entorno.
- **Producción** (por defecto, `VIMARKET_DEMO=0`): sin datos de ejemplo, sin
saldo automático y con verificación telefónica que exige proveedor SMS.
El primer administrador se crea con `VIMARKET_ADMIN_EMAIL` y
`VIMARKET_ADMIN_PASSWORD` (mínimo 8 caracteres); nunca hay credenciales
publicadas. Integraciones externas (SMS, R2, embeddings, Sentry, PostgreSQL):
ver **[docs/EXTERNAL_SERVICES_SETUP.md](docs/EXTERNAL_SERVICES_SETUP.md)**.

### Cuentas de demostración (solo con VIMARKET_DEMO=1, contraseña `demo1234`)
- Vendedores: `vendedor@vimarket.gq`, `tecno@vimarket.gq`, `autos@vimarket.gq`…
- Compradores: `comprador2@vimarket.gq`…
- Administración demo (aislada del entorno real): `admin@vimarket.gq` / `admin1234`

## Despliegue Docker (API + worker)

El repositorio incluye `Dockerfile`, `services/jobs-worker/Dockerfile`, `services/orama-search/Dockerfile` y `compose.yaml`. La imagen de API instala Tesseract y los diccionarios; Orama v3 y el worker pg-boss se ejecutan como servicios privados separados. Para desplegar:

```bash
cp .env.example .env
# Edita .env: VIMARKET_DATABASE_URL, VIMARKET_INTERNAL_TOKEN,
# VIMARKET_ADMIN_EMAIL y VIMARKET_ADMIN_PASSWORD son necesarios.
docker compose up --build -d
docker compose ps
curl http://localhost:8000/api/health
```

Usa una base PostgreSQL real (por ejemplo, Supabase) y la misma `VIMARKET_DATABASE_URL` en API y worker. Genera un token interno largo y aleatorio; nunca lo publiques ni lo reutilices como contraseña de usuario. El healthcheck no marca la API como lista si se selecciona pg-boss sin PostgreSQL o falta el token. Orama y el worker esperan a que sus dependencias estén listas. Orama no publica ningún puerto al exterior; API y servicios internos se comunican por la red privada de Compose.

## Privacidad y consentimiento de oportunidades

La recepción y distribución de oportunidades comerciales es **opt-in**: las cuentas nuevas empiezan con `consent_opportunities = false`. Confirmar una necesidad no activa ese permiso. El usuario lo activa o revoca desde `POST /api/auth/consent`; el motor de demandas comprueba el consentimiento vigente antes de avisar a vendedores referentes. La migración de despliegue reinicia todos los consentimientos anteriores a false: el sistema heredado no permite distinguir con fiabilidad una autorización expresa del valor por defecto. Cada usuario puede volver a activarlo voluntariamente.

## Catálogo comercial vigente

La fuente única de verdad es `app/engine/catalog.py`. `Sin Tienda` es una modalidad de publicación, no una suscripción: 2 fotos por publicación, 4 publicaciones activas y 3 nuevas por semana.

| Plan | Mensual (FCFA) | Anual (FCFA) | Fotos/publicación | Nuevas/semana | Activas | Tiendas |
|---|---:|---:|---:|---:|---:|---|
| Gratis | 0 | 0 | 1 | 6 | 3 | 1 |
| Básico | 1.000 | 10.000 | 3 | 10 | 10 | 1 |
| Pro | 2.500 | 25.000 | 8 | 20 | 25 | 1 |
| Premium | 5.000 | 50.000 | 10 | 30 | 35 | 2, mismo módulo |
| Business | 15.000 | 150.000 | 15 | 50 | 50 | 2, mismo o distinto módulo |

Promociones gratuitas por semana: Gratis 0, Básico 0, Pro 3, Premium 5 y Business 15. Publicaciones programadas y sustituciones automáticas por semana: Gratis 0, Básico 0, Pro 3, Premium 5 y Business 15. Inteligencia de Mercado: Pro (Básica), Premium (Avanzada) y Business (Business). Premium permite dos Tiendas del mismo módulo; Business permite dos Tiendas del mismo o de distintos módulos, a elección del titular.

La promoción de pago sigue costando 1.000 FCFA por publicación durante 7 días.

## Pagos (Muni Dinero / banco — flujo manual semiautomático)
1. El usuario solicita un plan o saldo → `POST /api/payments/request` (referencia única, estado `pendiente`).
2. Paga por Muni Dinero o transferencia indicando la referencia.
3. Administración verifica el ingreso → `POST /api/admin/payments/{id}/confirm` (o `/reject`).
4. Solo entonces se acredita el saldo o se activa el plan suscrito (queda registrado en el historial). Nunca se activa nada por la sola solicitud del usuario.

## Arquitectura

- **Backend**: FastAPI + Pydantic, SQLite o PostgreSQL real (`VIMARKET_DATABASE_URL`) con esquema idéntico y transacciones atómicas (`db.atomic()`, claims con rowcount). Migraciones VERSIONADAS en la tabla `migrations`: se aplican una sola vez, en la MISMA transacción que su transformación (una interrupción revierte todo; dos instancias simultáneas no duplican). Programador único por entorno: pg-boss en PostgreSQL/producción y APScheduler en desarrollo SQLite; no se ejecutan ambos sobre la misma base. pgvector/HNSW en `db/postgres_schema.sql`.
- **Búsqueda coordinada**: Whoosh BM25F + filtro inteligente local + Orama v3 (fallback si el servicio Node no responde) + motor semántico con CUATRO estrategias vectoriales (Identidad, Características e Intención de 512 dimensiones cada una + Combinado de 1.536 por concatenación; sin padding ni truncado, dimensiones incompatibles = error visible) fusionadas por Reciprocal Rank Fusion. Corrección ortográfica (SymSpell), sinónimos trilingües (3 diccionarios + expresiones locales), autocompletado con productos sugeridos (tipo Amazon), precios y ubicaciones en lenguaje natural.
- **Matching**: filtros obligatorios antes de puntuar (módulo, categoría, marca verificable, presupuesto min/max — una oferta sin precio no pasa un filtro de presupuesto —, ubicación por distancia Haversine, vehículo completo vs repuesto), umbral 0.55 y llamadas solo con ≥ 0.90 + teléfono verificado.
- **Observabilidad**: `app/engine/observability.py` registra cada operación de motor (sync vectorial, búsquedas pgvector, indexación) distinguiendo éxito, sin resultados, servicio no disponible, error dimensional, de persistencia o de consulta; estado por fila (`embedding_state`) y reindexación selectiva de filas obsoletas (`stale_vector_rows()`).
- **Automatizaciones**: publicaciones programadas y sustituciones automáticas con selector de modalidad en la PWA (Sin Tienda / En Tienda), claims atómicos idempotentes (dos workers nunca ejecutan el mismo trabajo), cuotas independientes por plan (Pro 3/semana, Premium 5/semana, Business 15/semana) y sustitución transaccional que no desactiva la publicación anterior si la nueva falla.
- **Seguridad**: scrypt (stdlib) con migración automática desde SHA-256, sesiones con caducidad, códigos de teléfono temporales (10 min, un solo uso, máx. 5 intentos), permisos de administrador, limitador de peticiones por IP; "Sin Tienda" es una modalidad de publicación, no una suscripción (rechazada en `/api/payments/request`); los pagos calculan el importe desde el catálogo central y son idempotentes.
- **Monetización**: catálogo único (`app/engine/catalog.py`) con los planes aprobados; promocionadas 1.000 FCFA/7 días (cuotas gratuitas semanales: Básica 1, Premium 2, Business 4, **Empresarial 10**), banners, patrocinados (4 espacios), campañas de leads (CTA "Lanzar Oferta") con consentimiento obligatorio. **Saldo de bienvenida**: al crear la primera Tienda con un plan elegido el usuario recibe 50.000 FCFA de saldo promocional que caduca a los 30 días — lo que quede sin usar expira (los cargos consumen primero el tramo de bienvenida; concesión única por cuenta, barrido diario + caducidad perezosa al autenticarse, todo registrado en `transactions`).
- **PWA** instalable en `static/` con insignia 🔥 solo por precio competitivo verificado por el sistema.

## Decisiones de producto y visión comercial

Las reglas aprobadas sobre coincidencias exactas, cinco alternativas más cercanas, demanda no cubierta, vendedores referentes, detección proactiva de intención de compra, funcionamiento en segundo plano y moderación de imágenes están documentadas en **[docs/DECISIONES_DEMANDA_INTENCION_Y_ALTERNATIVAS.md](docs/DECISIONES_DEMANDA_INTENCION_Y_ALTERNATIVAS.md)**. Este documento define requisitos de producto; no afirma que todas esas capacidades ya estén implementadas.

## Estructura

- `app/core.py` — API: auth, publicaciones, búsqueda coordinada, IA con cuotas, necesidades, llamadas, subida de fotos, verificación telefónica
- `app/commercial.py` — chat, Tiendas, oportunidades, monetización, pagos manuales, inteligencia de mercado, KPIs
- `app/engine/` — nlp, search_index (Whoosh), semantic (512d + RRF), matching (Haversine), opportunities, analytics, intelligence, ml, monetization, plans, catalog, thesaurus, embedding_provider (espacios vectoriales), vector_store (pgvector), observability
- `static/` — PWA vanilla · `tests/` — 213 tests (pytest; SQLite: 204 passed + 9 skip sin Tesseract; suite PostgreSQL real con pgvector: 209 passed + 4 skip, con VIMARKET_DATABASE_URL_TEST para las pruebas de pgserver)
- `services/jobs-worker/worker.js` — worker pg-boss (Node) que consume las colas de automatizaciones y dispara los ciclos programados de los motores (ver abajo)
- `run.py` — arranque local: API + APScheduler con los 12 trabajos periódicos, incluidos los tres ciclos de motores

## Ciclos automáticos de los motores (PROMPT 2)

Los tres ciclos tienen una única fuente de programación por entorno:
- Con PostgreSQL, pg-boss es el programador principal y APScheduler queda desactivado automáticamente.
- Con SQLite/local, APScheduler ejecuta los ciclos de desarrollo.
- Para forzar el modo: `VIMARKET_JOBS_BACKEND=pg-boss` o `VIMARKET_JOBS_BACKEND=apscheduler`.
- No despliegues dos programadores para la misma base de datos. Si PostgreSQL está activo, el worker pg-boss debe estar desplegado y conectado a la misma base de datos que la API.

| Ciclo | Frecuencia pg-boss | Endpoint interno | Función |
|---|---|---|---|
| `ciclo_eventos` | Cada minuto | `POST /api/internal/jobs/eventos` | Outbox, reintentos y búsqueda inversa oferta→demanda |
| `ciclo_demanda` | Cada 15 minutos | `POST /api/internal/jobs/demanda` | Reevaluación de necesidades, alternativas y caducidad |
| `ciclo_riesgos` | Minuto 20 de cada hora | `POST /api/internal/jobs/riesgos` | Detección preventiva y consolidación de riesgos |

### Variables del worker pg-boss

| Variable | Obligatoria | Descripción |
|---|---|---|
| `VIMARKET_DATABASE_URL` | Sí | PostgreSQL de producción (pg-boss crea su esquema aquí) |
| `VIMARKET_API_URL` | Sí | URL base de la API FastAPI |
| `VIMARKET_INTERNAL_TOKEN` | Sí | Token compartido para los endpoints internos; si falta, el worker ABORTA con `process.exit(1)` (nunca abre los endpoints) |

Los endpoints `/api/internal/jobs/*` rechazan con 403 cualquier petición sin el token o con un token erróneo.

### OCR de imágenes (moderación)

El OCR usa Tesseract (binario del sistema) + phonenumbers y está limitado a la detección de NÚMEROS DE TELÉFONO. Instalación: `apt install tesseract-ocr` (o equivalente). En producción, sin Tesseract la subida devuelve 503 y no acepta la fotografía; en desarrollo se permite un modo degradado explícito que queda registrado como `sin_analisis`. Los casos dudosos aparecen en `/api/admin/image-moderations` y se resuelven mediante `/api/admin/image-moderations/{id}/revisar`, con auditoría de administrador y fecha. Ningún otro análisis visual está permitido (ver `docs/DECISIONES_DEMANDA_INTENCION_Y_ALTERNATIVAS.md` §7).

## Visión integrada como funciones reales (PROMPT 1)

Los requisitos de `docs/DECISIONES_DEMANDA_INTENCION_Y_ALTERNATIVAS.md` están IMPLEMENTADOS, conectados y probados:

- **Escenarios A/B/C** (`app/engine/demand.py` + endpoints): coincidencias exactas explicadas; hasta 5 alternativas útiles que NUNCA incumplen condiciones innegociables y explican qué cumple/no cumple cada una; demanda no resuelta persistida y reevaluada de forma continua.
- **Máquina de estados de la demanda** (§6): pendiente_confirmacion → confirmada (con snapshot inmutable de condiciones, versión y fecha) → con_coincidencias / con_alternativas / no_resuelta → pausada / cancelada / satisfecha / caducada. Un cambio sustancial (título, categoría, presupuesto ±20%) exige reconfirmación.
- **Detección de intención** (`app/engine/intent.py`, §7): niveles busqueda → interes → intencion → demanda_confirmada, deterministas y explicables. Una búsqueda aislada JAMÁS es una demanda ni un lead. La confirmación humana crea una necesidad real; el rechazo se registra como etiqueta de aprendizaje.
- **Vendedores referentes y demanda no cubierta** (§5.2-C): al confirmarse una demanda sin oferta, los vendedores referentes (señales verificables: activos, ventas, reputación) reciben la señal con datos AGREGADOS, sin identidad ni contacto del comprador.
- **Motor transversal de seguridad** (`app/engine/risk.py`, §9): duplicados textuales (RapidFuzz), cuentas relacionadas (NetworkX sobre teléfonos verificados y contactos de Tienda), precios anómalos (mediana ×8/÷8) y creación masiva de cuentas. Puntuación gradual 0-100; una señal débil NUNCA sanciona; revisión y apelación por administración (`/api/admin/risks`).
- **OCR de imágenes limitado a teléfonos** (`app/engine/image_moderation.py`, §10): tesseract + phonenumbers (región GQ) en local; teléfono válido de confianza alta bloquea la subida, caso dudoso deriva a revisión con advertencia, sin OCR disponible nunca se bloquea. Sin análisis visual de ningún otro tipo.
- **Eventos idempotentes** (`app/jobs.py`, §13): la tabla `events` es el outbox persistente; consumo por marca de agua, dead-letter (`processed=2`) con recuperación al ciclo siguiente, consumidores idempotentes (dos entregas jamás duplican efectos).
- **Ciclos de trabajo continuo**: `eventos` (búsqueda inversa oferta→demanda, señales de intención), `demanda` (reevaluación continua, caducidad por vigencia, aviso al comprador cuando su demanda se cubre) y `riesgos` (detectores preventivos).
- **Métricas reales** (`/api/admin/metrics`, §18): solo datos medidos (búsquedas sin resultados, aceptación de oportunidades, confirmaciones vs rechazos de intención, demanda por estado, riesgos y revisiones, fallos de jobs); sin observaciones suficientes se devuelve None, nunca un número inventado.
- **Índice Whoosh auto-reparable**: ante corrupción en disco se reconstruye desde la base de datos (fuente de verdad) y reintenta una vez; nunca se sustituye en silencio por un índice vacío.

100% gratuito y local: sin servicios de pago obligatorios ni comisiones entre usuarios.
