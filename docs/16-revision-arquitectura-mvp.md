# Revisión de arquitectura — MVP definido vs. lo que existe hoy (2026-08-11)

> Documento interno. Responde a un pedido explícito de auditoría: comparar la arquitectura que se definió para el MVP contra lo que realmente está construido y probado, no contra lo que la documentación describe como objetivo. Método: lectura completa de `docs/06`, `docs/10`, `docs/11`, `docs/12`, `docs/13`, `docs/14`, `docs/15`, `schema.sql`, `migraciones/002_capacidades.sql`, `servicio-razonamiento/main.py`, `servicio-razonamiento/motor_ejecucion.py`, `servicio-razonamiento/admin_cli.py`, `laboratorio-tenants/ingesta.py`, `laboratorio-tenants/simular_dia.py`, `laboratorio-tenants/perfiles.json`, `BITACORA.md` y el historial de commits. No usar este lenguaje frente al cliente — ver `reglas-de-escritura.md`.

## Advertencia que condiciona todo lo demás

El repo tiene **dos arquitecturas superpuestas** en este momento, y hay que ser explícito sobre cuál es cuál:

1. **La que corrió de verdad contra WhatsApp real y quedó verificada** (`BITACORA.md`, Etapa 08, cerrada 2026-08-06): servicio de razonamiento con `catalogo_formulas` fijo (5 fórmulas de retail, cargadas a mano por Daniel), sin generación automática de capacidades nuevas — las solicitudes nuevas quedaban documentadas para revisión manual, no se ejecutaban solas.
2. **La que se diseñó y se escribió en código el mismo día de este pedido de auditoría** (`docs/11`, `docs/12`, `docs/13`, commits `20737bd` y `b5c8dae`, 2026-08-11): capacidades con `plan_ejecucion` propio, generadas por Sonnet sin catálogo de ejecutores, con auto-promoción inmediata. Tiene 24 pruebas unitarias (todas contra Postgres y Claude **simulados**, ninguna contra infraestructura real) y **nunca se desplegó, nunca corrió contra la base real, nunca se probó por WhatsApp**.

La matriz de abajo evalúa contra la arquitectura (2), que es la que de verdad contempla casi todo lo que pediste (capacidades parametrizables, reutilización semántica, generación automática de capacidades nuevas). Pero hay que leerla sabiendo que **una parte importante de los "✅" de esta matriz son "✅ diseñado y probado con datos falsos", no "✅ corriendo en producción"** — la distinción exacta que ya tienen ustedes mismos documentada en `docs/12` y que refuerza la memoria de sesiones anteriores: `BITACORA.md` es la fuente de verdad de lo construido y probado, la documentación describe el diseño objetivo.

---

## A. Matriz de cumplimiento

| # | Requisito definido | Estado | Evidencia |
|---|---|---|---|
| 1 | Fuentes desacopladas (Excel, CSV, Drive, correo, ERP, APIs, DB) | **Parcial** | Modelo genérico listo (`source_mappings`, `tenant_data_dictionary`) pero solo hay **un** conector real: Excel/CSV (`laboratorio-tenants/ingesta.py`). Drive, correo, ERP, APIs: cero código, solo simulados como export CSV (`tenant_005/ERP_export.csv`). Ya documentado con honestidad en `docs/11` sección 5.1. |
| 2 | Ingesta/conectores, MCP reservado a futuro (no como base de conocimiento) | **Cumple** | Explícito y consistente en `docs/10` sección 8 y `docs/11` sección 8: MCP nunca es el almacén de conocimiento, solo un conector futuro. Ningún código usa MCP hoy — coherente con "futuro". |
| 3 | Datos centralizados por tenant, con origen y trazabilidad | **Parcial — gap real** | `tenant_id` está en todas las tablas de negocio. Pero la tabla `raw_ingestions` (capa Bronze, el mecanismo de trazabilidad de origen) **no la usa ningún código** — confirmado por grep, cero referencias en `.py`. `ingesta.py` va directo de CSV/XLSX a `entities`/`events`, saltándose Bronze. El flujo documentado en `docs/06` sección 5 ("INSERT en raw_ingestions → … → INSERT en events") no es lo que el código hace hoy. |
| 4 | Conocimiento estructurado: metadata de datos | **Cumple** | `tenant_data_dictionary`, poblada por `ingesta.py` (`status='confirmado'` o `'sugerido'`). |
| 4 | … entidades y relaciones | **Parcial** | `entities` sí, con `entity_type` genérico. `entity_relations` existe en el schema con FK compuesta anti-fuga entre tenants (buen diseño), pero **cero código la usa** (confirmado por grep) — es una tabla vacía de facto. |
| 4 | … fuentes | **Cumple** | `source_mappings`, extendida en migración 002 con `tipo`/`status`/`ultima_sincronizacion`. |
| 4 | … capacidades | **Cumple, es la parte más sólida** | Tabla `capacidades` con `plan_ejecucion` propio — ver sección C para el porqué esto es mejor que un catálogo de ejecutores. |
| 4 | … intenciones | **Cumple** | `nombre_tecnico` / `intencion_normalizada`. |
| 4 | … parámetros | **Parcial** | `capacidades.parametros_schema` existe en el schema pero **no se valida ni se usa en ningún punto del código real** — el vocabulario real de parámetros es una constante fija en Python (`PERIODOS_VALIDOS`, un solo eje: periodo). Es decorativo hoy, ya reconocido por la propia auditoría del equipo (`docs/13`). |
| 4 | … procesos | **Cumple, se funde con capacidades** | No hay concepto separado de "proceso" — cada capacidad ya es su propio proceso ejecutable. |
| 4 | … ejecutores | **Cumple, con diseño distinto al literal** | No existe tabla `ejecutores` — decisión deliberada tras probar y descartar esa idea dos veces (`docs/11` sección 2). Ver corrección en sección C de este documento sobre por qué esto sí satisface la intención original. |
| 4 | … solicitudes | **Cumple** | `solicitudes_pendientes`, con expiración automática (30 min) ya implementada y probada. |
| 4 | … ejecuciones | **Parcial** | No hay tabla `ejecuciones` separada — vive como `conversations.trace` (JSONB). Correcto en diseño, pero ver hallazgo crítico más abajo: **hoy no se está guardando**. |
| 4 | … capacidades propuestas | **Cumple** | `capacidades_propuestas`, con `plan_ejecucion_propuesto` nullable si el plan no validó. |
| 4 | … permisos | **Parcial — solo el dato, no la regla** | `tenant_users.role/is_admin` y `capacidades.rol_minimo` existen en el schema. **Cero código los compara** (confirmado por grep: `rol_minimo` solo se `SELECT`, nunca se evalúa). |
| 5 | Interpretación semántica con IA (intención, capacidad, entidades, parámetros) | **Cumple** | `clasificar_mensaje()` con Haiku + structured outputs — coincidencia semántica, no por palabra clave, ya verificado con datos reales para el diseño anterior (escenario 2 de `BITACORA.md`). |
| 6 | Capacidades parametrizables, no fórmulas rígidas | **Cumple, y es un punto fuerte real** | `plan_ejecucion` declarativo interpretado por `motor_ejecucion.py` — ver detalle en sección C. |
| 7 | Reutilización cuando la solicitud es igual/equivalente/cambia parámetros | **Cumple en diseño, sin verificar en el nuevo modelo** | Los 3 escenarios (conocida, otra redacción, otro parámetro) están cubiertos por `clasificar_mensaje()` + `capacidades.parametros_schema`/`solicitudes_pendientes.parametros`. Probado con infraestructura real solo en el diseño anterior (catálogo fijo); en el diseño nuevo, solo con Postgres/Claude simulados. |
| 8 | Solicitud nueva → IA diseña capacidad propuesta estructurada | **Cumple** | `generar_propuesta_capacidad()` — objetivo, parámetros y plan en una sola llamada a Sonnet, con "principio de amplitud" explícito en el prompt. |
| 9 | **Administrador solo aprueba/rechaza/pide ajustes — nunca programa ni hace INSERT manual** | **NO cumple para el camino más común — hallazgo crítico, ver sección B.1** | El INSERT manual sí se evitó. Pero para una capacidad que nace de un mensaje real de cliente, el sistema **ejecuta y promueve la capacidad a `en_observacion` sin que ningún humano la apruebe** (`resolver_confirmacion()` → `promover_capacidad(conn, propuesta_id)` sin `revisado_por`). `admin_cli.py` solo interviene en propuestas de "análisis proactivo del admin" — un camino distinto y no el que describe el escenario 4 que definiste. |
| 10 | Separación capacidad / ejecutor (para no tocar `main.py` por cada capacidad nueva) | **Cumple, el objetivo se logra por otra vía** | Una capacidad nueva es una fila + un plan JSON — nunca requiere tocar `main.py` ni desplegar. Ver sección C. |
| 11 | Separación interpretación IA / ejecución determinística | **Cumple** | Sonnet/Haiku nunca calculan; `motor_ejecucion.py` hace todo el cálculo numérico contra SQL parametrizado con lista blanca de campos/funciones. |
| 12 | Distinción consulta / cálculo-análisis / ejecución / acción / modificación / creación de proceso | **Parcial, débil en la mitad de los casos** | `tipo_ejecucion` distingue `'lectura'`/`'accion'` a nivel de schema. "Ejecutar" y "consultar" son lo mismo hoy (ya reconocido en `docs/11` sección 5.1). "Modificar" un dato real: **cero código** — `motor_ejecucion.py` no tiene ninguna operación de escritura, solo lee. "Crear capacidad": sí existe. "Crear un registro de negocio" (ej. un pedido nuevo): no existe. |
| 13 | Evolución del conocimiento con datos/fuentes nuevas | **Parcial** | `ingesta.py` sí actualiza `tenant_data_dictionary` al cargar un archivo. Pero no hay control de versión de mapeos (`docs/10` ya señala que `source_mappings` necesita `version`/`confirmed_by`/`confirmed_at`, y la migración 002 no lo agregó — solo agregó `tipo`/`status`/`ultima_sincronizacion`). |
| 14 | Observabilidad completa (interpretó, parámetros, capacidad, datos, ejecutó, resultado, conocimiento modificado) | **Diseñado y generado, pero no se persiste hoy — hallazgo crítico, ver sección B.2** | `conversations.trace` (JSONB) captura exactamente lo pedido, ya construido en `main.py`. Pero el nodo 11 de n8n (el que hace el `INSERT INTO conversations` real) solo guarda `tenant_id/user_phone/question/answer/costo_estimado` — **no `trace`, no `intent`, no `entity_id`, no `tipo_tarea`** — confirmado en `docs/12` sección 2 y en el código del nodo documentado en `BITACORA.md` 2026-08-06. La observabilidad existe en la respuesta HTTP del servicio, se pierde antes de llegar a la base. |
| 15 | Golden set y pruebas de regresión | **No cumple, no construido** | Cero. Las 24 pruebas existentes (16 + 8) son pruebas unitarias de lógica pura contra bases falsas, no un conjunto de preguntas con resultado esperado corriendo como regresión. Planeado explícitamente para la Fase 6 (semana 4). |
| 16 | Aislamiento total entre tenants | **Parcial** | Buen aislamiento a nivel de esquema: FK compuesta `(tenant_id,id)` en `entity_relations`, filtro por `tenant_id` agregado como defensa en profundidad en `obtener_capacidad_por_id` tras la auditoría del 2026-08-11. Pero es aislamiento **por convención de código** (cada query recuerda filtrar), no una capa independiente — no hay Row-Level Security en Postgres, y **cero pruebas automatizadas de fuga entre tenants** todavía (planeadas para Fase 6). |
| 17 | Al menos 5 tenants ficticios, estructuras distintas | **Cumple en datos, no en servidor** | 4 tenants de laboratorio generados (`laboratorio-tenants/perfiles.json`): retail-B con columnas en español, logística con pedidos, servicios sin inventario, retail-C con export de ERP desordenado (fechas DD/MM/AAAA) — + el tenant real = 5. Diversidad real de estructura, no solo de nombre. **No cargados a Postgres real todavía** (Fase 5, no iniciada). |
| 18 | Datos sintéticos coherentes y suficientemente grandes | **Cumple, con volumen moderado** | `generar_datos.py` corrido y verificado. "Suficientemente grande" no está cuantificado contra un objetivo explícito, pero es razonable para el volumen real del negocio que la propia arquitectura ya asume (`docs/06` sección 2: cientos/pocos miles de eventos por tenant al mes). |
| 19 | Alimentación diaria simulada | **Parcial** | `simular_dia.py` construido y funcional, pero se corre a mano — no hay automatización (`docs/13` Fase 6 lo deja explícitamente pendiente: "necesita una base de datos real a la cual apuntar antes de tener sentido armarla"). |
| 20 | Al menos una acción controlada | **No cumple, no construido** | Solo diseño (`docs/12` escenario 6). Bloqueado por una decisión de modelo de datos sin resolver: `pedido` está mapeado como evento en `tenant_003`, pero la acción ("cambiar prioridad") necesita que sea entidad. `motor_ejecucion.py` no tiene ninguna operación de escritura todavía. |
| 21 | MVP funcional, no solo arquitectura documentada | **Parcial, con matiz importante** | La versión **anterior** (catálogo fijo, 5 fórmulas) sí es funcional de punta a punta, verificada con WhatsApp real (`BITACORA.md`, cerrado 2026-08-06). La versión **nueva** (la que de verdad cumple la mayoría de los puntos de arriba) existe solo como código + pruebas offline — nunca corrió contra Postgres real, nunca contra Claude real en su forma nueva, nunca por WhatsApp. |

### Los 5 escenarios que debe demostrar el piloto

| Escenario | Estado |
|---|---|
| 1. Solicitud conocida | Funcional en el diseño anterior (real, verificado). Diseño nuevo: solo pruebas offline. |
| 2. Misma intención, otra redacción | Igual que arriba — mecanismo semántico correcto, verificado en el diseño anterior. |
| 3. Mismo parámetro distinto | Igual — con el bug de "mes pasado" ya corregido y con prueba unitaria específica en el diseño nuevo. |
| 4. Solicitud nueva → propuesta → **admin aprueba** → activa → reutilizable | **No coincide con lo construido.** El sistema ejecuta y activa (`en_observacion`) solo, sin paso de aprobación para el camino de cliente. El paso de aprobación de `admin_cli.py` solo cubre un camino distinto (análisis proactivo). Nunca probado con infraestructura real. |
| 5. Acción → verifica permisos → confirma → ejecuta → registra | **No construido.** Solo diseño. |

---

## B. GAP analysis — qué falta y qué está mal planteado

### B.1 — Crítico: la aprobación del administrador desapareció del camino más común

Este es el gap más importante porque contradice un requisito que planteaste explícitamente, no uno genérico. El diseño del 2026-08-11 (`docs/11` sección 2, `docs/12` escenario 4) decidió — de forma consciente y documentada, no por descuido — que una capacidad que nace de un mensaje real de cliente se **ejecuta y se promueve a `en_observacion` en el mismo instante**, sin esperar a nadie. La razón que dan es válida (no hacer esperar al cliente una aprobación que puede tardar horas) pero la solución que eligieron elimina el control humano que pediste, no lo pospone: `admin_cli.py` (`servicio-razonamiento/admin_cli.py:1-11`) es explícito en su propio docstring — solo revisa propuestas de `origen_propuesta='analisis_proactivo_admin'`, nunca las de cliente, porque esas "se auto-promueven solas".

Esto no es un bug — es una decisión de arquitectura que hay que revisar a propósito, porque tal como está, el sistema puede acumular capacidades mal diseñadas (con `riesgos` que Sonnet identificó pero que nadie lee hasta que alguien va a buscarlas) sin que un humano se entere hasta que decide auditar. Corrección propuesta en la sección C.

### B.2 — Crítico: la observabilidad se construye pero se descarta antes de guardarse

`conversations.trace` es exactamente lo que pediste (interpretación, parámetros, capacidad, datos usados, ejecución, conocimiento generado) y **ya está implementado** en `servicio-razonamiento/main.py`. El problema es que vive solo en la respuesta HTTP de `/procesar` — el nodo 11 de n8n, construido antes de este rediseño, nunca se actualizó para guardar esa columna. Hoy, cada interacción real pierde toda la traza de interpretación en el momento en que n8n hace el `INSERT`. Sin esto, **el golden set que pediste (punto 15) no se puede construir** — no hay forma de medir "en qué etapa exacta falló" sin la traza guardada.

### B.3 — Bronze (`raw_ingestions`) es una tabla de papel

Confirmado por grep: ningún archivo Python del repo hace referencia a `raw_ingestions`. La tabla existe en `schema.sql`, el flujo está documentado en `docs/06` sección 5, pero `laboratorio-tenants/ingesta.py` — el único conector real que existe — va directo de CSV/XLSX a `entities`/`events`. Esto contradice el requisito explícito de "manteniendo origen y trazabilidad": hoy, si la lógica de extracción cambia, no hay nada crudo que reprocesar, porque nunca se guardó.

### B.4 — Acciones y modificación: 0% construido, y hay una decisión de modelado pendiente que lo bloquea

`motor_ejecucion.py` no tiene ninguna operación de escritura — las 5 operaciones soportadas (`agregar`, `agrupar_rankear`, `serie_temporal`, `diferencia_consecutiva`, `combinar`) son todas de lectura. No hay verificación de `rol_minimo` en ningún punto del código (confirmado por grep — la columna solo se lee, nunca se compara contra el usuario). Y hay un problema de modelado de datos sin resolver, ya identificado por el propio equipo: `pedido` está mapeado como evento en `tenant_003`, pero la acción de ejemplo ("cambiar prioridad de un pedido") necesita que sea una entidad con estado mutable. Nadie ha decidido esto todavía.

### B.5 — Aislamiento entre tenants: fuerte en el esquema, débil en garantías

La FK compuesta de `entity_relations` es un buen mecanismo — Postgres, no la aplicación, rechaza cualquier relación cruzada. Pero es la excepción, no la regla: el resto del aislamiento depende de que cada query nueva recuerde poner `WHERE tenant_id = %s`. La propia auditoría del 2026-08-11 encontró y corrigió un caso real donde esto no pasaba (`obtener_capacidad_por_id`). Sin pruebas automatizadas de fuga (planeadas pero no construidas), "aislamiento total" es hoy una intención de diseño, no algo verificado.

### B.6 — `parametros_schema` es decorativo

La columna existe, se llena, pero nada la lee para validar. El vocabulario real de parámetros que el sistema entiende es una constante fija en Python (`PERIODOS_VALIDOS`, un solo eje: periodo). Si una capacidad nueva necesitara un parámetro de otro tipo (producto + cliente a la vez, por ejemplo), el JSONB lo permitiría en teoría pero el código de clasificación no lo extraería. Ya lo reconoce la propia auditoría del equipo — lo confirmo como gap real, no crítico para el piloto pero sí una limitación activa hoy.

### B.7 — Conectores reales: solo uno de seis

Excel/CSV es el único conector con código real. Drive, correo (aunque `tenant_integrations` ya tiene cifrado pgcrypto listo para cuando exista), ERP y APIs son solo simulados o solo diseñados. Esto **no es necesariamente un problema para el piloto** — el MVP se definió alrededor de un caso de retail con datos que llegan como archivo — pero si "fuentes desacopladas" se entendía como parte del piloto y no solo del diseño a 5 años, es un gap real que hay que nombrar.

### B.8 — Higiene de documentación (menor, pero real)

- `schema.sql` no refleja la migración 002 — sigue mostrando `catalogo_formulas`, sin `capacidades`, `capacidades_propuestas` ni `tenant_data_dictionary`. La convención propia del proyecto ("`schema.sql` debe mantenerse idéntico a la sección 3 de `docs/06`") ya está rota desde que existe `docs/11` como fuente de verdad más nueva.
- `README.md`, que se autodescribe como "el único índice de documentación estratégica", no lista `docs/08` a `docs/15` — un lector que solo siga el README se queda sin ver la mitad del proyecto real.

---

## C. Arquitectura objetivo corregida

Ninguna corrección de abajo implica reescribir lo ya construido. Son ajustes puntuales sobre el mismo diseño del 2026-08-11.

### C.1 — Confirmo que "capacidad con plan propio" (sin tabla de ejecutores) es la decisión correcta

Vale la pena decirlo explícitamente porque tu mensaje original describía "separación entre capacidad y ejecutor" asumiendo dos tablas. El equipo probó esa idea dos veces (con 4 ejecutores, después con 7) y la descartó — un catálogo fijo de "formas de calcular" siempre termina corto para alguna pregunta real. La solución que quedó (cada capacidad trae su propio `plan_ejecucion` JSON, interpretado por un único motor fijo y revisado, `motor_ejecucion.py`) logra exactamente el objetivo que pediste — nunca tocar `main.py` para una capacidad nueva — con un diseño más robusto que una tabla de opciones. No recomiendo revertir esto.

### C.2 — Corrección: aprobación admin sin bloquear al cliente

En vez de "auto-promover en silencio" (lo que hay hoy) o "esperar aprobación antes de responder" (lo que originalmente definiste, y que hace esperar al cliente horas), una solución intermedia:

1. El sistema sigue respondiendo de inmediato al cliente con el resultado calculado — eso no cambia, es lo correcto para la experiencia de usuario.
2. La capacidad se guarda en `en_observacion`, pero con un campo nuevo `pendiente_notificacion_admin BOOLEAN DEFAULT true`.
3. Un job simple (puede ser un endpoint nuevo, o una extensión de `admin_cli.py`) notifica al admin (WhatsApp al número admin, o simplemente `admin_cli.py listar --nuevas`) cada vez que se auto-promovió una capacidad — no antes de responder, después.
4. El admin puede **aprobar, rechazar o pedir ajuste** sobre una capacidad ya activa — "rechazar" pasa `status='retirada'` y evita que se vuelva a usar; "pedir ajuste" es simplemente volver a generar el plan con una instrucción adicional del admin.

Esto cumple la letra de lo que pediste ("el admin solo aprueba/rechaza/pide ajustes, nunca programa") sin sacrificar la latencia de respuesta al cliente que el equipo ya decidió proteger, con razón.

### C.3 — Bronze: decisión explícita, no omisión por defecto

Dos caminos válidos, cualquiera es mejor que el estado actual (una tabla que existe pero a la que nadie escribe):
- **(a)** Wire real: `cargar_archivo()` en `ingesta.py` inserta el DataFrame crudo (o la fila cruda) en `raw_ingestions` antes de normalizar. Es barato — ya se tiene el archivo en memoria.
- **(b)** Retiro explícito: si el equipo decide que al volumen actual no vale la pena, se documenta esa decisión en `docs/06` y se quita la tabla de `schema.sql` — pero como decisión escrita, no como ausencia silenciosa.

Recomiendo (a): el costo es mínimo y es exactamente lo que "mantener origen y trazabilidad" pide.

### C.4 — Escritura/acciones: una operación nueva en el motor, no un motor nuevo

`motor_ejecucion.py` ya tiene el patrón correcto (lista blanca de campos/funciones, `tenant_id` siempre inyectado por el llamador). Extenderlo con una operación `"actualizar"` (tabla y columna de una lista blanca explícita, nunca abierta) es consistente con el resto del diseño. Antes de construirla: resolver la decisión de modelado de `pedido` (evento → entidad) en `laboratorio-tenants/ingesta.py`, porque la acción de ejemplo del piloto depende de eso.

### C.5 — Aislamiento: agregar una segunda capa, no reemplazar la primera

Row-Level Security de Postgres (`CREATE POLICY ... USING (tenant_id = current_setting('app.tenant_id')::uuid)`) sobre `entities`, `events`, `capacidades`, `conversations`, `solicitudes_pendientes` es barato de agregar y da una garantía independiente del código de aplicación — si una query nueva olvida el filtro, Postgres la corta igual. No es bloqueante para el piloto de 4 semanas, pero lo marco como la corrección técnica de más valor por esfuerzo antes de escalar a más tenants reales después del piloto.

---

## D. Cambios concretos

| Archivo/tabla/servicio | Cambio | Por qué | Prioridad |
|---|---|---|---|
| `servicio-razonamiento/main.py` (`resolver_confirmacion`, `promover_capacidad`) | Agregar notificación admin post-hoc en vez de auto-promoción silenciosa (C.2) | Cierra el gap B.1 | Alta |
| `migraciones/003_notificacion_admin.sql` (nueva) | `ALTER TABLE capacidades ADD COLUMN pendiente_notificacion_admin BOOLEAN DEFAULT true` | Soporta C.2 | Alta |
| n8n, nodo 11 (`Guardar conversación`) | Agregar `trace`, `intent`, `entity_id`, `tipo_tarea` al `INSERT`, tomados de la respuesta de `/procesar` | Cierra el gap B.2 — sin esto no hay datos para el golden set | Alta |
| `laboratorio-tenants/ingesta.py` (`cargar_archivo`) | Insertar el crudo en `raw_ingestions` antes de normalizar | Cierra el gap B.3 | Media |
| `laboratorio-tenants/ingesta.py`, mapeo de `tenant_003` | Decidir y corregir `pedido`: evento → entidad | Bloquea la acción controlada (B.4) | Alta (bloqueante de Fase 6) |
| `servicio-razonamiento/motor_ejecucion.py` | Nueva operación `"actualizar"` con lista blanca de tabla/columna | Habilita acciones de escritura | Alta (bloqueante de Fase 6) |
| `servicio-razonamiento/main.py` (`resolver_confirmacion`) | Verificar `rol_minimo` de la capacidad contra `tenant_users.role/is_admin` antes de ejecutar una acción | Requisito explícito del escenario 5 | Alta |
| `servicio-razonamiento/tests/` (nuevo archivo) | Golden set: mensajes con intención/parámetros/capacidad esperados, corridos como regresión | Cierra el gap B.5/15 | Alta |
| `servicio-razonamiento/tests/` (nuevo archivo) | Pruebas automatizadas de aislamiento (2+ tenants, verificar que una query nunca cruza) | Cierra el gap 16 | Alta |
| Postgres (servidor real, migración aparte) | Row-Level Security sobre tablas de negocio (C.5) | Aislamiento como garantía de DB, no solo de código | Media — no bloquea el piloto, sí recomendable antes de escalar |
| `schema.sql` | Fusionar `migraciones/002_capacidades.sql` una vez aplicada, y quitar el estado "todavía NO aplicada" | Mantener la convención propia del repo | Media |
| `docs/06-arquitectura-tecnica.md` sección 3 | Marcar explícitamente superada por `docs/11`, igual que ya se hizo en la sección 9 | Higiene de documentación (B.8) | Baja |
| `README.md` | Agregar enlaces a `docs/08` a `docs/15` en el índice | Higiene de documentación (B.8) | Baja |

---

## E. Plan de trabajo (~4 semanas)

El equipo ya tiene un plan de 4 semanas bien construido en `docs/13-plan-de-trabajo-mvp.md`, con fases, dependencias y quién hace qué (Daniel vs. local). No lo reemplazo — lo uso como base y marco dónde encajan los cambios de la sección D. Los ítems marcados **[NUEVO]** son los que este análisis agrega; el resto ya estaba planeado.

### Semana 1 (11-17 ago) — Fase 0 + Fase 1 + Fase 2

| Tarea | Dependencia | Criterio de aceptación |
|---|---|---|
| Fase 1 (código local, capacidades/plan_ejecucion) | — | ✅ Ya completa (2026-08-11), 24 pruebas pasando |
| **[NUEVO]** Corregir el gap de aprobación admin (C.2) antes de tocar el servidor | Fase 1 completa | `resolver_confirmacion` marca `pendiente_notificacion_admin`, no auto-promueve en silencio; `admin_cli.py` lista también estas |
| **[NUEVO]** Wire `raw_ingestions` en `ingesta.py` | Ninguna, es barato hacerlo ahora | Cada archivo cargado deja una fila en `raw_ingestions` antes de normalizar |
| **[NUEVO]** Decidir el modelado de `pedido` (evento vs. entidad) en `tenant_003` | Ninguna | Decisión escrita en `docs/11` sección 5.1, mapeo corregido en `ingesta.py` |
| Fase 2 (validar contra Postgres/Claude local, sin servidor) | Fase 1 + correcciones de arriba | Los 4 escenarios corren contra Docker local con datos reales de Claude, reutilización verificada comparando `trace` |

### Semana 2 (18-24 ago) — Fase 3 + Fase 4

| Tarea | Dependencia | Criterio de aceptación |
|---|---|---|
| Fase 3 (aplicar migración 002 + código nuevo al servidor real) | Fase 2 validada, acceso SSH resuelto | Las 5 capacidades originales siguen dando los mismos resultados documentados en `BITACORA.md` |
| **[NUEVO]** Actualizar nodo 11 de n8n (`trace`/`intent`/`entity_id`/`tipo_tarea`) | Se hace en el mismo despliegue que Fase 3, para no tocar el servidor dos veces | Una conversación real por WhatsApp deja `trace` completo en `conversations` |
| Fase 4 (probar "solicitud nueva" real, incluida reutilización) | Fase 3 | Ciclo completo por WhatsApp real: propuesta → notificación admin (no auto-aprobación silenciosa) → ejecutada → reutilizada la segunda vez |
| **Checkpoint semana 2** (ya definido en `docs/13`) | Fase 4 | Si no funciona de punta a punta, se para y se recorta alcance de semanas 3-4 |

### Semana 3 (25-31 ago) — Fase 5

| Tarea | Dependencia | Criterio de aceptación |
|---|---|---|
| Cargar los 4 tenants de laboratorio + el real (5 en total) al servidor | Checkpoint semana 2 superado | 5 tenants con datos cargados, `tenant_data_dictionary` poblado para cada uno, cada uno solo ve sus propios datos (verificación manual mínima) |
| Probar `proponer_mapeo()` contra la API real de Claude (nunca se hizo) | Tenants con archivos sin mapeo conocido disponibles | Al menos 1 archivo cargado vía mapeo automático, comparado contra `MAPEOS_REFERENCIA` |

### Semana 4 (1-7 sept) — Fase 6

| Tarea | Dependencia | Criterio de aceptación |
|---|---|---|
| **[NUEVO]** Operación `"actualizar"` en `motor_ejecucion.py` + verificación de `rol_minimo` | Modelado de `pedido` corregido (semana 1) | Un usuario sin permiso recibe negación; uno con permiso ejecuta el `UPDATE` y queda en `trace` |
| Acción controlada real (cambiar prioridad de pedido) | Operación `"actualizar"` lista | Escenario 5 completo: identifica acción → verifica permiso → confirma → ejecuta → registra |
| Golden set por tenant | Nodo 11 guardando `trace` (semana 2) | Suite de `pytest` corriendo contra respuestas reales, capaz de distinguir error de interpretación vs. parámetro vs. capacidad vs. ejecución |
| Pruebas automatizadas de aislamiento entre tenants | 5 tenants cargados (semana 3) | Prueba que intenta cruzar `tenant_id` falla explícitamente, para los puntos de acceso reales (no solo teoría) |
| Automatizar `simular_dia.py` → `ingesta.py` | Base de desarrollo/real disponible | Corre solo, sin intervención manual, al menos una vez programado |

### 8-11 sept — Demo

Ajustes finales + demo, como ya está en `docs/13`.

---

## F. Orden de implementación

1. **Corregir el gap de aprobación admin (C.2)** — es el hallazgo más importante de esta revisión y el más barato de arreglar ahora, antes de desplegar dos veces.
2. **Decidir el modelado de `pedido`** (evento vs. entidad) — bloquea la acción controlada de la semana 4 si se deja para después.
3. **Wire `raw_ingestions`** en `ingesta.py` — barato, hacerlo mientras ese código ya está en edición.
4. **Fase 2**: validar el código de capacidades contra Postgres/Claude reales, local — es la primera vez que el diseño nuevo toca infraestructura real.
5. **Fase 3 + actualización del nodo 11 de n8n en el mismo despliegue** — aplicar migración 002, desplegar servicio nuevo, y cerrar el gap de observabilidad en la misma ventana de cambio al servidor.
6. **Fase 4**: probar "solicitud nueva" real por WhatsApp, incluida la notificación admin corregida.
7. **Fase 5**: cargar los 5 tenants.
8. **Operación de escritura + permisos en `motor_ejecucion.py`**, ahora que el modelado de `pedido` ya está resuelto (paso 2).
9. **Acción controlada real** (escenario 5).
10. **Golden set + pruebas de aislamiento** — dependen de que el nodo 11 ya esté guardando `trace` (paso 5) y de que los 5 tenants ya estén cargados (paso 7).
11. **Automatizar la alimentación diaria**.
12. *(Fuera de las 4 semanas, backlog explícito)*: Row-Level Security (C.5), conectores reales más allá de Excel/CSV (correo, Drive, ERP, APIs), dispatcher + agentes de dominio multi-vertical, procesamiento por lotes/OCR, integración MCP para fuentes externas — todo esto ya está correctamente ubicado en `docs/10` como visión a mediano/largo plazo, no como parte del piloto.

---

## G. Actualización — correcciones aplicadas el mismo día (2026-08-11, sesión de auditoría)

Los puntos B.1, B.2 (parcial), B.3 y B.4 de esta revisión ya se corrigieron en código, **local, sin tocar el servidor real** — siguen las mismas reglas de la Fase 1/2 de `docs/13`: nada de esto se ha corrido contra Postgres ni WhatsApp reales todavía. 45 pruebas automatizadas pasando (33 en `servicio-razonamiento/tests/`, 12 en `laboratorio-tenants/tests/`), todas con base de datos y API de Claude simuladas.

- **B.1 (admin aprueba/rechaza, no se entera después de que ya pasó)** — `migraciones/003_revision_y_permisos.sql` agrega `capacidades.pendiente_notificacion_admin`/`revisado_por`/`revisado_at`. Una capacidad de cliente se sigue ejecutando y respondiendo al instante (no se sacrificó la latencia), pero ahora queda marcada para revisión — `admin_cli.py listar_nuevas`/`revisar <capacidad_id> aprobar|rechazar` es el camino nuevo. `capacidades_propuestas.status` distingue `'auto_promovida'` (nadie la revisó todavía) de `'aprobada'` (un humano ya la vio) — antes ambos casos se guardaban como `'aprobada'` sin que nadie hubiera aprobado nada.
- **B.2 (observabilidad se pierde antes de guardarse)** — corregido solo del lado del servicio: `/procesar` ahora devuelve `intent`/`entity_id`/`tipo_tarea` a nivel superior de la respuesta (no solo dentro de `trace`), para que el nodo 11 de n8n los pueda mapear directo a columnas sin parsear JSON anidado. **La mitad que falta —que Daniel actualice el nodo 11 en n8n para que de verdad guarde esas columnas— sigue pendiente y solo se puede hacer en el servidor real; queda asignada explícitamente en `docs/13` Fase 3.**
- **B.3 (Bronze no se usa)** — `laboratorio-tenants/ingesta.py` aterriza cada fila cruda en `raw_ingestions` antes de normalizar (`_aterrizar_crudo`), con prueba automatizada.
- **B.4 (acciones/escritura en 0%)** — `motor_ejecucion.py` tiene una operación nueva `"actualizar"` (única de escritura, lista blanca de campos, nunca toca otra tabla que no sea `entities.attributes`), con verificación de `rol_minimo` antes de ejecutar cualquier capacidad `tipo_ejecucion='accion'`. Se resolvió también la decisión de modelado pendiente: `pedido` en `tenant_003` pasó de evento a entidad en `laboratorio-tenants/ingesta.py`, con prueba automatizada — ya no bloquea construir la acción controlada de la Fase 6.
- **Hallazgo nuevo de esta sesión, corregido — riesgo de bucle en confirmaciones**: se pidió explícitamente revisar que el agente no "se vuelva loco" o quede repitiendo lo mismo. Se encontró un caso real: cualquier mensaje nuevo del cliente se interpreta primero como respuesta a una confirmación pendiente — si el cliente en realidad ya cambió de tema, el sistema lo marcaba "ambiguo" una y otra vez y repetía la pregunta vieja hasta que expirara sola (30 minutos). Corregido en `main.py`: después de `MAX_INTENTOS_AMBIGUOS` (2) respuestas ambiguas seguidas, se abandona la solicitud vieja y se reclasifica el mensaje actual de cero — con 3 pruebas dedicadas en `servicio-razonamiento/tests/test_bucle_confirmacion.py`.

**Lo que sigue sin corregir de esta revisión** (ver sección D para el resto): Row-Level Security (C.5, backlog post-piloto), `parametros_schema` decorativo (B.6, no bloquea el piloto), higiene de documentación de `schema.sql`/README (B.8, menor). Y lo más importante: **nada de lo corregido en esta sección corrió todavía contra infraestructura real** — eso sigue siendo exactamente el orden de `docs/13` (Fase 2 antes de Fase 3).
