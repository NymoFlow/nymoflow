# Plan de trabajo — Ingesta → Bronze → Silver → Gold

> Documento interno. No usar este lenguaje frente al cliente — ver `reglas-de-escritura.md`.
>
> Consolida los 3 checklists sueltos que ya existían (`docs/17` sección "Qué falta", `docs/19` sección 9, `docs/21` sección 7) en un solo orden de ejecución, con dueño y dependencias. No agrega alcance nuevo — el qué y el por qué de cada tarea siguen viviendo en `docs/17`/`19`/`21`, y los comandos literales en `docs/18`/`20`/`22`. Este documento solo responde **en qué orden, quién, y qué bloquea qué**, mismo objetivo que `docs/13-plan-de-trabajo-mvp.md` cumple para el rediseño de capacidades.

## Estado real al 2026-08-26 (antes de arrancar)

Nada de esta arquitectura (4 bases por capa) corrió todavía contra el servidor real — confirmado contra `BITACORA.md`, que no tiene ninguna entrada de Bronze/Silver/Gold en la estructura nueva. Lo que sí existe, ya escrito y local:

- Migraciones SQL completas: `005` (4 bases), `006` (aprovisiona Tienda de Prueba + los 4 dummies), `007` (`tenant_data_dictionary` + `indicadores`)
- `laboratorio-tenants/ingesta.py` ya separado por capa (`aterrizar_en_bronze()` / `normalizar_a_silver()` / `conectar_tenant()`), con pruebas
- Decisión de bucket tomada (MinIO local, `docs/18` paso 5) — sesión 2026-08-26, ver ese documento para el por qué

Es decir: el diseño y buena parte del código está listo — lo que falta es, en su mayoría, **aplicar al servidor** y **cerrar 2-3 piezas de código puntuales**.

## Regla de orden (por qué esta secuencia y no otra)

```
Fase A — Ingesta→Bronze (docs/17/18)
        │  Silver no tiene de dónde leer sin esto
        ▼
Fase B — Bronze→Silver (docs/19/20)
        │  Gold no tiene qué calcular sin esto
        ▼
Fase C — Silver→Gold + perfil (docs/21/22)  ← bocetada, no arranca hasta cerrar B
```

Dentro de cada fase, las tareas de **servidor (Daniel)** dependen de que las de **código local (Sergio)** que tocan lo mismo estén listas primero — mismo criterio que ya usa `docs/13`: nada se aplica al servidor real sin haber sido escrito y, cuando aplica, probado en frío antes.

---

## Fase A — Ingesta → Bronze (`docs/17`/`18`)

| # | Qué | Dueño | Depende de | Estado |
|---|---|---|---|---|
| A1 | Crear las 4 bases de datos (`migraciones/005`) | Daniel, servidor | nada | ✅ Hecho y verificado 2026-08-26 (`\l` muestra las 4 nuevas junto a `flow`/`nymoflow`) — de paso se corrigió un bug real en `docs/18` paso 1: `-f /opt/flow/...` fallaba siempre porque esa ruta no está montada en el contenedor; el fix (`< archivo` por stdin) ya quedó aplicado también en el paso 3 |
| A2 | Esquema `compartido` + `compartido.tenants` (incluye `slug`) en `nymoflow_core` (`docs/18` paso 2) | Daniel, servidor | A1 | ✅ Hecho y verificado 2026-08-26 — los 5 tenants insertados, `tienda_prueba` con su `id` real preservado (`4ef67a3b-431b-4037-bd90-f610e2cb1117`). Segundo bug real encontrado y corregido en `docs/18`: el SQL original dejaba ese `id` autogenerarse en vez de preservar el existente — habría desalineado la migración de datos reales del paso 3 |
| A3 | Aprovisionar Tienda de Prueba en las 4 bases + migrar sus datos reales desde `nymoflow` (`migraciones/006`, `docs/18` paso 3) | Daniel, servidor | A2, respaldo previo | ✅ Hecho y verificado 2026-08-28 — respaldo tomado, estructura creada (1 tabla en Bronze, 3 en Silver, 5 en Core, ninguna en Gold — sin fugas entre bases), datos migrados y verificados 1:1 contra el origen (`entities` 2, `events` 5, `tenant_users` 2, `conversations` 6, `solicitudes_pendientes` 23). Dos bugs reales más encontrados y corregidos en `docs/18`: (1) la migración 006 no tiene `\connect` entre secciones — correrla completa contra una sola base crea ahí las tablas de las 4 capas, sin error; (2) 3 de las 7 tablas con datos (`events`, `conversations`, `solicitudes_pendientes`) cambiaron el orden de columnas entre la base vieja y la nueva — sin lista explícita de columnas el `\copy` desplaza valores, en algunos casos sin ningún error visible |
| A4 | Aprovisionar los 4 esquemas dummy vacíos (`docs/18` paso 4) | Daniel, servidor | A2 (puede ir en paralelo con A3) | ✅ Hecho y verificado 2026-08-28 — 16 combinaciones (4 tenants × 4 bases) aplicadas y confirmadas vacías, sin bugs esta vez |
| A5 | Bucket local MinIO — `docker-compose` + crear `nymoflow-raw` + variables `BUCKET_*` (`docs/18` paso 5) | Daniel, servidor | nada — puede ir en paralelo con A1-A4 | ✅ Hecho y verificado 2026-08-28 — `flow-minio-1` corriendo (sin puerto público), bucket `nymoflow-raw` creado y vacío, 7 variables (`MINIO_*`/`BUCKET_*`) en `.env`, credenciales generadas por Claude y ya guardadas en Vaultwarden por Daniel. Los 5 servicios previos (`postgres`/`n8n`/`caddy`/`vaultwarden`/`razonamiento`) siguieron corriendo sin reinicio. Extra: consola web accesible en `https://minio.nymoflow.com` (subdominio nuevo vía Caddy, mismo patrón que `vault.nymoflow.com`, HTTPS confirmado con `200`) |
| A6 | `ingesta.py`: función `_copiar_a_bucket()` + llamarla desde `aterrizar_en_bronze()` (`docs/18` paso 7) | Sergio, código local | A5 (necesita las variables `BUCKET_*` definidas para probar, aunque el código se puede escribir antes) | ✅ Hecho y verificado 2026-08-28 — `_copiar_a_bucket()`/`_cliente_bucket()` nuevas, `aterrizar_en_bronze()` ahora recibe `tenant_slug` y sube al bucket antes de insertar en Postgres (`archivo_url` guardado), `cargar_archivo()`/`aterrizar_archivo_unico()` actualizados. Cliente del bucket inyectable (mismo patrón que las conexiones falsas ya usadas para DB) — las pruebas no necesitan un bucket real corriendo. 17/17 pruebas pasando (3 nuevas), corridas en un venv temporal ya que esta máquina no tenía entorno Python configurado para el laboratorio. **Además probado en vivo**: se corrió `_copiar_a_bucket()` real (no el mock) desde un contenedor dentro de `flow_default`, contra el MinIO real — el archivo de prueba apareció en `nymoflow-raw/tenant_002/...` (confirmado con `mc ls`), después borrado sin dejar rastro. **Bug real encontrado y corregido 2026-08-28, probando A8 con `ventas.xlsx` real (7021 filas) desde n8n**: `_aterrizar_crudo()` nunca pasaba los valores por `_limpiar()` — un `NaN` de pandas (celda de SKU vacía) llegaba a `json.dumps()` como el literal Python `NaN`, inválido en JSON, y Postgres rechazaba el `INSERT` en la columna `jsonb`. Corregido (18/18 pruebas, 1 nueva de regresión), redesplegado, y reverificado con el mismo archivo real: 7021 filas, 0 con `NaN` literal |
| A7 | Reconfigurar las credenciales Postgres de n8n para `tenant_users`/`conversations` (`docs/18` paso 8) | Daniel, servidor (guiado por Claude) | A3 | ✅ **Completo y verificado con WhatsApp real 2026-09-03/04**. Alcance real revisado: de los 6 nodos vigentes, solo 2 eran Postgres directo. **Corrección de arquitectura de paso, no bloqueante sino que lo simplificó**: `tenant_users` por esquema de cliente rompía "un solo número de WhatsApp para todos los clientes" — diseño **original** de `docs/06` línea 283, perdido al separar por esquema. `migraciones/008` lo movió a `compartido.tenant_users` — "Buscar tenant" quedó como una sola consulta estática, sin la resolución en 2 pasos que este ítem preveía antes. **Se fue un paso más allá de lo planeado, a pedido explícito**: en vez de agregar SQL dinámico a un segundo nodo Postgres para `conversations` (sí necesita quedar por-cliente, a diferencia de `tenant_users` — es dato de negocio, no un directorio), se movió el guardado a `servicio-razonamiento` (`guardar_conversacion()`, mismo patrón `conectar_tenant()`-validado que `ingesta.py`) — **el nodo "Guardar conversación" de n8n se eliminó del workflow**, n8n queda con un solo nodo Postgres (`Buscar tenant`). 4 pruebas nuevas (37/37 en el servicio). **Hallazgo grande, no relacionado con A7 pero destapado por el redeploy de `servicio-razonamiento`** (primera vez que el código del rediseño de capacidades del 11 de agosto corría contra el servidor real): `migraciones/002` y `003` nunca se habían aplicado a `nymoflow` — `capacidades`/`capacidades_propuestas`/`tenant_data_dictionary` no existían, `solicitudes_pendientes.capacidad_id` tampoco. Aplicadas ahora (con respaldo previo), verificadas, y confirmado con 2 preguntas reales por WhatsApp dando las mismas respuestas ya documentadas en `docs/15`. |
| A8 | Integración de Google Drive, 4 carpetas dummy, 1 workflow (`docs/18` paso 9) | Daniel, servidor (armado interactivo en n8n, guiado por Claude) | A6, A7 | ✅ **Completo** — 4/4 ramas cerradas y verificadas de punta a punta (2026-08-28 a 09-03) — OAuth en Google Cloud (cliente Web nuevo, junto al de Escritorio que ya usaba `autorizar_drive.py`) + credencial en n8n + 1 workflow con una rama por tenant, cada una con 2 triggers (File Updated + File Created) → Download → HTTP Request a `servicio-normalizacion`. `tenant_002` (`ventas.xlsx`, 7021 filas — reveló y ayudó a cerrar el bug de `NaN` de A6), `tenant_003` y `tenant_004` confirmados. `tenant_005` confirmado y además motivó construir la extracción de facturas PDF (A12). |
| A9 | Generador de datos diarios → sube a Drive en vez de escribir directo a Postgres | Sergio, código local | nada (puede ir en paralelo, se conecta en A8) | ✅ Ya estaba hecho (no en esta sesión) — `sincronizar_diario.py` + `drive_upload.py` verificados 2026-08-28: código correcto, y probado de verdad (commit real `2e17eaa` generado por el propio script). **Atrasado 2 días** (`.ultima_ejecucion=2026-08-26`) — depende de la tarea programada en la PC de Sergio, no de este servidor; no lo puedo poner al día yo, necesita el token de OAuth de Drive que solo vive ahí |
| A10 | Antes del primer cliente real pagado: migrar el bucket (y el backup de Postgres, `docs/06` línea 299) de MinIO local a almacenamiento externo | Daniel, servidor | — no bloquea el resto, es una tarea futura con fecha propia | 🔜 Anotado, no ahora |
| A11 | Antes del primer cliente real pagado: pasar de "1 workflow con una rama por tenant" a "1 workflow por cliente" + sub-workflow compartido (nodo "Execute Workflow" de n8n) para el paso Download→HTTP Request — decisión de sesión 2026-08-29, detalle y por qué en `docs/17` sección "Quién orquesta" | Daniel, n8n | — no bloquea el resto, es una tarea futura con fecha propia | 🔜 Anotado, no ahora |
| A12 | Documentos no tabulares (PDF) en Bronze + facturas de compra en Silver — `_aterrizar_no_tabular()`, `extraer_factura_pdf()`, `normalizar_factura_a_silver()`, `procesar_factura_compra()`, todo en `ingesta.py`; `/aterrizar` de `servicio-normalizacion` bifurca por extensión. Decisión completa (por qué NO se construyó un pipeline vectorial/RAG) en `docs/19` sección 10 | Sergio, código local + Daniel, desplegado | A6 | ✅ Hecho y verificado 2026-08-29 — probado de punta a punta contra el servidor real con una factura real de `tenant_005`: proveedor y evento de compra correctos (NIT, fecha, monto, número de factura), `iva: null` cuando la factura no lo detalla (nunca inventado). 24/24 pruebas (6 nuevas) en la parte pura/con conexión falsa — la extracción con Claude y la escritura a Silver no tienen prueba automatizada, mismo estado honesto que `normalizar_a_silver()` |
| A13 | Antes del primer cliente real con datos que importen de verdad: deduplicar `events` — ni `normalizar_factura_a_silver()` ni `normalizar_a_silver()` (tabular) evitan insertar el mismo evento dos veces si el mismo archivo se procesa 2 veces (solo las entidades tienen upsert idempotente). Encontrado reprocesando la misma factura durante las pruebas de A12 — no es nuevo de esta sesión, ya era así para eventos tabulares, pero se hizo visible ahí. Detalle en `docs/19` sección 10 | Sergio, código local | — no bloquea el resto, es una tarea futura con fecha propia | 🔜 Anotado, no ahora |

**Cierra cuando**: A1-A9 verificados (cada uno tiene su "Verificar" en `docs/18`) y aparece, sin subir nada a mano, una fila nueva en `nymoflow_bronze.tenant_002.raw_ingestions` al día siguiente de activar Drive. **✅ Fase A completa al 2026-09-04** — A1-A9 y A12 hechos y verificados; A10/A11/A13 son futuras no bloqueantes, con fecha propia (antes del primer cliente real).

**Nota de infraestructura, fuera de la numeración A1-A13** (2026-08-29): se agregó `ports: - "127.0.0.1:5432:5432"` al servicio `postgres` de `docker-compose.yml` — antes Postgres solo era alcanzable entre contenedores de `flow_default`, ni siquiera desde el propio sistema operativo del servidor, lo que impedía usar un túnel SSH para conectar un cliente gráfico (TablePlus, extensión de Postgres de VS Code, etc.) desde una máquina local. Atado a `127.0.0.1` — solo alcanzable desde dentro del servidor mismo (vía túnel SSH), nunca expuesto a la red pública. Contenedor recreado, los otros 6 servicios no se reiniciaron.

---

## Fase B — Bronze → Silver (`docs/19`/`20`)

No arranca hasta que la Fase A esté cerrada (necesita que un dato pueda llegar a Bronze primero).

| # | Qué | Dueño | Depende de | Estado |
|---|---|---|---|---|
| B1 | Aplicar `migraciones/007` (`tenant_data_dictionary` en Core, `indicadores` en Silver) al esquema de Tienda de Prueba en el servidor real | Daniel, servidor | Fase A cerrada | ✅ Hecho y verificado 2026-09-04 — mismo bug de migración 006 (sin `\connect` entre secciones) encontrado también acá y corregido en `docs/20`; ambas tablas creadas, vacías |
| B2 | Envolver `aterrizar_en_bronze()`/`normalizar_a_silver()` como servicio HTTP — `servicio-normalizacion/` (FastAPI + Dockerfile, mismo patrón que `servicio-razonamiento`) | Sergio, código local | nada — el código puro ya existe, esto es empaquetarlo | ✅ **Completo y verificado 2026-09-04** — `/normalizar` nuevo: descarga del bucket (`_descargar_de_bucket()`, lo inverso de `_copiar_a_bucket()`), `resolver_mapeo()` + `normalizar_a_silver()`. Probado con un archivo real (`tenant_003/inventario.csv`, 60 filas) de punta a punta: entidades correctas en Silver, diccionario actualizado en Core. 26/26 pruebas (2 nuevas). **3 bugs reales encontrados, primera vez que `proponer_mapeo()` corría contra la API real de Claude** (ver detalle abajo y en `ingesta.py`) — corregidos. **1 hallazgo real sin resolver, anotado como B14**: `productos.xlsx` de `tenant_002` tiene 2 hojas a propósito (catálogo real en la 2ª) — `ingesta.py` nunca soportó multi-hoja, leyó la equivocada |
| B3 | Validación de tipo/formato (Etapa A punto 4) — extender `GRAMATICA_MAPEO`/`proponer_mapeo` con `tipos_esperados` | Sergio, código local | nada | ⏳ Pendiente |
| B4 | Agregar `error_mensaje TEXT` a `raw_ingestions` | Sergio, migración + Daniel, servidor | Fase A cerrada | ⏳ Pendiente |
| B5 | `servicio-normalizacion/reglas_negocio/catalogo.py` — primeras 2-3 fórmulas (`promedio_periodo`, `suma_periodo`, `top_n`) | Sergio, código local | B2 | ⏳ Pendiente |
| B6 | Encadenar Etapa B (reglas de negocio) después de Etapa A dentro del mismo servicio | Sergio, código local | B2, B5 | ⏳ Pendiente |
| B7 | Rol de Postgres propio para `servicio-normalizacion` (permisos acotados: Silver r/w esquema cliente, Core esquema cliente + lectura `compartido.tenants`, Bronze solo `UPDATE` sobre `raw_ingestions`) | Daniel, servidor | Fase A cerrada | ⏳ Pendiente |
| B8 | Validar `slug` recibido contra `compartido.tenants` antes de cada escritura | Sergio, código local | B2 | ⏳ Pendiente |
| B9 | Nodo n8n "HTTP Request" nuevo, después del aterrizaje en Bronze, llamando a `servicio-normalizacion` | Daniel, servidor | B2 desplegado, A8 | ⏳ Pendiente |
| B10 | Aplicar `tenant_data_dictionary` a `tenant_002`-`tenant_005` (`nymoflow_core`) — la migración 007 asumía que los dummies "no la necesitan todavía", pero `normalizar_a_silver()` la requiere sin condición para cualquier archivo tipo entidad. Encontrado y corregido 2026-09-04 probando B2 con `tenant_003` | Daniel, servidor | Fase A cerrada | ✅ Hecho y verificado 2026-09-04 — las 4 tablas creadas |
| B14 | `ingesta.py` no soporta Excel con varias hojas — `productos.xlsx` de `tenant_002` tiene el catálogo real en la 2ª hoja (Hoja1 son notas sueltas, a propósito, ver `laboratorio-tenants/README.md`); `pd.read_excel()` sin `sheet_name` siempre lee la 1ª. Encontrado probando B2 en vivo (2026-09-04) — Claude propuso un mapeo razonable para datos que no eran el catálogo, y `entities.name` NULL rompió el `INSERT`. Necesita diseño real (¿cómo decide el sistema qué hoja es la tabla real? ¿se le muestran todas a Claude?), no un parche apurado | Sergio, código local | — no bloquea el resto | 🔜 Anotado, no resuelto |

**Cierra cuando**: un archivo que aterriza en Bronze (Fase A) termina, sin intervención manual, con filas en `entities`/`events` de Silver y, si el tenant tiene reglas definidas, en `indicadores`.

---

## Fase C — Silver → Gold + perfil del cliente (`docs/21`/`22`)

**Bocetada, no arranca hasta cerrar la Fase B** — mismo criterio que ya deja explícito `docs/21`.

| # | Qué | Dueño | Depende de |
|---|---|---|---|
| C1 | Migrar `capacidades`/`capacidades_propuestas`/`catalogo_formulas` a `nymoflow_core.compartido` | Daniel, servidor | Fase B cerrada |
| C2 | Endpoint `POST /recalcular` en `servicio-razonamiento` (reutiliza `motor_ejecucion.py`) | Sergio, código local | C1 |
| C3 | Endpoint `POST /perfil/analizar` + tabla `perfil_observaciones` por cliente | Sergio, código local | Fase B cerrada |
| C4 | Implementar de verdad `parametros_schema` (hoy decorativo, `docs/16` hallazgo B.6) | Sergio, código local | independiente, puede ir en paralelo |
| C5 | Workflow n8n con "Schedule Trigger" diario → `/perfil/analizar` por tenant activo | Daniel, servidor | C3 |
| C6 | Columna `actualizado_at` en `nymoflow_gold.<cliente>` + chequeo diario de frescura | Daniel/Sergio | C2 |

No se detalla más que esto acá a propósito — según `docs/21`, esta fase todavía puede cambiar de forma cuando se llegue a ella; el detalle vive ahí, no se duplica.

---

## Resumen de dependencias

```
Fase A (Bronze) ──> Fase B (Bronze→Silver) ──> Fase C (Silver→Gold)
```

Dentro de la Fase A: A5 (MinIO) y A9 (generador de datos) no bloquean nada más y pueden arrancar ya mismo, en paralelo con A1-A4.

## Próximo paso concreto

**Actualizado 2026-09-04**: Fase A completa. Arranca la Fase B (Bronze→Silver, tabla de abajo) — el primer paso sin dependencias es **B1** (aplicar `migraciones/007` al servidor real) o **B2** (segundo endpoint HTTP para `normalizar_a_silver()` en `servicio-normalizacion`, código local, sin depender del servidor).
