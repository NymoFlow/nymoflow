# Runbook — Ingesta → Bronze (para quien tenga acceso SSH)

> Complementa `docs/17-etapa-ingesta-capa-bronze.md` (ahí está el qué y el por qué). Esto es la secuencia literal, en orden — no sigas al paso siguiente si el "verificar" de un paso no da lo esperado.

**Contexto rápido, por si no lo tienes**: hoy toda la info de "Tienda de Prueba" (el cliente de prueba) vive en la base `nymoflow`, esquema `public` — una sola base para todo. Eso cambia: Bronze, Silver, Gold y Core pasan a ser 4 bases de datos separadas (`nymoflow_bronze`, `nymoflow_silver`, `nymoflow_gold`, `nymoflow_core`), cada una con un esquema por cliente adentro. Además, ningún archivo original (Excel/PDF/foto) se guarda en ningún lado hoy — solo se lee su contenido y se descarta. Este runbook cierra esos huecos y deja lista la integración de Google Drive para 4 tenants de prueba (dummies) — sin construir todavía un ejemplo de la otra rama (fuente con API propia), porque no hay ningún cliente real conectado así todavía.

---

## Paso 1 — Crear las 4 bases de datos

```bash
scp -i ~/.ssh/nymoflow_server migraciones/005_bases_por_capa.sql root@161.97.123.182:/opt/flow/
ssh -i ~/.ssh/nymoflow_server root@161.97.123.182
docker exec -i flow-postgres-1 psql -U n8n_flow -d flow -f /opt/flow/005_bases_por_capa.sql
```
(`CREATE DATABASE` no corre dentro de una transacción — por eso el archivo no lleva `BEGIN`/`COMMIT`, cada sentencia es su propia transacción implícita. Se conecta a `flow` solo porque hay que estar conectado a alguna base para poder crear las otras cuatro.)

**Verificar**: `docker exec -it flow-postgres-1 psql -U n8n_flow -d flow -c "\l"` — deben aparecer `nymoflow_bronze`, `nymoflow_silver`, `nymoflow_gold`, `nymoflow_core` junto a `flow` y `nymoflow` (esta última no se toca todavía, sigue siendo el respaldo hasta el paso 4).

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

INSERT INTO compartido.tenants (slug, name, whatsapp_phone_id, vertical, business_rules)
VALUES ('tienda_prueba', 'Tienda de Prueba', 'sandbox-twilio-piloto', 'retail', '{"tono":"cercano y directo"}')
RETURNING id;  -- guardar este UUID: es el tenant_id real de Tienda de Prueba en la estructura nueva

INSERT INTO compartido.tenants (slug, name, whatsapp_phone_id, vertical)
VALUES
  ('tenant_002', 'Minimercado La Colonial', 'lab-tenant-002', 'retail'),
  ('tenant_003', 'Transportes El Dorado', 'lab-tenant-003', 'logistica'),
  ('tenant_004', 'Spa & Estética Bella Vida', 'lab-tenant-004', 'servicios'),
  ('tenant_005', 'Comercializadora San José', 'lab-tenant-005', 'retail')
RETURNING slug, id;  -- guardar los 4 UUID, son el tenant_id real de cada dummy
```

**Nota importante — consecuencia real de separar por base de datos, no un detalle menor**: las columnas `tenant_id` de las tablas en `nymoflow_bronze`/`nymoflow_silver`/`nymoflow_gold` ya **no pueden** tener `REFERENCES compartido.tenants(id)` — Postgres no permite foreign keys entre bases distintas. La columna se conserva (el código sigue filtrando por `tenant_id` igual), pero pasa de ser una relación que la base garantiza a una que la aplicación debe mantener correcta por convención — el esquema separado por cliente ya hace la mayor parte de ese trabajo de aislamiento.

**Verificar**: `docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow_core -c "SELECT slug, name FROM compartido.tenants;"` — deben aparecer los 5.

---

## Paso 3 — Aprovisionar Tienda de Prueba en las 4 bases + migrar sus datos reales

Solo Tienda de Prueba tiene datos reales hoy — por eso se migra lo que ya existe (en vez de crear tablas vacías, que es el paso 4, para los dummies).

Respaldo primero, sin excepciones:
```bash
docker exec flow-postgres-1 pg_dump -U n8n_flow nymoflow > /opt/flow/backups/nymoflow_antes_de_separar_$(date +%Y%m%d).sql
```

Crear la estructura nueva (`migraciones/006_aprovisionar_tienda_prueba.sql`, sección por sección contra cada base):
```bash
scp -i ~/.ssh/nymoflow_server migraciones/006_aprovisionar_tienda_prueba.sql root@161.97.123.182:/opt/flow/
ssh -i ~/.ssh/nymoflow_server root@161.97.123.182
docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow_bronze -f /opt/flow/006_aprovisionar_tienda_prueba.sql
docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow_silver -f /opt/flow/006_aprovisionar_tienda_prueba.sql
docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow_gold   -f /opt/flow/006_aprovisionar_tienda_prueba.sql
docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow_core  -f /opt/flow/006_aprovisionar_tienda_prueba.sql
```
El archivo trae las 4 secciones juntas, separadas por `-- ==========` — cada corrida contra una base solo ejecuta la sección que le corresponde (Postgres avisa/falla en las secciones ajenas porque referencian esquemas que no aplican ahí; revisar el output de cada corrida, no asumir que las 4 salieron limpias).

Migrar los datos reales, tabla por tabla, con `\copy`. La mayoría (`entities`, `events`, `entity_relations`, `tenant_users`, `tenant_integrations`, `conversations`, `solicitudes_pendientes`) tienen las mismas columnas, en el mismo orden, que la tabla vieja — el patrón genérico de `entities` de abajo sirve igual para esas, cambiando el nombre de tabla y la base de destino (`nymoflow_silver` para `entities`/`events`/`entity_relations`, `nymoflow_core` para el resto):
```bash
docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow -c "\copy (SELECT * FROM entities WHERE tenant_id = '<uuid-tienda-de-prueba>') TO '/tmp/entities.csv' CSV HEADER"
docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow_silver -c "\copy tienda_prueba.entities FROM '/tmp/entities.csv' CSV HEADER"
```

**`source_mappings` y `raw_ingestions` son distintas — sus tablas nuevas tienen más columnas que la vieja, y `\copy` sin lista de columnas exige que coincidan exacto.** Para estas dos, listar las columnas explícitamente en vez de usar `SELECT *`/`\copy tabla FROM`:

```bash
# source_mappings -- la tabla nueva agrega tipo/status/ultima_sincronizacion al final, se quedan NULL en lo migrado
docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow -c "\copy (SELECT id, tenant_id, source_name, column_map FROM source_mappings WHERE tenant_id = '<uuid-tienda-de-prueba>') TO '/tmp/source_mappings.csv' CSV HEADER"
docker exec flow-postgres-1 psql -U n8n_flow -d nymoflow_core -c "\copy tienda_prueba.source_mappings (id, tenant_id, source_name, column_map) FROM '/tmp/source_mappings.csv' CSV HEADER"
```
```bash
# raw_ingestions -- la tabla nueva inserta archivo_url en la posición 5; se queda NULL en lo migrado (no hay backup en B2 de archivos históricos)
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

## Paso 5 — Bucket en Backblaze B2

1. En el panel de Backblaze (misma cuenta que ya usan para los backups de Postgres): crear bucket privado `nymoflow-raw`.
2. Generar una Application Key restringida solo a ese bucket (no la master key de la cuenta).
3. Guardar `keyID`, `applicationKey`, nombre del bucket y el endpoint S3 (lo muestra el panel) en Vaultwarden.
4. En el servidor, agregar a `/opt/flow/.env`:
   ```
   B2_KEY_ID=<de Vaultwarden>
   B2_APPLICATION_KEY=<de Vaultwarden>
   B2_BUCKET=nymoflow-raw
   B2_ENDPOINT=s3.<region>.backblazeb2.com
   ```

**Verificar**: confirmar en el `docker-compose.yml` que el servicio que va a correr `ingesta.py` tiene estas 4 variables en su `environment`. Reversible: es solo configuración, no toca datos.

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

def _copiar_a_b2(ruta: Path, tenant_slug: str, fuente: str) -> str:
    cliente = boto3.client(
        "s3",
        endpoint_url=f"https://{os.environ['B2_ENDPOINT']}",
        aws_access_key_id=os.environ["B2_KEY_ID"],
        aws_secret_access_key=os.environ["B2_APPLICATION_KEY"],
    )
    clave = f"{tenant_slug}/{fuente}/{date.today().strftime('%Y-%m')}/{ruta.name}"
    cliente.upload_file(str(ruta), os.environ["B2_BUCKET"], clave)
    return clave
```

`aterrizar_en_bronze()` no recibe `tenant_slug` hoy, solo `tenant_id` (UUID) — agregarlo como parámetro nuevo de la función (`cargar_tenant()` ya lo tiene disponible, es el mismo valor que usa para `conectar_tenant()`). `fuente` puede ser simplemente `ruta.stem` (el nombre del archivo sin extensión) si no hace falta algo más específico.

Llamar a `_copiar_a_b2()` como la primera línea de `aterrizar_en_bronze()`, y pasar la `clave` devuelta hasta `_aterrizar_crudo()` para guardarla en `archivo_url` al insertar en `raw_ingestions` — sigue siendo una conexión sola, solo a `nymoflow_bronze` (`docs/19` sección 1.1); `normalizar_a_silver()` no necesita tocar esto.

**Orden importante**: subir a B2 primero, insertar en Postgres después. Si el `INSERT` falla, el archivo ya está a salvo en B2 y se puede reintentar solo la parte de Postgres.

**Verificar**: correr `ingesta.py` a mano contra un archivo de prueba (`--tenant tenant_002 --tenant-id <uuid-real>`), confirmar que aparece en el panel de B2 (`nymoflow-raw/tenant_002/...`) y que `archivo_url` en `nymoflow_bronze.tenant_002.raw_ingestions` tiene esa misma ruta.

---

## Paso 8 — Reconfigurar las credenciales Postgres de n8n

Cada nodo Postgres de n8n que hoy apunta a `nymoflow` necesita apuntar a la base correcta según qué tabla consulta: `nymoflow_core` para `tenant_users`/`conversations`/`solicitudes_pendientes` (nodo 3 "Buscar tenant" y nodo 11 "Guardar conversación"), `nymoflow_silver` para `entities`/`events`, `nymoflow_bronze` para `raw_ingestions`. Esto implica **crear varias credenciales Postgres nuevas en n8n** (una por base), no reusar la credencial única de hoy — revisar nodo por nodo cuál usa cuál (`docs/06` sección 9: son 6 nodos vigentes, 1-4 y 10-11 — los antiguos 5-9 ya no existen como nodos de n8n, esa lógica vive en `servicio-razonamiento` desde el rediseño del 2026-08-11).

**Problema real que este paso no resuelve solo, anotado para no ocultarlo**: el nodo 3 hoy hace `SELECT ... FROM tenant_users WHERE phone = <from>` contra una sola tabla compartida entre todos los clientes. Con la separación por esquema, `tenant_users` vive dentro de `nymoflow_core.<cliente>` — ya no hay una tabla única para buscar por teléfono sin saber antes a qué cliente pertenece. Resolución correcta: dos consultas encadenadas, no una — (1) `SELECT slug FROM compartido.tenants WHERE whatsapp_phone_id = <to>` (tabla sí compartida, sin ambigüedad) para saber el esquema, (2) recién ahí `SELECT ... FROM <slug>.tenant_users WHERE phone = <from>` para confirmar que el remitente es un usuario autorizado de ese cliente. **No bloqueante hoy** — Tienda de Prueba es el único cliente real en WhatsApp, así que el nodo 3 puede seguir apuntando fijo a su esquema mientras tanto — pero esto tiene que resolverse de verdad **antes del segundo cliente real en WhatsApp**, mismo criterio que ya advierte `docs/17`/`docs/18` para el aprovisionamiento de esquemas.

**Verificar regresión** (no seguir si esto falla): mandar por WhatsApp real la misma pregunta ya documentada en `docs/15` ("¿Debería comprar el artículo A?") y confirmar que la respuesta sigue siendo la misma de siempre.

---

## Paso 9 — Integración de Google Drive para las 4 empresas dummy

Primera fuente real que se conecta — sirve de plantilla para las que sigan (correo).

1. Usar el Drive de la cuenta madre del proyecto (`nymo.admin@gmail.com`, `BITACORA.md` Etapa 00) — estos 4 son tenants internos de prueba, no clientes reales con su propia cuenta de Google que autorizar. Dentro de ese Drive, crear una carpeta por cada uno de los 4 tenants (mismos nombres del paso 2).
2. Autorizar acceso vía OAuth (con esa cuenta) y guardar la conexión en `nymoflow_core.<tenant>.tenant_integrations`, una fila por tenant (`provider='google_drive'`). Para un cliente real, en cambio, se autoriza con la cuenta de Google del cliente, no con la cuenta madre.
3. **Un solo workflow de n8n, no 4** — 4 nodos "Google Drive Trigger" (uno por carpeta), todos alimentando el mismo procesamiento después. Sondeo cada 15-30 minutos (definir la cadencia exacta y dejarla anotada — es lo que después se le comunica al cliente real).
4. Cuando un trigger detecta un archivo nuevo: n8n lo descarga (nodo nativo de Drive) a una ruta temporal, y llama a `ingesta.py --tenant <slug> --tenant-id <uuid> --archivo <ruta_temporal>` — desde ahí, `ingesta.py` hace lo del paso 7: sube a B2 y aterriza en `nymoflow_bronze`, nada más. n8n nunca sube directo a B2 — eso lo hace siempre `ingesta.py`. Encadenado después (nodo "HTTP Request" nuevo), n8n llama a `servicio-normalizacion` con el `archivo_url` que ese aterrizaje acaba de generar — ese segundo paso, aparte, es el que mapea y escribe en `nymoflow_silver` (`docs/19`/`20`).

   **Corrección de alcance (`docs/19` sección 1.1)**: versiones anteriores de este runbook describían `ingesta.py` escribiendo en `nymoflow_bronze` **y** `nymoflow_silver` en la misma llamada, con la misma conexión. Eso ya no es válido con las 4 bases separadas — ninguna conexión puede escribir en dos bases a la vez, ni por mantenimiento ni por gestión de permisos. `ingesta.py` queda acotado solo a Bronze; la normalización a Silver se separó a `servicio-normalizacion`, con su propia conexión.

**Del lado de Sergio (no es este runbook, pero desbloquea la prueba)**: un script que corre `laboratorio-tenants/simular_dia.py` una vez al día por tenant dummy y sube el archivo generado a la carpeta de Drive correspondiente, en vez de escribir directo a Postgres como hace hoy.

**Verificar**: al día siguiente de que las dos partes estén activas, sin subir nada a mano, debe aparecer un archivo nuevo en Drive y una fila nueva en `nymoflow_bronze.tenant_002.raw_ingestions` (o el esquema del tenant dummy que corresponda) con `archivo_url` apuntando a B2.

---

## Antes del segundo cliente real

Los pasos 2-4 fueron a mano para 5 tenants porque el proyecto está arrancando. **Antes de agregar un cliente nuevo, esto tiene que ser un script parametrizado por `slug`** que corra las 4 secciones en las 4 bases — repetir esto a mano cada vez es exactamente el costo operativo que ya advierte `docs/17` en la sección de herramientas.

---

## Si algo falla en cualquier paso

Los pasos 1-2 y 4 son reversibles o aditivos (crear base/esquema/tablas no borra nada). El paso 3 es el único que mueve datos reales — tiene respaldo previo, y `nymoflow` (la base vieja) no se borra hasta confirmar que todo funciona. Los pasos 5-9 son aditivos o de código nuevo, no tocan lo existente. Ante cualquier duda, comparar contra el respaldo del paso 3.
