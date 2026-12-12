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

## Saldo de bienvenida para todos los planes de Tienda

**APROBADO** — Estrategia de captación y activación de vendedores.

Todos los planes de Tienda —**Básica, Premium, Business y Empresarial**— reciben
un saldo de bienvenida de **50.000 FCFA**. No es un beneficio exclusivo del
plan Empresarial.

### Objetivo comercial

El saldo busca incentivar que los vendedores creen una Tienda en ViMarket y
puedan probar las herramientas y prestaciones comerciales de la plataforma.
La intención es que conozcan su utilidad mediante el uso real durante el primer
mes y aumente la probabilidad de que continúen utilizando y contratando los
servicios de ViMarket.

### Reglas aprobadas

- Se concede un saldo de bienvenida de **50.000 FCFA** asociado a los planes de
  Tienda. La concesión corresponde a todos los planes indicados; la frecuencia
  exacta de concesión (por cuenta, por tienda o por contratación) queda pendiente
  de confirmación y no debe suponerse.
- Es aplicable a todos los planes de Tienda: Básica, Premium, Business y
  Empresarial.
- El saldo se utiliza para pagar herramientas o prestaciones de ViMarket que
  admitan expresamente ese medio de pago. No equivale a dinero en efectivo ni
  puede retirarse o transferirse a otra persona.
- Su vigencia es de **un mes desde la fecha y hora de concesión**.
- Al cumplirse ese mes, el saldo caduca automáticamente, tanto si no se ha usado
  como si queda una parte sin gastar.
- El saldo no utilizado no se conserva, no se acumula para el siguiente mes y
  no se renueva automáticamente.
- El saldo de bienvenida es independiente de las promociones gratuitas
  semanales incluidas en cada plan.
- Cada concesión debe registrarse con fecha de activación, fecha de caducidad,
  importe inicial, saldo consumido y saldo restante, para permitir trazabilidad.

### Detalles pendientes de definición

La decisión sobre el importe, los planes beneficiarios, el objetivo y la
caducidad está APROBADA. Antes de implementar el monedero deben concretarse,
sin inventar reglas:

- La lista exacta de herramientas y prestaciones que aceptarán el saldo.
- La frecuencia exacta de concesión: por cuenta, por tienda o por contratación,
  y las excepciones comerciales autorizadas.
- El orden de consumo cuando coincidan saldo de bienvenida, saldo comprado u
  otros créditos.
- El tratamiento de reembolsos, cancelaciones, errores de cobro y operaciones
  revertidas.
- La presentación del saldo, su historial y los avisos de próxima caducidad.

Estos detalles pendientes no alteran las reglas ya aprobadas ni autorizan a
cambiar el importe o extender su vigencia.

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
