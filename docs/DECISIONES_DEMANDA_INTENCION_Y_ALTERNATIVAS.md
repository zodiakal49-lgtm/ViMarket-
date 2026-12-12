# Decisiones de producto: demanda, alternativas, detección de intención y seguridad de imágenes

**Estado:** decisiones aprobadas por el propietario de ViMarket.  
**Rama de referencia:** `main`.  
**Propósito:** conservar estas reglas de negocio como referencia compartida para cualquier persona que trabaje en ViMarket. No son una descripción de funciones ya implementadas; son el comportamiento que el producto debe conseguir.

> Estas reglas prevalecen sobre interpretaciones técnicas que confundan «no se encontró una coincidencia para este comprador» con «no existe oferta en ViMarket».

## 1. Distinción obligatoria: no hay coincidencia exacta ≠ no existe oferta

ViMarket debe distinguir, como mínimo, estos estados:

1. **Coincidencia exacta:** existe una oferta que cumple las condiciones obligatorias y satisface la necesidad.
2. **Sin coincidencia exacta, pero con alternativas útiles:** existen ofertas que no cumplen todo lo solicitado o no son exactas, pero se acercan suficientemente a la necesidad.
3. **Sin oferta adecuada ni alternativas suficientemente útiles en el marketplace:** no se ha encontrado una oferta que pueda presentarse honestamente como solución o alternativa útil. Solo en este caso se activa el flujo de demanda no cubierta.
4. **Búsqueda no concluyente o fallo técnico:** no se pudo completar la búsqueda por indisponibilidad, error o datos insuficientes. Nunca debe presentarse este estado como inexistencia de oferta.

### 1.1 Sin coincidencia exacta, pero con alternativas

No significa que el producto no exista ni que ViMarket carezca de oferta. Puede deberse a que el comprador indicó un presupuesto demasiado bajo, una condición muy específica, una característica poco habitual, una ubicación restrictiva u otro requisito difícil de satisfacer.

Comportamiento obligatorio:

- Informar al comprador con claridad: **«No hemos encontrado coincidencias exactas con todos tus requisitos»**.
- Mostrar las **cinco mejores ofertas alternativas** que más se aproximen a su demanda, siempre que existan cinco alternativas suficientemente útiles. Si existen menos, mostrar solo las válidas; no rellenar la lista con resultados irrelevantes.
- Ordenarlas por compatibilidad global, respetando primero las condiciones realmente obligatorias.
- Explicar de forma comprensible qué requisitos cumple cada alternativa y cuáles no cumple o en qué se diferencia.
- No ocultar diferencias importantes de precio, ubicación, estado, características o disponibilidad.
- Permitir al comprador ajustar sus requisitos, ampliar presupuesto, cambiar ubicación o explorar alternativas.
- No modificar silenciosamente los requisitos del comprador ni presentar una alternativa como coincidencia exacta.
- No activar el flujo de «demanda sin oferta» solo porque no exista una coincidencia exacta.

Ejemplo: alguien solicita una Toyota Hilux con un presupuesto muy bajo. ViMarket no encuentra una Hilux que cumpla exactamente, pero sí encuentra cinco Hilux cercanas al presupuesto o con otras diferencias relevantes. Debe presentar esas alternativas y explicar las diferencias; no debe afirmar que no hay Hilux disponibles.

### 1.2 Cuando realmente no hay oferta adecuada

Solo cuando ViMarket haya buscado correctamente y no encuentre coincidencias exactas ni alternativas suficientemente útiles dentro de su inventario publicado, debe considerar que esa necesidad está **no cubierta dentro de ViMarket**.

Entonces debe:

- Conservar la necesidad como demanda pendiente, con su estado, fecha, condiciones, vigencia y evolución.
- Analizarla y agruparla con otras necesidades equivalentes, sin perder los requisitos individuales de cada comprador.
- Identificar categoría, producto, características, presupuesto, ubicación, urgencia y condiciones obligatorias.
- Buscar vendedores referentes y proveedores potenciales que tengan especialización, historial o puntos fuertes relevantes para esa categoría.
- Notificar a los vendedores relevantes que existe una necesidad real, indicando la información comercial necesaria y el número de compradores confirmados cuando corresponda.
- No revelar identidad, teléfono, ubicación exacta ni otros datos personales del comprador sin autorización.
- Mantener la demanda activa y volver a buscar automáticamente cuando aparezcan nuevas ofertas o cambien las condiciones.
- Cuando aparezca una oferta adecuada, volver a evaluar compatibilidad y facilitar la conexión.

No debe confundirse «no existe oferta en el catálogo actual de ViMarket» con «ese producto no existe en el mercado real». La comunicación debe decir que no se ha encontrado oferta adecuada **en ViMarket**, no afirmar una inexistencia universal.

## 2. Flujo del comprador cuando registra una necesidad

Cuando un comprador publica o registra formalmente una necesidad:

### 2.1 Si existen coincidencias exactas

- Analizar la necesidad y extraer sus requisitos.
- Aplicar primero todas las condiciones obligatorias.
- Buscar ofertas compatibles.
- Clasificar las coincidencias por relevancia y adecuación.
- Facilitar conexiones entre comprador y vendedores adecuados.
- Continuar observando cambios de precio, disponibilidad, ubicación y nuevas publicaciones.
- Respetar preferencias, permisos, límites y reglas de contacto de ViMarket.

### 2.2 Si no existen coincidencias exactas, pero sí alternativas útiles

- Informar que no hay coincidencias exactas.
- Mostrar hasta cinco alternativas útiles, ordenadas por cercanía a la necesidad.
- Explicar qué diferencias tiene cada una.
- No etiquetar la necesidad como «sin oferta».
- No notificar a vendedores referentes como si la oferta no existiera, salvo que exista además una demanda no cubierta concreta que justifique una acción separada.
- Permitir que el comprador decida si acepta explorar alternativas o modifica sus requisitos.

### 2.3 Si no existen coincidencias ni alternativas suficientemente útiles

- Registrar y conservar la demanda pendiente.
- Analizarla continuamente.
- Identificar vendedores referentes y proveedores potenciales.
- Notificar a los vendedores relevantes que hay una necesidad real.
- Volver a buscar cuando se incorporen nuevas ofertas.
- Mantener informado al comprador cuando aparezcan posibles soluciones.

## 3. Flujo del vendedor cuando publica una oferta

Cuando un vendedor publica una oferta:

### 3.1 Si ya existe demanda real compatible

- Analizar la publicación y sus características.
- Buscar necesidades y compradores con intención de compra suficientemente acreditada.
- Verificar que las demandas siguen vigentes y que las condiciones obligatorias coinciden.
- Generar oportunidades y facilitar conexiones con los compradores adecuados.
- No tratar búsquedas casuales, visitas o consultas aisladas como compradores confirmados.

### 3.2 Si no se encuentra demanda registrada para esa oferta

No debe concluirse inmediatamente que no hay compradores en el mercado.

ViMarket debe:

- Conservar e indexar la publicación.
- Analizar los puntos fuertes y la especialización del vendedor.
- Identificar si es un vendedor referente de esa categoría (por ejemplo, un especialista o referente en venta de Toyota Hilux), basándose en señales verificables y no en una etiqueta autodeclarada.
- Analizar señales de demanda real dentro de ViMarket, incluidas las necesidades detectadas mediante actividad de usuarios.
- Si existen compradores con intención de compra suficientemente acreditada y compatibilidad real, generar oportunidades y notificar al vendedor pertinente.
- Si no existe demanda suficientemente acreditada, no inventar leads. Mantener la oferta disponible y continuar buscando y analizando nuevas señales y necesidades.

## 4. Detección proactiva de necesidades e intención de compra

La detección de necesidades que no se han publicado formalmente es uno de los objetivos centrales de ViMarket y una de las razones principales para que los motores trabajen continuamente en segundo plano.

ViMarket no debe depender exclusivamente de que una persona complete un formulario de «Publicar necesidad». Debe poder reconocer señales legítimas de necesidad e intención de compra dentro de la actividad de la plataforma, analizarlas y decidir cuándo corresponde actuar.

Debe distinguir los siguientes niveles:

- **Búsqueda:** una persona consulta un producto o servicio. Por sí sola no demuestra intención de compra.
- **Interés:** una persona muestra señales adicionales de interés, por ejemplo, compara varias ofertas o vuelve repetidamente a una categoría. Sigue sin ser prueba suficiente de compra.
- **Intención de compra:** existen señales convergentes, explícitas y verificables de que la persona quiere adquirir algo, con condiciones o próximos pasos concretos.
- **Demanda confirmada:** el comprador expresa y confirma una necesidad concreta, con información suficiente para evaluar qué busca y bajo qué condiciones.

### 4.1 Cómo debe actuar ViMarket

- Observar eventos y señales permitidas de la actividad de los usuarios, no espiar ni inferir datos fuera del uso autorizado de la plataforma.
- Combinar señales relevantes en lugar de convertir una sola búsqueda o visita en una demanda.
- Evaluar categoría, repetición, comparación, consultas, acciones explícitas, presupuesto y otros indicadores disponibles y legítimos.
- Estimar el nivel de confianza y conservar la procedencia de las señales.
- Cuando haya indicios, pero no certeza suficiente, seguir observando o solicitar confirmación al usuario mediante una interacción apropiada.
- Cuando exista intención suficientemente acreditada, crear una oportunidad interna o una demanda detectada, según las reglas aprobadas, sin afirmar que el usuario confirmó algo que no confirmó.
- Cuando la demanda esté confirmada, buscar ofertas o, si no hay oferta adecuada, conservarla y activar el flujo de vendedores referentes.
- Respetar privacidad, consentimiento, preferencias, permisos y límites de notificaciones.
- No compartir identidad ni datos de contacto del comprador con vendedores sin autorización.

La detección proactiva no debe limitarse a búsquedas. Debe considerar el conjunto de señales legítimas disponibles en ViMarket y su evolución temporal. Sin embargo, una búsqueda aislada, una impresión, una visita o una visualización nunca debe convertirse automáticamente en una compra confirmada ni en un lead facturable.

## 5. Flujo del vendedor referente

Un vendedor referente es un vendedor cuya especialización, catálogo, historial de publicaciones, disponibilidad, fiabilidad y actividad verificable indican que puede ser especialmente adecuado para una categoría o necesidad.

ViMarket debe identificar estos puntos fuertes mediante datos verificables. No debe depender exclusivamente de que el vendedor se autodefina como especialista.

Cuando exista demanda no cubierta:

- Identificar vendedores referentes relevantes para esa necesidad.
- Priorizar a quienes realmente puedan satisfacerla, teniendo en cuenta ubicación, características, disponibilidad, reputación y condiciones.
- Notificar que uno o varios compradores tienen una necesidad real.
- Comunicar número de compradores confirmados y requisitos generales, sin exponer datos privados.
- Evitar notificaciones repetitivas, irrelevantes o a vendedores sin capacidad razonable de atenderla.
- Permitir que el vendedor manifieste si puede satisfacer la necesidad.
- Volver a evaluar la oportunidad cuando el vendedor responda o publique una oferta compatible.

## 6. Trabajo continuo y segundo plano

La detección proactiva de necesidades y la conexión de oportunidades forman parte del objetivo de funcionamiento permanente de ViMarket.

Los motores deben continuar trabajando cuando los usuarios no están utilizando la aplicación:

- Analizar nuevos eventos y señales autorizadas.
- Actualizar necesidades detectadas y su nivel de confianza.
- Revaluar demandas pendientes.
- Buscar coincidencias al publicarse o modificarse ofertas.
- Identificar vendedores referentes.
- Detectar cambios en la oferta y la demanda.
- Recuperar tareas interrumpidas.
- Evitar duplicar oportunidades o notificaciones.
- Mantener estados y trazabilidad de cada decisión.

La continuidad no significa consultar repetidamente toda la base de datos sin necesidad. El sistema debe reaccionar a eventos, mantener tareas persistentes y ejecutar análisis periódicos donde tenga sentido.

## 7. Seguridad del contenido de las imágenes

ViMarket debe poder detectar y bloquear contenido de contacto externo dentro de las fotografías de publicaciones, de acuerdo con sus reglas de comunicación interna.

**Decisión vigente (PROMPT 2): la moderación OCR de imágenes se limita EXCLUSIVAMENTE a números de teléfono y números de contacto externos prohibidos.** Está expresamente EXCLUIDO del alcance del OCR:

- Detección de direcciones de correo electrónico.
- Detección de enlaces o direcciones web.
- Detección de usuarios o identificadores de redes sociales.
- Descripciones automáticas de imágenes.
- Extracción general de características visuales.
- Embeddings visuales, CLIP, pHash/ImageHash, búsqueda visual o comparación perceptual de fotografías.
- Cualquier otro análisis visual mediante IA.

Alcance del OCR autorizado:

- Números telefónicos (formato local de Guinea Ecuatorial, prefijo +240 y formatos internacionales).
- Números o referencias destinados a contactar por WhatsApp (son, en esencia, números de teléfono).
- Números con espacios, guiones, separadores y caracteres disimulados.

El reconocimiento de texto en imágenes debe distinguirse de la detección de duplicados: leer texto requiere OCR; comparar imágenes requiere huellas exactas o perceptuales y/o análisis visual. No se debe asumir que una sola técnica resuelve ambas tareas. Nótese que la decisión vigente LIMITA el OCR a teléfonos: NO se implementan huellas perceptuales ni análisis visual en ninguna ruta.

Reglas de moderación:

- Analizar cada imagen al cargarla y cuando se sustituya o modifique (TODAS las rutas pasan por el mismo control).
- Detectar formatos de números con espacios, guiones, prefijos y caracteres disimulados.
- Aplicar reglas apropiadas para Guinea Ecuatorial y formatos internacionales.
- Usar umbrales de confianza: bloquear solo cuando la detección sea suficientemente fiable y explicar el motivo.
- En casos dudosos, solicitar una nueva imagen o revisión en lugar de sancionar automáticamente al usuario.
- No bloquear fotografías válidas de productos por una detección incierta.
- Si Tesseract no está disponible, registrar claramente que el análisis NO se pudo realizar (nunca afirmar que una fotografía fue revisada si no lo fue).
- Conservar evidencia técnica y trazabilidad de las decisiones, respetando la privacidad.

## 8. Reglas que nunca deben confundirse

1. **No encontrar coincidencia exacta no significa que no exista oferta.**
2. Si hay alternativas útiles, mostrar las cinco mejores como máximo y explicar sus diferencias.
3. Solo activar el flujo de demanda no cubierta cuando no haya coincidencias ni alternativas suficientemente útiles en el catálogo de ViMarket.
4. Un producto no encontrado en ViMarket no debe declararse inexistente en el mercado real.
5. Una búsqueda no equivale a interés; interés no equivale a intención; intención no equivale automáticamente a demanda confirmada.
6. ViMarket debe detectar proactivamente necesidades mediante señales legítimas y verificables, no depender solo de formularios.
7. No inventar compradores, demandas, leads, vendedores referentes ni oportunidades.
8. No notificar a vendedores con datos privados del comprador sin autorización.
9. Respetar siempre las condiciones obligatorias del comprador y las condiciones reales de la oferta.
10. Mantener la demanda pendiente y revaluarla cuando cambie el mercado.
11. Las decisiones deben ser explicables, trazables y proporcionales a la confianza de los datos.
12. Estos comportamientos son requisitos de producto; documentarlos no significa que ya estén implementados.

## 9. Ejemplos de aceptación

### Ejemplo A: presupuesto demasiado bajo

El comprador solicita una Hilux por 5 millones. No hay una Hilux que cumpla exactamente, pero existen cinco publicaciones cercanas con precios superiores.

**Resultado esperado:** informar que no hay coincidencias exactas, presentar hasta cinco alternativas y explicar la diferencia de precio. No declarar que no existe oferta ni activar automáticamente la notificación de demanda no cubierta.

### Ejemplo B: no hay oferta ni alternativas útiles

El comprador solicita una maquinaria con características obligatorias específicas. No hay ninguna publicación que cumpla ni alternativas razonablemente útiles.

**Resultado esperado:** registrar la demanda pendiente, analizarla, identificar vendedores referentes y notificarles que existe una necesidad real, sin revelar la identidad del comprador.

### Ejemplo C: demanda detectada sin formulario

Una persona compara repetidamente ofertas, solicita información concreta y realiza acciones explícitas que, combinadas, acreditan intención de compra.

**Resultado esperado:** ViMarket evalúa las señales, su confianza y permisos. Si no hay certeza suficiente, solicita confirmación o continúa observando. Si se acredita la intención, puede activar el proceso de oportunidad sin afirmar que hubo una solicitud formal que nunca se publicó.

### Ejemplo D: oferta nueva y demanda existente

Un vendedor publica una Hilux y hay compradores con necesidades confirmadas y compatibles.

**Resultado esperado:** ViMarket detecta las demandas vigentes, verifica condiciones y facilita las conexiones correspondientes.

### Ejemplo E: oferta nueva sin demanda registrada

Un vendedor referente publica una Hilux y no hay necesidades registradas compatibles.

**Resultado esperado:** ViMarket analiza sus puntos fuertes y busca señales de demanda real. Si identifica compradores con intención suficientemente acreditada, notifica al vendedor. Si no, conserva la oferta y sigue analizando sin inventar leads.

### Ejemplo F: fallo de búsqueda

El servicio de búsqueda está temporalmente indisponible.

**Resultado esperado:** mostrar que no se pudo completar la búsqueda, reintentar y conservar la solicitud. Nunca afirmar que no existe oferta por un fallo técnico.

---

**Principio final:** ViMarket debe ayudar a satisfacer la necesidad real del comprador, no limitarse a obedecer literalmente un formulario. Debe reconocer cuándo el comprador ha establecido requisitos demasiado restrictivos, ofrecer alternativas útiles y, cuando realmente no haya solución en el marketplace, convertir la demanda no cubierta en una oportunidad para encontrar vendedores capaces de satisfacerla. Además, debe descubrir necesidades e intención de compra de forma proactiva y responsable, mientras sus motores trabajan continuamente en segundo plano.
