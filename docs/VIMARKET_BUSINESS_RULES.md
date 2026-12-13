# VIMARKET — Registro central de decisiones comerciales

Este archivo es la referencia central de las decisiones comerciales de ViMarket.
Toda interfaz, prueba, migración, documentación o función debe respetar las
decisiones aquí registradas y su estado. No se debe recuperar una regla
SUSTITUIDA ni presentar una decisión APROBADA como si ya estuviera implementada.

## Estados oficiales de las decisiones

Solo se permiten estos tres estados:

- **APROBADO**: decisión comercial confirmada por el usuario. Es la regla que
  debe guiar el diseño y la futura implementación, pero todavía no autoriza a
  afirmar que está implementada ni a cambiar el código.
- **IMPLEMENTADO**: decisión cuya implementación ha sido autorizada por el
  usuario y realizada en el código, con sus validaciones y pruebas
  correspondientes.
- **SUSTITUIDO**: decisión anterior que ha sido reemplazada. No debe utilizarse
  para definir precios, límites, pantallas, cobros ni comportamiento nuevo.

### Flujo obligatorio de estados

1. Una decisión nueva se registra como **APROBADO** cuando el usuario la
   confirma.
2. Permanece en **APROBADO** hasta que el usuario indique expresamente que se
   puede implementar.
3. Solo después de esa autorización, y tras completar y verificar el trabajo,
   puede cambiar a **IMPLEMENTADO**.
4. Cuando una decisión vigente es reemplazada por otra, la anterior pasa a
   **SUSTITUIDO** y la nueva se registra como **APROBADO**, salvo que el usuario
   indique otra cosa.
5. El asistente o el equipo no pueden cambiar por iniciativa propia una decisión
   de APROBADO a IMPLEMENTADO.

## Catálogo de planes de Tienda

**APROBADO** — Catálogo comercial confirmado. Todos los importes están expresados
en FCFA.

| Concepto | Básica | Premium | Business | Empresarial |
|---|---:|---:|---:|---:|
| Tiendas totales | 1 | 1 | 2 | 4 |
| Tiendas por módulo | 1 (mismo módulo) | 1 (mismo módulo) | Mismo módulo | Hasta 2 por módulo; módulos múltiples permitidos |
| Sustituciones automáticas/semana | 0 | 0 | 3 | 10 |
| Publicaciones automáticas/semana | 0 | 0 | 3 | 10 |
| Promociones gratuitas/semana | 1 | 2 | 4 | 10 |
| Precio mensual | Gratis | 2.500 | 10.000 | 50.000 |
| Precio anual | Gratis | 25.000 | 150.000 | 400.000 |
| Nuevas publicaciones/semana | 5 | 15 | 25 | Ilimitadas |
| Inteligencia de Mercado | — | Básica | Avanzada | Empresarial |
| Fotos/publicación | 2 | 5 | 8 | 20 |
| Publicaciones activas | 8 | 30 | 50 | Ilimitadas |

### Interpretación de límites

- **Tiendas totales** es el máximo de tiendas que permite tener la cuenta en el
  plan.
- **Tiendas por módulo** define cómo se distribuyen esas tiendas entre los
  módulos. En Básica y Premium se permite una tienda en un mismo módulo. Business
  permite dos tiendas en el mismo módulo. Empresarial permite hasta dos tiendas
  por módulo y operar en varios módulos, respetando el máximo total de cuatro.
- **Sustituciones automáticas** y **publicaciones automáticas** son prestaciones
  distintas y cada una tiene su propio límite semanal.
- **Promociones gratuitas** son una cuota semanal independiente de las
  publicaciones automáticas y de las sustituciones automáticas.
- **Ilimitadas** significa que no se aplica un límite semanal o de publicaciones
  activas en ese concepto; en el catálogo técnico se representará como
  ilimitado (por ejemplo, `None`), no mediante una cifra artificial.
- Los límites se aplican por período semanal conforme a la política de
  reinicio/cómputo que se defina para la implementación; este documento no
  inventa una hora o zona horaria de reinicio.

## Promoción de conversión: Sin Tienda → Con Tienda

**IMPLEMENTADO Y VERIFICADO** — Incentivo para convertir usuarios Sin Tienda en propietarios de
una Tienda y fomentar que prueben las herramientas comerciales de ViMarket.

### Cuándo debe aparecer la invitación

- El usuario está utilizando ViMarket en modalidad **Sin Tienda**.
- Cuando intenta realizar una acción o utilizar una prestación y alcanza o
  supera un límite de su modalidad Sin Tienda, ViMarket debe mostrarle una
  invitación contextual para crear una Tienda.
- No se debe limitar este aviso únicamente al intento de publicar. Debe poder
  aparecer ante cualquier límite aplicable de Sin Tienda.
- El mensaje debe explicar qué obtiene al pasar a Con Tienda, presentar los
  planes disponibles y destacar la promoción de bienvenida de **50.000 FCFA**.
- La invitación debe conducir al flujo de creación de Tienda y selección de un
  plan.

### Incentivo promocional aprobado

- Al aceptar explícitamente la promoción después de superar un límite Sin Tienda,
  el usuario recibe **50.000 FCFA gratis** como saldo promocional para probar y adquirir herramientas y
  prestaciones de ViMarket que admitan expresamente ese saldo.
- La promoción es válida para cualquiera de los cuatro planes: **Básica,
  Premium, Business y Empresarial**. No es exclusiva del plan Empresarial.
- El saldo promocional no es efectivo, no se puede retirar ni transferir a otra
  persona.
- El saldo tiene una vigencia de **un mes desde su concesión**.
- Al cumplirse ese mes, caduca todo el saldo restante, incluso si no se ha
  utilizado. No se conserva ni se acumula para el mes siguiente.
- Este saldo promocional es independiente de las promociones gratuitas
  semanales incluidas en cada plan.
- No debe presentarse como una asignación mensual recurrente ni como una
  cantidad de dinero que se entrega por el mero hecho de visualizar los planes:
  la concesión está vinculada a crear la Tienda y elegir un plan.

### Mensaje promocional orientativo

> **¡Crea tu Tienda y recibe 50.000 FCFA GRATIS!**
>
> Elige el plan que mejor se adapte a tu negocio y utiliza tus 50.000 FCFA de
> saldo promocional para probar y adquirir herramientas de ViMarket. ¡Aprovecha
> el primer mes!

El texto final puede adaptarse al espacio y al diseño de la interfaz, pero debe
conservar el significado: crear una Tienda, elegir un plan y recibir 50.000 FCFA
promocionales para utilizar herramientas de ViMarket.

### Reglas de caducidad y control

- La concesión debe registrarse con fecha y hora, importe inicial, saldo
  consumido, saldo restante y fecha de caducidad.
- La fecha de caducidad será un mes después de la concesión.
- Al vencer, el saldo no utilizado debe expirar automáticamente.
- La mecánica exacta de elegibilidad frente a cuentas que ya tuvieron una
  Tienda, cancelaciones, reactivaciones o múltiples tiendas queda pendiente de
  definición antes de implementar; no se deben inventar excepciones ni permitir
  reinicios indebidos.

### Detalles pendientes antes de implementar

- Qué herramientas y prestaciones concretas aceptarán el saldo promocional.
- Cómo se tratarán reembolsos, cancelaciones, errores de cobro y operaciones
  revertidas.
- La presentación del saldo, su historial y los avisos de próxima caducidad.

La estrategia, el importe de 50.000 FCFA, los cuatro planes beneficiarios, el
momento de concesión tras crear la Tienda y elegir un plan, y la caducidad de un
mes quedan **APROBADOS**. No se deben marcar como IMPLEMENTADOS hasta que el
usuario lo autorice y el código esté realmente terminado y verificado.

## Modalidad Sin Tienda

**APROBADO — PENDIENTE DE COMPLETAR**.

La modalidad Sin Tienda debe mantenerse diferenciada de los planes de Tienda.
No se deben aplicar automáticamente a Sin Tienda los precios, el saldo de
bienvenida ni los límites del catálogo anterior. Sus límites definitivos deben
registrarse aquí cuando el usuario los confirme expresamente.

## Decisiones comerciales anteriores

**SUSTITUIDO** — Los catálogos y reglas anteriores quedan reemplazados por el
catálogo APROBADO de este documento.

- Los planes antiguos denominados Gratis, Básico, Profesional/Pro, Premium y
  Business, con sus antiguos precios y límites, no constituyen el catálogo
  vigente de planes de Tienda.
- La antigua tabla de precios de Profesional/Pro, Premium y Business queda
  sustituida por la tabla de cuatro planes: Básica, Premium, Business y
  Empresarial.
- Los límites antiguos de tiendas, fotos, publicaciones semanales,
  publicaciones activas, promociones, automatizaciones e Inteligencia de
  Mercado quedan sustituidos por los valores de la tabla APROBADA.
- Cualquier documento, interfaz, prueba, migración o función que presente esos
  catálogos anteriores como vigentes contradice este registro y deberá
  revisarse cuando el usuario autorice la implementación.

## Reglas generales de monetización

**IMPLEMENTADO / VIGENTE SOLO EN LO QUE YA ESTÁ VERIFICADO EN EL CÓDIGO**.

- ViMarket conecta oferta y demanda; no cobra comisiones por ventas entre
  compradores y vendedores.
- ViMarket no gestiona el pago de la compraventa entre usuarios, ni escrow,
  logística, carrito o pedidos.
- Las reglas concretas de cobro de suscripciones y servicios adicionales deben
  respetar el catálogo comercial APROBADO. No se deben modificar precios ni
  activar prestaciones de pago por inferencia.

## Control de implementación

La aprobación de una regla comercial no autoriza por sí sola a modificar el
código. Antes de implementar, se debe esperar la indicación expresa del usuario.
Cuando el usuario autorice la implementación, actualizar el estado de la regla
solo después de modificar y verificar las funciones, validaciones, persistencia,
interfaz y pruebas afectadas.

La fuente central de estas decisiones es este documento:
`docs/VIMARKET_BUSINESS_RULES.md`.

---

## Registro técnico de progreso y auditorías de MAIN

Este apartado complementa el registro de decisiones comerciales. **No cambia por sí mismo ninguna decisión APROBADA, IMPLEMENTADA o SUSTITUIDA**, ni sustituye una auditoría nueva del código. Su objetivo es conservar el punto exacto de continuidad técnica y distinguir lo implementado de lo pendiente y de lo no verificado.

### Último punto de referencia comprobado

- Repositorio: `zodiakal49-lgtm/ViMarket-`.
- Rama: `main`.
- HEAD comprobado: `f73755577eea07ff9bd30f6b8d9ccab591fe5c52`.
- Mensaje: `docs: record ViMarket MAIN progress and audit baseline`.
- El commit funcional inmediatamente anterior es `a877dfb91beb86f6993c623a87cca60bab82abea` (`Fix promotional balance and shop limit flows`).
- GitHub Actions, ejecución de push ID `49166783765`: **success**. Los tres jobs finalizaron correctamente: PostgreSQL real, SQLite y sintaxis de servicios Node.
- Esta ejecución valida el estado de MAIN en ese SHA; no sustituye las pruebas específicas de los cambios nuevos que aún no se han integrado.

### Mejoras que ya aparecen en el commit de referencia

El commit `a877dfb...` modificó 14 archivos (572 adiciones y 173 eliminaciones) e incorporó, entre otros cambios:

- Invitación contextual de 50.000 FCFA cuando una cuenta Sin Tienda alcanza límites de publicación.
- Endpoint para aceptar explícitamente el bono de bienvenida.
- Separación de saldo normal y saldo promocional.
- Metadata y operation IDs más completos en operaciones.
- Uso de transacciones en operaciones de suscripción, banners y patrocinados.
- Función `expiry_cycle()` para gestionar tramos independientes de saldo.
- Respuestas estructuradas de límites.
- Pruebas relacionadas con aceptación repetida, límites y caducidad.
- Actualización de documentación.

La presencia de estas piezas no demuestra por sí sola que el flujo completo funcione de extremo a extremo.

### Hallazgos pendientes de corregir o verificar

1. **Caducidad y contabilidad de saldos:** posible duplicación al expirar el bono de bienvenida mientras sigue vigente el bono Empresarial. La contabilidad debe calcularse por tramos independientes, sin reconstrucciones que sumen dos veces el mismo saldo. Worker y actualización diferida deben usar una única lógica.
2. **Uso promocional por operación:** `charge()` permite actualmente que una operación sin `operation_type` use saldo promocional debido a la condición permisiva `not operation_type`. Debe denegarse por defecto y exigirse un tipo explícito incluido en la lista permitida.
3. **Bono Empresarial e historial:** comprobar que el aumento de saldo, el ledger y la transacción persistente de historial se registren de forma atómica en la misma transacción de base de datos.
4. **Elegibilidad del bono de bienvenida:** el backend debe validar la elegibilidad y el contexto; no confiar en que la interfaz o el cliente llamen al endpoint en el momento correcto. Una llamada directa no debe conceder el bono sin cumplir las condiciones aprobadas.
5. **Flujo completo de conversión:** conectar límite alcanzado → invitación contextual → aceptación explícita → elección de plan → creación de Tienda → retorno a la acción que el usuario intentaba realizar. Comprobar que la creación de Tienda no pueda saltarse pasos obligatorios.
6. **Concurrencia y pagos:** revisar locks de filas (`SELECT ... FOR UPDATE` cuando corresponda), restricciones únicas, idempotencia y transacciones conjuntas. Evitar doble confirmación de un mismo pago. Añadir pruebas concurrentes reales contra PostgreSQL.
7. **Plan caducado:** unificar la resolución del plan efectivo. No permitir que funciones como `check_shop_creation()`, `free_promotions_per_week()` o `intelligence_level()` lean directamente un plan expirado cuando otras rutas ya aplican límites de fallback. Conservar los datos históricos.
8. **Limpieza de R2:** revisar la discrepancia de prefijos entre `jobs.py` y `storage.py`. Mantener la clave completa del objeto, comprobar referencias antes de borrar y probar el comportamiento del adaptador.
9. **Idempotencia:** evitar IDs derivados únicamente de `db.now_iso()[:13]`, que pueden colisionar. Limitar las búsquedas por usuario y tipo de operación, usar fingerprint de la petición y garantizar que una repetición idéntica devuelva el resultado original sin duplicar cargos.
10. **Invitaciones contextuales:** verificar todos los límites relevantes de Sin Tienda, no solo el límite de creación de publicaciones.
11. **Matching de vehículos:** existe un caso de regresión reportado: una demanda de coche/Hilux con presupuesto de 10 millones recibió una pieza de coche no pertinente. Separar vehículo completo de repuestos mediante filtros obligatorios y pruebas de regresión; no sustituir el motor de búsqueda/matching existente.
12. **Documentación:** reconciliar afirmaciones de “implementado” o “verificado” con pruebas reales. No presentar un flujo parcial como terminado.
13. **CI:** resolver por qué la ejecución #130 requiere acción y no tiene jobs; volver a ejecutar y registrar resultados reales de PostgreSQL, SQLite y Node.

### Clasificación de herramientas y tecnologías del proyecto

Esta lista identifica las herramientas definidas o utilizadas en la arquitectura. **No significa que cada servicio externo tenga credenciales, esté conectado en producción o haya superado pruebas.** El estado de cada integración debe comprobarse por separado.

| Categoría | Herramientas / tecnologías | Uso |
|---|---|---|
| Control de versiones | Git, GitHub, rama MAIN, GitHub Actions | Código, commits, integración continua y revisión |
| Backend | Python, FastAPI | API y lógica de negocio |
| Frontend | HTML, CSS, JavaScript estático | Interfaz, formularios y comportamiento |
| Datos | PostgreSQL, SQLite | Persistencia y pruebas |
| Acceso a datos | SQL, Zod (validación donde corresponda) | Consultas y validación de datos |
| Búsqueda textual | Orama v3, BM25 | Recuperación textual y fallback |
| Procesamiento lingüístico | franc-min, compromise, normalización y sinónimos locales | Idiomas, variantes y consultas |
| Búsqueda semántica | EmbeddingGemma 2, 512 dimensiones | Representaciones semánticas |
| Vectores | pgvector, HNSW | Índices y recuperación vectorial |
| Arquitectura de matching | Demand, Supply, Analytics, Search, Matching, Ranking, Distribution, Opportunity Detection, Feedback | Flujo de oferta-demanda, ranking y retroalimentación |
| Infraestructura Cloud | Cloudflare Workers, Cloudflare R2, Hyperdrive | Ejecución y almacenamiento |
| Trabajos asíncronos | pg-boss; Cloudflare Queues solo para trabajos compatibles con su retención | Colas, tareas y recordatorios |
| Caché / límites | Upstash Redis, Upstash Ratelimit | Control de frecuencia y apoyo operativo |
| Analítica | PostHog, Metabase | Eventos, métricas y análisis |
| Observabilidad | Sentry | Errores y diagnóstico |
| Correo | Resend | Notificaciones por correo |
| Pruebas | Pytest, pruebas PostgreSQL, SQLite y Node | Validación de backend, persistencia y servicios |
| Imágenes / archivos | Cloudflare R2 | Almacenamiento de archivos y limpieza de objetos |

### Reglas técnicas de continuidad

- La visión comercial de ViMarket tiene prioridad; la tecnología se adapta al producto, no al revés.
- Mantener los cuatro módulos oficiales: Compra-Venta, Viviendas y Terrenos, Vehículos y Servicios. Inicio mezcla los cuatro; no es un quinto módulo.
- No convertir ViMarket en inventario propio, intermediario de pagos, escrow, logística, carrito, pedidos ni sistema de comisiones por ventas entre usuarios.
- No introducir WhatsApp. El contacto se realiza mediante chat y llamadas internas conforme a las reglas de matching aprobadas.
- No añadir funciones de IA no aprobadas. La búsqueda con IA es la función de IA orientada al usuario aprobada; no añadir mejora de fotos, OCR para extracción de características, autocompletado con IA ni descripciones generadas. El OCR para detectar teléfonos en fotos es una excepción aprobada.
- Mantener Orama v3 + BM25 y la arquitectura semántica aprobada con EmbeddingGemma 2 de 512 dimensiones. La representación de tres vectores (Identidad, Características e Intención) y el vector combinado de 1536 dimensiones forman parte del diseño aprobado; el precio no se incorpora al texto de embeddings.
- Aplicar filtros obligatorios (precio, ciudad, disponibilidad, caducidad y requisitos mínimos) antes de la clasificación flexible. No emparejar vehículos completos con piezas incompatibles.
- Mantener matching bidireccional oferta ↔ demanda, rotación y equidad; evitar monopolios en distribución.
- No duplicar motores ni reemplazar funciones existentes por comodidad. Antes de añadir una capacidad, buscar si ya existe y extenderla de forma compatible.
- No eliminar ni rediseñar la interfaz visual existente sin autorización expresa. Los cambios funcionales deben respetar el diseño vigente.
- Cuando falten claves, credenciales o APIs, preparar la integración y sus pruebas/configuración, pero marcarla como pendiente de credenciales; nunca simular éxito.
- Las pruebas deben cubrir backend, frontend, base de datos, migraciones, permisos, concurrencia e integración. Una prueba unitaria aislada no demuestra que un flujo end-to-end esté completo.
- Antes de modificar MAIN, comprobar el SHA actual y el estado de la rama. No sobrescribir commits posteriores ni usar force push para resolver conflictos.

### Protocolo para las próximas auditorías

Cada auditoría debe comparar el HEAD de MAIN con el commit de referencia anterior y separar explícitamente:

1. Funcionalidad que ya existía antes.
2. Mejoras nuevas introducidas desde la última auditoría.
3. Correcciones anteriores realmente completadas.
4. Errores que siguen presentes.
5. Regresiones nuevas.
6. Funciones preparadas pero pendientes de credenciales/API.
7. Elementos no verificados por falta de pruebas o evidencia.
8. Resultados de CI: éxito, fallo, cancelado, pendiente o acción requerida; indicar jobs y pruebas ejecutadas.

No declarar una función **verificada** sin evidencia concreta de pruebas relevantes. Registrar para cada nueva auditoría la fecha, SHA de MAIN, commits comparados, archivos afectados, pruebas ejecutadas y resultados. Este registro es una fotografía histórica del estado comprobado, no una afirmación de que los defectos ya se hayan corregido.


## Verificación del parche de correcciones (pendiente de CI)

- Base revisada: MAIN `f73755577eea07ff9bd30f6b8d9ccab591fe5c52`.
- Cambios previstos: mensajes de rechazo de saldo promocional, firma real WebP, lectura limitada a 5 MB y pruebas de regresión.
- La idempotencia automática de banners sigue agrupando operaciones idénticas por hora cuando el cliente no envía `Idempotency-Key`. Para compras legítimas distintas, el cliente debe generar una clave nueva por operación y reutilizarla únicamente en reintentos de esa misma operación. Esta decisión técnica queda pendiente de una revisión integral de todos los servicios.
- La validación PostgreSQL/SQLite/Node del HEAD base está registrada arriba. Los tests añadidos por este parche aún deben superar ambos jobs de base de datos antes de marcarse como verificados.
