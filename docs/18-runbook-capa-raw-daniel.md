# Runbook — capa raw (Bronze) + bases por capa + Backblaze B2 (para quien tenga acceso SSH)

> Complementa `docs/17-etapa-ingesta-capa-raw.md` (ahí está el qué y el por qué). Esto es la secuencia literal, en orden, con qué mirar después de cada paso para saber si salió bien antes de seguir al siguiente. No sigas al paso siguiente si el "verificar" de un paso no da lo esperado.

**Antes de empezar**: esto reemplaza el runbook anterior de "esquemas dentro de `nymoflow`" — ese diseño se descartó antes de aplicarse a ningún servidor (ver `docs/17` para el porqué: separar por capa debe ser base de datos, separar por cliente debe ser esquema, no al revés). Nada de lo de abajo se ha corrido contra el servidor real todavía.

---

## Paso 1 — Crear las 4 bases de datos

```bash
ssh -i ~/.ssh/nymoflow_server root@161.97.123.182
docker exec -i flow-postgres-1 psql -U n8n_flow -d flow < /opt/flow/005_bases_por_capa.sql
```
(subir el archivo primero con `scp`, mismo patrón de siempre — `scp -i ~/.ssh/nymoflow_server migraciones/005_bases_por_capa.sql root@161.97.123.182:/opt/flow/`)

**Verificar**:
```bash
docker exec -it flow-postgres-1 psql -U n8n_flow -d flow -c "\l"
```
Deben aparecer `nymoflow_bronze`, `nymoflow_silver`, `nymoflow_gold`, `nymoflow_core` en la lista, junto a `flow` y `nymoflow` (esta última no se toca todavía).

---

## Paso 2 — Aprovisionar el esquema compartido en `nymoflow_core`

Correr el bloque SQL que está comentado al inicio de `migraciones/006_aprovisionar_tienda_prueba.sql` (`CREATE SCHEMA compartido`, tabla `tenants`, tabla `catalogo_formulas`) conectado a `nymoflow_core`. El `INSERT` de `tenants` para "Tienda de Prueba" devuelve un UUID — **guardarlo**, se usa en el paso 3.

**Verificar**:
```bash
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow_core -c "SELECT id, slug, name FROM compartido.tenants;"
```
Debe mostrar la fila de "Tienda de Prueba" con el UUID que guardaste.

---

## Paso 3 — Aprovisionar el cliente "Tienda de Prueba" en las 4 bases

```bash
scp -i ~/.ssh/nymoflow_server migraciones/006_aprovisionar_tienda_prueba.sql root@161.97.123.182:/opt/flow/
ssh -i ~/.ssh/nymoflow_server root@161.97.123.182
docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow_bronze < /opt/flow/006_aprovisionar_tienda_prueba.sql
docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow_silver < /opt/flow/006_aprovisionar_tienda_prueba.sql
docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow_gold < /opt/flow/006_aprovisionar_tienda_prueba.sql
docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow_core < /opt/flow/006_aprovisionar_tienda_prueba.sql
```
El archivo trae las 4 secciones juntas (separadas por `-- ==========`) — cada `psql` corrido contra una base distinta va a fallar en las secciones que no le corresponden (tablas ya creadas por el schema equivocado, no existe conflicto real porque cada `CREATE TABLE` referencia su propio esquema `tienda_prueba`, pero conviene revisar el output de cada corrida en vez de asumir que las 4 salieron limpias).

**Verificar** (una por base):
```bash
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow_bronze -c "\dt tienda_prueba.*"
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow_silver -c "\dt tienda_prueba.*"
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow_core -c "\dt tienda_prueba.*"
```
Bronze debe mostrar `raw_ingestions`; Silver debe mostrar `entities`, `events`, `entity_relations`; Core debe mostrar `tenant_users`, `source_mappings`, `tenant_integrations`, `conversations`, `solicitudes_pendientes`.

---

## Paso 4 — Migrar los datos reales del cliente de prueba desde `nymoflow` (la base vieja)

Esto es lo único de este runbook que mueve datos reales, no solo estructura — ir con cuidado.

```bash
# Respaldo primero, sin excepciones:
docker exec flow-postgres-1 pg_dump -U n8n_flow nymoflow > /opt/flow/backups/nymoflow_antes_de_migrar_$(date +%Y%m%d).sql
```

Para cada tabla (`entities`, `events`, `entity_relations`, `tenant_users`, `source_mappings`, `tenant_integrations`, `conversations`, `solicitudes_pendientes`), usar `pg_dump` con `--data-only` filtrando por el `tenant_id` de "Tienda de Prueba" y restaurar contra la base/esquema nuevo correspondiente. Ejemplo con `entities`:

```bash
docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow -c "\copy (SELECT * FROM entities WHERE tenant_id = '<uuid-tienda-de-prueba>') TO '/tmp/entities.csv' CSV HEADER"
docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow_silver -c "\copy tienda_prueba.entities FROM '/tmp/entities.csv' CSV HEADER"
```

Repetir para cada tabla, apuntando cada `\copy` de salida a la base que le corresponde (silver, core, o bronze si hay algo real en `raw_ingestions` — hoy probablemente no, según `docs/16`).

**Verificar**: contar filas en el origen y en el destino, deben coincidir:
```bash
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow -c "SELECT count(*) FROM entities WHERE tenant_id = '<uuid>';"
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow_silver -c "SELECT count(*) FROM tienda_prueba.entities;"
```

**No borrar `nymoflow` todavía** — dejarla como respaldo hasta confirmar que el flujo completo funciona contra la estructura nueva (paso 6).

---

## Paso 5 — Reconfigurar las credenciales Postgres de n8n

Cada nodo Postgres de n8n que hoy apunta a `nymoflow` necesita apuntar a la base correcta según qué tabla consulta: `nymoflow_silver` para `entities`/`events` (nodo 3, "Buscar tenant", en realidad ahora lee de `nymoflow_core.tienda_prueba.tenant_users` — revisar cuál nodo lee qué), `nymoflow_core` para `tenant_users`/`conversations`/`solicitudes_pendientes`, `nymoflow_bronze` para `raw_ingestions`. Esto implica **crear varias credenciales Postgres nuevas en n8n** (una por base), no reusar la credencial única de hoy — y revisar nodo por nodo cuál usa cuál, referenciando `docs/06` sección 9 para la lista de los 11 nodos.

**Verificar regresión** (no seguir si esto falla): mandar por WhatsApp real la misma pregunta ya documentada en `docs/15` paso 4 ("¿Debería comprar el artículo A?") y confirmar que la respuesta sigue siendo la misma de siempre.

---

## Paso 6 — Backblaze B2 (archivo original)

Igual que en la versión anterior de este runbook:

1. Bucket privado `nymoflow-raw` en Backblaze (misma cuenta de los backups), Application Key restringida a ese bucket, credenciales guardadas en Vaultwarden.
2. `B2_KEY_ID` / `B2_APPLICATION_KEY` / `B2_BUCKET` / `B2_ENDPOINT` en `/opt/flow/.env`.
3. `ingesta.py` sube el archivo original a B2 (ruta `{cliente}/{fuente}/{año-mes}/archivo`) antes de parsear, usando `boto3` contra el endpoint de B2 — el `archivo_url`/`archivo_checksum` ya existen en `raw_ingestions` (migración 004, ya incluidos en el `CREATE TABLE` de la migración 006).

**Verificar**: correr `ingesta.py` contra el cliente de prueba y confirmar en el panel de Backblaze que el archivo aparece en `nymoflow-raw/tienda_prueba/...`, y en Postgres que `nymoflow_bronze.tienda_prueba.raw_ingestions.archivo_url` tiene esa misma ruta.

---

## Paso 7 — Agente sencillo: alimentar los tenants de laboratorio en Drive, todos los días

Cierra el pendiente de `docs/13` Fase 6 ("automatizar `simular_dia.py`") y a la vez sirve como prueba continua real del flujo Drive → B2 → Bronze del paso 6, sin tener que subir archivos a mano cada vez que se quiera probar algo.

1. Crear una carpeta en el Drive de la empresa por cada tenant de laboratorio (`tenant_002` a `tenant_005`, `laboratorio-tenants/perfiles.json`), y conectarla como fuente de ese tenant (mismo patrón de `docs/17` sección 7 — OAuth vía `tenant_integrations`, Drive Trigger de n8n sondeando esa carpeta).
2. Un agente sencillo (cron en el servidor, o un workflow de n8n con "Schedule Trigger", una vez al día) corre `laboratorio-tenants/simular_dia.py` para ese tenant y, en vez de escribir directo a Postgres como hace hoy, **sube el archivo generado a la carpeta de Drive de ese tenant** — así entra por el camino real (Drive Trigger → descarga → B2 → Bronze), no por un atajo directo a la base.

**Verificar**: al día siguiente de activarlo, sin que nadie suba nada a mano, debe aparecer un archivo nuevo en la carpeta de Drive y una fila nueva en `nymoflow_bronze.<tenant>.raw_ingestions` con `archivo_url` apuntando a B2. Si no aparece, revisar primero el Drive Trigger (¿está sondeando esa carpeta?) antes que el agente que genera el archivo.

---

## Antes del segundo cliente real

Los pasos 2-4 fueron a mano para "Tienda de Prueba" porque es el único cliente y sirve para validar que el diseño funciona. **Antes de agregar un cliente nuevo, esto tiene que ser un script** (parametrizado por `slug`), no repetir estos pasos a mano otra vez — ver la nota al final de `migraciones/006_aprovisionar_tienda_prueba.sql`.

---

## Si algo falla en cualquier paso

No sigas al siguiente. El paso 4 es el único que mueve datos reales — todo lo demás es aditivo (crea estructura nueva, no toca `nymoflow`). Ante cualquier duda, `nymoflow` (la base vieja) sigue intacta hasta que se confirme que la estructura nueva funciona de punta a punta — es el plan de rollback más simple: mientras no se borre, se puede volver a apuntar n8n ahí.
