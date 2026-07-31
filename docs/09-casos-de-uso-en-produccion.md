# Casos de uso en producción — ciclo completo, después de configurar

> Complementa `08-casos-de-uso.md`. Ese documento responde "¿qué preguntar antes de vender esto?" (dimensionamiento). Este responde el ciclo de vida completo de cada caso una vez ya está armado: qué se pide, qué tuvo que enseñársele al sistema antes para que sea capaz de entenderlo, por dónde circula la información y en qué momento se crea y se guarda cada dato, quién decide qué en la lógica, qué recursos usa el sistema para generar la salida final (texto, PDF, reporte), y cómo se sabe — o se detecta que no — que la respuesta fue correcta. Todo trazado nodo por nodo y tabla por tabla contra `06-arquitectura-tecnica.md`, con los mismos casos ya definidos en `08-casos-de-uso.md`, sin inventar componentes que no estén en el diseño real.

---

## Mapa completo: dónde entra la IA (Claude)

El diagrama de arquitectura decía "dos puntos, no más" (extracción de documentos y respuesta final). Es incompleto — la propia documentación ya describe más puntos, solo que dispersos en distintas secciones. Aquí están juntos, los 6 reales:

| # | Punto | Dónde ocurre | Qué NO hace |
|---|---|---|---|
| **A** | Extracción de campos de documentos no estructurados | Bronze, cuando llega un PDF/foto/escaneado (`06-arquitectura-tecnica.md` §5) | No decide si el documento es válido — solo estructura lo que lee |
| **B** | Mapeo de columnas en onboarding | Una vez por cliente con fuente Excel, se le muestra una fila de ejemplo (`06-arquitectura-tecnica.md` §5) | Después del onboarding, el mapeo guardado en `source_mappings` se aplica sin IA — determinístico |
| **C** | Clasificación de intención + resolución de ambigüedad | Nodo 4 del flujo (`06-arquitectura-tecnica.md` §9); incluye el matching de "tapita para toma" → tapa ciega (`08-casos-de-uso.md` Caso 1) | No decide la respuesta final, solo el enrutamiento (a qué rama del Switch va) |
| **D** | Generación de la respuesta final | Nodo 9, sobre métricas ya calculadas en Gold + `business_rules` del tenant | Nunca calcula el número — lo recibe y lo explica |
| **E** | Redacción de alertas proactivas | Mismo patrón que D, pero disparadas por un trigger programado (mora, vencimiento) en vez de una pregunta entrante — módulo Alertas proactivas | El umbral que dispara la alerta es una regla de negocio (Gold), no una decisión de Claude |
| **F** | Asistente conversacional de comandos | Módulos de Procesamiento por lotes y Captura en vivo — "créame este contrato", "mándale este correo a tal proveedor", "márcalo urgente" (`08-casos-de-uso.md` Casos 1 y 3) | Ejecuta la acción con datos ya en Silver/plantillas ya definidas — no redacta contenido legal ni de negocio desde cero |
| **G** | Auditoría nocturna de respuestas ya dadas | Workflow por lotes que revisa `conversations` del día (`06-arquitectura-tecnica.md` §11) | No corrige nada automáticamente — señala, un humano decide |

Los únicos puntos donde Claude **nunca** entra: el cálculo de métricas (Gold, siempre código) y la aplicación del mapeo de Excel ya guardado (determinístico después del onboarding). Es la regla de diseño de toda la arquitectura: la IA interpreta y redacta, el código calcula.

Dos disparadores distintos aparecen en los casos de abajo, y cambian todo el flujo: **pregunta entrante** (alguien escribe y espera respuesta, arranca en un webhook) y **tarea programada** (el sistema actúa solo, arranca en un trigger de n8n con cron, sin que nadie escriba nada).

---

## Caso 1 — Tienda de productos eléctricos

**La solicitud**: un cliente final escribe "necesito una tapita para una toma" — no sabe que el nombre real del producto es tapa ciega, solo describe lo que necesita. Disparador: **pregunta entrante**.

**Configuración previa — qué le enseña esto al sistema antes de que llegue el primer mensaje**: catálogo cargado en `entities` (`entity_type='producto'`) con los alias reales guardados en `attributes.alias` — esto es lo único que le permite a Claude reconocer "tapita para toma" como "tapa ciega"; no lo sabe de fábrica, lo sabe porque se le cargó. Además: inventario inicial como eventos `ajuste_stock`, plantilla de factura, número de WhatsApp conectado.

**Flujo de la información y la lógica, paso a paso**:

| Paso | Qué ocurre | Quién decide / calcula | Dónde queda guardado |
|---|---|---|---|
| 1 | Llega "necesito una tapita para una toma" | Meta/Twilio → webhook → nodo 1 | tránsito, nada persiste aún |
| 2 | Se extrae quién escribe y qué dijo | Código (nodo 2) | en memoria del flujo |
| 3 | Se identifica a qué negocio pertenece ese número | Postgres SELECT vs `tenant_users` (nodo 3) | lectura |
| 4 | Se interpreta la intención y se busca el producto por alias | **Claude** (nodo 4, punto **C**) | resultado en memoria, aún no se guarda |
| 5 | Se trae precio/stock actual de ese producto | Postgres SELECT vs `entities`/`events` (nodo 7, Silver) | lectura |
| 6 | Se calcula el total de la cotización | Código JS (nodo 8, Gold) — nunca Claude | en memoria |
| 7 | Se redacta la respuesta en lenguaje natural | **Claude** (nodo 9, punto **D**) | en memoria |
| 8 | Se envía la respuesta | WhatsApp Cloud API (nodo 10) | — |
| 9 | Se guarda la conversación completa | Postgres INSERT (nodo 11) | fila nueva en `conversations`: intent, entity_id, métricas usadas, respuesta, tokens, costo |
| 10 | El cliente confirma el pago | Evento nuevo | fila en `events` (`event_type='pagado'`) sobre la entidad "pedido" |
| 11 | "Márcalo urgente" desde WhatsApp | **Claude** interpreta el comando (punto **F**) | nuevo evento sobre la misma entidad pedido, la pantalla en vivo lee de ahí |

**Generación de la salida**: siempre texto por WhatsApp, nunca PDF ni imagen en este caso. El recurso es una sola llamada HTTP a Claude (nodo 9) con tres insumos: la pregunta original, el número ya calculado (nodo 8) y las `business_rules` del tenant. Claude no inventa el precio — lo recibe y lo redacta.

**Verificación — cómo se sabe que respondió bien, y cómo se detecta que no**: no hay chequeo en el momento — el nodo 9 no se autoevalúa antes de responder. Lo que existe es la auditoría nocturna (punto **G**): un workflow aparte lee las `conversations` del día y le pide a Claude comparar el número citado en `answer` contra `computed_metrics` de esa misma fila; si no coinciden, se marca para revisión humana — es detección al día siguiente, no en el momento. Si el sistema simplemente no respondió (n8n falló a mitad del flujo), eso no se ve en `conversations` — porque si el flujo no llegó al nodo 11, no queda ninguna fila. La única forma de detectarlo es el historial de ejecuciones fallidas de n8n.

**3 preguntas que podrían surgir en operación**:
1. ¿El bot le habla directo al cliente final de la tienda, o el empleado transcribe el pedido? Cambia si el número es compartido (uso interno, patrón por defecto de `06-arquitectura-tecnica.md` §6) o dedicado (whitelabel, se cotiza aparte).
2. Si Claude no encuentra un match claro en el catálogo, ¿el flujo pregunta al cliente para desambiguar o escala al dueño? No hay hoy un umbral de confianza definido para decidir cuándo preguntar.
3. La pantalla en vivo no existe como pieza de infraestructura todavía — ¿página web aparte leyendo directo de Postgres, o hace falta una API intermedia?

**Cómo depurar si algo falla**:

| Síntoma | Dónde mirar | Qué debería verse si está bien |
|---|---|---|
| El bot cotizó el producto equivocado | `conversations.intent` y `entity_id` de esa fila | `entity_id` apuntando al producto correcto — si quedó `NULL`, el matching de alias (punto **C**) no encontró nada y debió preguntar en vez de adivinar |
| La cotización llegó pero el número está mal | nodo 8 (Gold, JS) y los eventos que trajo el nodo 7 | el cálculo es código puro — el bug está en la fórmula o en `events`, nunca en Claude |
| El pedido no descontó inventario | evento `ajuste_stock` en `events`, fecha de hoy | si no existe, el trigger de "pedido completado" no disparó |

---

## Caso 2 — Prestamista con web app propia

**La solicitud**: dos solicitudes distintas conviven en el mismo caso — (a) el sistema mismo decide avisar cuando alguien se atrasa, nadie lo pregunta (disparador: **tarea programada**), y (b) el prestamista escribe "Juan ya pagó" para actualizar el estado (disparador: **pregunta/comando entrante**).

**Configuración previa**: conector (API o acceso a base de datos) hacia su web app existente — sin esto no hay de dónde leer los préstamos; regla de negocio de a cuántos días de mora se dispara la alerta y a quién (deudor, prestamista, o ambos), guardada en `business_rules`; fechas de vencimiento sincronizadas desde su sistema.

**Flujo (a) — la alerta proactiva**:

| Paso | Qué ocurre | Quién decide | Dónde queda |
|---|---|---|---|
| 1 | Trigger programado corre una vez al día — sin mensaje entrante | n8n (cron) | — |
| 2 | Se calculan los días de mora de cada préstamo activo | Código JS (Gold) | lectura de `events` |
| 3 | Se compara contra el umbral configurado | Código, no Claude | — |
| 4 | Si cruza el umbral, se redacta el mensaje con el tono definido | **Claude** (punto **E**) | en memoria |
| 5 | Se envía por WhatsApp | WhatsApp Cloud API | — |
| 6 | Queda registro de que se envió | Postgres INSERT | fila en `conversations`/`events` con fecha de hoy |

**Flujo (b) — "Juan ya pagó"**:

| Paso | Qué ocurre | Quién decide | Dónde queda |
|---|---|---|---|
| 1 | Mensaje entrante | Webhook | — |
| 2 | Se clasifica como comando, no pregunta | **Claude** (punto **C**) | — |
| 3 | Se interpreta a qué préstamo/deudor se refiere | **Claude** (punto **F**) | — |
| 4 | Se marca el pago | Postgres INSERT | fila nueva en `events` (`event_type='pago'`) |
| 5 | Si hay conector de escritura, se propaga | conector externo, fuera del schema de NymoFlow | su base de datos, no la de NymoFlow |

**Generación de la salida**: en (a), un mensaje de WhatsApp con plantilla aprobada por Meta si va al deudor (fuera de la ventana de 24h, tiene costo — `06-arquitectura-tecnica.md` §7.2). En (b) no hay salida relevante hacia el usuario más allá de una confirmación breve — el resultado real es el cambio de estado en la base de datos.

**Verificación**: para (a), la prueba de que funcionó es que exista la fila con fecha de hoy — si el cron no corrió, no hay ninguna fila nueva, esa ausencia es la señal. Para (b), el riesgo real no es que el sistema "sepa" que falló, sino que interprete mal a qué Juan se refiere y marque el pago equivocado sin que nadie se entere hasta la próxima alerta de mora — no hay confirmación explícita antes de escribir en `events` hoy.

**3 preguntas que podrían surgir en operación**:
1. Si el prestamista actualiza un pago por WhatsApp pero su web app no tiene API de escritura, ¿los dos sistemas quedan desincronizados indefinidamente, o hace falta reconciliación periódica?
2. Si hay dos deudores llamados "Juan", ¿el flujo pide confirmación antes de marcar el pago, o corregir después es aceptable?
3. Las plantillas de WhatsApp para cobro a terceros necesitan aprobación previa de Meta — ¿ya están aprobadas, o el piloto arranca solo con alertas internas al prestamista?

**Cómo depurar si algo falla**:

| Síntoma | Dónde mirar | Qué debería verse si está bien |
|---|---|---|
| No llegó la alerta de mora | ejecuciones del trigger diario en n8n + el cálculo de Gold para ese préstamo | el trigger debió correr hoy, y el préstamo debió cruzar el umbral de `business_rules` |
| "Juan ya pagó" no actualizó nada | `conversations` de ese mensaje: `intent` y `entity_id` resuelto | si `entity_id` es `NULL` o apunta al Juan equivocado, falló la resolución (punto **C**/**F**), no el conector |
| Su web app no se actualizó pero NymoFlow sí tiene el evento | logs del nodo HTTP hacia su API externa | el conector de escritura falló — la lógica de NymoFlow ya hizo su parte |

---

## Caso 3 — Facturación mensual y contratación

**La solicitud**: dos disparadores conviven — (a) llegan documentos de un contratista para cruzar y consolidar (disparador: **entrada de documentos**, por lotes o uno a uno), y (b) alguien escribe "créame este contrato" o "mándale este correo a tal proveedor" (disparador: **comando entrante**).

**Configuración previa**: parámetros de vigencia por tipo de documento (regla de negocio, Gold); plantilla del formato interno; plantillas de contrato y de correo; cuentas de Gmail conectadas por proyecto en `tenant_integrations`.

**Flujo (a) — documentos entrantes, hasta el PDF consolidado**:

| Paso | Qué ocurre | Quién decide / calcula | Dónde queda guardado |
|---|---|---|---|
| 1 | Llega un documento (correo, WhatsApp, carpeta) | trigger de ingesta | fila en `raw_ingestions`, `processed=false` |
| 2 | Se extraen los campos del documento, incluso escaneados | **Claude** (punto **A**) | resultado en memoria |
| 3 | Se valida cada fecha contra el parámetro de vigencia | Código, no Claude | — |
| 4 | Los datos ya válidos entran a Silver | Postgres INSERT | `events`, y `raw_ingestions.processed=true` |
| 5 | Se arma el PDF consolidado en el orden definido | generador de PDF (plantilla + datos de Silver) | archivo nuevo — no vive en el schema de negocio, es un artefacto generado |
| 6 | Se llena el formato interno con los datos ya extraídos | mismo generador, otra plantilla | archivo nuevo |

**Flujo (b) — "créame este contrato"**:

| Paso | Qué ocurre | Quién decide | Dónde queda |
|---|---|---|---|
| 1 | Comando por WhatsApp | Webhook → nodo 4 | — |
| 2 | Se interpreta qué se pide y con qué datos | **Claude** (punto **F**) | — |
| 3 | Se genera el documento desde la plantilla + datos ya en Silver | generador de documentos | archivo nuevo |
| 4 | Se dispara el envío con la cuenta correcta del proyecto | Gmail vía OAuth (`tenant_integrations`) | — |

**Generación de la salida**: este es el caso con salidas más variadas de los cinco — no solo texto: un **PDF consolidado**, un **formato interno diligenciado**, un **contrato generado desde plantilla**, y un **correo enviado**. Todos comparten el mismo mecanismo: plantilla fija + datos ya estructurados en Silver, nunca texto libre inventado por Claude para el contenido legal/formal.

**Verificación**: la validación de fechas es determinística, así que "está mal" ahí es siempre un parámetro configurado mal, no una duda de la IA. El punto ciego real es la extracción (paso 2 del flujo a): si Claude lee mal un dato de un documento borroso, nada en el flujo hoy lo detecta antes de que ese dato entre a Silver — no hay una validación cruzada (ej. sumas de ítems) como sí se propone para el Caso 4. Que un documento se quedó sin procesar se detecta con `raw_ingestions.processed=false` acumulando filas viejas.

**3 preguntas que podrían surgir en operación**:
1. Si Claude extrae mal un dato de un documento escaneado de baja calidad, ¿se marca para revisión humana antes de validar la vigencia, o se confía ciegamente en la extracción?
2. Si el token OAuth de una cuenta de Gmail expira a mitad de un lote grande, ¿el flujo reintenta, alerta, o pierde silenciosamente los correos pendientes?
3. "Créame este contrato" puede disparar un correo con datos reales de un contratista — ¿hace falta confirmación humana antes de que salga, o el envío es automático desde el día uno?

**Cómo depurar si algo falla**:

| Síntoma | Dónde mirar | Qué debería verse si está bien |
|---|---|---|
| Falta un contratista en el PDF consolidado | `raw_ingestions.processed` para ese documento | si `processed=false`, nunca llegó a Silver — revisar por qué la extracción no corrió |
| Una fecha de vigencia se validó mal | el parámetro configurado para ese tipo de documento | la validación es código puro contra un parámetro — si está mal, hay que corregir el parámetro, no la IA |
| El correo salió de la cuenta equivocada | `tenant_integrations`: `provider`, `account_email`, `status` para ese proyecto | debe haber una sola fila `status='active'` con el email correcto para ese proyecto |

---

## Caso 4 — Cruce automático con la DIAN

**La solicitud**: al cierre de cada mes, cruzar documentos del portal de la DIAN contra facturas de venta/compra y calcular impuestos. Disparador: **tarea programada** — nadie pregunta nada, el sistema actúa solo en la fecha de cierre.

**Configuración previa**: credenciales del portal (para RPA) o certificado digital (para facturación electrónica vía API); reglas de cálculo de impuestos; qué reportes descargar y con qué frecuencia.

**Flujo, paso a paso**:

| Paso | Qué ocurre | Quién decide / calcula | Dónde queda guardado |
|---|---|---|---|
| 1 | Trigger programado (cierre mensual) | n8n (cron) | — |
| 2 | RPA entra al portal con las credenciales del cliente y descarga lo definido | automatización de navegador — **no es IA** | archivos crudos |
| 3 | Ingesta de esos archivos | — | fila en `raw_ingestions`, `processed=false` |
| 4 | Se extraen los datos relevantes de cada documento | **Claude** (punto **A**) | resultado en memoria |
| 5 | Se cruza contra las facturas ya en Silver | código determinístico | — |
| 6 | Se calculan los impuestos con las reglas configuradas | Código JS (Gold) — nunca Claude | reporte final |

Este es el caso con **menos** superficie de IA de los cinco: Claude solo entra en el paso 4. Ni la descarga ni el cálculo del número que va en una declaración de impuestos se le confían a un modelo de lenguaje — es la decisión de diseño más deliberada de toda la arquitectura.

**Generación de la salida**: un reporte para pago o declaración — no texto conversacional, es el único caso pensado desde el inicio como salida tipo informe/reporte estructurado.

**Verificación**: el cálculo (paso 6) es 100% determinístico, así que un número mal ahí siempre es un bug de fórmula o un dato de entrada mal cruzado, nunca "la IA se equivocó". El punto ciego es el paso 4: hoy no hay una validación (ej. que la suma de los ítems extraídos coincida con el total del documento) antes de que ese dato entre a Silver — se confía en la extracción tal cual. Si el RPA falla (portal cambiado), no hay alerta automática: se detecta por ausencia — `raw_ingestions` de ese tenant y esa fecha se queda vacío, y nadie lo sabe hasta que se busca.

**3 preguntas que podrían surgir en operación**:
1. Si el portal de la DIAN cambia su interfaz —pasa— el RPA se rompe silenciosamente. ¿Quién se entera primero, el cliente o NymoFlow?
2. ¿El cliente entiende y autoriza explícitamente que un tercero use sus credenciales del portal? Es un tema de autorización, no solo técnico.
3. ¿Hace falta una validación cruzada (suma de ítems vs. total) antes de que el dato extraído entre a Silver, o se confía en la extracción tal cual?

**Cómo depurar si algo falla**:

| Síntoma | Dónde mirar | Qué debería verse si está bien |
|---|---|---|
| El reporte de impuestos dio un número raro | Gold (fórmula JS) y los datos cruzados en Silver | el cálculo es determinístico — el bug es la fórmula o los datos de entrada, nunca la IA |
| Faltan documentos del portal | ejecución del RPA (fuera del schema, logs de esa automatización) | si el RPA no corrió, `raw_ingestions` de ese tenant/fecha estará vacío |
| Un dato extraído está mal | comparar el documento original contra lo que quedó en Silver | si el documento es legible y el dato está mal, es error de extracción (punto **A**); si es ilegible, es problema de calidad del insumo |

---

## Caso 5 — El caso base: comerciante y ganadería

Es el ejemplo ya completamente trazado en `06-arquitectura-tecnica.md` §10 — la traza más completa que existe, aquí solo se organiza en el mismo formato de ciclo de vida. Disparador: **pregunta entrante**.

**La solicitud**: "¿Debería volver a comprar el artículo A?" o "¿Ya debería vender el lote 5?" — una pregunta de negocio directa, sin ambigüedad de producto.

**Configuración previa**: tenant con su `vertical`; catálogo de entidades (`producto` o `lote_ganado`) ya cargado; historial de eventos (`venta`, `compra`, `pesaje`, `gasto_veterinario`...) acumulándose desde el día uno de uso.

**Flujo, paso a paso**:

| Paso | Qué ocurre | Quién decide / calcula | Dónde queda guardado |
|---|---|---|---|
| 1 | Llega la pregunta | Webhook (nodo 1) | tránsito |
| 2 | Se extrae el mensaje | Código (nodo 2) | memoria |
| 3 | Se identifica el tenant | Postgres SELECT (nodo 3) | lectura |
| 4 | Se clasifica la intención | **Claude** (nodo 4, punto **C**) | memoria |
| 5 | Se busca la entidad por nombre | Postgres SELECT (nodo 6) | lectura |
| 6 | Se traen sus eventos de los últimos 90-180 días | Postgres SELECT (nodo 7, Silver) | lectura |
| 7 | Se calculan rotación / kg ganados / margen | Código JS (nodo 8, Gold) — nunca Claude | memoria |
| 8 | Se redacta la respuesta final | **Claude** (nodo 9, punto **D**) | memoria |
| 9 | Se envía por WhatsApp | WhatsApp Cloud API (nodo 10) | — |
| 10 | Se guarda todo | Postgres INSERT (nodo 11) | fila en `conversations` |
| 11 | Cada noche, se revisan las respuestas del día | **Claude**, workflow aparte (punto **G**) | señala anomalías, no corrige |

**Generación de la salida**: texto por WhatsApp. El nodo 9 recibe la pregunta original, el número ya calculado en el nodo 8, y las `business_rules` del tenant — exactamente el mismo patrón del Caso 1.

**Verificación**: la misma auditoría nocturna del Caso 1 (punto **G**) es el único chequeo sistemático — compara `answer` contra `computed_metrics` guardado en la misma fila de `conversations`. No hay verificación en el momento de responder.

**3 preguntas que podrían surgir en operación**:
1. Si el nodo 6 no encuentra ningún producto que coincida, hoy no hay un paso explícito de "¿te refieres a...?" — ¿se agrega, o se responde "no encontré ese producto" sin más?
2. La ventana de eventos del nodo 7 es "90-180 días" — ¿fija para todo tenant, o configurable por vertical? Una ganadería con ciclos de 45 días necesita una ventana distinta a un comerciante con rotación mensual.
3. Si dos empleados del mismo negocio escriben casi al mismo tiempo, ¿hay algún límite de consultas concurrentes por tenant, o cada mensaje entra como ejecución independiente sin conflicto?

**Cómo depurar si algo falla**:

| Síntoma | Dónde mirar | Qué debería verse si está bien |
|---|---|---|
| La respuesta no tiene sentido | `conversations.intent` (nodo 4) vs `answer` (nodo 9) | si el intent es correcto pero la respuesta no, el problema es el prompt del nodo 9, no la clasificación |
| El número que dio el bot está mal | nodo 8, no nodo 9 | Gold es código — revisar la fórmula y los eventos del nodo 7 antes de sospechar de Claude |
| El bot no encontró el producto/lote | nodo 6 (`SELECT` por nombre) | revisar si el nombre existe tal cual en `entities.name`, o si hace falta desambiguación |

---

## Nota de honestidad

Las trazas de arriba son correctas contra el diseño documentado, pero varias piezas que asumen (la pantalla en vivo del Caso 1, la reconciliación bidireccional del Caso 2, la validación cruzada del Caso 4, la confirmación humana del Caso 3) **no están construidas todavía** — son las siguientes decisiones de diseño, no funcionalidad ya desplegada. Este documento describe cómo *debería* comportarse el sistema una vez armado, no lo que ya corre hoy en el servidor (eso sigue siendo `BITACORA.md`). El patrón que se repite en los cinco casos, y que vale la pena recordar: **la IA decide qué significa algo y cómo decirlo; el código decide cuánto es y si es correcto.** Cuando algo sale mal, esa regla dice dónde mirar primero.
