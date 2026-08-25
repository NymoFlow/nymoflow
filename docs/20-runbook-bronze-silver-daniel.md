# Runbook — procesamiento Bronze → Silver (para quien tenga acceso SSH)

> ⚠️ **EN REVISIÓN (2026-08-25)** — asume la arquitectura de 4 bases descartada en `docs/17`. Se reescribe cuando se retome esta etapa.
>
> Complementa `docs/19-etapa-bronze-silver.md` (el qué y el por qué). Depende de que `docs/18` (Bronze) ya esté aplicado — las 4 bases y el esquema del cliente de prueba tienen que existir antes de esto.

---

## Paso 1 — Exponer la normalización como servicio HTTP

Hoy `laboratorio-tenants/ingesta.py` se corre a mano por CLI. Para que n8n lo pueda llamar (`docs/19` sección 2), necesita un endpoint — mismo patrón que ya existe en `servicio-razonamiento/main.py` (FastAPI). No es reescribir la lógica de normalización, es envolver las funciones que ya existen (`cargar_archivo`, `_aterrizar_crudo`) detrás de un endpoint tipo `POST /normalizar` que reciba `{tenant_slug, archivo_url, fuente}` y devuelva cuántas entidades/eventos escribió.

**Esto es desarrollo de código, no un comando de servidor** — no hay un paso literal de shell que darte acá.

---

## Paso 2 — Orden de escritura: B2 antes que Postgres, siempre

Al integrar el `_subir_a_b2` de `docs/18` paso 4 dentro del servicio nuevo: la subida a B2 va **antes** del `INSERT` en `raw_ingestions`, nunca después. Ruta determinística (`{tenant}/{fuente}/{año-mes}/archivo`, ya definida) para que un reintento no cree un archivo duplicado en B2. Si el `INSERT` falla después, el archivo ya está a salvo — se reintenta solo la escritura en Postgres.

---

## Paso 3 — Columna de error en Bronze

```sql
-- Conectado a nymoflow_bronze, esquema de cada cliente:
ALTER TABLE tienda_prueba.raw_ingestions ADD COLUMN error_mensaje TEXT;
```

Cuando la normalización falla (parseo, o la llamada a Claude del paso de limpieza/resolución de entidades), se guarda el motivo acá en vez de descartar la fila en silencio (`processed` queda `false`).

**Verificar**: `\d tienda_prueba.raw_ingestions` en `nymoflow_bronze` debe mostrar la columna nueva.

---

## Paso 4 — Rol de Postgres propio para el servicio de normalización

No reutilizar `n8n_flow` (dueño de todo). Un rol nuevo, con acceso solo a `nymoflow_bronze` y `nymoflow_silver`:

```sql
CREATE ROLE servicio_normalizacion LOGIN PASSWORD '<generar con openssl rand -base64 24, guardar en Vaultwarden>';
GRANT ALL ON ALL TABLES IN SCHEMA tienda_prueba TO servicio_normalizacion;  -- correr en nymoflow_bronze y en nymoflow_silver
GRANT USAGE ON SCHEMA compartido TO servicio_normalizacion;  -- en nymoflow_core, solo lectura de tenants
GRANT SELECT ON compartido.tenants TO servicio_normalizacion;
```

Repetir el `GRANT` de cada esquema por cada cliente nuevo que se aprovisione (`docs/18`, nota de "antes del segundo cliente real" — aplica igual acá).

**Verificar**: conectar con este rol y confirmar que `SELECT * FROM compartido.capacidades` (en `nymoflow_core`) falla por permisos — no necesita verlas, ese servicio nunca las toca.

---

## Paso 5 — Validar el `slug` antes de escribir

Dentro del servicio (paso 1), antes de cualquier `INSERT`: `SELECT slug FROM compartido.tenants WHERE slug = %s` — si no devuelve fila, rechazar la petición en vez de escribir en un esquema que no está registrado. Defensa en profundidad, barata de agregar.

---

## Si algo falla en cualquier paso

Los pasos 3-4 son SQL real y reversible. Los pasos 1-2 y 5 son desarrollo — si algo no cuadra con lo que ya existe en `ingesta.py`, pausar y revisar contra `docs/12-flujos-tecnicos-detallados.md` antes de improvisar.
