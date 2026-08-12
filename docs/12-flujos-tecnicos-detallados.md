# Flujos técnicos detallados — MVP de capacidades/ejecutores

> Documento interno. Complementa `docs/11-mvp-capacidades-ejecutores.md` (arquitectura, GAP analysis, backlog) con el nivel de detalle técnico de "qué nodo/función/tabla toca qué, en qué orden". Escrito 2026-08-11. Marca explícitamente qué está construido y verificado vs. qué está diseñado pero pendiente de código (ver `docs/11` sección 10 para el backlog completo).

## 0. Resumen de las decisiones (versión final, 2026-08-11)

1. **`capacidades` es por tenant, nunca compartida por vertical.** Columna `tenant_id` (`NOT NULL`) reemplaza a `vertical` como filtro de clasificación — cada negocio construye su propio conocimiento, aunque otro tenant del mismo rubro repita exactamente lo mismo. `vertical` se conserva como columna informativa.
2. **No existe ninguna tabla ni catálogo de "ejecutores" del que la IA elige.** Corrección final tras varias rondas: cada capacidad tiene su propio `plan_ejecucion` (JSONB), compuesto de cero por Sonnet específicamente para ella — nunca una referencia a algo compartido. Ver `docs/11` sección 2.
3. **Toda propuesta lleva `plan_calculo`** (texto legible, lo que revisa un admin) y `plan_ejecucion_propuesto` (el plan real) — ya no existe el campo `requiere_ejecutor_nuevo`, porque ya no hay un catálogo contra el cual "no encajar".
4. **Principio de amplitud**: una capacidad nueva debe diseñarse pensando en la familia de solicitudes parecidas (todas las dimensiones relevantes disponibles), no solo en la pregunta puntual que la disparó — así una sola capacidad cubre variantes futuras sin rediseñarse.
5. **Solo se confirma la intención, nunca el resultado.** Se descartó un paso de "mostrar el resultado y pedir confirmación" antes de guardar la capacidad.
6. **Una capacidad recién creada entra en `status = 'en_observacion'`, no `'activa'` directo** — pero el control de calidad formal (quién revisa qué, cuándo se gradúa) queda deliberadamente sin resolver por ahora, decisión explícita de esta sesión.
7. **Asesoría proactiva del admin** — un admin puede pedirle a la IA que analice los datos de un tenant y sugiera capacidades antes de que un cliente las pida. Misma tabla `capacidades_propuestas`, `origen_propuesta = 'analisis_proactivo_admin'`.

## 1. Elementos fijos del flujo (para no repetirlos en cada escenario)

| Elemento | Detalle |
|---|---|
| Canal | WhatsApp, Sandbox de Twilio `+14155238886` (número de producción pendiente) |
| Workflow n8n | `Piloto - Asesor WhatsApp`, `https://app.nymoflow.com` |
| Nodo 1 | Webhook — `POST /webhook/whatsapp-in`, publicado |
| Nodo 2 | Code `"Extraer mensaje"` — extrae `{from, text}` de `body.WaId` / `body.Body` (formato Twilio, no Meta) |
| Nodo 3 | Postgres `"Buscar tenant"` — `SELECT` contra `tenant_users JOIN tenants` por `phone = from`, credencial `Postgres - nymoflow (negocio)` |
| Nodo 4 | HTTP Request — `POST http://razonamiento:8000/procesar`, body `{tenant_id, vertical, user_phone, text, business_rules}` (armado desde nodos 2 y 3) |
| Nodo 10 | HTTP Request `"Enviar respuesta WhatsApp"` — `POST` a la API de Twilio, credencial `Twilio Basic Auth` |
| Nodo 11 | Postgres `"Guardar conversación"` — `INSERT INTO conversations`, parámetros como array `{{ [a,b,c,d,e] }}` (no comas sueltas — ver bug corregido en `BITACORA.md` 2026-08-06) |
| Servicio de razonamiento | FastAPI, `servicio-razonamiento/main.py`, único endpoint relevante: `POST /procesar` |
| Base de datos | Postgres, base `nymoflow`, host `postgres` (red interna Docker) |
| Modelos | `claude-haiku-4-5` (clasificar, interpretar confirmación) · `claude-sonnet-5` (redactar, generar propuestas) |

Los nodos 1-3 y 10-11 **no cambian en ningún escenario** — siempre reciben, arman el body, y al final envían/guardan. Todo lo que varía entre escenarios pasa **dentro** del nodo 4 (la llamada a `/procesar`).

---

## 2. Escenario 1 — Solicitud conocida

*"Dame el reporte de ventas de este mes."* — tenant con la capacidad `reporte_ventas` ya `activa`.

1. Cliente escribe al número de WhatsApp → Twilio reenvía el mensaje como `POST` al webhook de n8n (**nodo 1**).
2. **Nodo 2** corre el Code: `{from: "573108033416", text: "Dame el reporte de ventas de este mes."}`.
3. **Nodo 3** hace el `SELECT` a `nymoflow` y trae `tenant_id`, `vertical`, `business_rules` del tenant dueño de ese `phone`.
4. **Nodo 4** hace `POST /procesar` con ese body. Dentro de `main.py`, la función `procesar()`:
   - Llama a `buscar_solicitud_pendiente(conn, tenant_id, user_phone)` → no hay pendiente.
   - Llama a `obtener_capacidades_activas(conn, tenant_id)` → `SELECT ... FROM capacidades WHERE tenant_id = %s AND activo = true AND status IN ('activa','en_observacion')` → trae la fila de `reporte_ventas`.
   - Llama a `clasificar_mensaje(...)` → Claude Haiku, `output_config` con JSON Schema, devuelve `{"nombre_tecnico": "reporte_ventas", "entity_name": null, "parametros": {"periodo": null}}`.
   - `nombre_tecnico` matchea contra la lista → `tipo = "conocida"`, `capacidad_id` resuelto.
   - `proponer_y_confirmar()` hace `INSERT INTO solicitudes_pendientes (tenant_id, user_phone, mensaje_original, tipo, nombre_tecnico_catalogo, capacidad_id, entity_name, parametros, propuesta)` y devuelve `{"paso": "propuesta_enviada", "respuesta": "Entendí que quieres el resumen de ventas del período, ¿confirmo?"}`.
5. **Nodo 10** envía esa pregunta por WhatsApp. **Nodo 11** guarda la fila en `conversations`. **Corrección (auditoría 2026-08-11)**: no está confirmado que el nodo 11 real guarde `trace` — la construcción documentada en `BITACORA.md` (2026-08-06) inserta solo `tenant_id/user_phone/question/answer/costo_estimado`; la columna `conversations.trace` se agregó recién en la migración 002, todavía sin aplicar. Falta actualizar el nodo 11 en n8n para que también guarde `trace` una vez la migración esté aplicada — no dar esto por hecho.
6. Cliente responde "sí" → mismo camino nodos 1-4 → dentro de `procesar()`:
   - `buscar_solicitud_pendiente()` **sí** encuentra la fila pendiente esta vez.
   - `resolver_confirmacion()` → `interpretar_confirmacion()` (Haiku) → `"confirma"`.
   - Chequeo de `limite_costo_tenant()` / `gasto_mensual_tenant()` — no bloqueado.
   - `ejecutar_capacidad()`: busca la capacidad por `capacidad_id`, toma su `plan_ejecucion` propio y lo pasa al intérprete interno (código fijo, sin tabla de referencia) → corre `SELECT count(*) AS numero_de_ventas, sum(quantity) AS unidades_vendidas, sum(amount) AS ingresos_totales FROM events WHERE tenant_id=%s AND event_type='venta' AND event_date >= %s AND event_date <= %s` (rango resuelto según el parámetro `periodo`).
   - `redactar_respuesta()` (Sonnet) convierte las métricas en 2-3 líneas de texto.
7. **Nodo 10** envía la respuesta final. **Nodo 11** guarda `conversations` con `costo_estimado` y `trace`.

**Estado**: construido y probado con las 5 capacidades originales (contra los números documentados en `BITACORA.md`); la migración al modelo `tenant_id` está escrita pero no aplicada al servidor real.

---

## 3. Escenario 2 — Misma intención, otra redacción

*"¿Cuánto vendimos este mes?"* en vez de "dame el reporte de ventas".

Idéntico al escenario 1 — la diferencia entera vive en un solo punto: dentro de `clasificar_mensaje()`, el `system` prompt le da a Haiku la lista de capacidades con su `descripcion_para_clasificar` (texto libre, no palabras clave) y le pide interpretar el **objetivo** del mensaje, no compararlo literalmente. Haiku devuelve el mismo `nombre_tecnico: "reporte_ventas"` sin que nada más en el código cambie. No hay lógica adicional que construir para este escenario — ya funciona hoy con las 5 capacidades reales.

---

## 4. Escenario 3 — Misma capacidad, parámetro distinto

*"Dame las ventas del mes pasado"* y *"del año pasado"*.

Idéntico al escenario 1 hasta el paso de clasificación, con una diferencia: `clasificar_mensaje()` también llena `parametros.periodo = "mes_pasado"` (o `"año_pasado"`) — ese valor viaja guardado en `solicitudes_pendientes.parametros` (columna JSONB) y, al ejecutar, el intérprete resuelve el rango de calendario real del mes anterior (no una ventana fija de 30 días desde hoy — ese era el bug que motivó todo este rediseño). El `plan_ejecucion` de la capacidad es exactamente el mismo; solo cambia el parámetro que se le pasa en tiempo de ejecución.

**Estado**: construido y verificado con datos falsos (`test_resolver_rango_fechas_distingue_periodos`) — pendiente probar contra Postgres real.

---

## 5. Escenario 4 — Solicitud nueva (versión final — ver `docs/11` sección 2 y 6)

*"Dame el reporte de ventas de julio"* — tenant sin ninguna capacidad todavía (ni siquiera "reporte de ventas").

1. Nodos 1-4 igual que siempre. Dentro de `procesar()`, `obtener_capacidades_activas(tenant_id)` no trae nada (el tenant no tiene ninguna capacidad todavía, solo `tenant_data_dictionary`) → `clasificar_mensaje()` devuelve `nombre_tecnico: null` → `tipo = "nueva"`.
2. `proponer_y_confirmar()` confirma la intención en lenguaje natural (*"Lo que quieres es un informe de ventas de julio, ¿confirmo?"*) — **solo confirmación de intención, no de resultado**. Nodo 10/11 como siempre.
3. Cliente confirma → `resolver_confirmacion()` detecta `tipo == "nueva"` → llama a `generar_propuesta_capacidad(conn, tenant_id, mensaje_original, costos)`:
   - Sonnet recibe el mensaje original + `tenant_data_dictionary` del tenant (qué campos existen de verdad) — **no recibe ningún catálogo de ejecutores, porque ya no existe**.
   - Devuelve, en una sola respuesta: `objetivo`, `intencion_normalizada`, `plan_calculo` (texto legible), `parametros_schema`, y `plan_ejecucion` — el plan propio de esta capacidad, compuesto de cero. Por el **principio de amplitud** (`docs/11` sección 2), el plan trae las dimensiones relevantes disponibles (por producto, por categoría, etc. si el tenant tiene esos datos), no solo el total — así la misma capacidad sirve para "¿y por tienda?" más adelante sin rediseñarse.
   - El plan se valida contra una gramática interna fija (código, no una tabla consultable) antes de aceptarse.
4. El plan se **ejecuta de inmediato** contra los datos reales del tenant — no espera aprobación de nadie para responder al cliente.
5. Se responde al cliente con el resultado. La capacidad queda guardada (`status='en_observacion'`, `capacidades.plan_ejecucion`) — disponible para la próxima solicitud parecida sin volver a diseñarse.
6. Control de calidad (quién revisa qué, cuándo se gradúa de `'en_observacion'` a `'activa'`) — **deliberadamente fuera de alcance por ahora** (decisión explícita de esta sesión), se resuelve más adelante.

**Estado**: los 6 pasos ya están escritos en `main.py`/`motor_ejecucion.py` y probados con datos falsos (16 pruebas, incluida una auditoría con 2 agentes que encontró y corrigió 3 problemas reales — ver `docs/13-plan-de-trabajo-mvp.md`). **Pendiente real**: nunca se corrió contra Postgres ni Claude reales — eso es la Fase 2-4 del plan de trabajo.

---

## 6. Escenario 5 — Asesoría proactiva del admin

No pasa por WhatsApp — lo dispara el admin directamente (CLI o comando, pendiente de construir).

1. Admin corre algo como `sugerir_capacidades(tenant_id)`.
2. Misma función `generar_propuesta_capacidad()`, pero sin un mensaje de cliente como disparador — el prompt a Sonnet le pide analizar `tenant_data_dictionary` completo de ese tenant y proponer capacidades útiles todavía no cubiertas, en vez de responder a un mensaje puntual.
3. Cada candidata se guarda igual en `capacidades_propuestas`, con `origen_propuesta = 'analisis_proactivo_admin'` y `mensaje_original = NULL`.
4. Mismo camino de revisión que el escenario 4 — el admin aprueba **una a la vez**, nunca todas juntas, para poder atribuir cualquier problema a una capacidad específica mientras está en `'en_observacion'`.

**Estado**: diseñado, sin código (parte del mismo backlog de `generar_propuesta_capacidad`/`admin_cli`).

---

## 7. Escenario 6 — Acción (escritura)

*"Pon este pedido de primero en la cola"* — capacidad con `tipo_ejecucion = 'accion'`.

1. Nodos 1-4 igual. Clasificación igual que cualquier otra capacidad conocida — la diferencia está en la ejecución.
2. Antes de ejecutar, `resolver_confirmacion()` (extensión pendiente) verifica el `rol_minimo` de la capacidad contra el `role`/`is_admin` de la fila en `tenant_users` que corresponde a `user_phone` — si no alcanza, responde negando el permiso en vez de ejecutar.
3. Si tiene permiso, el plan de ejecución de esta capacidad (de tipo escritura, no lectura) hace el `UPDATE` correspondiente (ej. `pedidos.prioridad`) dentro de la propia base `nymoflow`, nunca contra un sistema externo en este MVP.
4. La ejecución queda registrada en `trace` igual que una lectura — qué se cambió, quién lo pidió, cuándo.

**Estado**: solo diseño. **Depende de una decisión sin resolver todavía** (`docs/11` sección 5.1): en `laboratorio-tenants/ingesta.py`, `pedido` está mapeado como EVENTO (algo que pasó), no como ENTIDAD (algo con estado mutable) — un `UPDATE pedidos.prioridad` como el del paso 3 necesita que sea entidad. Corregir el mapeo antes de construir esta acción, no después.

---

## 8. Monitoreo / observabilidad

Todo lo de arriba deja rastro en **`conversations.trace`** (JSONB, 1 fila por interacción):

```json
{
  "interpretacion": {
    "tipo_solicitud": "consulta",
    "intencion": "reporte_ventas",
    "capacidad_candidata": "reporte_ventas",
    "capacidad_id": "…",
    "parametros_extraidos": {"periodo": "mes_pasado"},
    "entidades_extraidas": []
  },
  "datos_utilizados": {"plan_ejecucion": {…}, "parametros": {"periodo": "mes_pasado"}},
  "ejecucion": {"metricas": {…}}
}
```
(`error_ejecucion` solo aparece en la traza cuando de verdad hubo un error — no es una clave que siempre esté presente con `null`.)

Esto ya está construido (`main.py`, función `procesar()`) y es lo que permite, para el golden set (Fase 6 del plan de trabajo, `docs/13-plan-de-trabajo-mvp.md`), detectar en qué etapa exacta falló algo: si `intencion` no coincide con lo esperado → error de interpretación; si `parametros_extraidos.periodo` no coincide → error de parámetros; si `capacidad_candidata` es distinta de la esperada habiendo una capacidad que sí aplicaba → error de reutilización.

Para el ciclo de capacidad nueva (escenario 4), `trace["conocimiento_generado"]` ya está construido (`main.py`, dentro de `resolver_confirmacion`) — guarda `propuesta_id`, `capacidad_id` (si se promovió) y `riesgos`, para que el golden set pueda medir también la calidad de las propuestas, no solo de la clasificación.

---

## 9. Escenario 7 — Ingesta de un archivo nuevo (no es WhatsApp)

*Un admin sube `ventas.xlsx` de un cliente nuevo a `/opt/flow/uploads/<tenant_id>/`.*

Este escenario no pasa por n8n ni por `/procesar` — es un flujo aparte, disparado a mano (por ahora), que construye el conocimiento que los otros 6 escenarios necesitan para funcionar.

1. Admin sube el archivo a la carpeta del tenant en el servidor (`scp`, manual — ver `docs/13` Fase 5).
2. Corre `python ingesta.py --tenant <carpeta> --tenant-id <uuid>`.
3. `cargar_tenant()` lista los archivos de la carpeta y, para cada uno, llama a `resolver_mapeo()`:
   - Si el archivo/tenant ya tiene un mapeo escrito a mano en `MAPEOS` → lo usa directo (`origen='manual'`).
   - Si no → `proponer_mapeo()`: Sonnet recibe las columnas + una muestra de 5 filas, devuelve un mapeo con la misma gramática (`GRAMATICA_MAPEO`), se valida (`validar_mapeo_estructura`) antes de aceptarlo.
4. `cargar_archivo()` normaliza cada fila (`normalizar_entidades`/`normalizar_eventos`) e inserta en `entities`/`events` — idempotente para entidades (no duplica si se corre dos veces).
5. `_actualizar_diccionario()` escribe en `tenant_data_dictionary` — con `status='confirmado'` si el mapeo era manual, `status='sugerido'` si lo propuso Sonnet (queda pendiente de revisión humana, no se trata como verdad definitiva).
6. A partir de acá, cuando llegue una solicitud nueva por WhatsApp (escenario 4), `generar_propuesta_capacidad()` va a ver estos campos en `tenant_data_dictionary` y los va a usar para diseñar el plan.

**Estado**: escrito (`laboratorio-tenants/ingesta.py`), 8 pruebas sobre la parte pura (normalización, validación de mapeo). **Nunca corrió contra Postgres ni contra la API real de Claude** — eso es Fase 2/5 del plan de trabajo.