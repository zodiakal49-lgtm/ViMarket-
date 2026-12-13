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
