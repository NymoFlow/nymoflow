# Etapa 3: Silver → Gold — capacidades y el perfil del cliente

> Documento interno. No usar este lenguaje frente al cliente — ver `reglas-de-escritura.md`.
>
> Alcance: cómo se llega a saber quién es un cliente, cómo se crean las capacidades (manuales y asistidas por IA), cómo su ejecución llena Gold con procedencia clara, y cómo se mantiene Gold sano con el tiempo. **Depende de que `docs/19`/`20` (Bronze→Silver) estén aplicados** — un dato tiene que poder llegar limpio a Silver antes de que tenga sentido calcular nada de acá. Lo que pasa después con esos datos (el agente que responde al cliente por WhatsApp, cómo clasifica una pregunta) es `docs/11`-`13` y la Etapa 4, no este documento.

## Objetivo

Convertir los datos ya limpios de Silver en respuestas de negocio concretas — Gold — y en el conocimiento de quién es cada cliente y qué quiere, que es lo que hace que esas respuestas tengan sentido para ese negocio en particular.

## 1. El orden importa: primero se sabe quién es el cliente, después se crean capacidades

No son dos ramas paralelas que arrancan del mismo lugar — hay una dependencia real:

```
Onboarding del cliente (manual, sección 2) ──┐
                                              ▼
                          Perfil del cliente (nymoflow_core.<cliente>.perfil_observaciones)
                          identidad + objetivos (desde onboarding) + patrones (desde Silver, diario) ◄── Silver (normalizado)
   │
   │  informa
   ▼
Capacidades (nymoflow_core.<cliente>.capacidades) — ya construido, docs/11
   plan propio por capacidad, origen manual o asistido por IA
   │
   │  se ejecuta (motor_ejecucion.py)
   ▼
Gold (nymoflow_gold.<cliente>.resultados)
   el número/resultado + de qué capacidad salió, con qué parámetros, cuándo
```

Por qué el orden importa: no se puede proponer de forma sensata "esta capacidad le sirve a este cliente" sin saber antes qué tipo de negocio es. Un hotel necesita ocupación diaria; una tienda de barrio necesita rotación de inventario — la misma pregunta genérica ("dame un resumen") no arma la misma capacidad para los dos. Por eso el perfil no es opcional ni paralelo: es el primer paso real de esta etapa.

## 2. El perfil del cliente — se amplía, no se duplica

`perfil_observaciones` ya estaba bocetado (versión anterior de este documento), pero solo para *patrones inferidos de los datos* ("vende más los fines de semana"). Lo que hace falta ahora es más amplio: identidad del negocio y sus objetivos declarados — y eso llega **primero**, no como resultado de analizar Silver con el tiempo.

**No se crea una tabla nueva** — la tabla ya tiene la forma correcta (`observacion JSONB`, con revisión y sin sobreescribir), solo se documenta un vocabulario más amplio para el campo `tipo` dentro del JSONB:

```sql
-- Sin cambios de schema respecto al boceto anterior — mismo CREATE TABLE.
-- Lo que cambia es qué valores puede tener observacion->>'tipo':
--   'identidad_negocio'  -- ej. {"tipo":"identidad_negocio","ciudad":"Medellín","vertical":"retail","empleados_aprox":5,"que_vende":"abarrotes"}
--   'objetivo_negocio'   -- ej. {"tipo":"objetivo_negocio","plazo":"corto","detalle":"reducir quiebres de inventario"}
--   'patron_observado'   -- el uso original, ej. {"tipo":"patron_observado","detalle":"vende más los fines de semana"}
CREATE TABLE perfil_observaciones (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  observacion JSONB NOT NULL,
  origen TEXT NOT NULL,              -- 'agente' | 'manual'
  confianza NUMERIC,
  status TEXT NOT NULL DEFAULT 'propuesta',  -- 'propuesta' | 'confirmada' | 'descartada'
  created_at TIMESTAMPTZ DEFAULT now()
);
```

**Cómo se llena cada tipo**:
- `identidad_negocio` / `objetivo_negocio` — al arrancar con un cliente (onboarding), no esperan al análisis diario. Versión simple para empezar: quien hace el onboarding (Sergio/Daniel) los registra a mano, a partir de lo que el cliente ya contó — `origen='manual'`, `status='confirmada'` directo, no necesita revisión porque ya lo dijo el cliente. **Asistencia de IA, opcional y no bloqueante**: un agente puede proponer objetivos/indicadores típicos del rubro a partir de la identidad ya registrada (ej. "para un hotel, esto suele importar: ocupación diaria, tarifa promedio") — queda como `origen='agente'`, `status='propuesta'`, alguien lo confirma o descarta igual que cualquier propuesta de este sistema. **Investigación en internet en vivo (lo que pediste de "que la IA investigue")** queda fuera de esta primera versión — hoy ningún servicio del repo tiene esa capacidad conectada; se agrega cuando haga falta de verdad, no antes (ver "Qué falta").
- `patron_observado` — sigue igual que el boceto original: `POST /perfil/analizar`, disparado una vez al día por tenant vía n8n, analiza Silver + lo ya `confirmada`.

**Por qué esto no es sobre-ingeniería**: es la misma tabla, la misma mecánica de confirmación, un campo que ya era JSONB libre — no se agrega infraestructura nueva para cubrir el pedido, solo se documenta un uso más amplio del que ya existía.

## 3. Capacidades — ya construido, no se rediseña

No es un concepto nuevo — es exactamente lo que `docs/11`-`13` ya construyeron y probaron (45 pruebas, `BITACORA.md`). La estructura que pediste ya existe, campo por campo:

| Lo pedido | Ya existe como (`docs/11` sección 5) |
|---|---|
| nombre | `nombre_tecnico` |
| resumen (para que el modelo clasifique rápido) | `descripcion_para_clasificar` |
| descripción (completa, legible) | `descripcion_canonica` |
| receta / código que la ejecuta | `plan_ejecucion` JSONB — interpretado por `motor_ejecucion.py`, la IA nunca escribe SQL directo |
| parámetros y sus tipos | `parametros_schema` |
| keywords | `ejemplos_solicitudes TEXT[]` (columna ya existe; ningún código la llena todavía — hueco de wiring, no de diseño, ver `docs/11` sección 4) |
| se prueba antes de darla por buena | `status='en_observacion'` (recién creada) → `'activa'` (madura) — ya existe en `docs/11`, es justo el "se va a tener que probar" que pediste |
| separada por cliente | `tenant_id NOT NULL`, siempre — **nunca compartida entre tenants del mismo rubro** |

**Dónde vive cada tabla de `nymoflow_core`** (compartido vs. por cliente) — ver sección 8, ya actualizada con el movimiento de `tenant_users` a `compartido` (`migraciones/008`, 2026-09-03).

**Corrección respecto a la versión anterior de este documento**: acá decía que `capacidades` vivía en `nymoflow_core.compartido`, compartida entre tenants del mismo rubro. Eso contradice tanto la arquitectura ya dictada como la propia tabla de `docs/11` (`tenant_id NOT NULL REFERENCES tenants(id)`, con el comentario explícito "nunca compartida entre tenants"). Era un boceto viejo que quedó desalineado — corregido: **`capacidades` vive en `nymoflow_core.<cliente>`**, como el resto de las tablas por cliente (`source_mappings`, `tenant_data_dictionary`, `perfil_observaciones`). Lo único que sí se comparte entre tenants del mismo rubro es `catalogo_formulas` (si se retoma esa idea más adelante) — nunca `capacidades`.

**Dos orígenes, sin cambios respecto a `docs/11`**:
- **Manual** — un desarrollador la carga directo (`origen='humano'`).
- **Asistida por IA** — reactiva (el cliente pregunta algo nuevo, `generar_propuesta_capacidad`, ya existe — Etapa 4) o proactiva (nueva acá: el agente de perfil, con las observaciones confirmadas de la sección 2 como contexto, sugiere una capacidad antes de que el cliente la pida).

## 4. Ejecución — cómo se llena Gold, con procedencia

`motor_ejecucion.py` ya calcula siempre desde el dato más fino que existe en Silver (`events`, con fecha real) usando `GROUP BY`/`date_trunc` — nunca guarda una copia "por día" y otra "por mes" por separado (revisado en el código real: `_paso_serie_temporal` recibe la granularidad como parámetro, no como tabla distinta). **Esto ya resuelve la preocupación de no duplicar datos por cada nivel de agrupación** — pedir otro período es cambiar un parámetro de la misma consulta, no mantener una tabla nueva.

Lo que sí es nuevo: Gold pasa de "se calcula al vuelo cada vez que el cliente pregunta" a también **guardar el resultado con quién/cómo/cuándo lo generó**, para que el agente que responde (Etapa 4) sepa con qué está interactuando antes de usarlo.

**Tabla única, genérica — igual que `indicadores` en Silver (`docs/19` sección 4), mismo criterio: una tabla por cliente, no una tabla nueva por cada capacidad que se cree.**

```sql
CREATE TABLE <esquema_cliente>.resultados (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  capacidad_id UUID NOT NULL,          -- de nymoflow_core -- sin FK real, bases distintas, igual que ya pasa con tenant_id (docs/18 paso 2)
  parametros_usados JSONB,             -- con qué parámetros se calculó esta fila (periodo, entidad, dimensión...)
  entity_id UUID,                      -- si el resultado es por entidad puntual (ej. este producto); NULL si es del negocio completo
  resultado JSONB NOT NULL,            -- el valor calculado -- un número, una serie, un ranking, lo que la capacidad devuelva
  generado_por TEXT NOT NULL,          -- 'evento_silver' | 'schedule' | 'bajo_demanda'
  generado_at TIMESTAMPTZ DEFAULT now(),
  ultima_consulta_at TIMESTAMPTZ,
  veces_consultado INT NOT NULL DEFAULT 0
);
-- Índice único por expresión, no UNIQUE simple sobre entity_id -- ver
-- nota debajo y migraciones/009.
CREATE UNIQUE INDEX idx_resultados_unico ON <esquema_cliente>.resultados (
  tenant_id, capacidad_id, parametros_usados,
  COALESCE(entity_id, '00000000-0000-0000-0000-000000000000'::uuid)
);
```

**Por qué el índice es por expresión y no un `UNIQUE` simple**: en Postgres, `NULL` nunca es igual a otro `NULL` para un índice único — con un `UNIQUE` normal sobre `entity_id`, las capacidades sin dimensión de entidad (ej. `reporte_ventas`, que responde por el negocio completo) se duplicarían en cada recálculo en vez de actualizarse, justo la acumulación redundante que se quería evitar (bug real, encontrado en auditoría 2026-08-25 — mismo defecto y mismo arreglo que `indicadores` en `docs/19`).

`generado_por` responde "cómo se creó": `evento_silver` (recalculada porque llegó un dato nuevo), `schedule` (recalculada por horario), `bajo_demanda` (el cliente preguntó algo que no estaba cacheado y se calculó ahí mismo). `capacidad_id` responde "para qué" — es la propia capacidad la que ya declara su objetivo (`descripcion_canonica`). Cuando el agente de Etapa 4 lee una fila de acá, sabe exactamente de dónde salió sin tener que adivinar.

**Quién actualiza `ultima_consulta_at`/`veces_consultado`**: el propio paso de lectura, en Etapa 4 — un `UPDATE` liviano junto al `SELECT`, no una tarea aparte.

## 5. Herramienta, dónde, quién, cuándo

| Pieza | Herramienta | Dónde corre | Quién lo dispara | Cuándo |
|---|---|---|---|---|
| Identidad/objetivos del cliente (sección 2) | Registro manual (Sergio/Daniel) + propuesta opcional de IA sobre indicadores típicos del rubro | — / `servicio-razonamiento` | Onboarding | Una vez al iniciar con el cliente, se puede actualizar después |
| Patrones observados (sección 2) | `POST /perfil/analizar` (ya bocetado) | `servicio-razonamiento` | n8n, Schedule Trigger | Diario, por tenant |
| Capacidad nueva — proactiva | Encadenado al endpoint de arriba, usa `generar_propuesta_capacidad` (ya existe) con el perfil confirmado como contexto | `servicio-razonamiento` | El propio endpoint de perfil, si hay observaciones nuevas | Justo después de actualizar el perfil, mismo disparo diario |
| Capacidad nueva — reactiva | `generar_propuesta_capacidad` (ya existe) | `servicio-razonamiento` | Cliente pregunta algo nuevo | Por evento — Etapa 4, no acá |
| Ejecución / mantenimiento de Gold | `POST /recalcular` (ya bocetado), reutiliza `motor_ejecucion.py` | `servicio-razonamiento` | El servicio de normalización (`docs/19`/`20`), apenas termina de escribir en Silver | Inmediato, por evento — nunca cron |
| Log de ejecución (sección 6) | Se escribe desde el mismo `motor_ejecucion.py`, cada corrida | `servicio-razonamiento` | Cada ejecución, cualquier origen | Por evento |
| Monitoreo de consumo y poda de Gold (sección 6) | Workflow n8n nuevo | n8n + `servicio-razonamiento` | n8n, Schedule Trigger | Semanal (cadencia a ajustar con datos reales) |

**Por qué dentro de `servicio-razonamiento` y no en `servicio-normalizacion`**: ya tiene `motor_ejecucion.py` y la conexión a Claude con contexto de negocio — no se duplica eso en el servicio de `docs/19`.

## 6. Log de ejecución y poda de Gold — las dos cosas nuevas de monitoreo que pediste

**Log de ejecución** — nueva tabla, `nymoflow_core.<cliente>.capacidad_ejecuciones`:

```sql
CREATE TABLE capacidad_ejecuciones (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  capacidad_id UUID NOT NULL,
  disparado_por TEXT NOT NULL,   -- 'evento_silver' | 'schedule' | 'cliente'
  parametros JSONB,
  duracion_ms INT,
  filas_resultado INT,
  error TEXT,                     -- NULL si salió bien
  created_at TIMESTAMPTZ DEFAULT now()
);
```

Cada corrida de `motor_ejecucion.py` (venga de `/recalcular`, de un schedule, o de una pregunta directa del cliente) escribe una fila acá — qué capacidad, por qué se disparó, cuánto tardó, si falló y por qué. Responde exactamente lo que pediste: "qué capacidades ejecutó, cuándo".

**Poda de Gold** — un workflow n8n, semanal: busca en `resultados` (sección 4) las filas con `ultima_consulta_at` más viejo que un umbral (a definir con datos reales de uso, no un número inventado ahora) **y** cuya capacidad no esté en modo de recálculo continuo (`generado_por` mayormente `evento_silver`/`schedule` es señal de que sigue siendo relevante, no se borra aunque nadie la haya *leído* — se borra solo la que nadie pide y tampoco se mantiene sola). Las borra. No es más complejo que eso — no hace falta un sistema de retención sofisticado para el tamaño actual del piloto.

## 7. Manejo de errores, monitoreo y seguridad

| Dónde puede fallar | Qué pasa |
|---|---|
| Silver→Gold (`/recalcular`, fire-and-forget) | Queda registrado en `capacidad_ejecuciones` con el `error`; un chequeo diario (n8n) compara `generado_at` contra la última escritura en Silver — si Gold quedó más viejo de lo esperado, se detecta sin depender de que alguien pregunte primero |
| Perfil / propuesta proactiva | Si falla, se reintenta al día siguiente — menor riesgo, no es lo que responde al cliente en el momento |

Seguridad: mismo criterio que `docs/19` secciones 7-8 (historial de n8n + logs por `docker logs`, alerta diaria vía WhatsApp admin, credenciales en `.env`/Vaultwarden) — no se repite el diseño acá, se reutiliza el mismo.

## 8. Estructura completa de `nymoflow_core`, actualizada

**`compartido`** (entre todos los tenants, sin datos de negocio de ninguno):
- `tenants` — registro de todos los clientes
- `tenant_users` — directorio de quién puede escribir y de qué cliente es cada uno (movido acá 2026-09-03, `migraciones/008` — un solo número de WhatsApp compartido para todos los clientes, se identifica el tenant por el teléfono de quien escribe; no es dato de negocio sensible, es routing, mismo criterio que `tenants`)

**`<cliente>`** (uno por cliente, nunca cruzado — **`capacidades` vive acá, no en `compartido`, ver sección 3**):
- `tenant_integrations`, `source_mappings`, `tenant_data_dictionary`, `conversations`, `solicitudes_pendientes` (`docs/17`/`18`) — estas sí son específicas de cada cliente (credenciales de sus integraciones, su propio historial de conversación), a diferencia de `tenant_users`
- `perfil_observaciones` — identidad, objetivos y patrones del cliente (sección 2)
- `capacidades`, `capacidades_propuestas` (`docs/11`, nunca en `compartido`)
- `capacidad_ejecuciones` — log de ejecución (sección 6)

## 9. Qué falta para cerrar esta etapa

- [ ] Aplicar `migraciones/009_capacidades_gold.sql` (renumerada de 008 el 2026-09-05, `008` ya tomado por `008_tenant_users_compartido.sql`) — crea `capacidades` (con las 5 reales del piloto ya cargadas, mismo `plan_ejecucion` que corre hoy), `capacidades_propuestas`, `perfil_observaciones`, `capacidad_ejecuciones` (`nymoflow_core.tienda_prueba`) y `resultados` (`nymoflow_gold.tienda_prueba`) — ver `docs/22` paso 1
- [ ] Endpoint `POST /recalcular` en `servicio-razonamiento` — coordinación con quien trabaje `docs/11`-`13`, toca `motor_ejecucion.py` directo; agregar la escritura en `capacidad_ejecuciones` y en `resultados` (con procedencia) como parte de este endpoint
- [ ] Endpoint `POST /perfil/analizar` en `servicio-razonamiento`
- [ ] Proceso de onboarding (manual, sección 2) para registrar identidad/objetivos de un cliente nuevo — hoy no existe ni siquiera como formulario informal
- [ ] Implementar de verdad `parametros_schema` (hoy decorativo, `docs/16` B.6) — bloqueante real para que las capacidades varíen de verdad por parámetro
- [ ] Workflow de n8n con Schedule Trigger diario para `/perfil/analizar`, y otro semanal para la poda de `resultados` (sección 6)
- [ ] `ejemplos_solicitudes` — columna ya existe en `capacidades`, ningún código la llena todavía (`docs/11` sección 4)

**Fuera de alcance a propósito, no es un olvido**: investigación en internet en vivo para proponer identidad/objetivos (sección 2) — se agrega cuando haya evidencia de que hace falta, no antes; hoy ningún servicio del repo tiene esa capacidad conectada.

## Siguiente etapa

Etapa 4 (consumo, cara al cliente) — cómo el agente clasifica una pregunta contra las capacidades existentes, decide si ejecutar/reutilizar/crear una nueva, y responde por el canal correspondiente. Ya construido y probado en gran parte (`docs/11`-`13`, `docs/06` sección 9) — no es un documento nuevo, es el mismo servicio de razonamiento que esta etapa ya usa.
