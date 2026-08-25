# Runbook — Ingesta → Raw (para quien tenga acceso SSH)

> Complementa `docs/17-etapa-ingesta-capa-raw.md` (ahí está el qué y el por qué). Esto es la secuencia literal, en orden — no sigas al paso siguiente si el "verificar" de un paso no da lo esperado.

**Contexto rápido, por si no lo tienes**: hoy toda la info de "Tienda de Prueba" (el cliente de prueba) vive en la base `nymoflow`, esquema `public`, junto con las tablas de cualquier otro cliente que se agregue después — eso hay que separarlo. Además, ningún archivo original (Excel/PDF/foto) se guarda en ningún lado hoy — solo se lee su contenido y se descarta. Este runbook cierra esos dos huecos y deja lista la integración de Google Drive para 4 tenants de prueba (dummies) — sin construir todavía un ejemplo de la otra rama (fuente con API propia), porque no hay ningún cliente real conectado así todavía.

---

## Paso 1 — Esquemas + columna `slug` en `tenants`

```bash
scp -i ~/.ssh/nymoflow_server migraciones/005_esquema_cliente.sql root@161.97.123.182:/opt/flow/
ssh -i ~/.ssh/nymoflow_server root@161.97.123.182
docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow < /opt/flow/005_esquema_cliente.sql
```

Esto crea los 5 esquemas (`tienda_prueba`, `tenant_002` a `tenant_005`) y agrega `tenants.slug` — la columna que le dice al sistema a qué esquema de Postgres corresponde cada `tenant_id` (sin esto, no hay forma de que n8n/`ingesta.py` sepan dónde escribir).

**Verificar**: `docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow -c "\dn"` — deben aparecer los 5 junto a `public`. Y `\d tenants` debe mostrar la columna `slug`.

---

## Paso 2 — Mover las tablas de Tienda de Prueba a su esquema

Solo Tienda de Prueba tiene datos reales hoy — por eso se mueve lo que ya existe, en vez de crear tablas nuevas (eso es el paso 3, para los dummies).

```bash
docker exec -it flow-postgres-1 pg_dump -U n8n_flow --schema-only nymoflow > /opt/flow/backups/nymoflow_antes_de_esquemas_$(date +%Y%m%d).sql
```

Con el respaldo hecho:
```sql
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow -c "
ALTER TABLE raw_ingestions SET SCHEMA tienda_prueba;
ALTER TABLE entities SET SCHEMA tienda_prueba;
ALTER TABLE events SET SCHEMA tienda_prueba;
ALTER TABLE entity_relations SET SCHEMA tienda_prueba;
ALTER TABLE tenant_users SET SCHEMA tienda_prueba;
ALTER TABLE source_mappings SET SCHEMA tienda_prueba;
ALTER TABLE tenant_integrations SET SCHEMA tienda_prueba;
ALTER TABLE conversations SET SCHEMA tienda_prueba;
ALTER TABLE solicitudes_pendientes SET SCHEMA tienda_prueba;
"
```
Se mueven las 9 — a diferencia de los dummies (paso 3), Tienda de Prueba ya tiene un flujo real de conversación por WhatsApp funcionando (`tenant_users`/`conversations`/`solicitudes_pendientes` incluidas), y separar sus tablas entre dos esquemas rompería eso. `tenants` se queda en `public` — no le pertenece a un solo cliente, es el registro de todos.

Marcar su fila con el `slug`:
```sql
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow -c "UPDATE tenants SET slug = 'tienda_prueba' WHERE name = 'Tienda de Prueba';"
```

**Verificar**: `\dt tienda_prueba.*` debe listar las 9 tablas.

Para que n8n no tenga que reescribir cada query con el nombre del esquema:
```sql
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow -c "ALTER ROLE n8n_flow IN DATABASE nymoflow SET search_path = tienda_prueba, public;"
docker compose restart n8n
```

**Verificar**: los datos siguen ahí, sin perder nada en el movimiento:
```sql
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow -c "SELECT count(*) FROM tienda_prueba.entities;"
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow -c "SELECT count(*) FROM tienda_prueba.events;"
```
Los números deben ser los mismos de antes de mover las tablas (comparar contra el respaldo si hace falta). Si algo no cuadra, no sigas al paso 3.

---

## Paso 3 — Crear las tablas en los 4 esquemas dummy

Estos 4 (`tenant_002` Minimercado La Colonial, `tenant_003` Transportes El Dorado, `tenant_004` Spa & Estética Bella Vida, `tenant_005` Comercializadora San José) no tienen tablas en ningún lado — el paso 1 solo creó el esquema, vacío. Y a diferencia de Tienda de Prueba, acá **no** se crean `tenant_users`/`conversations`/`solicitudes_pendientes` — esas son de la conversación por WhatsApp, no de esta etapa, y estos 4 tenants no van a tener ese flujo activo, solo se usan para probar la ingesta.

**Nota honesta**: sí se crean `entities`/`events`/`entity_relations`, aunque esas tablas pertenecen conceptualmente a Silver, no a Raw — se crean acá porque `ingesta.py` (el script real de hoy) las escribe en el mismo paso que aterriza el crudo, y sin ellas el script falla. No es una decisión de arquitectura de esta etapa, es una limitación del código actual que no se resuelve ahora (ver nota en `docs/17`).

Ejemplo con `tenant_002` (repetir igual para `tenant_003`, `tenant_004`, `tenant_005`, cambiando el nombre del esquema):

```sql
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow -c "
SET search_path TO tenant_002;

CREATE TABLE raw_ingestions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID,
  source TEXT NOT NULL,
  raw_payload JSONB NOT NULL,
  archivo_url TEXT,
  processed BOOLEAN DEFAULT false,
  processed_into_event_id UUID,
  received_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE entities (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID,
  entity_type TEXT NOT NULL,
  name TEXT NOT NULL,
  attributes JSONB,
  created_at TIMESTAMPTZ DEFAULT now(),
  UNIQUE (tenant_id, id)
);

CREATE TABLE events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID,
  entity_id UUID REFERENCES entities(id),
  event_type TEXT NOT NULL,
  event_date DATE NOT NULL,
  event_time TIME,
  quantity NUMERIC,
  amount NUMERIC,
  metadata JSONB,
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE entity_relations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID,
  parent_entity_id UUID NOT NULL,
  child_entity_id UUID NOT NULL,
  relation_type TEXT NOT NULL,
  created_at TIMESTAMPTZ DEFAULT now(),
  FOREIGN KEY (tenant_id, parent_entity_id) REFERENCES entities(tenant_id, id),
  FOREIGN KEY (tenant_id, child_entity_id) REFERENCES entities(tenant_id, id)
);

CREATE TABLE source_mappings (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID,
  source_name TEXT,
  column_map JSONB
);

CREATE TABLE tenant_integrations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID,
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
"
```

Su fila en `tenants` (en `public`, con el `slug` que ya identifica el esquema):
```sql
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow -c "
INSERT INTO tenants (name, whatsapp_phone_id, vertical, slug)
VALUES ('Minimercado La Colonial', 'lab-tenant-002', 'retail', 'tenant_002')
RETURNING id;
"
```
(cambiar nombre/vertical/slug para cada uno de los 4, usando los nombres de arriba). El `id` (UUID) que devuelve cada `INSERT` es el `tenant_id` real que usan las tablas de ese esquema.

**Verificar**: `\dt tenant_002.*` debe listar las 6 tablas, vacías (`count(*) = 0` en todas).

---

## Paso 4 — Bucket en Backblaze B2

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

## Paso 5 — Aplicar la migración del puntero al archivo, en los 5 esquemas

Ya existe como archivo real (`migraciones/004_archivo_original.sql`) — agrega `archivo_url` a `raw_ingestions`. Para Tienda de Prueba hace falta correrla (los dummies del paso 3 ya la incluyen en su `CREATE TABLE`):

```bash
scp -i ~/.ssh/nymoflow_server migraciones/004_archivo_original.sql root@161.97.123.182:/opt/flow/
ssh -i ~/.ssh/nymoflow_server root@161.97.123.182
docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow -c "SET search_path TO tienda_prueba;" -f /opt/flow/004_archivo_original.sql
```

**Verificar**: `\d tienda_prueba.raw_ingestions` debe mostrar la columna nueva.

---

## Paso 6 — `ingesta.py`: agregar la copia del archivo al bucket

Hoy `cargar_archivo(conn, tenant_id, ruta, mapeo, desde_fecha, origen_mapeo)` (en `laboratorio-tenants/ingesta.py`) lee el Excel/CSV y descarta el archivo. Agregar, **antes** de leerlo con pandas:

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

`cargar_archivo()` no recibe `tenant_slug` hoy, solo `tenant_id` (UUID) — agregarlo como parámetro nuevo de la función (ya está disponible en `tenants.slug`, se consulta una vez al arrancar el script, igual que ya se hace con `tenant_id` en la CLI de `ingesta.py --tenant tenant_002 --tenant-id <uuid>`, `docs/15`). `fuente` puede ser simplemente `ruta.stem` (el nombre del archivo sin extensión) si no hace falta algo más específico.

Llamar a `_copiar_a_b2()` como la primera línea de `cargar_archivo()`, y guardar la `clave` devuelta en `archivo_url` al insertar en `raw_ingestions` (columna ya agregada, pasos 3/5).

**Orden importante**: subir a B2 primero, insertar en Postgres después. Si el `INSERT` falla, el archivo ya está a salvo en B2 y se puede reintentar solo la parte de Postgres.

**Verificar**: correr `ingesta.py` a mano contra un archivo de prueba (`--tenant tenant_002 --tenant-id <uuid-real>`), confirmar que aparece en el panel de B2 (`nymoflow-raw/tenant_002/...`) y que `archivo_url` en `raw_ingestions` tiene esa misma ruta.

---

## Paso 7 — Integración de Google Drive para las 4 empresas dummy

Primera fuente real que se conecta — sirve de plantilla para las que sigan (correo).

1. Usar el Drive de la cuenta madre del proyecto (`nymo.admin@gmail.com`, `BITACORA.md` Etapa 00) — estos 4 son tenants internos de prueba, no clientes reales con su propia cuenta de Google que autorizar. Dentro de ese Drive, crear una carpeta por cada uno de los 4 tenants (mismos nombres del paso 3).
2. Autorizar acceso vía OAuth (con esa cuenta) y guardar la conexión en `tenant_integrations`, una fila por tenant (la tabla ya existe en cada esquema dummy desde el paso 3, se usa igual que para Gmail/Calendar — `provider='google_drive'`). Para un cliente real, en cambio, se autoriza con la cuenta de Google del cliente, no con la cuenta madre.
3. **Un solo workflow de n8n, no 4** — 4 nodos "Google Drive Trigger" (uno por carpeta), todos alimentando el mismo procesamiento después. Es el mismo "script reutilizado, parametrizado por cliente" del principio de `docs/17` — la lógica que sigue (descargar, subir a B2, cargar a Postgres) es una sola, solo cambia qué carpeta disparó el trigger. Sondeo cada 15-30 minutos (definir la cadencia exacta y dejarla anotada — es lo que después se le comunica al cliente real: "tus datos se actualizan cada X").
4. Cuando un trigger detecta un archivo nuevo: n8n lo descarga (nodo nativo de Drive) a una ruta temporal, y llama a `ingesta.py --tenant <slug> --tenant-id <uuid> --archivo <ruta_temporal>` (agregar este último argumento a la CLI si no existe) — desde ahí, `ingesta.py` hace lo del paso 6 (sube a B2, parsea, escribe en Postgres). n8n nunca sube directo a B2 — eso lo hace siempre `ingesta.py`, para que quede en un solo lugar del código, no repetido.

**Del lado de Sergio (no es este runbook, pero desbloquea la prueba)**: un script que corre `laboratorio-tenants/simular_dia.py` una vez al día por tenant dummy y sube el archivo generado a la carpeta de Drive correspondiente, en vez de escribir directo a Postgres como hace hoy.

**Verificar**: al día siguiente de que las dos partes estén activas, sin subir nada a mano, debe aparecer un archivo nuevo en Drive y una fila nueva en `tenant_002.raw_ingestions` (o el esquema del tenant dummy que corresponda) con `archivo_url` apuntando a B2.

---

## Si algo falla en cualquier paso

Los pasos 1-3 son reversibles o aditivos (crear esquema/tablas no borra nada; mover tablas tiene respaldo previo). Los pasos 4-7 son aditivos o de código nuevo, no tocan lo existente. Ante cualquier duda, comparar contra el respaldo del paso 2.
