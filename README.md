# ViMarket

Marketplace multivendedor de intermediación inteligente de Guinea Ecuatorial.
Implementación 100% funcional del plan de empresa: búsqueda inteligente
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

## Pagos (Muni Dinero / banco — flujo manual semiautomático)
1. El usuario solicita un plan o saldo → `POST /api/payments/request` (referencia única, estado `pendiente`).
2. Paga por Muni Dinero o transferencia indicando la referencia.
3. Administración verifica el ingreso → `POST /api/admin/payments/{id}/confirm` (o `/reject`).
4. Solo entonces se acredita el saldo o se activa el plan suscrito (queda registrado en el historial). Nunca se activa nada por la sola solicitud del usuario.

## Arquitectura

- **Backend**: FastAPI + Pydantic, SQLite o PostgreSQL real (`VIMARKET_DATABASE_URL`) con esquema idéntico y transacciones atómicas (`db.atomic()`, claims con rowcount). Migraciones VERSIONADAS en la tabla `migrations`: se aplican una sola vez, en la MISMA transacción que su transformación (una interrupción revierte todo; dos instancias simultáneas no duplican). APScheduler (motor de relaciones cada 10 min + ciclo diario 06:00 + refresco horario del índice + caducidad diaria de publicaciones, todo registrado en `job_runs`). pgvector/HNSW en `db/postgres_schema.sql`.
- **Búsqueda coordinada**: Whoosh BM25F + filtro inteligente local + Orama v3 (fallback si el servicio Node no responde) + motor semántico con CUATRO estrategias vectoriales (Identidad, Características e Intención de 512 dimensiones cada una + Combinado de 1.536 por concatenación; sin padding ni truncado, dimensiones incompatibles = error visible) fusionadas por Reciprocal Rank Fusion. Corrección ortográfica (SymSpell), sinónimos trilingües (3 diccionarios + expresiones locales), autocompletado con productos sugeridos (tipo Amazon), precios y ubicaciones en lenguaje natural.
- **Matching**: filtros obligatorios antes de puntuar (módulo, categoría, marca verificable, presupuesto min/max — una oferta sin precio no pasa un filtro de presupuesto —, ubicación por distancia Haversine, vehículo completo vs repuesto), umbral 0.55 y llamadas solo con ≥ 0.90 + teléfono verificado.
- **Observabilidad**: `app/engine/observability.py` registra cada operación de motor (sync vectorial, búsquedas pgvector, indexación) distinguiendo éxito, sin resultados, servicio no disponible, error dimensional, de persistencia o de consulta; estado por fila (`embedding_state`) y reindexación selectiva de filas obsoletas (`stale_vector_rows()`).
- **Automatizaciones**: publicaciones programadas y sustituciones automáticas con selector de modalidad en la PWA (Sin Tienda / En Tienda), claims atómicos idempotentes (dos workers nunca ejecutan el mismo trabajo), cuotas independientes por plan (Business 3/semana, Empresarial 10/semana) y sustitución transaccional que no desactiva la publicación anterior si la nueva falla.
- **Seguridad**: scrypt (stdlib) con migración automática desde SHA-256, sesiones con caducidad, códigos de teléfono temporales (10 min, un solo uso, máx. 5 intentos), permisos de administrador, limitador de peticiones por IP; "Sin Tienda" es una modalidad de publicación, no una suscripción (rechazada en `/api/payments/request`); los pagos calculan el importe desde el catálogo central y son idempotentes.
- **Monetización**: catálogo único (`app/engine/catalog.py`) con los planes aprobados; promocionadas 1.000 FCFA/7 días (Básica 1, Premium 2, Business 4 por semana; Empresarial pendiente de configuración comercial), banners, patrocinados (4 espacios), campañas de leads (CTA "Lanzar Oferta") con consentimiento obligatorio.
- **PWA** instalable en `static/` con insignia 🔥 solo por precio competitivo verificado por el sistema.

## Decisiones de producto y visión comercial

Las reglas aprobadas sobre coincidencias exactas, cinco alternativas más cercanas, demanda no cubierta, vendedores referentes, detección proactiva de intención de compra, funcionamiento en segundo plano y moderación de imágenes están documentadas en **[docs/DECISIONES_DEMANDA_INTENCION_Y_ALTERNATIVAS.md](docs/DECISIONES_DEMANDA_INTENCION_Y_ALTERNATIVAS.md)**. Este documento define requisitos de producto; no afirma que todas esas capacidades ya estén implementadas.

## Estructura

- `app/core.py` — API: auth, publicaciones, búsqueda coordinada, IA con cuotas, necesidades, llamadas, subida de fotos, verificación telefónica
- `app/commercial.py` — chat, Tiendas, oportunidades, monetización, pagos manuales, inteligencia de mercado, KPIs
- `app/engine/` — nlp, search_index (Whoosh), semantic (512d + RRF), matching (Haversine), opportunities, analytics, intelligence, ml, monetization, plans, catalog, thesaurus, embedding_provider (espacios vectoriales), vector_store (pgvector), observability
- `static/` — PWA vanilla · `tests/` — 149 tests (pytest; PostgreSQL real con pgserver)

100% gratuito y local: sin servicios de pago obligatorios ni comisiones entre usuarios.
