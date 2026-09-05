# Runbook — procesamiento Bronze → Silver (para quien tenga acceso SSH)

> Complementa `docs/19-etapa-bronze-silver.md` (ahí está el qué y el por qué). Depende de que `docs/18` (Bronze) ya esté aplicado — las 4 bases y el esquema del cliente de prueba tienen que existir antes de esto.

**Contexto rápido, por si no lo tienes**: Bronze ya deja el dato crudo en `nymoflow_bronze.<cliente>.raw_ingestions` — eso lo hace el paso de aterrizaje (`docs/17`/`18`), que se queda como está y solo escribe ahí. Esta etapa arranca donde termina ese paso: un servicio nuevo, aparte, que solo conecta a `nymoflow_silver`/`nymoflow_core` (nunca a `nymoflow_bronze` salvo para marcar la fila como procesada), y hace dos cosas encadenadas: primero normalización (mapea columnas, valida tipos, escribe `entities`/`events`), después reglas de negocio (calcula lo que el cliente haya pedido — promedios, totales — y lo guarda en una tabla nueva, `indicadores`). Las funciones de normalización ya existen como código puro (`laboratorio-tenants/ingesta.py`), corridas a mano por CLI hoy; este runbook las reutiliza dentro de un servicio nuevo con conexión propia — no envuelve el código viejo tal cual, porque ese mezclaba Bronze y Silver en una sola conexión (`docs/19` sección 1.1).

---

## Paso 1 — Crear las tablas que faltan: `tenant_data_dictionary` e `indicadores`

**Corrección aplicada 2026-09-04, mismos 2 bugs que ya se habían encontrado con la migración 006 (`docs/18` paso 3)**: `-f /opt/flow/...` falla siempre (esa ruta no está montada dentro del contenedor), y correr el archivo completo contra una sola base no falla en la sección ajena — la crea igual, en la base equivocada, sin ningún error visible. Hay que extraer cada sección y correr solo esa contra su base:

```bash
awk '/^-- ========== nymoflow_core/{f=1;next}/^-- ========== nymoflow_silver/{f=0}f'          migraciones/007_diccionario_e_indicadores.sql | sed '/^-- (conectar con/d' > /tmp/007_core.sql
awk '/^-- ========== nymoflow_silver/{f=1;next}/^-- ========== Nota para el segundo cliente/{f=0}f' migraciones/007_diccionario_e_indicadores.sql | sed '/^-- (conectar con/d' > /tmp/007_silver.sql

scp -i ~/.ssh/nymoflow_server /tmp/007_core.sql /tmp/007_silver.sql root@161.97.123.182:/opt/flow/
ssh -i ~/.ssh/nymoflow_server root@161.97.123.182 "docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow_core   < /opt/flow/007_core.sql"
ssh -i ~/.ssh/nymoflow_server root@161.97.123.182 "docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow_silver < /opt/flow/007_silver.sql"
```

**Verificar**: `\d tienda_prueba.tenant_data_dictionary` en `nymoflow_core` y `\d tienda_prueba.indicadores` en `nymoflow_silver` deben mostrar las tablas nuevas, vacías. **Ya aplicado y verificado contra el servidor real, 2026-09-04** — ambas tablas existen, vacías.

**Corrección 2026-09-04, encontrada probando el paso 2 contra `tenant_003` real**: `tenant_data_dictionary` (no `indicadores`) también hace falta para los 4 tenants dummy — `normalizar_a_silver()` la requiere sin condición, no es opcional como se había asumido. Ya creada para los 4 (`tenant_002` a `tenant_005`, solo la sección `tenant_data_dictionary` de la migración 007, no `indicadores`).

---

## Paso 2 — Exponer la normalización (Silver) como servicio HTTP

**Ojo con el alcance de este paso — solo normalización, no aterrizaje.** `aterrizar_en_bronze()` NO es responsabilidad de este documento ni de `servicio-normalizacion` — sigue siendo de Ingesta→Bronze (`docs/17`/`18`, sección 1.1 de `docs/19`), disparada como ya describe `docs/18` paso 9 punto 4 (n8n llama a `ingesta.py` por CLI/Execute Command, no por HTTP). Si en algún momento también hace falta exponerla como HTTP, esa decisión y ese trabajo van en `docs/18`, no acá — este runbook solo construye el paso de normalización.

**Ya hecho (2026-08-25), a nivel de código**: `laboratorio-tenants/ingesta.py` ya no mezcla Bronze y Silver en una conexión — `normalizar_a_silver(conn_silver, conn_core, ...)` toca solo `nymoflow_silver`+`nymoflow_core`, nunca `raw_ingestions`, con `conectar_tenant(dbname, tenant_slug)` fijando `search_path` y validando el slug antes de conectar. Hay pruebas nuevas en `laboratorio-tenants/tests/test_ingesta.py` que verifican la separación con conexiones falsas.

**Lo que falta de verdad**: envolver `normalizar_a_silver()` como el endpoint `POST /normalizar` de `docs/19` sección 2 — `servicio-normalizacion/`, FastAPI, mismo patrón que `servicio-razonamiento/main.py`. Recibe `{tenant_slug, tenant_id, archivo_url, fuente}` (el `archivo_url` es el puntero al bucket — MinIO local por ahora, `docs/18` paso 5 — que el paso de aterrizaje ya generó) — el endpoint descarga el archivo del bucket con ese puntero (no lee `raw_ingestions` de Bronze) y llama a `normalizar_a_silver()`. Si necesita marcar la fila de Bronze como procesada (`docs/19` sección 6), abre una tercera conexión, de solo `UPDATE` sobre `raw_ingestions` — nunca la conexión de Silver.

**Esto es desarrollo de código, no un comando de servidor** — no hay un paso literal de shell que darte acá.

---

## Paso 3 — Validación de tipo y formato (Etapa A, `docs/19` sección 3 punto 4)

Dos cosas que agregar dentro de `normalizar_entidades`/`normalizar_eventos` (`laboratorio-tenants/ingesta.py`):

1. Extender `GRAMATICA_MAPEO` con un campo opcional `tipos_esperados` (`{"attributes.precio_unitario": "numerico"}`) para que `proponer_mapeo()` también lo proponga cuando ve un archivo nuevo.
2. Antes de guardar cada campo marcado como `numerico`, intentar convertirlo; si falla, guardar `None` en ese campo puntual (no descartar la fila) y anotar en `metadata.campos_descartados` cuál fue y por qué:

```python
def _limpiar_numerico(valor, campo: str, metadata: dict) -> float | None:
    if valor is None:
        return None
    try:
        return float(valor)
    except (TypeError, ValueError):
        metadata.setdefault("campos_descartados", []).append({"campo": campo, "valor_original": str(valor)})
        return None
```

Aplica igual el criterio de "no lo tomamos" a caracteres que puedan romper el guardado (saltos de línea sueltos, caracteres de control) en cualquier campo de texto — una función `sanitizar_texto()` genérica, llamada desde `_limpiar()`.

**Esto es desarrollo de código.**

---

## Paso 4 — Catálogo de reglas de negocio + primer archivo por tenant (Etapa B, `docs/19` sección 4)

Crear `servicio-normalizacion/reglas_negocio/catalogo.py` con las primeras funciones reutilizables. Usan la misma conexión a `nymoflow_silver` que el paso 2 ya deja con `search_path` fijado al esquema del cliente — por eso las consultas van a tabla sin calificar esquema (`events`, no `tienda_prueba.events`), y la misma función sirve para cualquier tenant:

```python
def promedio_periodo(conn, tenant_id: str, entity_type: str, metric: str, dias: int) -> float | None:
    with conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT AVG(e.{metric}) FROM events e
            JOIN entities en ON en.id = e.entity_id
            WHERE e.tenant_id = %s AND en.entity_type = %s
              AND e.event_date >= CURRENT_DATE - %s * INTERVAL '1 day'
            """,
            (tenant_id, entity_type, dias),
        )
        return cur.fetchone()[0]
```

(`suma_periodo`, `conteo_periodo`, `top_n` siguen la misma forma — parámetros genéricos, sin nada de un cliente en particular.)

Crear el primer archivo por tenant, `servicio-normalizacion/reglas_negocio/tienda_prueba.py` (solo si Tienda de Prueba ya tiene una regla pedida — si no, este paso se salta, no es obligatorio por cliente):

```python
from . import catalogo

REGLAS = [
    {
        "key": "promedio_ventas_mensual",
        "fn": catalogo.promedio_periodo,
        "params": {"entity_type": "producto", "metric": "amount", "dias": 30},
    },
]
```

Un runner genérico (dentro del servicio) importa el módulo del tenant por `slug`, corre cada regla de `REGLAS`, y hace `INSERT ... ON CONFLICT (tenant_id, indicador_key, periodo_inicio, periodo_fin, (COALESCE(entity_id, '00000000-0000-0000-0000-000000000000'::uuid))) DO UPDATE` en `indicadores`. **Ojo**: el `ON CONFLICT` tiene que calzar exacto con el índice único de `migraciones/007` (`idx_indicadores_unico`, con `COALESCE`) — un `ON CONFLICT` sin el `COALESCE` no matchea ese índice (encontrado en auditoría 2026-08-25: sin esto, un indicador sin entidad puntual como "promedio de ventas del mes" se duplicaba en cada corrida en vez de actualizarse). Si el módulo no existe para ese `slug` (`ModuleNotFoundError`), no es un error — significa que ese tenant no tiene reglas todavía.

**Esto es desarrollo de código.**

---

## Paso 5 — Encadenar Etapa B después de Etapa A

Dentro del mismo endpoint `POST /normalizar` (paso 2): al terminar de escribir `entities`/`events` sin error, llamar al runner del paso 4 con el mismo `tenant_slug`/`tenant_id`, antes de devolver la respuesta a n8n. Un error en una regla puntual de Etapa B se loguea y se salta esa regla — nunca revierte lo que Etapa A ya escribió en Silver (`docs/19` sección 6).

**Esto es desarrollo de código.**

---

## Paso 6 — Columna de error en Bronze

```sql
-- Conectado a nymoflow_bronze, esquema de cada cliente:
ALTER TABLE tienda_prueba.raw_ingestions ADD COLUMN error_mensaje TEXT;
```

Cuando el mapeo falla (Etapa A paso 2 de `docs/19`), se guarda el motivo acá en vez de descartar la fila en silencio (`processed` queda `false`).

**Verificar**: `\d tienda_prueba.raw_ingestions` en `nymoflow_bronze` debe mostrar la columna nueva.

---

## Paso 7 — Rol de Postgres propio para el servicio de normalización

No reutilizar `n8n_flow` (dueño de todo). Permisos acotados por base, según lo que cada una necesita de verdad (`docs/19` sección 1.1 y 8) — el rol es el mismo en las 3 bases (los roles de Postgres son globales al servidor), pero los `GRANT` se corren por separado, cada uno conectado a su base:

```bash
docker exec -it flow-postgres-1 psql -U n8n_flow -d flow -c "CREATE ROLE servicio_normalizacion LOGIN PASSWORD '<generar con openssl rand -base64 24, guardar en Vaultwarden>';"
```

```bash
# nymoflow_bronze: SOLO actualizar processed/error_mensaje, nunca insertar ni leer de más
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow_bronze -c "GRANT UPDATE (processed, error_mensaje) ON tienda_prueba.raw_ingestions TO servicio_normalizacion;"
```

```bash
# nymoflow_silver: lectura/escritura completa del esquema del cliente
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow_silver -c "GRANT ALL ON ALL TABLES IN SCHEMA tienda_prueba TO servicio_normalizacion;"
```

```bash
# nymoflow_core: tenant_data_dictionary completo, tenants solo lectura
docker exec -it flow-postgres-1 psql -U n8n_flow -d nymoflow_core -c "
GRANT ALL ON tienda_prueba.tenant_data_dictionary TO servicio_normalizacion;
GRANT USAGE ON SCHEMA compartido TO servicio_normalizacion;
GRANT SELECT ON compartido.tenants TO servicio_normalizacion;
"
```

Repetir los `GRANT` de cada esquema por cada cliente nuevo que se aprovisione (`docs/18`, nota de "antes del segundo cliente real" — aplica igual acá).

**Verificar**: conectar con este rol y confirmar que `SELECT * FROM compartido.capacidades` (en `nymoflow_core`) falla por permisos — no necesita verlas, ese servicio nunca las toca.

---

## Paso 8 — Validar el `slug` antes de escribir

Dentro del servicio (paso 2), antes de cualquier `INSERT`: `SELECT slug FROM compartido.tenants WHERE slug = %s` — si no devuelve fila, rechazar la petición en vez de escribir en un esquema que no está registrado.

**Esto es desarrollo de código.**

---

## Si algo falla en cualquier paso

Los pasos 1, 6 y 7 son SQL real y reversible (crear tabla/columna/rol no borra nada). Los pasos 2-5 y 8 son desarrollo — si algo no cuadra con lo que ya existe en `ingesta.py`, pausar y revisar contra `docs/19` antes de improvisar. El paso 4 en particular: si una fórmula del catálogo no alcanza para lo que un cliente pidió, no forzarla — es señal de que hace falta una fórmula nueva en `catalogo.py`, no un caso especial dentro del archivo del tenant.
