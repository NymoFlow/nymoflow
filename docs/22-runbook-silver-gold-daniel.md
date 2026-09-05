# Runbook — Silver → Gold, capacidades y perfil del cliente (para quien tenga acceso SSH)

> Complementa `docs/21-etapa-silver-gold.md` (ahí está el qué y el por qué). Depende de que `docs/20-runbook-bronze-silver-daniel.md` esté aplicado primero.

**Contexto rápido, por si no lo tienes**: el servidor real hoy tiene 5 capacidades que ya funcionan de verdad contra WhatsApp, pero en el formato viejo (`catalogo_formulas`, en la base única `nymoflow`) — la migración que las iba a modernizar (`migraciones/002_capacidades.sql`) nunca llegó a correr contra el servidor real (`BITACORA.md` Etapa 08). Este runbook no depende de que 002 haya corrido: `migraciones/008` inserta las 5 capacidades directo en la estructura nueva, con el mismo `plan_ejecucion` que ya está probado — no se reinventa la lógica de cálculo, solo cambia dónde vive.

---

## Paso 1 — Aplicar `migraciones/008_capacidades_gold.sql`

```bash
scp -i ~/.ssh/nymoflow_server migraciones/008_capacidades_gold.sql root@161.97.123.182:/opt/flow/
ssh -i ~/.ssh/nymoflow_server root@161.97.123.182
```

Antes de correrla, reemplazar `<uuid-tienda-de-prueba>` (aparece 5 veces, una por capacidad) por el UUID real guardado en `docs/18` paso 2:

```bash
sed -i "s/<uuid-tienda-de-prueba>/$(docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow_core -t -c "SELECT id FROM compartido.tenants WHERE slug='tienda_prueba'" | tr -d ' ')/g" /opt/flow/008_capacidades_gold.sql
```

```bash
docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow_core -f /opt/flow/008_capacidades_gold.sql
docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow_gold  -f /opt/flow/008_capacidades_gold.sql
```

El archivo trae las 2 secciones juntas, separadas por `-- ==========` — cada corrida solo ejecuta la que le corresponde.

**No se toca la `catalogo_formulas` vieja de `nymoflow`** — sigue respondiendo por WhatsApp mientras se valida esto. El corte real (nodo 4 de n8n apuntando a la nueva base) es el mismo paso 8 de `docs/18`, no antes.

**Verificar**: `SELECT nombre_tecnico, status FROM tienda_prueba.capacidades;` en `nymoflow_core` debe devolver las 5 (`reporte_ventas`, `estado_inventario`, `producto_mas_vendido`, `rotacion_inventario`, `margen_producto`), todas `activa`. `\dt tienda_prueba.*` en `nymoflow_gold` debe listar `resultados`, vacía.

---

## Paso 2 — Registrar identidad y objetivos de Tienda de Prueba (onboarding)

Manual, con lo que ya se sabe del cliente de prueba — no espera a ningún análisis automático:

```bash
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow_core -c "
INSERT INTO tienda_prueba.perfil_observaciones (observacion, origen, status) VALUES
  ('{\"tipo\":\"identidad_negocio\",\"ciudad\":\"<completar>\",\"vertical\":\"retail\",\"que_vende\":\"<completar>\"}', 'manual', 'confirmada'),
  ('{\"tipo\":\"objetivo_negocio\",\"plazo\":\"corto\",\"detalle\":\"<completar, ej. reducir quiebres de inventario>\"}', 'manual', 'confirmada');
"
```

**Verificar**: `SELECT observacion FROM tienda_prueba.perfil_observaciones;` en `nymoflow_core` debe mostrar las 2 filas.

---

## Paso 3 — Endpoint `POST /recalcular` en `servicio-razonamiento`

**Esto es desarrollo de código, no un comando de servidor.**

Reutiliza `motor_ejecucion.py` — no se reescribe la lógica de cálculo. Recibe `{tenant_id, entity_id, event_type}` desde `servicio-normalizacion` (`docs/19`/`20`, apenas termina de escribir en Silver), busca qué capacidades activas de ese tenant dependen de ese tipo de dato (comparar contra `datos_requeridos` de cada capacidad), y por cada una:

1. Corre `ejecutar_plan()` (ya existe).
2. Escribe el resultado en `nymoflow_gold.<cliente>.resultados` — `INSERT ... ON CONFLICT (tenant_id, capacidad_id, parametros_usados, (COALESCE(entity_id, '00000000-0000-0000-0000-000000000000'::uuid))) DO UPDATE`, con `generado_por='evento_silver'`. **Ojo**: el `ON CONFLICT` tiene que calzar exacto con la expresión del índice único de `migraciones/008` (`idx_resultados_unico`, con el mismo `COALESCE`) — un `ON CONFLICT (tenant_id, capacidad_id, parametros_usados, entity_id)` a secas, sin el `COALESCE`, no matchea ese índice y Postgres lo rechaza.
3. Escribe una fila en `nymoflow_core.<cliente>.capacidad_ejecuciones` — `disparado_por='evento_silver'`, `duracion_ms` medido, `error` si algo falló (y en ese caso el paso 2 no se hace, no se guarda un resultado a medias).

Nunca recalcula todo el negocio del cliente por un dato suelto — solo lo que depende de lo que cambió.

---

## Paso 4 — Endpoint `POST /perfil/analizar` en `servicio-razonamiento`

**Esto es desarrollo de código.**

Disparado una vez al día por tenant vía n8n. Dos partes, no una:

1. **Patrones** (ya bocetado): junta un resumen de entidades/eventos recientes de Silver + lo ya `confirmada` en `perfil_observaciones`, se lo manda a Claude, guarda la respuesta como fila nueva con `observacion->>'tipo'='patron_observado'`, `status='propuesta'`.
2. **Propuesta proactiva de capacidad** (encadenada, mismo endpoint): si hay observaciones `confirmada` nuevas desde la última corrida (de cualquier tipo — identidad, objetivo o patrón), llama a `generar_propuesta_capacidad` (ya existe) usando esas observaciones como contexto adicional al mensaje. Guarda en `capacidades_propuestas` con `origen_propuesta='analisis_proactivo_admin'`, `status='pendiente_revision'` — nunca se activa sola.

---

## Paso 5 — Validar `parametros_schema` de verdad

Hoy existe la columna pero nada la valida (`docs/16` B.6) — el vocabulario real es una constante fija en Python (`PERIODOS_VALIDOS`). Tarea de código: que la clasificación de una pregunta extraiga los parámetros según lo que declare `parametros_schema` de la capacidad que matcheó, no contra una constante fija. Bloqueante real para que las capacidades varíen de verdad por parámetro — sin esto, `parametros_schema` es decorativo.

---

## Paso 6 — `ejemplos_solicitudes`, wiring pendiente

La columna existe en `capacidades` desde el diseño original pero ningún código la llena (`docs/11` sección 4). Tarea de código: cuando se confirma una capacidad nueva (manual o por `generar_propuesta_capacidad`), agregar el mensaje original que la disparó a `ejemplos_solicitudes`; cada vez que una solicitud matchea una capacidad existente con una redacción distinta a las ya guardadas, agregarla también (tope razonable, ej. 10 ejemplos, para no crecer sin límite).

---

## Paso 7 — Workflows de n8n: perfil diario y poda semanal de Gold

**Perfil diario**: un workflow con "Schedule Trigger" (una vez al día) que llama a `POST /perfil/analizar` por cada tenant activo — mismo patrón que cualquier otro Schedule Trigger ya usado en el proyecto.

**Poda semanal de `resultados`**: workflow nuevo, Schedule Trigger semanal, que por cada esquema de cliente en `nymoflow_gold` corre:

```sql
DELETE FROM tienda_prueba.resultados
WHERE COALESCE(ultima_consulta_at, generado_at) < now() - INTERVAL '90 days'  -- umbral inicial, ajustar con datos reales de uso
  AND generado_por = 'bajo_demanda';                    -- nunca borra lo que se mantiene por evento_silver/schedule
```

**Ojo con `COALESCE(ultima_consulta_at, generado_at)`, no usar `ultima_consulta_at` solo**: esa columna es `NULL` hasta la primera lectura — `ultima_consulta_at < ...` sobre `NULL` no da `TRUE`, da `NULL`, así que una fila que se calculó una vez y **nunca** se volvió a consultar (el caso más claro de "nadie la pide") nunca se borraría con la condición ingenua.

El umbral de 90 días es un punto de partida, no un número validado — se ajusta cuando haya datos reales de cuánto se reconsulta cada capacidad.

**Verificar** (ambos): revisar el historial de ejecuciones de n8n al día siguiente de activarlos — mismo criterio de monitoreo que `docs/19` sección 7.

---

## Si algo falla en cualquier paso

El paso 1 es el único con SQL real y datos de producción de por medio (las 5 capacidades reales) — por eso el paso 1 explícitamente no toca la `catalogo_formulas` vieja, para poder comparar ambas antes de cortar. Los pasos 2 y 7 son SQL/configuración reversible. Los pasos 3-6 son desarrollo — si algo no cuadra con lo que ya existe en `motor_ejecucion.py`/`main.py`, pausar y revisar contra `docs/12-flujos-tecnicos-detallados.md` antes de improvisar.
