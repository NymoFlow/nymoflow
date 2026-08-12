# Runbook — aplicar y probar en el servidor real (para quien tenga acceso SSH)

> Complementa `docs/13-plan-de-trabajo-mvp.md` Fase 3, 4 y 5. Ahí está el "qué y por qué" con más contexto; esto es la secuencia literal de comandos, en orden, con qué mirar después de cada uno para saber si salió bien antes de seguir al siguiente. No sigas al paso siguiente si el "verificar" de un paso no da lo esperado — pará ahí y revisá qué pasó. **Todo lo que se construyó local en esta sesión (`servicio-razonamiento/`, `laboratorio-tenants/`) no sirve de nada hasta que se ejecuta acá, contra el servidor real — este documento es el puente entre "está escrito" y "está funcionando".**

**Antes de empezar**: todo el código de este runbook (`main.py`, `motor_ejecucion.py`, `admin_cli.py`, `ingesta.py`, `migraciones/002_capacidades.sql`) está escrito, probado localmente (24 pruebas automáticas) y auditado — pero **nunca corrió contra este servidor ni contra Postgres real**. Es la primera vez. Por eso el paso 1 es respaldo antes que nada.

---

## Paso 1 — Respaldo de la base real

```bash
ssh -i ~/.ssh/nymoflow_server root@161.97.123.182
docker exec flow-postgres-1 pg_dump -U n8n_flow --schema-only nymoflow > /opt/flow/backups/nymoflow_schema_$(date +%Y%m%d).sql
```

**Verificar**: el archivo se creó y no está vacío — `ls -lh /opt/flow/backups/nymoflow_schema_*.sql` (debería pesar varios KB, no 0).

**Si algo sale mal acá**: no sigas. Sin respaldo, no hay paso 2.

---

## Paso 2 — Aplicar la migración

```bash
# Desde tu máquina local, con el repo actualizado (git pull primero):
scp -i ~/.ssh/nymoflow_server migraciones/002_capacidades.sql root@161.97.123.182:/opt/flow/

ssh -i ~/.ssh/nymoflow_server root@161.97.123.182
docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow < /opt/flow/002_capacidades.sql
```

**Verificar**: el archivo termina con un bloque `DO $$ ... RAISE EXCEPTION ...` que revienta solo si algo quedó mal — si el comando de arriba no imprime ningún `ERROR`, pasó la verificación interna. Confirmá también a mano:

```sql
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow -c "SELECT nombre_tecnico, tenant_id, status FROM capacidades;"
```

Deberías ver las 5 filas de siempre (`reporte_ventas`, `rotacion_inventario`, `producto_mas_vendido`, `estado_inventario`, `margen_producto`), todas con el mismo `tenant_id` (el de "Tienda de Prueba") y `status='activa'`.

**Si algo sale mal acá**: la migración corre en una sola transacción (`BEGIN`/`COMMIT`) — si falló, no debería haber quedado nada a medias. Si quedaste en duda, comparar contra el respaldo del paso 1.

---

## Paso 3 — Desplegar el código nuevo

```bash
# Desde tu máquina local:
scp -i ~/.ssh/nymoflow_server -r servicio-razonamiento root@161.97.123.182:/opt/flow/

ssh -i ~/.ssh/nymoflow_server root@161.97.123.182
cd /opt/flow && docker compose up -d --build razonamiento
```

**Verificar**:
```bash
docker logs flow-razonamiento-1 --tail 30
curl http://localhost:8000/health   # desde dentro del servidor, o vía la red interna de Docker
```
Debería responder `{"status":"ok"}` sin errores en los logs de arranque.

---

## Paso 4 — Confirmar que lo viejo sigue funcionando (regresión, antes de probar nada nuevo)

Mandá por WhatsApp real al Sandbox de Twilio (+14155238886), desde un número ya registrado como `tenant_user` de "Tienda de Prueba": **"¿Debería comprar el artículo A?"**

**Verificar contra el número ya documentado en `BITACORA.md` (2026-08-06)**: la respuesta debe seguir diciendo que no conviene comprar más — 3 unidades vendidas en 90 días, inventario 40, más de 1000 días de inventario restante. Si el número cambió o la respuesta ya no tiene sentido, algo se rompió en la migración del `plan_ejecucion` de `rotacion_inventario` — no sigas al paso 5 hasta resolver esto.

---

## Paso 5 — Probar el escenario nuevo (Fase 4 del plan)

Mandá por WhatsApp una pregunta que **hoy no tiene ninguna capacidad** — por ejemplo: **"¿Cada cuántos días en promedio nos vuelve a comprar un cliente?"**

1. El sistema debería responder confirmando la intención (no una respuesta con números todavía).
2. Contestá "sí".
3. **Verificar**: en unos segundos debería llegar una respuesta con un número real (días promedio), no un mensaje genérico de "el equipo lo revisa".

Confirmá en la base que quedó guardada:
```sql
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow -c "SELECT nombre_tecnico, status, riesgos FROM capacidades WHERE origen='ia_asistida';"
```
Deberías ver una fila nueva, `status='en_observacion'`. Revisá la columna `riesgos` — puede tener una limitación anotada (ej. si mide algo distinto de lo que la pregunta pedía literalmente) que vale la pena leer antes de confiar ciegamente en la respuesta.

---

## Paso 6 — Confirmar que se reutiliza (el punto que más costó definir en el diseño)

Mandá una pregunta parecida, con otras palabras — ej. **"¿Cada cuánto reincide un cliente en promedio?"**

**Verificar**: la respuesta debería llegar directo, sin volver a pasar por "confirmame la intención primero" con el mismo detalle que la vez anterior — señal de que matcheó la capacidad ya creada en el paso 5, no que diseñó una nueva. Podés confirmarlo en la traza:
```sql
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow -c "SELECT trace->'interpretacion'->>'capacidad_candidata' FROM conversations ORDER BY created_at DESC LIMIT 1;"
```
Debería mostrar el mismo `nombre_tecnico` de la capacidad creada en el paso 5.

---

## Paso 7 — Cargar los 4 tenants de laboratorio (Fase 5)

Solo después de que los pasos 1-6 dieron bien — esto asume que la migración y el código nuevo ya están corriendo sin problemas.

```bash
# Desde tu máquina local, con el repo actualizado:
scp -i ~/.ssh/nymoflow_server -r laboratorio-tenants root@161.97.123.182:/opt/flow/uploads/
```

Para cada uno de los 4 (`tenant_002` Minimercado La Colonial, `tenant_003` Transportes El Dorado, `tenant_004` Spa & Estética Bella Vida, `tenant_005` Comercializadora San José — nombres en `laboratorio-tenants/perfiles.json`):

```sql
-- Primero crear la fila real en tenants (un UUID nuevo por cada uno):
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow -c "
INSERT INTO tenants (name, whatsapp_phone_id, vertical)
VALUES ('Minimercado La Colonial', 'lab-tenant-002', 'retail')
RETURNING id;"
```

Con ese `id` real:

```bash
# Corriendo Python con acceso a la base (variables DB_HOST/DB_NAME/DB_USER/DB_PASSWORD del .env del servidor):
cd /opt/flow/uploads/laboratorio-tenants
python ingesta.py --tenant tenant_002 --tenant-id <el-uuid-que-devolvió-el-insert>
```

**Verificar**: el comando imprime, por cada archivo, cuántas entidades/eventos nuevos insertó — debería ser un número mayor a 0 y NO fallar con ningún error de Python. Confirmá en la base:
```sql
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow -c "SELECT entity_type, count(*) FROM entities WHERE tenant_id='<el-uuid>' GROUP BY entity_type;"
```

Repetir para los otros 3 tenants.

**Si algo sale mal acá**: `ingesta.py` es idempotente para entidades (correrlo de nuevo no duplica), así que reintentar después de corregir algo es seguro. Si el mapeo automático (Sonnet) propone algo raro para un archivo sin mapeo conocido, el mensaje `[mapeo automático] confianza=...` en la salida del comando lo va a decir — revisar antes de confiar en los datos cargados.

---

## Paso 8 — Aislamiento básico (Fase 5-6)

```sql
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow -c "
SELECT tenant_id, count(*) FROM entities GROUP BY tenant_id;"
```

**Verificar**: cada `tenant_id` de la lista (el real + los 4 nuevos) tiene sus propias filas, sin mezclarse. Si dos tenants distintos muestran números que no cuadran con lo que cargó cada uno en el paso 7, hay un problema de aislamiento — no seguir sin resolverlo.

---

## Si algo falla en cualquier paso

No sigas al siguiente paso. Anotá exactamente qué comando corriste y qué salió (logs, mensaje de error, captura de WhatsApp) y volvé a la conversación de diseño (`docs/11`, `docs/12`) para ubicar en qué parte del flujo estás — cada paso de este runbook corresponde a una sección específica de esos documentos si hace falta más contexto de por qué algo debería comportarse de cierta manera.
