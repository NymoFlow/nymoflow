# Plan de trabajo — MVP de capacidades (versión final)

> Documento interno para Sergio y Daniel. Complementa `docs/11-mvp-capacidades-ejecutores.md` (arquitectura) y `docs/12-flujos-tecnicos-detallados.md` (flujos). Este documento responde qué se hace, cómo, cuándo, dónde (aplicación / integraciones / datos / flujo / arquitectura) y qué probar en cada paso — ordenado para que nada del piloto real (`tenant_001`, "Tienda de Prueba") se rompa en el camino.

## Regla general de seguridad de todo el plan

**Nada toca el servidor real (Contabo, base `nymoflow` de producción) hasta que esté validado localmente primero.** El orden de las fases existe justamente para eso — construir y probar en frío (sin servidor), después probar contra una base de desarrollo, y solo al final tocar producción, con respaldo antes de cada cambio (mismo patrón que ya usa el proyecto — ver `BITACORA.md` Etapa 05).

---

## Calendario (fechas estimadas, no fijas — el objetivo real es el piloto ~2026-09-11)

| Semana | Fechas | Fases que cubre | Quién | Qué debería estar listo al final |
|---|---|---|---|---|
| 1 | 11-17 ago | Fase 0 (Daniel) + Fase 1 (código local) + Fase 2 (validar en dev) | Nosotros (local) — Fase 0 es conversación con Daniel, no requiere servidor | Daniel al tanto; código nuevo probado sin tocar el servidor |
| 2 | 18-24 ago | Fase 3 (aplicar al servidor real) + Fase 4 (probar "solicitud nueva" con WhatsApp real) | **Daniel** (o Sergio si resuelve acceso SSH antes) — es contra el servidor real | **✅ CHECKPOINT** — ver abajo |
| 3 | 25-31 ago | Fase 5 (datos sintéticos + ingesta de los 4 tenants de laboratorio) | Mixto: el código y los datos ya los armamos nosotros; **cargarlos al servidor real es de Daniel** | Los 5 tenants (el real + 4 de laboratorio) con datos cargados |
| 4 | 1-7 sept | Fase 6 (alimentación diaria simulada, golden set, acción controlada, aislamiento) | Mixto: el golden set y los scripts los armamos nosotros; **correrlos contra el servidor real es de Daniel** | Pruebas automatizadas corriendo, al menos 1 acción de escritura probada |
| — | 8-11 sept | Ajustes finales + demo | Daniel + nosotros | Piloto listo para mostrar |

**Regla general de quién hace qué**: todo lo que se puede escribir/probar sin tocar el servidor (código, pruebas con base falsa, datos sintéticos) lo hacemos nosotros, en esta sesión o las que sigan. Todo lo que necesita el servidor real, Postgres real, o WhatsApp real — aplicar la migración, desplegar, correr las pruebas contra datos reales — es de Daniel (`docs/15-runbook-servidor-daniel.md` tiene el paso a paso exacto para esa parte). No es reparto arbitrario: es que hoy solo Daniel tiene acceso SSH al servidor.

**Checkpoint de la semana 2 (fin de Fase 4)**: si para el 24 de agosto el ciclo completo de "solicitud nueva" (crear capacidad → ejecutar → responder → reutilizar la próxima vez) NO funciona de punta a punta contra el servidor real, se para ahí y se decide explícitamente qué recortar de las semanas 3-4 — no se sigue construyendo encima de algo que no se validó con datos reales. Este es el mismo criterio que ya habíamos acordado antes de escribir código.

Fase 1 ya se completó dentro del plazo de la semana 1 (terminada el 11 de agosto, el mismo día que arrancó).

---

## Fase 0 — Acuerdo con Daniel (antes de escribir código)

| | |
|---|---|
| **Qué** | Compartir `docs/11` y `docs/12` con Daniel. Confirmar la nueva fecha del piloto (~2026-09-11) y que el cambio es principalmente interno al servicio de razonamiento — los nodos 1-4 y 10-11 de n8n que él construyó **no cambian de forma**, solo lo que pasa dentro de la llamada al nodo 4. |
| **Cómo** | Conversación directa (no técnica) — mostrarle el resumen de decisiones (`docs/12` sección 0). |
| **Dónde** | Fuera del código — es una conversación de equipo. |
| **Cuándo** | Antes de la Fase 3 (antes de tocar el servidor real) — puede correr en paralelo con las Fases 1-2. |
| **Prueba** | Que Daniel entienda y esté de acuerdo con el reparto de lo que sigue. |

---

## Fase 1 — Reescribir el código (local, sin servidor, sin red) — ✅ COMPLETA (2026-08-11)

| Nivel | Qué | Cómo / dónde | Estado |
|---|---|---|---|
| **Aplicación** | `servicio-razonamiento/motor_ejecucion.py` (nuevo, reemplaza `ejecutores.py` — eliminado) — intérprete interno de un `plan_ejecucion` propio por capacidad, sin tabla de referencia externa. Incluye `validar_plan_estructura()` (valida encadenamiento entre pasos antes de ejecutar). | Archivo nuevo | ✅ Escrito |
| **Aplicación** | `generar_propuesta_capacidad()` reescrita en `main.py` — ya no recibe catálogo de ejecutores; Sonnet compone `plan_ejecucion` de cero en una sola llamada, con el **principio de amplitud** explícito en el prompt. Para solicitudes de cliente, el plan se ejecuta y la capacidad se promueve de inmediato (sin esperar aprobación) — ver `docs/11` sección 6. | `servicio-razonamiento/main.py` | ✅ Escrito |
| **Aplicación** | `promover_capacidad()` simplificada — ya no existe el caso "requiere ejecutor nuevo"; si el plan no validó, `plan_ejecucion` queda `NULL` y `promover_capacidad` lo bloquea con un error claro. | `servicio-razonamiento/main.py` | ✅ Escrito |
| **Aplicación** | `admin_cli.py` ajustado a `plan_ejecucion_propuesto` — en la práctica revisa sobre todo propuestas de la asesoría proactiva (`origen_propuesta='analisis_proactivo_admin'`), porque las de cliente se auto-promueven. | `servicio-razonamiento/admin_cli.py` | ✅ Escrito |
| **Datos** | `migraciones/002_capacidades.sql` (nuevo nombre, reemplaza `002_capacidades_ejecutores.sql`) — sin tabla `ejecutores`; `capacidades.plan_ejecucion JSONB NOT NULL`; `capacidades_propuestas` simplificada a `plan_ejecucion_propuesto`. | `migraciones/002_capacidades.sql` (todavía no aplicada a ningún servidor) | ✅ Escrita |
| **Prueba** | Regresión offline: las 5 capacidades de `tenant_001`, migradas a `plan_ejecucion`, dan los mismos resultados documentados en `BITACORA.md` (2026-08-06) — 16 pruebas contra una conexión Postgres falsa, sin red (12 iniciales + 4 agregadas tras la auditoría, ver abajo). Incluye validación de encadenamiento de pasos y de `diferencia_consecutiva` (operación nueva). | `pytest servicio-razonamiento/tests/` (venv local) | ✅ 16/16 pasando |

**Pendiente real de esta fase, no bloqueante para seguir**: nada de esto se ha corrido contra Postgres real todavía — las pruebas verifican la lógica (matemática, validación de estructura, lista blanca de seguridad) con una base de datos falsa, no el SQL real ni las llamadas reales a Claude. Eso es exactamente la Fase 2.

### Auditoría con 2 agentes (2026-08-11) — antes de dar la Fase 1 por buena

Se simuló el flujo completo de 4 escenarios (conocida, misma intención otra redacción, mismo parámetro distinto, solicitud nueva) con un agente haciendo de "el sistema" (trazando cada paso contra el código real, línea por línea) y otro agente auditando esa traza de forma independiente (sin confiar en las citas del primero). Encontró 3 problemas reales, ya corregidos en el código:

1. **Crítico — corregido**: `validar_plan_estructura` solo exigía que existieran las claves de primer nivel de un paso (ej. `"metrica"`), no que tuvieran la forma correcta adentro (`"metrica": {"campo":..., "funcion":...}`). Un plan diseñado por Sonnet con esa forma incompleta pasaba la validación y reventaba con un `KeyError` sin capturar al ejecutar — un 500 real, sin respuesta al cliente. Ahora valida en profundidad (`motor_ejecucion.py`), con 4 pruebas nuevas que cubren específicamente este hueco.
2. **Corregido**: los `riesgos` que Sonnet identifica al diseñar una capacidad nueva (ej. "esto mide recurrencia de producto, no de cliente, porque no hay entidad cliente en los datos") se generaban y se perdían — `redactar_respuesta()` ni siquiera tiene un parámetro para recibirlos, y no llegaban a ningún lado revisable. Ahora se guardan en `capacidades.riesgos` (columna nueva) y en `trace["conocimiento_generado"]`.
3. **Corregido, menor**: `obtener_capacidad_por_id` no filtraba por `tenant_id` (dependía de que el llamador nunca le pasara un id ajeno). Ahora sí, como defensa en profundidad.

Además se corrigieron 3 inconsistencias entre esta documentación y el código real (columna `activo=true` faltante en la descripción de una query en `docs/12`, una afirmación sobre `conversations.trace` que no está confirmada que el nodo 11 real haga, y referencias a nombres de archivo viejos en la tabla de GAP de `docs/11`).

**Lo que la auditoría dejó anotado pero sin resolver todavía** (no bloquea seguir, pero hay que volver a esto): cero pruebas automatizadas para la lógica de `main.py` (clasificación, generación de propuestas, promoción — solo `motor_ejecucion.py` está cubierto), y `capacidades.parametros_schema` no se valida ni se usa en ningún punto del código (el vocabulario real de parámetros lo fija una constante en `main.py`, no esa columna) — es decorativo hoy.

**Total de pruebas automatizadas al 2026-08-11 (dos suites separadas, cada una se corre desde su propia carpeta)**: 16 en `servicio-razonamiento/tests/` (motor de ejecución) + 8 en `laboratorio-tenants/tests/` (normalización y validación de mapeos, agregadas junto con el mapeo automático) = **24 en total**. Ninguna de las dos corrió nunca contra Postgres ni Claude reales — ambas usan datos falsos o funciones puras.

### Auditoría de arquitectura (`docs/16-revision-arquitectura-mvp.md`, 2026-08-11, misma tarde) — 4 correcciones adicionales

Revisión independiente comparando la arquitectura definida originalmente contra lo construido. Encontró 2 gaps críticos (contradecían requisitos explícitos, no eran solo huecos genéricos) y aprovechó para resolver 2 pendientes que ya estaban anotados. Los 4 ya están en código, local, mismo estándar que el resto de la Fase 1 — sin correr contra Postgres/Claude reales todavía:

1. **Crítico, corregido — la aprobación del admin había desaparecido del camino de cliente.** Una capacidad nueva que nace de un mensaje real se ejecutaba y se promovía a `en_observacion` sin que ningún humano se enterara — `admin_cli.py` solo cubría el camino de análisis proactivo. `migraciones/003_revision_y_permisos.sql` agrega `capacidades.pendiente_notificacion_admin`; `admin_cli.py listar_nuevas`/`revisar` es el camino nuevo para aprobar/rechazar DESPUÉS de que el cliente ya recibió su respuesta (no se sacrificó la latencia).
2. **Riesgo de bucle, corregido — el pedido explícito de esta revisión fue "vigilar que el agente no se ponga loco o quede en bucle".** Se encontró un caso real: un mensaje nuevo se interpreta siempre primero como respuesta a una confirmación pendiente; si el cliente ya había cambiado de tema, el sistema repetía la misma pregunta vieja indefinidamente (hasta los 30 minutos de expiración). `main.py` ahora corta ese bucle después de `MAX_INTENTOS_AMBIGUOS=2` respuestas ambiguas seguidas — abandona la solicitud vieja y reclasifica el mensaje actual de cero.
3. **Bloqueaba la Fase 6, resuelto — `motor_ejecucion.py` no tenía ninguna operación de escritura.** Se agregó `"actualizar"` (lista blanca de campos, solo `entities.attributes`, nunca otra tabla), con verificación de `capacidades.rol_minimo` antes de ejecutar cualquier acción.
4. **Bloqueaba la Fase 6, resuelto — decisión de modelado de `pedido` pendiente desde `docs/11`.** `laboratorio-tenants/ingesta.py`: `tenant_003/pedidos.csv` pasó de mapearse como evento a mapearse como entidad (`entity_type='pedido'`), porque la acción controlada necesita algo con estado mutable.

**Total de pruebas automatizadas al 2026-08-11 (misma tarde, tras estas 4 correcciones)**: 33 en `servicio-razonamiento/tests/` — 25 en `test_motor_ejecucion.py` (16 previas + 9 nuevas de `"actualizar"`: 4 de validación de estructura + 5 de ejecución) y 8 nuevas en `test_bucle_confirmacion.py` (3 de corte de bucle + 5 de `tiene_permiso`) — más 12 en `laboratorio-tenants/tests/` (10 previas + 2 nuevas: `pedido`-como-entidad y aterrizaje en `raw_ingestions`) = **45 en total, 45/45 pasando**. Sigue sin correr ninguna contra Postgres ni Claude reales.

**Pendiente real que solo se resuelve en el servidor (Daniel, Fase 3)**: la mitad de la corrección de observabilidad (B.2 de `docs/16`) que sí requiere tocar la UI de n8n — `/procesar` ya devuelve `intent`/`entity_id`/`tipo_tarea` a nivel superior de la respuesta, pero el nodo 11 real todavía no los guarda en `conversations`. Ver Fase 3 más abajo, ítem agregado explícitamente.

---

## Fase 2 — Validar contra una base de desarrollo (todavía no producción)

**Responsable: nosotros (local)** — no necesita a Daniel ni acceso al servidor, solo Docker en la máquina de quien la corra + una `ANTHROPIC_API_KEY` propia.

**Alcance — incluye**: levantar Postgres local, aplicar la migración ahí, probar los 4 escenarios llamando directo al servicio (sin WhatsApp todavía), gastar unas pocas llamadas reales a Claude para confirmar que el diseño de capacidades nuevas funciona con el modelo real (no solo simulado).
**Alcance — NO incluye**: nada de n8n, nada del servidor Contabo, nada de los 4 tenants de laboratorio (eso es Fase 5).

| Nivel | Qué | Cómo / dónde |
|---|---|---|
| **Integraciones** | Levantar un Postgres local (Docker, en la máquina de quien lo construya) con el `schema.sql` + la migración 002 nueva aplicada — datos de prueba, nunca datos reales de clientes. | Docker local, no el servidor Contabo |
| **Flujo** | Correr manualmente el escenario "nueva" completo contra esta base (sin pasar por WhatsApp/n8n todavía, llamando el endpoint directo con el servicio corriendo local: `uvicorn main:app --reload`):<br>`curl -X POST http://localhost:8000/procesar -H "Content-Type: application/json" -d '{"tenant_id":"<uuid-de-prueba>","vertical":"retail","user_phone":"573000000000","text":"¿cada cuánto vuelve un cliente?"}'`<br>Repetir el mismo `curl` (mismo `tenant_id`/`user_phone`) para simular la confirmación, con `"text":"sí"` — así se completa el ciclo de dos idas y vueltas. | `curl` contra el servicio corriendo local |
| **Datos** | Esto sí requiere `ANTHROPIC_API_KEY` real (consume crédito real, mínimo — unas pocas llamadas de prueba). | Variable de entorno local |
| **Prueba** | Repetir la misma pregunta una segunda vez y confirmar que reutiliza la capacidad ya creada en vez de rediseñarla (esto es lo que separa "funciona" de "funciona pero no reutiliza"). | Manual, comparando el `trace` de ambas respuestas |

---

## Fase 3 — Aplicar al servidor real, con respaldo

**Responsable: Daniel** (runbook completo y literal en `docs/15-runbook-servidor-daniel.md`) — o Sergio, si resuelve su propio acceso SSH antes de que llegue este punto.

**Alcance — incluye**: respaldo de la base real, aplicar la migración (schema nuevo), desplegar el código nuevo, verificar que las 5 capacidades del tenant real siguen dando los mismos resultados de siempre.
**Alcance — NO incluye**: probar la capacidad nueva de "solicitud nueva" con datos reales (eso es Fase 4, un paso después, para no mezclar "¿se rompió algo viejo?" con "¿funciona lo nuevo?" en la misma verificación).

| Nivel | Qué | Cómo / dónde |
|---|---|---|
| **Arquitectura/Infra** | Confirmar acceso SSH — pendiente para Sergio (ver conversación anterior sobre Vaultwarden/llave propia). Sin esto, esta fase la hace Daniel. | Servidor Contabo, `/opt/flow/` |
| **Datos** | `pg_dump --schema-only` de respaldo antes de nada — mismo patrón que ya documenta `BITACORA.md` para migraciones anteriores. | Servidor, `/opt/flow/backups/` |
| **Datos** | Aplicar la migración 002 (reescrita) **y la 003** (agregada 2026-08-11 tras la auditoría de `docs/16` — `pendiente_notificacion_admin`/`revisado_por`/`revisado_at` en `capacidades`, `intentos_ambiguos` en `solicitudes_pendientes`) en la misma ventana, una transacción cada una. | `psql` contra el servidor |
| **Aplicación** | Desplegar `main.py`/`motor_ejecucion.py`/`admin_cli.py` nuevos — `scp -i ~/.ssh/nymoflow_server -r servicio-razonamiento root@161.97.123.182:/opt/flow/` seguido de `ssh -i ~/.ssh/nymoflow_server root@161.97.123.182 "cd /opt/flow && docker compose up -d --build razonamiento"` (mismo proceso ya documentado en `servicio-razonamiento/README.md`). | Servidor |
| **[NUEVO] Integraciones** | Actualizar el nodo 11 de n8n (`Guardar conversación`) para que el `INSERT INTO conversations` agregue `trace`, `intent`, `entity_id`, `tipo_tarea` — `/procesar` ya los devuelve (`trace` completo, y `intent`/`entity_id`/`tipo_tarea` a nivel superior de la respuesta, agregados en la auditoría del 2026-08-11 justamente para que este mapeo sea directo). Sin esto, el golden set de la Fase 6 no tiene con qué medir. | n8n, nodo 11 — **único cambio de n8n en toda esta fase**, los nodos 1-4 siguen igual |
| **Prueba** | Repetir contra el servidor real las mismas verificaciones ya documentadas en `BITACORA.md` (ej. "artículo A": 3 unidades, inventario 40 → mismo resultado) — confirmar que las 5 capacidades migradas siguen respondiendo igual que antes de tocar nada. | WhatsApp real, tenant de prueba |
| **[NUEVO] Prueba** | Verificar que una conversación real deja `trace`/`intent`/`entity_id`/`tipo_tarea` en la fila de `conversations` — confirma que el cambio del nodo 11 quedó bien conectado antes de seguir a la Fase 4. | WhatsApp real, consulta directa a `conversations` |

---

## Fase 4 — Escenario "solicitud nueva" en producción real

**Responsable: Daniel** (mismo runbook, pasos 5-6) — necesita WhatsApp real contra el tenant real.

**Alcance — incluye**: una pregunta real que hoy no tiene capacidad, por WhatsApp real, contra el tenant real de prueba — de principio a fin, incluida la reutilización la segunda vez.
**Alcance — NO incluye**: acciones de escritura (Fase 6), ni los tenants de laboratorio (Fase 5) — esto es solo sobre el tenant real, para validar el mecanismo con el mínimo de variables posible.

| Nivel | Qué | Cómo / dónde |
|---|---|---|
| **Flujo** | Mandar por WhatsApp real una pregunta que hoy no tiene capacidad (ej. algo que no sea ninguna de las 5 actuales), confirmar, y verificar que el ciclo completo funciona: propuesta generada, ejecutada, respondida, capacidad guardada `en_observacion`. | WhatsApp real, tenant de prueba |
| **Prueba** | Repetir una pregunta parecida (otra redacción) y confirmar que reutiliza la capacidad recién creada sin volver a diseñarla — este es el punto que más nos costó definir en el diseño, es el que más vale la pena validar primero con datos reales. | WhatsApp real |
| **[NUEVO] Prueba — comportamiento del agente, prioridad alta desde el arranque** | Antes de dar la Fase 4 por buena, provocar a propósito los dos casos que más preocupan de un sistema que decide solo: (a) responder algo ambiguo dos veces seguidas a una confirmación y verificar que el sistema corta el bucle en vez de repetir la misma pregunta indefinidamente (`main.py::MAX_INTENTOS_AMBIGUOS`, corregido y con pruebas offline el 2026-08-11 — esto es la primera vez que se prueba con Claude/WhatsApp reales, no solo simulados); (b) confirmar que la capacidad que se auto-promovió aparece en `admin_cli.py listar_nuevas` y que `revisar <id> aprobar\|rechazar` funciona contra la base real. | WhatsApp real + `admin_cli.py` contra el servidor |
| **Verificar `admin_cli.py listar_nuevas`** | Cada capacidad nueva que se auto-promovió durante esta fase debe aparecer marcada `pendiente_notificacion_admin=true` — repasar al menos una manualmente (`revisar <id> aprobar`) para confirmar el flujo completo, no solo que la columna se llenó. | `admin_cli.py`, servidor real |

---

## Fase 5 — Laboratorio de 5 tenants

**Responsable: mixto** — el código (`generar_datos.py`, `ingesta.py`, `simular_dia.py`) y los datos ya están hechos, nosotros, local. **Cargarlos de verdad al servidor real es de Daniel** (crear las 4 filas de `tenants` de laboratorio, correr `ingesta.py` apuntando a Postgres real).

**Alcance — incluye**: cargar los 4 tenants sintéticos ya generados (`laboratorio-tenants/`) más el tenant real (5 en total), poblar `tenant_data_dictionary` para cada uno.
**Alcance — NO incluye**: probar capacidades nuevas sobre estos tenants todavía (eso empieza a pasar naturalmente en Fase 6, cuando se prueban golden sets y aislamiento) — Fase 5 es solo "que los datos entren bien".

**Actualización (2026-08-11, adelantado)**: `laboratorio-tenants/ingesta.py` ya soporta dos caminos, no solo el mapeo escrito a mano:
1. **Mapeo conocido** (`MAPEOS`, los 4 tenants de laboratorio) — sin costo de API, ya verificado con pruebas (`tests/test_ingesta.py`).
2. **Mapeo automático** (`proponer_mapeo()`) — para un archivo sin mapeo conocido, Sonnet mira las columnas y una muestra de filas y propone uno, con el mismo patrón de "propone, se valida la estructura, nunca se aplica en silencio" que `generar_propuesta_capacidad`. Los campos que vienen de un mapeo automático quedan en `tenant_data_dictionary` con `status='sugerido'` (no `'confirmado'`) hasta que alguien lo revise. Esto es lo que hace que un cliente nuevo no dependa de que un desarrollador le escriba el mapeo a mano — necesario para que esto escale más allá de los 4 tenants de laboratorio.

**Dónde viven los archivos**: se descartó montar un bucket/object storage (S3, MinIO) para el piloto — es infraestructura de más para el volumen actual. Carpeta por tenant en el servidor (`/opt/flow/uploads/<tenant_id>/`), subida manual por ahora (`scp`); un bucket real solo tendría sentido cuando exista un canal automático de verdad (documento por WhatsApp, Drive) que lo alimente solo.

**Pendiente real**: `proponer_mapeo()` nunca se probó contra la API real de Claude (consume crédito, no se corrió en esta sesión) — solo `validar_mapeo_estructura()` (la parte pura) tiene pruebas. Antes de confiar en el mapeo automático con un archivo real, correrlo en la Fase 2.

| Nivel | Qué | Cómo / dónde | Estado |
|---|---|---|---|
| **Datos** | Generar datos sintéticos coherentes para `tenant_002`...`tenant_005` (volumen moderado, distintas estructuras/fuentes). | `laboratorio-tenants/generar_datos.py` | ✅ Hecho, corrido y verificado |
| **Integraciones** | Conector genérico CSV/XLSX → `raw_ingestions` (Bronze, agregado 2026-08-11) → `entities`/`events` → `tenant_data_dictionary`, con mapeo manual o automático (Sonnet). | `laboratorio-tenants/ingesta.py` | ✅ Escrito, 10 pruebas de la parte pura — **sin probar contra Postgres/Claude reales** |
| **Datos** | **Corregir el modelo de `pedido`**: mapeado como evento (`tenant_003`), pero la acción controlada de Fase 6 (cambiar prioridad) necesita que sea entidad — ver `docs/11` sección 5.1. | `laboratorio-tenants/ingesta.py`, mapeo de `tenant_003` | ✅ **Corregido 2026-08-11** — `pedido` ahora es `entity_type='pedido'`, con prueba automatizada. Ya no bloquea la Fase 6. |
| **Datos** | Crear las filas de `tenants` para los 4 de laboratorio y correr `ingesta.py` contra Postgres real. | Servidor — **Daniel** | ⏳ Pendiente (Fase 3-4 primero) |
| **Prueba** | Confirmar aislamiento básico: cada tenant solo ve sus propios datos/capacidades. | Consultas directas + pruebas automatizadas de aislamiento | ⏳ Pendiente (Fase 6) |

---

## Fase 6 — Alimentación diaria, golden set, acción controlada

**Responsable: mixto** — `simular_dia.py` ya está hecho (nosotros, local). Escribir el golden set lo hacemos nosotros; **correrlo contra el servidor real, y probar la acción de escritura contra datos reales, es de Daniel** (necesita Postgres real; la decisión de modelo de `pedido` y la operación `"actualizar"` del motor ya están resueltas y escritas — ver la auditoría del 2026-08-11 arriba — lo que falta acá es aplicarlo y probarlo contra infraestructura real, no diseñarlo).

**Alcance — incluye**: simular varios días de datos nuevos llegando, un conjunto de preguntas con respuesta esperada corriendo como prueba automática, una sola acción de escritura real (cambiar prioridad de un pedido) con permisos, y pruebas explícitas de que un tenant nunca ve datos de otro.
**Alcance — NO incluye**: cualquier acción sobre un sistema externo real (todo queda dentro de nuestra propia base de datos), y no se construyen más acciones que esa una — es para probar el patrón, no para cubrir todos los casos de uso de acciones.

| Nivel | Qué | Cómo / dónde |
|---|---|---|
| **Flujo** | `simular_dia.py` — comprime N días de evolución de datos en una corrida. | Script local, apunta al servidor de prueba |
| **Flujo** | Automatizar la cadena `simular_dia.py` → `ingesta.py` corriendo sola cada día (idea de sesión 2026-08-11) — para poder preguntar "qué pasó" y tener una respuesta real, no solo archivos locales creciendo. Necesita una base de datos real a la cual apuntar (mínimo la de desarrollo de la Fase 2) antes de tener sentido armarla. | Job programado (`schedule`), pendiente de configurar cuando exista destino |
| **Flujo** | Golden set por tenant — mensajes con resultado esperado (intención, parámetros, capacidad), corrido como regresión automatizada. **Depende de que el nodo 11 de n8n ya esté guardando `trace`/`intent` (Fase 3)** — sin eso no hay contra qué comparar el resultado esperado. | `pytest`, nuevo archivo |
| **Flujo** | Al menos una acción controlada (`tipo_ejecucion='accion'`, cambiar `attributes.prioridad` de un pedido en `tenant_003`) — el motor y la verificación de `rol_minimo` ya están escritos (`motor_ejecucion.py` operación `"actualizar"`, corregido 2026-08-11); lo que falta es crear la capacidad real (fila en `capacidades`, `origen='humano'`, igual que las 5 originales de retail) y probarla contra Postgres/WhatsApp reales. | Nueva capacidad (seed manual, no generada por Sonnet — ver `docs/16` sección C.4) contra `tenant_003` ya cargado |
| **Prueba** | Casos de error deliberados: pedir algo ambiguo, intentar confundir tenants, verificar que el sistema no inventa números cuando falta un dato. | Golden set + pruebas manuales dirigidas |

---

## Resumen de dependencias (qué bloquea qué)

```
Fase 0 (acuerdo con Daniel) ──┐
                               ├──> Fase 3 (servidor real) ──> Fase 4 ──> Fase 5 ──> Fase 6
Fase 1 (código local) ──> Fase 2 (dev/staging) ──┘
```

Fase 0 y Fase 1-2 pueden correr en paralelo. Nada de Fase 3 en adelante empieza sin: (a) Daniel al tanto, (b) Fase 1-2 validadas sin servidor, (c) acceso SSH resuelto.