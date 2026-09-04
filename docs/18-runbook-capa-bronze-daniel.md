# Runbook — Ingesta → Bronze (para quien tenga acceso SSH)

> Complementa `docs/17-etapa-ingesta-capa-bronze.md` (ahí está el qué y el por qué). Esto es la secuencia literal, en orden — no sigas al paso siguiente si el "verificar" de un paso no da lo esperado.

**Contexto rápido, por si no lo tienes**: hoy toda la info de "Tienda de Prueba" (el cliente de prueba) vive en la base `nymoflow`, esquema `public` — una sola base para todo. Eso cambia: Bronze, Silver, Gold y Core pasan a ser 4 bases de datos separadas (`nymoflow_bronze`, `nymoflow_silver`, `nymoflow_gold`, `nymoflow_core`), cada una con un esquema por cliente adentro. Además, ningún archivo original (Excel/PDF/foto) se guarda en ningún lado hoy — solo se lee su contenido y se descarta. Este runbook cierra esos huecos y deja lista la integración de Google Drive para 4 tenants de prueba (dummies) — sin construir todavía un ejemplo de la otra rama (fuente con API propia), porque no hay ningún cliente real conectado así todavía.

---

## Paso 1 — Crear las 4 bases de datos

```bash
scp -i ~/.ssh/nymoflow_server migraciones/005_bases_por_capa.sql root@161.97.123.182:/opt/flow/
ssh -i ~/.ssh/nymoflow_server root@161.97.123.182 "docker exec -i flow-postgres-1 psql -U n8n_flow -d flow < /opt/flow/005_bases_por_capa.sql"
```
(`CREATE DATABASE` no corre dentro de una transacción — por eso el archivo no lleva `BEGIN`/`COMMIT`, cada sentencia es su propia transacción implícita. Se conecta a `flow` solo porque hay que estar conectado a alguna base para poder crear las otras cuatro.

**Corrección aplicada 2026-08-26, encontrada ejecutando este paso por primera vez**: la versión anterior de este comando usaba `psql ... -f /opt/flow/005_bases_por_capa.sql` — falla siempre con "No such file or directory", porque `/opt/flow` es una ruta del host, no está montada dentro del contenedor `flow-postgres-1` (`docker-compose.yml` solo monta `./postgres-data`). El archivo tiene que entrar por `stdin` (`< archivo`, como queda arriba), no por `-f`. Mismo problema en los 4 comandos del paso 3 — ya corregidos ahí también.)

**Verificar**: `ssh -i ~/.ssh/nymoflow_server root@161.97.123.182 "docker exec flow-postgres-1 psql -U n8n_flow -d flow -c '\l'"` — deben aparecer `nymoflow_bronze`, `nymoflow_silver`, `nymoflow_gold`, `nymoflow_core` junto a `flow` y `nymoflow` (esta última no se toca todavía, sigue siendo el respaldo hasta el paso 4). Sin `-it` en el `docker exec`: solo hace falta si vas a quedarte en una sesión interactiva de `psql`; para un comando de una sola línea desde fuera del servidor, `-it` falla con "cannot attach stdin to a TTY-enabled container" al no haber terminal real del otro lado.

---

## Paso 2 — Esquema `compartido` en `nymoflow_core`

Lo que no le pertenece a un solo cliente (el registro de todos los clientes, el catálogo de fórmulas por rubro) vive en `nymoflow_core.compartido`, no en el esquema de ningún cliente. Conectar y pegar el bloque completo:

```bash
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow_core
```
```sql
CREATE SCHEMA IF NOT EXISTS compartido;

CREATE TABLE compartido.tenants (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  slug TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL,
  whatsapp_phone_id TEXT UNIQUE NOT NULL,
  vertical TEXT NOT NULL,
  business_rules JSONB,
  limite_costo_mensual NUMERIC,
  created_at TIMESTAMPTZ DEFAULT now()
);

-- id explícito: preserva el tenant_id real que ya existe en la base
-- vieja (nymoflow.tenants) -- sin esto, DEFAULT gen_random_uuid()
-- genera uno nuevo, y la migración de datos reales del paso 3
-- (entities/events/conversations, que referencian el UUID viejo)
-- quedaría apuntando a un tenant_id que no coincide con este registro.
-- Confirmar primero contra la base vieja: SELECT id FROM tenants; (nymoflow, esquema public)
INSERT INTO compartido.tenants (id, slug, name, whatsapp_phone_id, vertical, business_rules)
VALUES ('4ef67a3b-431b-4037-bd90-f610e2cb1117', 'tienda_prueba', 'Tienda de Prueba', 'sandbox-twilio-piloto', 'retail', '{"tono":"cercano y directo"}')
RETURNING id;

-- los 4 dummy no tienen tenant_id previo en ningún lado (confirmado
-- contra laboratorio-tenants/perfiles.json, que no trae UUID) -- acá sí
-- corresponde dejar que DEFAULT gen_random_uuid() los genere.
INSERT INTO compartido.tenants (slug, name, whatsapp_phone_id, vertical)
VALUES
  ('tenant_002', 'Minimercado La Colonial', 'lab-tenant-002', 'retail'),
  ('tenant_003', 'Transportes El Dorado', 'lab-tenant-003', 'logistica'),
  ('tenant_004', 'Spa & Estética Bella Vida', 'lab-tenant-004', 'servicios'),
  ('tenant_005', 'Comercializadora San José', 'lab-tenant-005', 'retail')
RETURNING slug, id;  -- guardar los 4 UUID, son el tenant_id real de cada dummy
```

**Corrección aplicada 2026-08-26, encontrada ejecutando este paso por primera vez**: la versión anterior de este bloque dejaba `tienda_prueba` con `id` autogenerado (`DEFAULT gen_random_uuid()`), igual que los 4 dummy. Eso era un bug real — Tienda de Prueba **no es un tenant nuevo**, ya tiene un `tenant_id` en producción (`nymoflow.tenants`) que un montón de filas existentes referencian (`entities`, `events`, `conversations`). Generar uno nuevo acá habría dejado `compartido.tenants` con un UUID que no coincide con nada de lo que se migra en el paso 3 — sin que Postgres lo avisara con error (no hay FK entre bases). Corregido a `id` explícito, igual al de la base vieja.

**UUID ya generados en el servidor real** (2026-08-26, para no tener que volver a correr esto): `tienda_prueba = 4ef67a3b-431b-4037-bd90-f610e2cb1117` (preservado), `tenant_002 = 3ed13f6a-bd22-43ba-bc92-c5309436e10e`, `tenant_003 = 39e4121a-e369-4523-99a7-f421a902c252`, `tenant_004 = 729b1413-3ee7-4fdf-8725-1561c7c5c3bb`, `tenant_005 = c9d7c71d-3902-4521-b7e6-69986818938c`.

**Nota importante — consecuencia real de separar por base de datos, no un detalle menor**: las columnas `tenant_id` de las tablas en `nymoflow_bronze`/`nymoflow_silver`/`nymoflow_gold` ya **no pueden** tener `REFERENCES compartido.tenants(id)` — Postgres no permite foreign keys entre bases distintas. La columna se conserva (el código sigue filtrando por `tenant_id` igual), pero pasa de ser una relación que la base garantiza a una que la aplicación debe mantener correcta por convención — el esquema separado por cliente ya hace la mayor parte de ese trabajo de aislamiento.

**Verificar**: `docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow_core -c "SELECT slug, name, id FROM compartido.tenants;"` (sin `-it`, mismo motivo que el paso 1) — deben aparecer los 5, con `tienda_prueba` mostrando el mismo `id` que tiene hoy en `nymoflow.tenants`.

**Agregado 2026-09-03 — correr `migraciones/008_tenant_users_compartido.sql` a continuación** (mismo `docker exec ... < archivo`, contra `nymoflow_core`): crea `compartido.tenant_users`. Corrección de arquitectura, no parte del diseño original de esta etapa — decisión de negocio (un solo número de WhatsApp compartido para todos los clientes, se identifica el tenant por el teléfono de quien escribe, no por a qué número le escribieron) hizo que `tenant_users` por esquema de cliente ya no sirviera: "Buscar tenant" (n8n) necesita preguntar "¿de quién es este teléfono?" sin saber antes a qué cliente pertenece, y eso no se puede responder con una sola consulta estática si `tenant_users` vive repartida en N esquemas. Detalle completo en el encabezado de esa migración. **Correr antes del paso 3** — `migraciones/006` ya asume que `compartido.tenant_users` existe (la sección `nymoflow_core` de ese archivo ya no crea `tenant_users` por cliente).

---

## Paso 3 — Aprovisionar Tienda de Prueba en las 4 bases + migrar sus datos reales

Solo Tienda de Prueba tiene datos reales hoy — por eso se migra lo que ya existe (en vez de crear tablas vacías, que es el paso 4, para los dummies).

Respaldo primero, sin excepciones:
```bash
docker exec flow-postgres-1 pg_dump -U n8n_flow nymoflow > /opt/flow/backups/nymoflow_antes_de_separar_$(date +%Y%m%d).sql
```

Crear la estructura nueva (`migraciones/006_aprovisionar_tienda_prueba.sql`, sección por sección contra cada base):

**Corrección aplicada 2026-08-28, encontrada ejecutando este paso por primera vez** — la afirmación anterior de este documento ("cada corrida contra una base solo ejecuta la sección que le corresponde, Postgres avisa/falla en las secciones ajenas") **es falsa**. El archivo no tiene ningún `\connect`/`\c` entre secciones: si se corre completo contra `nymoflow_bronze`, Postgres no tiene ninguna razón para fallar en la sección de Silver — no hay FK entre bases (`migraciones/006` lo dice explícito en su propio encabezado), así que simplemente **crea también `entities`/`events`/`entity_relations` dentro de `nymoflow_bronze`**, sin ningún error, rompiendo en silencio la separación por capa que es el punto de todo este diseño. Mismo riesgo en las otras 3 bases. Corrección: extraer cada sección a un archivo aparte (usando los marcadores `-- ========== nymoflow_X ==========` del propio archivo) y correr **solo esa sección** contra su base — nunca el archivo completo contra ninguna base:

```bash
awk '/^-- ========== nymoflow_bronze ==========/{f=1;next}/^-- ========== nymoflow_silver ==========/{f=0}f' migraciones/006_aprovisionar_tienda_prueba.sql | sed '/^-- (conectar con/d' > /tmp/006_bronze.sql
awk '/^-- ========== nymoflow_silver ==========/{f=1;next}/^-- ========== nymoflow_gold ==========/{f=0}f'   migraciones/006_aprovisionar_tienda_prueba.sql | sed '/^-- (conectar con/d' > /tmp/006_silver.sql
awk '/^-- ========== nymoflow_gold ==========/{f=1;next}/^-- ========== nymoflow_core ==========/{f=0}f'    migraciones/006_aprovisionar_tienda_prueba.sql | sed '/^-- (conectar con/d;/^-- Reservado/d;/^-- (Gold pasa/d' > /tmp/006_gold.sql
awk '/^-- ========== nymoflow_core ==========/{f=1;next}/^-- ========== Nota para el segundo cliente/{f=0}f' migraciones/006_aprovisionar_tienda_prueba.sql | sed '/^-- (conectar con/d' > /tmp/006_core.sql

scp -i ~/.ssh/nymoflow_server /tmp/006_bronze.sql /tmp/006_silver.sql /tmp/006_gold.sql /tmp/006_core.sql root@161.97.123.182:/opt/flow/
ssh -i ~/.ssh/nymoflow_server root@161.97.123.182 "docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow_bronze < /opt/flow/006_bronze.sql"
ssh -i ~/.ssh/nymoflow_server root@161.97.123.182 "docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow_silver < /opt/flow/006_silver.sql"
ssh -i ~/.ssh/nymoflow_server root@161.97.123.182 "docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow_gold   < /opt/flow/006_gold.sql"
ssh -i ~/.ssh/nymoflow_server root@161.97.123.182 "docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow_core  < /opt/flow/006_core.sql"
```
(mismo bug del paso 1 en el fondo: `-f /opt/flow/...` seguiría fallando por la misma razón — ya viene corregido acá a `< archivo`, redirección de `stdin` desde el host.)

Migrar los datos reales, tabla por tabla, con `\copy`.

**Corrección aplicada 2026-08-28, encontrada ejecutando este paso por primera vez**: la afirmación de que "la mayoría tienen las mismas columnas, en el mismo orden" **es falsa para 3 de las 7 tablas** — `events`, `conversations` y `solicitudes_pendientes` tienen columnas agregadas en momentos distintos que quedaron en **otra posición física** en la tabla nueva (`migraciones/006`) que en la vieja (`nymoflow`, esquema `public`). Sin lista explícita de columnas, `\copy tabla FROM archivo CSV HEADER` mapea por posición, no por nombre — el `HEADER` solo salta la primera línea, no empareja por nombre. Con columnas de tipos distintos (ej. `event_time` TIME recibiendo un valor `NUMERIC`) esto revienta con un error de conversión, que al menos se nota; pero `entity_name`/`nombre_tecnico_catalogo` en `solicitudes_pendientes` son **ambas `TEXT`** — el desplazamiento habría insertado silenciosamente el valor equivocado en cada columna, sin ningún error. Corrección: **usar lista explícita de columnas en ambos lados (origen y destino) para las 7 tablas, no solo para `source_mappings`/`raw_ingestions`** — nunca `SELECT *`/`\copy tabla FROM` a secas, ni siquiera para las que "sí" coinciden hoy (si alguna migra bien es casualidad de cuándo se agregó cada columna, no una garantía).

Patrón para `entities` (columnas iguales en ambos lados, iguales por casualidad — igual explícitas):
```bash
docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow -c "\copy (SELECT id, tenant_id, entity_type, name, attributes, created_at FROM entities WHERE tenant_id = '<uuid-tienda-de-prueba>') TO '/tmp/entities.csv' CSV HEADER"
docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow_silver -c "\copy tienda_prueba.entities (id, tenant_id, entity_type, name, attributes, created_at) FROM '/tmp/entities.csv' CSV HEADER"
```
Mismo patrón para `tenant_users` (`id, tenant_id, phone, name, role, is_admin`) y `entity_relations` (`id, tenant_id, parent_entity_id, child_entity_id, relation_type, created_at`, si tiene filas).

Para `events` — `event_time` está al final en la tabla vieja, pero junto a `event_date` en la nueva:
```bash
docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow -c "\copy (SELECT id, tenant_id, entity_id, event_type, event_date, event_time, quantity, amount, metadata, created_at FROM events WHERE tenant_id = '<uuid-tienda-de-prueba>') TO '/tmp/events.csv' CSV HEADER"
docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow_silver -c "\copy tienda_prueba.events (id, tenant_id, entity_id, event_type, event_date, event_time, quantity, amount, metadata, created_at) FROM '/tmp/events.csv' CSV HEADER"
```

Para `conversations` — `tipo_tarea`/`created_at` están en orden invertido entre las dos tablas:
```bash
docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow -c "\copy (SELECT id, tenant_id, user_phone, question, intent, entity_id, computed_metrics, answer, tokens_input, tokens_output, costo_estimado, tipo_tarea, created_at FROM conversations WHERE tenant_id = '<uuid-tienda-de-prueba>') TO '/tmp/conversations.csv' CSV HEADER"
docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow_core -c "\copy tienda_prueba.conversations (id, tenant_id, user_phone, question, intent, entity_id, computed_metrics, answer, tokens_input, tokens_output, costo_estimado, tipo_tarea, created_at) FROM '/tmp/conversations.csv' CSV HEADER"
```

Para `tenant_integrations` — `access_token`/`refresh_token` están al final en la vieja, junto a `provider`/`account_email` en la nueva (si tiene filas):
```bash
docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow -c "\copy (SELECT id, tenant_id, provider, account_email, access_token, refresh_token, token_expires_at, scopes, status, connected_by, created_at, updated_at FROM tenant_integrations WHERE tenant_id = '<uuid-tienda-de-prueba>') TO '/tmp/tenant_integrations.csv' CSV HEADER"
docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow_core -c "\copy tienda_prueba.tenant_integrations (id, tenant_id, provider, account_email, access_token, refresh_token, token_expires_at, scopes, status, connected_by, created_at, updated_at) FROM '/tmp/tenant_integrations.csv' CSV HEADER"
```

Para `solicitudes_pendientes` — `entity_name` está al final en la vieja, pero justo después de `nombre_tecnico_catalogo` en la nueva (este es el caso más peligroso: ambas columnas son `TEXT`, así que un desplazamiento acá no da error, solo mete el valor equivocado):
```bash
docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow -c "\copy (SELECT id, tenant_id, user_phone, mensaje_original, tipo, nombre_tecnico_catalogo, entity_name, propuesta, costo_estimado, status, created_at, resolved_at FROM solicitudes_pendientes WHERE tenant_id = '<uuid-tienda-de-prueba>') TO '/tmp/solicitudes_pendientes.csv' CSV HEADER"
docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow_core -c "\copy tienda_prueba.solicitudes_pendientes (id, tenant_id, user_phone, mensaje_original, tipo, nombre_tecnico_catalogo, entity_name, propuesta, costo_estimado, status, created_at, resolved_at) FROM '/tmp/solicitudes_pendientes.csv' CSV HEADER"
```

`source_mappings` y `raw_ingestions` además tienen columnas nuevas que la tabla vieja ni tiene (no solo reordenadas):

```bash
# source_mappings -- la tabla nueva agrega tipo/status/ultima_sincronizacion al final, se quedan NULL en lo migrado
docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow -c "\copy (SELECT id, tenant_id, source_name, column_map FROM source_mappings WHERE tenant_id = '<uuid-tienda-de-prueba>') TO '/tmp/source_mappings.csv' CSV HEADER"
docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow_core -c "\copy tienda_prueba.source_mappings (id, tenant_id, source_name, column_map) FROM '/tmp/source_mappings.csv' CSV HEADER"
```
```bash
# raw_ingestions -- la tabla nueva inserta archivo_url en la posición 5; se queda NULL en lo migrado (no hay copia del archivo original de esos históricos en el bucket)
docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow -c "\copy (SELECT id, tenant_id, source, raw_payload, processed, processed_into_event_id, received_at FROM raw_ingestions WHERE tenant_id = '<uuid-tienda-de-prueba>') TO '/tmp/raw_ingestions.csv' CSV HEADER"
docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow_bronze -c "\copy tienda_prueba.raw_ingestions (id, tenant_id, source, raw_payload, processed, processed_into_event_id, received_at) FROM '/tmp/raw_ingestions.csv' CSV HEADER"
```
(si `raw_ingestions` no tiene filas en la base vieja, se salta esta tabla — no hay nada que migrar).

**Verificar**: contar filas en el origen (`nymoflow`) y en el destino (base nueva correspondiente) — deben coincidir exactamente antes de seguir, tabla por tabla, incluidas las dos de arriba. **No borrar `nymoflow` todavía** — queda como respaldo hasta confirmar que el flujo completo funciona contra la estructura nueva (paso 8).

---

## Paso 4 — Crear los 4 esquemas dummy, vacíos, en las 4 bases

`tenant_002` a `tenant_005` no tienen tablas en ningún lado — a diferencia de Tienda de Prueba, acá **no** se crean `tenant_users`/`conversations`/`solicitudes_pendientes` en `nymoflow_core` — esas son de la conversación por WhatsApp, y estos 4 tenants no van a tener ese flujo activo, solo se usan para probar la ingesta.

Ejemplo con `tenant_002` (repetir igual para `tenant_003`, `tenant_004`, `tenant_005`, cambiando el nombre del esquema en cada una de las 4 bases). Conectar a cada base y pegar su bloque correspondiente — son 4 conexiones distintas, una por base:

```bash
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow_bronze
```
```sql
CREATE SCHEMA IF NOT EXISTS tenant_002;
CREATE TABLE tenant_002.raw_ingestions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  source TEXT NOT NULL,
  raw_payload JSONB NOT NULL,
  archivo_url TEXT,
  processed BOOLEAN DEFAULT false,
  processed_into_event_id UUID,
  received_at TIMESTAMPTZ DEFAULT now()
);
```
```bash
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow_silver
```
```sql
CREATE SCHEMA IF NOT EXISTS tenant_002;
CREATE TABLE tenant_002.entities (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  entity_type TEXT NOT NULL,
  name TEXT NOT NULL,
  attributes JSONB,
  created_at TIMESTAMPTZ DEFAULT now(),
  UNIQUE (tenant_id, id)
);
CREATE TABLE tenant_002.events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  entity_id UUID REFERENCES tenant_002.entities(id),
  event_type TEXT NOT NULL,
  event_date DATE NOT NULL,
  event_time TIME,
  quantity NUMERIC,
  amount NUMERIC,
  metadata JSONB,
  created_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE tenant_002.entity_relations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  parent_entity_id UUID NOT NULL,
  child_entity_id UUID NOT NULL,
  relation_type TEXT NOT NULL,
  created_at TIMESTAMPTZ DEFAULT now(),
  FOREIGN KEY (tenant_id, parent_entity_id) REFERENCES tenant_002.entities(tenant_id, id),
  FOREIGN KEY (tenant_id, child_entity_id) REFERENCES tenant_002.entities(tenant_id, id)
);
```
```bash
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow_gold
```
```sql
-- reservado, sin tablas todavía -- ver docs/21
CREATE SCHEMA IF NOT EXISTS tenant_002;
```
```bash
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow_core
```
```sql
CREATE SCHEMA IF NOT EXISTS tenant_002;
CREATE TABLE tenant_002.source_mappings (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  source_name TEXT,
  column_map JSONB
);
CREATE TABLE tenant_002.tenant_integrations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  provider TEXT NOT NULL,
  account_email TEXT,
  access_token BYTEA,
  refresh_token BYTEA,
  token_expires_at TIMESTAMPTZ,
  scopes TEXT,
  status TEXT NOT NULL DEFAULT 'active',
  created_at TIMESTAMPTZ DEFAULT now(),
  updated_at TIMESTAMPTZ DEFAULT now()
);
```

**Verificar**: `\dt tenant_002.*` en cada una de las 3 bases (bronze/silver/core) debe listar sus tablas, vacías (`count(*) = 0`).

---

## Paso 5 — Bucket local con MinIO

**Decisión 2026-08-25/26, cambiada respecto a la versión anterior de este documento** (que decía Backblaze B2) — ver "Por qué" más abajo antes de reproducir esto en otro lado.

1. Agregar el servicio a `docker-compose.yml`, mismo patrón que `flow-razonamiento-1` (sin puerto público, solo red interna de Docker):
   ```yaml
   minio:
     image: minio/minio
     container_name: flow-minio-1
     command: server /data --console-address ":9001"
     environment:
       MINIO_ROOT_USER: <generar, guardar en Vaultwarden>
       MINIO_ROOT_PASSWORD: <generar, guardar en Vaultwarden>
     volumes:
       - minio_data:/data
     restart: unless-stopped
   ```
   Agregar `minio_data:` a la sección `volumes:` del compose.
2. `docker compose up -d minio`.
3. Crear el bucket `nymoflow-raw` (una sola vez), con el cliente `mc` desde un contenedor temporal en la misma red:
   ```bash
   docker run --rm --network flow_default \
     -e MC_HOST_local=http://<MINIO_ROOT_USER>:<MINIO_ROOT_PASSWORD>@flow-minio-1:9000 \
     minio/mc mb local/nymoflow-raw
   ```
4. En el servidor, agregar a `/opt/flow/.env` — **nombres de variable genéricos, no atados a MinIO**, justo para que migrar a un proveedor externo después (paso "Antes del primer cliente real", abajo) sea solo cambiar 5 valores, no tocar código ni nombres:
   ```
   BUCKET_ENDPOINT=flow-minio-1:9000
   BUCKET_ACCESS_KEY=<MINIO_ROOT_USER>
   BUCKET_SECRET_KEY=<MINIO_ROOT_PASSWORD>
   BUCKET_NAME=nymoflow-raw
   BUCKET_USE_SSL=false
   ```

**Por qué MinIO local y no Backblaze B2**: la versión original de este paso asumía que ya había una cuenta de Backblaze en uso para los backups de Postgres, y que sumar el bucket ahí era "cero fricción nueva". Al revisar `BITACORA.md` eso no era cierto — el único backup real hoy es un `pg_dump` local en `/opt/flow/backups/`, no existe cuenta de Backblaze contratada. Sin ese atajo, había que decidir de cero entre pagar un proveedor externo ahora o empezar local, y se optó por local porque: (a) hoy solo hay tenants dummy, no hay dato real de cliente que proteger todavía; (b) MinIO habla el mismo protocolo S3 que B2/R2 — el código de `ingesta.py` (paso 7) no cambia una línea al migrar, solo las variables `BUCKET_*`; (c) evita abrir cuenta y facturación con un proveedor nuevo antes de que haga falta.

**Contrapartida, explícita, no ignorada**: si el servidor se pierde, se pierde el archivo original y el dato ya extraído en Postgres al mismo tiempo — MinIO local no da la protección de "backup externo" que sí daría B2/R2. Por eso, **antes de conectar el primer cliente real pagado**: migrar este bucket (y el backup de Postgres, mismo problema sin resolver, `docs/06` línea 299) a almacenamiento externo — copiar lo que haya en MinIO con `rclone sync` (ambos hablan S3) y cambiar las 5 variables `BUCKET_*`. Anotado también en `docs/17`, sección "Qué falta", para que no se pierda antes del piloto (`docs/13`).

**Verificar**: `docker exec -it flow-minio-1 mc ls local/nymoflow-raw` (o la consola web en `flow-minio-1:9001`, solo accesible desde dentro del servidor) muestra el bucket, vacío. Confirmar en el `docker-compose.yml` que el servicio que corre `ingesta.py` tiene las 5 variables `BUCKET_*` en su `environment`. Reversible: es solo configuración + un contenedor nuevo, no toca datos existentes.

**Acceso a la consola web sin túnel SSH (agregado 2026-08-28)**: `Caddyfile` tiene un bloque nuevo, `minio.nymoflow.com { reverse_proxy minio:9001 }` — mismo patrón que `vault.nymoflow.com` (HTTPS automático de Caddy, la consola sigue protegida por su propio login con `MINIO_ROOT_USER`/`MINIO_ROOT_PASSWORD`). **Requiere un registro DNS aparte, todavía sin agregar**: un registro `A`, `minio` → `161.97.123.182`, en el proveedor de DNS del dominio (fuera del servidor, hay que agregarlo a mano donde esté gestionado `nymoflow.com`). Sin ese registro, Caddy reintenta el certificado solo y no rompe nada — no hace falta volver a tocar el servidor una vez que el DNS exista, empieza a funcionar solo.

---

## Paso 6 — ELIMINADO, ya no aplica (se deja el número para no romper referencias de `docs/19`/`20` a "paso 9" y siguientes)

**Corrección 2026-08-25, encontrada en auditoría de claridad**: este paso decía que había que aplicar `migraciones/004_archivo_original.sql` (agrega `archivo_url` a `raw_ingestions`) contra el esquema de Tienda de Prueba. Eso era cierto cuando `migraciones/004` se escribió, pero `migraciones/006_aprovisionar_tienda_prueba.sql` (paso 3, arriba) **ya crea `tienda_prueba.raw_ingestions` con `archivo_url` incluida en el `CREATE TABLE`** — igual que ya pasaba con los dummies del paso 4. Correr `004` después del paso 3 falla con `column "archivo_url" already exists`. `migraciones/004_archivo_original.sql` queda como archivo histórico (documenta por qué existe la columna) pero no se ejecuta contra la estructura de 4 bases — quedó superada por la 006 antes de aplicarse.

**Verificar** (que el paso 3 ya haya dejado la columna, no que este paso hizo algo): `\d tienda_prueba.raw_ingestions` en `nymoflow_bronze` debe mostrar `archivo_url`.

---

## Paso 7 — `ingesta.py`: agregar la copia del archivo al bucket

**Esto es desarrollo de código, no un comando de servidor** — no hay un paso literal de shell que darte acá, es una función Python nueva a agregar.

**Actualizado 2026-08-25** — `cargar_archivo()` ya no hace esto solo; se separó en `aterrizar_en_bronze(conn_bronze, tenant_id, ruta)` (Bronze) y `normalizar_a_silver(conn_silver, conn_core, ...)` (Silver+Core), ver `docs/19` sección 1.1. Este paso toca **solo** `aterrizar_en_bronze()`, que hoy lee el Excel/CSV y descarta el archivo. Agregar, **antes** de leerlo con pandas:

```python
import boto3
from datetime import date

def _copiar_a_bucket(ruta: Path, tenant_slug: str, fuente: str) -> str:
    usa_ssl = os.environ.get("BUCKET_USE_SSL", "true") == "true"
    cliente = boto3.client(
        "s3",
        endpoint_url=f"{'https' if usa_ssl else 'http'}://{os.environ['BUCKET_ENDPOINT']}",
        aws_access_key_id=os.environ["BUCKET_ACCESS_KEY"],
        aws_secret_access_key=os.environ["BUCKET_SECRET_KEY"],
    )
    clave = f"{tenant_slug}/{fuente}/{date.today().strftime('%Y-%m')}/{ruta.name}"
    cliente.upload_file(str(ruta), os.environ["BUCKET_NAME"], clave)
    return clave
```

(nombre de la función y de las variables de entorno, genéricos — `_copiar_a_bucket()`/`BUCKET_*`, no `_copiar_a_b2()`/`B2_*` — a propósito, para que migrar de MinIO a un proveedor externo más adelante (paso 5, "Contrapartida") no requiera tocar este código, solo los valores de `.env`.)

`aterrizar_en_bronze()` no recibe `tenant_slug` hoy, solo `tenant_id` (UUID) — agregarlo como parámetro nuevo de la función (`cargar_tenant()` ya lo tiene disponible, es el mismo valor que usa para `conectar_tenant()`). `fuente` puede ser simplemente `ruta.stem` (el nombre del archivo sin extensión) si no hace falta algo más específico.

Llamar a `_copiar_a_bucket()` como la primera línea de `aterrizar_en_bronze()`, y pasar la `clave` devuelta hasta `_aterrizar_crudo()` para guardarla en `archivo_url` al insertar en `raw_ingestions` — sigue siendo una conexión sola, solo a `nymoflow_bronze` (`docs/19` sección 1.1); `normalizar_a_silver()` no necesita tocar esto.

**Orden importante**: subir al bucket primero, insertar en Postgres después. Si el `INSERT` falla, el archivo ya está a salvo en el bucket y se puede reintentar solo la parte de Postgres.

**Verificar**: correr `ingesta.py` a mano contra un archivo de prueba (`--tenant tenant_002 --tenant-id <uuid-real>`), confirmar que aparece en MinIO (`docker exec -it flow-minio-1 mc ls local/nymoflow-raw/tenant_002/...`, o la consola web) y que `archivo_url` en `nymoflow_bronze.tenant_002.raw_ingestions` tiene esa misma ruta.

---

## Paso 8 — Reconfigurar las credenciales Postgres de n8n

**Alcance real, revisado 2026-09-03 contra los nodos tal como están hoy** (no el alcance más amplio que asumía la versión anterior de este párrafo): de los 6 nodos vigentes (`docs/06` sección 9: 1-4 y 10-11 — los antiguos 5-9 ya no existen como nodos de n8n, esa lógica vive en `servicio-razonamiento`), solo **2 son Postgres directo** — `Buscar tenant` (lee `tenant_users`/`tenants`) y `Guardar conversación` (escribe `conversations`). Ninguno de los 6 toca `entities`/`events`/`raw_ingestions` directo — eso lo maneja `servicio-razonamiento` con su propia conexión, que este paso **no toca** (sigue en `nymoflow`; migrar esa conexión es Fase C, `docs/21`, porque `capacidades`/`catalogo_formulas` todavía no se movieron a `nymoflow_core.compartido`). Alcanza con **una credencial nueva**, `Postgres - nymoflow_core` (host `postgres`, mismo usuario/password que la credencial vieja, `database: nymoflow_core`).

**Decisión de negocio que cambió el diseño (2026-09-03)**: un solo número de WhatsApp compartido para todos los clientes — no uno por cliente, evita el costo/operación de verificar y mantener N números — identificando el tenant por el teléfono de **quien escribe**, no por a qué número le escribieron. Esto es lo que ya hacía la consulta original (`WHERE tu.phone = $1`, sin mirar `To` para nada), y significa que `tenant_users` **no puede** vivir repartida por esquema de cliente — sin eso, no hay forma de responder "¿de quién es este teléfono?" con una sola consulta estática (Postgres no permite parametrizar el nombre de un esquema). Por eso `migraciones/008_tenant_users_compartido.sql` (correr antes que esto, ver paso 2) movió `tenant_users` a `compartido.tenant_users` — resuelve el problema de raíz, no queda nada pendiente "antes del segundo cliente" como decía la versión anterior de este documento.

1. Crear la credencial `Postgres - nymoflow_core` en n8n (UI: Credentials → + Add → Postgres — host `postgres`, database `nymoflow_core`, mismo user/password que ya usa `Postgres - nymoflow (negocio)`).
2. Nodo **`Buscar tenant`**: cambiar la credencial a la nueva, y la query a:
   ```sql
   SELECT tu.id AS user_id, tu.tenant_id, tu.name AS user_name, tu.role, tu.is_admin,
          t.name AS tenant_name, t.vertical, t.business_rules
   FROM compartido.tenant_users tu
   JOIN compartido.tenants t ON t.id = tu.tenant_id
   WHERE tu.phone = $1
   ```
   (`Query Replacement` no cambia — sigue siendo `{{ $json.from }}`.)
3. Nodo **`Guardar conversación`**: cambiar la credencial a la nueva, y la query a:
   ```sql
   INSERT INTO tienda_prueba.conversations (tenant_id, user_phone, question, answer, costo_estimado)
   VALUES ($1, $2, $3, $4, $5)
   ```
   (`conversations` sí sigue siendo por esquema de cliente — a diferencia de `tenant_users`, es historial propio de cada uno, no un directorio de routing. `tienda_prueba` hardcodeado acá es el mismo atajo válido de siempre: único cliente real hoy.)

**Verificar regresión** (no seguir si esto falla): mandar por WhatsApp real la misma pregunta ya documentada en `docs/15` ("¿Debería comprar el artículo A?") y confirmar que la respuesta sigue siendo la misma de siempre.

---

## Paso 9 — Integración de Google Drive para las 4 empresas dummy

Primera fuente real que se conecta — sirve de plantilla para las que sigan (correo).

1. Usar el Drive de la cuenta madre del proyecto (`nymo.admin@gmail.com`, `BITACORA.md` Etapa 00) — estos 4 son tenants internos de prueba, no clientes reales con su propia cuenta de Google que autorizar. Dentro de ese Drive, crear una carpeta por cada uno de los 4 tenants (mismos nombres del paso 2).
2. Autorizar acceso vía OAuth (con esa cuenta) y guardar la conexión en `nymoflow_core.<tenant>.tenant_integrations`, una fila por tenant (`provider='google_drive'`). Para un cliente real, en cambio, se autoriza con la cuenta de Google del cliente, no con la cuenta madre.
3. **Un solo workflow de n8n, no 4** — 4 nodos "Google Drive Trigger" (uno por carpeta), todos alimentando el mismo procesamiento después. Sondeo cada 15-30 minutos (definir la cadencia exacta y dejarla anotada — es lo que después se le comunica al cliente real).
4. Cuando un trigger detecta un archivo nuevo: n8n lo descarga (nodo nativo de Drive, queda como dato binario en memoria dentro del workflow — no hace falta escribirlo a una ruta temporal en disco) y llama, por HTTP, a `servicio-normalizacion` (`POST /aterrizar`, nodo "HTTP Request", `multipart/form-data` con `tenant_slug`, `tenant_id` y el archivo). n8n nunca sube directo al bucket ni escribe directo en Postgres — eso lo hace siempre `servicio-normalizacion`, que internamente llama a `aterrizar_en_bronze()` (`ingesta.py`, paso 7 de arriba): sube al bucket (MinIO) y aterriza en `nymoflow_bronze`, nada más.

   **Corrección 2026-08-28, encontrada armando este paso**: versiones anteriores de este punto decían "n8n llama a `ingesta.py` por CLI" — eso no es posible, el contenedor de n8n (`n8nio/n8n`) no tiene Python instalado, nunca podría correr el script directo. Se construyó `servicio-normalizacion/` (FastAPI, mismo patrón que `servicio-razonamiento`, ver su propio `README.md`) para que n8n tenga a quién llamar por HTTP — hoy solo expone `/aterrizar` (esta etapa, Bronze); la normalización a Silver (`docs/19`/`20`, Etapa A/B) es la siguiente pieza del mismo servicio, no uno nuevo. **Ya desplegado y probado de punta a punta contra el servidor real** (2026-08-28): `POST /aterrizar` con un archivo de prueba para `tenant_002` dejó la fila correcta en `raw_ingestions` (con `archivo_url`) y el archivo real en el bucket — verificado y luego borrado, no quedó dato de prueba.

   **Corrección de alcance previa, que sigue vigente (`docs/19` sección 1.1)**: ninguna conexión puede escribir en `nymoflow_bronze` y `nymoflow_silver` a la vez — `servicio-normalizacion` hoy solo toca Bronze; cuando se construya la Etapa A de `docs/19`, será un segundo paso dentro del mismo servicio, con su propia conexión a Silver.

**Del lado de Sergio — ya hecho, no pendiente**: `sincronizar_diario.py` + `drive_upload.py` ya cubren esto (verificado 2026-08-28, con un commit real de una corrida automática, `2e17eaa`) — corren una vez al día en la PC de Sergio, avanzan los 4 tenants dummy y suben el resultado a Drive. Si está atrasado al momento de probar este paso, es porque esa tarea programada no corrió (PC apagada) — no es parte de este runbook, no se resuelve acá.

**Verificar**: al día siguiente de que Drive Trigger + credencial OAuth estén activos en n8n, sin subir nada a mano, debe aparecer un archivo nuevo en Drive y una fila nueva en `nymoflow_bronze.tenant_002.raw_ingestions` (o el esquema del tenant dummy que corresponda) con `archivo_url` apuntando al bucket MinIO.

---

## Antes del segundo cliente real

Los pasos 2-4 fueron a mano para 5 tenants porque el proyecto está arrancando. **Antes de agregar un cliente nuevo, esto tiene que ser un script parametrizado por `slug`** que corra las 4 secciones en las 4 bases — repetir esto a mano cada vez es exactamente el costo operativo que ya advierte `docs/17` en la sección de herramientas.

---

## Si algo falla en cualquier paso

Los pasos 1-2 y 4 son reversibles o aditivos (crear base/esquema/tablas no borra nada). El paso 3 es el único que mueve datos reales — tiene respaldo previo, y `nymoflow` (la base vieja) no se borra hasta confirmar que todo funciona. Los pasos 5-9 son aditivos o de código nuevo, no tocan lo existente. Ante cualquier duda, comparar contra el respaldo del paso 3.
