# Runbook — procesamiento Bronze → Silver (para quien tenga acceso SSH)

> Complementa `docs/19-etapa-bronze-silver.md` (ahí está el qué y el por qué). Depende de que `docs/18` (Bronze) ya esté aplicado — las 4 bases y el esquema del cliente de prueba tienen que existir antes de esto.

**Contexto rápido, por si no lo tienes**: Bronze ya deja el dato crudo en `nymoflow_bronze.<cliente>.raw_ingestions` — eso lo hace el paso de aterrizaje (`docs/17`/`18`), que se queda como está y solo escribe ahí. Esta etapa arranca donde termina ese paso: un servicio nuevo, aparte, que solo conecta a `nymoflow_silver`/`nymoflow_core` (nunca a `nymoflow_bronze` salvo para marcar la fila como procesada), y hace dos cosas encadenadas: primero normalización (mapea columnas, valida tipos, escribe `entities`/`events`), después reglas de negocio (calcula lo que el cliente haya pedido — promedios, totales — y lo guarda en una tabla nueva, `indicadores`). Las funciones de normalización ya existen como código puro (`laboratorio-tenants/ingesta.py`), corridas a mano por CLI hoy; este runbook las reutiliza dentro de un servicio nuevo con conexión propia — no envuelve el código viejo tal cual, porque ese mezclaba Bronze y Silver en una sola conexión (`docs/19` sección 1.1).

---

## Paso 1 — Crear las tablas que faltan: `tenant_data_dictionary` e `indicadores`

```bash
scp -i ~/.ssh/nymoflow_server migraciones/007_diccionario_e_indicadores.sql root@161.97.123.182:/opt/flow/
ssh -i ~/.ssh/nymoflow_server root@161.97.123.182
docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow_core   -f /opt/flow/007_diccionario_e_indicadores.sql
docker exec -i flow-postgres-1 psql -U n8n_flow -d nymoflow_silver -f /opt/flow/007_diccionario_e_indicadores.sql
```

El archivo trae las 2 secciones juntas, separadas por `-- ==========` — cada corrida contra una base solo ejecuta la sección que le corresponde (revisar el output de cada una, no asumir que las 2 salieron limpias).

**Verificar**: `\d tienda_prueba.tenant_data_dictionary` en `nymoflow_core` y `\d tienda_prueba.indicadores` en `nymoflow_silver` deben mostrar las tablas nuevas, vacías.

---

## Paso 2 — Separar aterrizaje (Bronze) de normalización (Silver), y exponer esta última como servicio HTTP

**Corrección de alcance, importante**: hoy `laboratorio-tenants/ingesta.py` (`cargar_archivo()`) hace las dos cosas en una sola llamada, con una sola conexión a una sola base — aterriza en Bronze (`_aterrizar_crudo`) y normaliza a Silver (`entities`/`events`) seguido. Eso ya no es válido con las 4 bases separadas: no puede haber una conexión que escriba en dos bases a la vez (`docs/19` sección 1.1). Esto no es "envolver lo que ya existe", es partirlo en dos:

1. **Aterrizaje (se queda donde está, solo se le quita lo que no le corresponde)**: `_aterrizar_crudo()` sigue igual, conexión únicamente a `nymoflow_bronze`. Se sigue disparando como hoy — n8n llama a este paso primero (`docs/18` paso 9, ya corregido ahí).
2. **Normalización (código nuevo, `servicio-normalizacion/`)**: un endpoint `POST /normalizar` (FastAPI, mismo patrón que `servicio-razonamiento/main.py`) que recibe `{tenant_slug, tenant_id, archivo_url, fuente}` — el `archivo_url` es el puntero a B2 que el paso 1 acaba de generar. Este servicio **descarga el archivo de B2 usando ese puntero** (no lee `raw_ingestions` de Bronze) y reutiliza las funciones puras que ya existen (`proponer_mapeo`, `normalizar_entidades`, `normalizar_eventos`, `validar_mapeo_estructura` — ninguna toca la base de datos, se importan tal cual). Lo que sí es código nuevo es la capa de conexión: abre una conexión a `nymoflow_silver` y otra a `nymoflow_core`, y en **cada una**, apenas conecta, corre `SET search_path TO {tenant_slug}, public;` — así ninguna consulta necesita calificar el esquema a mano y el mismo código sirve para cualquier tenant. Si necesita marcar la fila de Bronze como procesada (`docs/19` sección 6), usa una tercera conexión, de solo `UPDATE` sobre `raw_ingestions` — nunca la conexión de Silver.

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

Un runner genérico (dentro del servicio) importa el módulo del tenant por `slug`, corre cada regla de `REGLAS`, y hace `INSERT ... ON CONFLICT (tenant_id, indicador_key, periodo_inicio, periodo_fin, entity_id) DO UPDATE` en `indicadores`. Si el módulo no existe para ese `slug` (`ModuleNotFoundError`), no es un error — significa que ese tenant no tiene reglas todavía.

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
