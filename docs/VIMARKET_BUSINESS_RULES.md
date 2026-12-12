# VIMARKET — Registro central de decisiones comerciales

Este archivo es la referencia comercial central del proyecto. Si un archivo,
interfaz, prueba, migración o instrucción contradice una decisión marcada
IMPLEMENTADA, debe corregirse ese elemento; no se debe resucitar una regla
SUSTITUIDA.

## Estados permitidos

- **IMPLEMENTADA**: decisión vigente reflejada en la fuente central, en las
  funciones que la aplican y en pruebas de regresión.
- **SUSTITUIDA**: decisión anterior que ya no puede utilizarse para diseñar,
  calcular, mostrar, cobrar o limitar funciones.

No se admiten estados adicionales ni se debe presentar una suposición como
decisión comercial.

## Catálogo de Tiendas vigente

**IMPLEMENTADA** — Importes en FCFA.

| Plan | Mensual | Anual | Fotos por publicación | Publicaciones nuevas/semana | Publicaciones activas |
|---|---:|---:|---:|---:|---:|
| Gratis | 0 | 0 | 1 | 6 | 3 |
| Básico | 1.000 | 10.000 | 3 | 10 | 10 |
| Pro | 2.500 | 25.000 | 8 | 20 | 25 |
| Premium | 5.000 | 50.000 | 10 | 30 | 35 |
| Business | 15.000 | 150.000 | 15 | 50 | 50 |

## Tiendas y funciones incluidas

**IMPLEMENTADA**
- Gratis, Básico y Pro: máximo 1 Tienda por cuenta.
- Premium: máximo 2 Tiendas, ambas del mismo módulo.
- Business: máximo 2 Tiendas; pueden pertenecer al mismo módulo o a módulos
  distintos, a elección del titular.
- Promociones gratuitas por semana: Gratis 0, Básico 0, Pro 3, Premium 5,
  Business 15.
- Publicaciones programadas y sustituciones automáticas por semana: Gratis 0,
  Básico 0, Pro 3, Premium 5 y Business 15.
- Inteligencia de Mercado: Pro = Básica; Premium = Avanzada; Business = Business.
- La modalidad Sin Tienda no es un plan de suscripción. Mantiene sus propios
  límites: 2 fotos por publicación, 4 publicaciones activas y 3 publicaciones
  nuevas por semana.

## Modelo de monetización y pagos

**IMPLEMENTADA**
- ViMarket monetiza las Tiendas mediante suscripciones; no cobra comisiones por
  ventas entre compradores y vendedores.
- Los períodos de suscripción son mensual o anual.
- Métodos de pago acordados: Muni Dinero y transferencia bancaria BANGE.
- El flujo es manual/semi-automático: referencia única, importe exacto,
  verificación del ingreso por administración y activación solo después de la
  confirmación. Capturas, SMS o declaraciones del usuario no son prueba
  suficiente por sí solos.
- Una renovación anticipada conserva el tiempo ya pagado y extiende la fecha
  desde el vencimiento vigente. Si vence sin renovación, el usuario pasa a
  Gratis; sus publicaciones y datos no se eliminan.
## Prueba gratuita

La decisión comercial recuperada es ofrecer 30 días de prueba antes de mostrar
los planes de pago. El historial disponible no define el evento que inicia el
contador ni qué nivel de prestaciones se concede durante esos 30 días. Por
tanto, no se atribuye al código una implementación de esos detalles ni se
inventan valores para completarlos.

## Decisiones comerciales anteriores

**SUSTITUIDA**
- La denominación Profesional como plan de 2.500/25.000 FCFA fue reemplazada
  por Pro.
- El precio mensual anterior de Business de 10.000 FCFA fue sustituido por
  15.000 FCFA. El precio anual vigente es 150.000 FCFA.
- Los límites anteriores de fotos, publicaciones activas y publicaciones
  semanales no son vigentes. Se aplican exclusivamente los valores de las
  tablas actuales.
- Cualquier catálogo, migración, documentación, interfaz o prueba que vuelva a
  ofrecer la tabla anterior queda en contradicción con este registro y debe
  corregirse antes de considerarse válido.

## Fuente de implementación

- Catálogo ejecutable: `app/engine/catalog.py`.
- Aplicación de límites: `app/engine/plans.py`.
- Cobros, solicitudes y activación: `app/commercial.py` y
  `app/engine/monetization.py`.
- Migración segura de claves y solicitudes pendientes: `app/db.py`.
- Pruebas de regresión: `tests/test_vimarket.py` y
  `tests/test_consolidacion.py`.

Cualquier cambio comercial futuro debe actualizar primero este registro y el
catálogo central en el mismo cambio, junto con sus pruebas. Ninguna regla
antigua se recupera por ser la última que aparezca en un archivo o en un prompt.
