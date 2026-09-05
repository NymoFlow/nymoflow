# Etapa 2: procesamiento Bronze → Silver

> Documento interno. No usar este lenguaje frente al cliente — ver `reglas-de-escritura.md`.
>
> Alcance: **solo** cómo se procesa un dato que ya aterrizó en Bronze (`docs/17`) hasta que queda escrito en Silver — herramienta, dónde corre, quién lo dispara, cuándo, manejo de errores y seguridad de esta transición. Lo que pasa después con eso en Silver (Silver → Gold, el perfil del cliente, capacidades) es la siguiente etapa, aparte — `docs/21`.

## Objetivo

Llevar un dato de Bronze (crudo, tal cual llegó) a Silver (limpio, mapeado a `entities`/`events`, y con la información de negocio ya calculada que el cliente pidió). Lo que pasa con ese dato en Gold no es parte de este documento.

## 1. Dos sub-etapas, no una — y por qué no se organizan igual

```
Bronze (raw_ingestions)
        │
        ▼
┌───────────────────────────┐
│ Etapa A — normalización   │  motor único, reutilizable
│ y reglas simples          │  (mapeo + tipos + limpieza)
└───────────────────────────┘
        │
        ▼
Silver: entities / events / entity_relations
        │
        ▼
┌───────────────────────────┐
│ Etapa B — reglas de       │  catálogo compartido +
│ negocio e indicadores     │  un archivo por tenant
└───────────────────────────┘
        │
        ▼
Silver: indicadores
```

Las dos etapas corren dentro del mismo servicio (`servicio-normalizacion/`, sección 2), una después de la otra, pero se organizan distinto por una razón concreta:

- **Etapa A**: lo único que cambia de un cliente a otro es un *dato de configuración* — qué columna de su Excel es cuál campo canónico. El código que aplica ese mapeo es idéntico para todos. Por eso es **un motor único**, y el mapeo vive en una tabla (el catálogo/diccionario), no en código repetido por cliente. La lógica de mapeo/normalización ya existe, construida y probada, en `laboratorio-tenants/ingesta.py` (sección 1.1 aclara qué de ahí se reutiliza tal cual y qué se reescribe).
- **Etapa B**: lo que cambia de un cliente a otro es la lógica misma — qué promedios, qué totales, qué agrupaciones le importan a ese negocio en particular. Eso si es distinto por cliente de verdad, así que **sí es un archivo por tenant** — mismo patrón que ya existe en este repo: `laboratorio-tenants/datos_comunes.py` (compartido) + un archivo por tenant que lo usa (`generar_datos.py`, `simular_dia.py`). Acá se repite esa forma: un catálogo de fórmulas reutilizables + un archivo por tenant que declara cuáles le aplican.

No hay contradicción entre "un servicio, no un proceso por cliente" (la infraestructura) y "un script por tenant" (la Etapa B): el servicio sigue siendo uno solo, corriendo en un solo contenedor; lo que varía por tenant es un archivo de configuración que ese servicio importa en tiempo de ejecución, no un proceso ni un contenedor nuevo por cliente.

## 1.1 El procesamiento se separa igual que los datos

Los datos ya están separados por capa — una base de Postgres por capa, nunca mezcladas (`docs/17`). Eso mismo tiene que ser cierto del código que los escribe: **ninguna función abre una sola conexión y escribe en dos bases a la vez**, ni por mantenimiento ni por gestión de permisos — mezclar las dos cosas en un mismo paso es exactamente el error que la separación de bases quería evitar.

Hasta el 2026-08-25, `laboratorio-tenants/ingesta.py` sí las mezclaba: `cargar_archivo()` aterrizaba en Bronze (`raw_ingestions`) y normalizaba a Silver (`entities`/`events`) con la misma conexión, a una sola base (`DB_NAME`). Eso ya no era válido con las 4 bases separadas, y `docs/17` (línea "Nota, ya resuelta en `docs/19`") lo había dejado anotado como pendiente de acá. **Ya se separó, a nivel de código** (no solo de documento) en dos responsabilidades, cada una con su propia conexión:

- **`aterrizar_en_bronze(conn_bronze, tenant_id, ruta)`** — conexión únicamente a `nymoflow_bronze`. Sigue siendo responsabilidad de Ingesta→Bronze (`docs/17`/`18`) — no cambió de dueño ni de etapa, solo se le quitó la parte que no le corresponde. Ver corrección aplicada en `docs/18` paso 9.
- **`normalizar_a_silver(conn_silver, conn_core, ...)`** — conexión a `nymoflow_silver` (escribe) y `nymoflow_core` (lee `compartido.tenants`, lee/escribe `tenant_data_dictionary`). Nunca inserta en `raw_ingestions` — recibe el `DataFrame` que ya devolvió `aterrizar_en_bronze()`, no vuelve a leer el archivo ni toca Bronze.
- **`conectar_tenant(dbname, tenant_slug)`** — conecta y fija `SET search_path` al esquema del cliente, validando el slug primero (`_SLUG_VALIDO`) para que un slug con SQL suelto nunca llegue al `search_path` (ese comando no admite parámetros como los `INSERT`/`SELECT`).
- **`cargar_tenant()`** — abre las 3 conexiones (bronze/silver/core), llama a las dos funciones de arriba encadenadas, y las cierra al terminar. Es la que usa hoy el CLI del laboratorio.

Probado: `laboratorio-tenants/tests/test_ingesta.py` tiene pruebas nuevas que verifican con conexiones falsas que `aterrizar_en_bronze()` solo escribe en su conexión, y que `conectar_tenant()` rechaza un slug inválido antes de intentar conectar.

**Actualizado 2026-08-28**: el servicio ya existe (`servicio-normalizacion/`, FastAPI, desplegado y corriendo en el servidor real) — pero adelantado solo para Bronze (`POST /aterrizar`, construido durante `docs/18` paso 9/A8, para que n8n tuviera a quién llamar). **Lo que sigue pendiente de verdad**: el segundo endpoint, `normalizar_a_silver()` expuesto como paso HTTP separado — hoy esa función solo se invoca desde el CLI del laboratorio (`cargar_archivo()`), no desde el servicio. Cuando se construya, será un segundo endpoint dentro del mismo servicio (no uno nuevo), disparado por un evento de n8n distinto al de aterrizaje.

## 2. Herramienta, dónde, quién, cuándo

| Pieza | Herramienta | Dónde corre | Quién lo dispara | Cuándo |
|---|---|---|---|---|
| Etapa A — normalización | Servicio Python nuevo, `servicio-normalizacion/` (reutiliza las funciones puras de `laboratorio-tenants/ingesta.py` — sección 1.1 — detrás de un endpoint HTTP, mismo patrón FastAPI que `servicio-razonamiento`) | Contenedor Docker propio, mismo servidor y red interna, sin puerto público — igual que `flow-razonamiento-1` | n8n, nodo "HTTP Request", justo después de que el archivo aterriza en Bronze (`docs/17`/`18`) | Por evento, cada vez que llega un dato nuevo |
| Etapa B — reglas de negocio | Mismo servicio, mismo contenedor — un paso interno adicional, no un endpoint ni un contenedor distinto | Mismo contenedor que Etapa A | La propia Etapa A, internamente, apenas termina de escribir en `entities`/`events` sin error | Encadenado, inmediatamente después de Etapa A, mismo evento |

**Por qué un servicio aparte de `servicio-razonamiento` y no metido ahí**: perfiles de carga distintos. Razonamiento responde en el momento — el cliente espera por WhatsApp. Normalización puede tardar más con un archivo grande; si se traba, no debe afectar la velocidad de respuesta al cliente.

## 3. Etapa A — normalización y reglas simples, en detalle

Por cada archivo/dato nuevo que llega de n8n:

1. **Ya aterrizó en Bronze** — en un paso previo y separado (`docs/17`/`18`, sección 1.1). Este servicio nunca inserta en `raw_ingestions`; como mucho actualiza `processed`/`error_mensaje` de la fila que ya existe (sección 6). Recibe `archivo_url` (el puntero al bucket — MinIO local por ahora, ver `docs/18` paso 5 — que generó el aterrizaje) y lee el archivo desde ahí.
2. **Mapeo de columnas** — ¿qué columna de origen es cuál campo canónico? Ya construido: `proponer_mapeo()` (Claude, Sonnet) lo hace automáticamente la primera vez que ve un archivo con una estructura nueva; si ya se vio antes, se reutiliza lo guardado. Nunca se aplica en silencio — queda marcado `status='sugerido'` en el catálogo (`tenant_data_dictionary`) hasta que alguien lo confirme. **Esto es exactamente el "catálogo/diccionario" que evita reinventar la rueda por cada cliente nuevo.**
3. **Limpieza de columnas** — de todo lo que trae el archivo, solo se toman los campos que el mapeo declara (`columnas`, `metadata_columnas`); el resto se ignora. Ya construido, es lo que hace `normalizar_entidades`/`normalizar_eventos` hoy.
4. **Validación de tipo y formato — nueva, hay que agregarla**: para cada campo que el mapeo marca como numérico (`quantity`, `amount`, o un `attributes.*` que el agente identifique como número — se extiende `GRAMATICA_MAPEO` con un `tipos_esperados` opcional para que `proponer_mapeo` también lo proponga), si el valor de origen no convierte a número, **ese campo específico** queda `null` en vez de romper la fila entera — se registra en `metadata` que ese campo se descartó y por qué, no se pierde en silencio. Caracteres de control o espacios/saltos de línea sueltos que puedan romper el guardado se limpian con una función genérica (`sanitizar_texto`), aplicada a todo campo de texto, igual para todos los tenants.
5. **¿Entidad nueva o ya existe?** — resuelto por idempotencia (`external_id`), ya construido.
6. **Escribe en Silver**, esquema del cliente correspondiente: `entities`, `events`, `entity_relations`.

Termina ahí — la Etapa A nunca calcula agregados ni aplica reglas de negocio del cliente. Eso es la Etapa B, sección 4.

**Nota honesta sobre lo que falta de verdad**: las funciones puras — `proponer_mapeo`, `normalizar_entidades`, `normalizar_eventos`, `validar_mapeo_estructura` — no tocan la base de datos, ya están construidas y usadas en el laboratorio de 4 tenants dummy, y se reutilizan tal cual. El código que las envuelve (`aterrizar_en_bronze`, `normalizar_a_silver`, `conectar_tenant`, en `laboratorio-tenants/ingesta.py`) **ya se separó por capa** (sección 1.1) — eso ya no es trabajo pendiente. Lo que sí sigue pendiente: (a) exponer `normalizar_a_silver()` como segundo endpoint HTTP en `servicio-normalizacion/` — el de `aterrizar_en_bronze()` (`/aterrizar`) ya está construido y desplegado, ver nota 2026-08-28 arriba; (b) la validación de tipo/formato del punto 4; (c) crear `tenant_data_dictionary` en la estructura de 4 bases nueva, en el servidor real — la migración ya existe (`migraciones/007`), pero no se ha aplicado a ningún Postgres real todavía.

## 4. Etapa B — reglas de negocio e indicadores, en detalle

Esto es lo que responde a "el cliente siempre quiere ver el promedio de ventas del último mes" — información derivada, agrupada o resumida, que no es un hecho crudo (como una venta puntual) sino algo calculado a partir de varios.

**Estructura, calcada de `laboratorio-tenants/datos_comunes.py` + los scripts que la usan:**

- `servicio-normalizacion/reglas_negocio/catalogo.py` — funciones reutilizables, genéricas, sin nada de un cliente en particular: `promedio_periodo()`, `suma_periodo()`, `conteo_periodo()`, `top_n()`. Cada una recibe `(conn, tenant_id, entity_type, metric, dias, ...)` y devuelve un valor o una lista — no sabe nada de qué cliente la está llamando, y usa la misma conexión a `nymoflow_silver` que ya trae `search_path` fijado al esquema del cliente (sección 1.1) — ninguna consulta del catálogo califica tabla por esquema a mano, así la misma función sirve para cualquier tenant sin cambiar el SQL.
- `servicio-normalizacion/reglas_negocio/<slug>.py` — un archivo por tenant, **solo** cuando ese tenant tiene al menos una regla pedida. Declara una lista `REGLAS` que dice qué función del catálogo usar, con qué parámetros, y qué `indicador_key` le pone al resultado. Ejemplo (`tienda_prueba.py`):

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

- Un archivo nuevo no es un contenedor ni un proceso nuevo — es un módulo Python más que el servicio importa por `slug` (`importlib.import_module`). Si el tenant no tiene archivo todavía, la Etapa B simplemente no hace nada para él — no es un error, un cliente puede pasar semanas sin ninguna regla de negocio pedida.

**Dónde queda el resultado**: tabla nueva en Silver, esquema del cliente — `indicadores` (una sola tabla genérica, no una tabla nueva por cada indicador que se agregue):

```sql
CREATE TABLE <esquema_cliente>.indicadores (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  indicador_key TEXT NOT NULL,
  periodo_inicio DATE,
  periodo_fin DATE,
  entity_id UUID REFERENCES <esquema_cliente>.entities(id),
  valor NUMERIC,
  detalle JSONB,
  calculado_at TIMESTAMPTZ DEFAULT now()
);
-- Índice único por expresión, no UNIQUE simple -- ver migraciones/007
-- y la nota de la sección 1.1 de docs/21 (mismo defecto, mismo arreglo).
CREATE UNIQUE INDEX idx_indicadores_unico ON <esquema_cliente>.indicadores (
  tenant_id, indicador_key, periodo_inicio, periodo_fin,
  COALESCE(entity_id, '00000000-0000-0000-0000-000000000000'::uuid)
);
```

`entity_id` queda `NULL` cuando el indicador es del negocio completo (ej. "promedio de ventas del mes"); tiene valor cuando es por entidad puntual (ej. "promedio de ventas de este producto"). `detalle JSONB` es para indicadores que no son un solo número (ej. `top_n` devuelve una lista). **Por qué el índice único es por expresión y no un `UNIQUE` simple**: en Postgres, `NULL` nunca es igual a otro `NULL` para un índice único — con un `UNIQUE (tenant_id, indicador_key, periodo_inicio, periodo_fin, entity_id)` normal, todo indicador sin entidad puntual (`entity_id IS NULL`) se duplicaría en cada recálculo en vez de actualizarse, exactamente la acumulación redundante que esta tabla existe para evitar (bug real, encontrado en auditoría 2026-08-25). El `COALESCE` a un UUID fijo hace que todas las filas "sin entidad" sí choquen entre sí, permitiendo `ON CONFLICT ... DO UPDATE` de verdad.

**Cuándo se recalcula**: mismo evento que dispara la Etapa A (sección 2) — apenas Silver tiene el dato nuevo, se recalculan las reglas de ese tenant. Es una consulta agregada simple sobre su propio esquema, no algo caro a este volumen de datos. Si más adelante el volumen lo justifica, esto se puede mover a un cálculo diario (mismo mecanismo que `perfil_observaciones` en `docs/21`) — no se construye así ahora porque no hay evidencia todavía de que haga falta.

## 5. La frontera con Gold — decisión explícita de alcance, no un detalle que se está evitando

`indicadores` (Silver) y lo que `docs/21` describe para Gold **no son lo mismo, y por ahora no se conectan.** Esta etapa se detiene en dejar el indicador calculado y guardado en Silver — qué de eso se expone directo al cliente por WhatsApp, qué se recalcula distinto para Gold, o si Gold en algún momento simplemente lee de `indicadores` en vez de recalcular desde cero, es una decisión de `docs/21`, que todavía no arranca. Se deja anotado acá para que quede claro que no se ignoró el tema — se pospuso a propósito.

## 6. Manejo de errores

| Dónde puede fallar | Qué pasa | Por qué es seguro |
|---|---|---|
| Mapeo (Etapa A, paso 2) — el agente no logra proponer uno válido, o `validar_mapeo_estructura` lo rechaza | La fila de Bronze queda `processed=false` + `error_mensaje` con el motivo | Nunca se descarta en silencio — queda visible para reprocesar |
| Validación de tipo (Etapa A, paso 4) — un campo puntual no convierte | Solo ese campo queda `null`, la fila sigue su curso, se anota en `metadata` qué campo se descartó | No se pierde el resto de una fila válida por un solo campo sucio — consistente con "no lo tomamos" (el campo), no "no tomamos nada" |
| Reglas de negocio (Etapa B) — la fórmula falla (ej. divide por cero, no hay datos en el período) | Se loguea y se salta esa regla puntual, las demás del mismo tenant siguen corriendo | Un indicador roto de un cliente no debe tumbar la escritura de Silver de la Etapa A, que ya se completó antes |

## 7. Monitoreo — sin agregar herramienta nueva

- n8n ya trae historial de ejecuciones fallidas, nativo — primera fuente de verdad.
- `servicio-normalizacion` loguea a stdout, revisable con `docker logs`.
- Alerta simple: un workflow de n8n, una vez al día, revisa ejecuciones fallidas y le manda un WhatsApp al número admin — mismo mecanismo que el control de gasto por tenant (`docs/06` sección 7.3).

## 8. Seguridad

- **`servicio-normalizacion` necesita su propio rol de Postgres**, con permisos acotados a: `nymoflow_silver` (esquema del cliente, lectura/escritura completa), `nymoflow_core` (esquema del cliente — `tenant_data_dictionary` — más lectura de `compartido.tenants`), y `nymoflow_bronze` **solo** `UPDATE` sobre `raw_ingestions` (nunca `INSERT`/`SELECT` amplio — esa tabla la escribe el paso de aterrizaje, sección 1.1, este servicio solo actualiza `processed`/`error_mensaje` de la fila que ya existe). No reutilizar `n8n_flow`.
- **Validar el `slug` recibido contra `nymoflow_core.compartido.tenants` antes de escribir** — defensa en profundidad para que un bug de n8n nunca escriba al esquema de un cliente equivocado.
- Credenciales (bucket — `BUCKET_*`, MinIO local por ahora, `docs/18` paso 5 —, `ANTHROPIC_API_KEY`) siguen el patrón ya establecido: `.env` del servidor + Vaultwarden, nunca en el repo.

## 9. Qué falta para cerrar esta etapa

- [x] Separar `laboratorio-tenants/ingesta.py` por capa — `aterrizar_en_bronze()` (solo Bronze) y `normalizar_a_silver()` (solo Silver+Core), cada una con su conexión, `conectar_tenant()` con `search_path` y validación de slug (sección 1.1) — hecho 2026-08-25, con pruebas nuevas en `laboratorio-tenants/tests/test_ingesta.py`
- [x] Crear `servicio-normalizacion/` (FastAPI + Dockerfile, mismo patrón que `servicio-razonamiento/`) — hecho 2026-08-28, desplegado y probado contra el servidor real, pero **solo** el endpoint `/aterrizar` (`aterrizar_en_bronze()`)
- [ ] Segundo endpoint en `servicio-normalizacion/` para `normalizar_a_silver()` — el de Bronze ya está, este sigue pendiente
- [x] Actualizar `docs/18` paso 9 punto 4 para que el aterrizaje y la normalización queden como dos llamadas separadas (ya corregido, ver `docs/18`)
- [ ] Crear `tenant_data_dictionary` en `nymoflow_core`, esquema del cliente (falta en la migración 006 — el código ya la usa, la tabla no existe en la estructura de 4 bases)
- [ ] Crear `indicadores` en `nymoflow_silver`, esquema del cliente (sección 4)
- [ ] Extender `GRAMATICA_MAPEO`/`proponer_mapeo` con `tipos_esperados`, y agregar la validación de tipo/formato (sección 3, punto 4)
- [ ] Crear `servicio-normalizacion/reglas_negocio/catalogo.py` con las primeras 2-3 fórmulas reutilizables (`promedio_periodo`, `suma_periodo`, `top_n`)
- [ ] Encadenar Etapa B después de Etapa A dentro del mismo servicio (sección 2)
- [ ] Agregar `error_mensaje TEXT` a `raw_ingestions`
- [ ] Rol de Postgres propio para `servicio-normalizacion`
- [ ] Validación de `slug` contra `compartido.tenants` antes de cada escritura

## Siguiente etapa (aparte, ya bocetada pero no al mismo nivel de esta)

Silver → Gold (capacidades, ya construido en `docs/11`-`13`) y el perfil del cliente (`perfil_observaciones`, nuevo) — `docs/21-etapa-silver-gold.md` / `docs/22-runbook-silver-gold-daniel.md`. Incluye resolver la frontera de la sección 5.
