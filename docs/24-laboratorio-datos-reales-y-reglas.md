# Laboratorio con datos reales + reglas de Silver + capacidades semilla

> Documento interno. Consolida el trabajo hecho el 2026-09-04 para pasar
> el laboratorio de 5 tenants de datos sintéticos genéricos ("Gaseosa",
> "Jabón" con nombres inventados) a **datasets públicos reales** — sin
> tocar el piloto real (`tenant_001 / tienda_prueba`) — y montar el resto
> del enfoque **final→principio** que Sergio pidió:
>
> preguntas del cliente → indicadores → reglas de Silver → uso de Bronze
> → capacidades de Gold.

## Alcance de este documento

- **Qué cambió** en los archivos de datos por tenant (fuente pública real,
  columnas exactas conservadas)
- **Qué se agregó** de código local (`servicio-normalizacion/reglas_negocio/`)
  y de SQL (migraciones 007, 008, 009)
- **Qué debe correr Daniel en el servidor** para que todo esto quede
  operando de verdad, en qué orden, y qué NO se rompe con esto

No repite lo que ya vive en `docs/19`/`20` (arquitectura Bronze→Silver),
`docs/21`/`22` (Silver→Gold), `docs/23` (checklist consolidado por fase),
o los BIBLIA.md por tenant en `laboratorio-tenants/tenant_00X/`.

---

## 1. Datos reales por tenant — fuente y adaptador

| Tenant | Fuente pública | Adaptador local | Archivos generados |
|---|---|---|---|
| `tenant_001` | Sin cambio — datos reales del piloto | — | (WhatsApp, no archivos) |
| `tenant_002` | **UCI Online Retail** (541k filas, tienda británica accesorios/regalos) | `laboratorio-tenants/datos_fuente/adaptar_tenant_002.py` | `productos.xlsx` (118 SKUs, Hoja1 notas + Hoja2 catálogo), `ventas.xlsx` (8000 ventas con ~117 cancelaciones) |
| `tenant_003` | **Northwind Orders** (830 pedidos, 77 productos, fechas de shipping reales) | `laboratorio-tenants/datos_fuente/adaptar_tenant_003.py` | `inventario.csv` (77 productos), `pedidos.csv` (2155 líneas con `estado` derivado de fechas reales) |
| `tenant_004` | **Hotel Booking Demand** (119k reservas con estados `Check-Out/Canceled/No-Show`) | `laboratorio-tenants/datos_fuente/adaptar_tenant_004.py` | `clientes.csv` (2246 clientes), `ventas.xlsx` (4998 citas), `notas_agenda.txt` |
| `tenant_005` | **Northwind Products/Suppliers/Categories** + PDFs generados con `fpdf2` | `laboratorio-tenants/datos_fuente/adaptar_tenant_005.py` | `inventario.xlsx` (77 artículos), `ERP_export_carga_inicial_2026-09-04.csv` (2155 movimientos), `facturas_compra/*.pdf` (8 facturas, 3 formatos distintos por proveedor) |

**Todas las columnas de los archivos existentes se preservaron exactas** —
`ingesta.py`/`proponer_mapeo` no necesitan cambio. Lo que cambió es el
contenido (más real, más sucio en el sentido correcto).

**Fuentes descartadas por dependencia de credenciales**:
- Kaggle (Corporación Favorita, Olist, Instacart, Yelp) — CLI de Kaggle
  no está instalado en la máquina y no se decidió configurarlo esta
  sesión. Alternativas públicas alcanzaron para los 4 tenants.

**Alcance honesto** (cada BIBLIA.md documenta esto con precisión):
- tenant_002 pasa de "minimercado" a "tienda de accesorios/regalos" — el
  rubro conceptual (retail al público, curva Pareto, cancelaciones,
  huecos) se mantiene, los productos son distintos
- tenant_003 pasa de "logística de repuestos" a "logística de mercancías/
  perecederos" — el rubro logístico se mantiene
- tenant_004 los nombres/teléfonos de cliente son SINTÉTICOS deterministas
  (Hotel Booking no publica identidad de huéspedes); reservas, estados,
  precios sí son reales del dataset
- tenant_005 reutiliza Northwind (mismo dataset base que 003) pero mira
  otra parte del negocio (catálogo + facturas de proveedores) — es
  legítimo, es como un ERP real donde varias áreas leen el mismo maestro

## 2. Biblia del cliente por tenant (nuevo)

Un archivo por cada tenant dummy:
`laboratorio-tenants/tenant_00X/BIBLIA.md`

Estructura estándar:
1. Quién es (persona que atiende)
2. Qué hace (giro)
3. Dónde está
4. Qué tiene (datos que entrega, con fuente pública)
5. Qué tipo de negocio (volumen, patrones)
6. Por qué contrató a Flow (contexto de contratación)
7. **Preguntas típicas por WhatsApp** (5-11 ejemplos concretos)
8. **Indicadores que le importan** (tabla clave → definición → fuente)
9. Casos borde para probar al final

**Los indicadores de la sección 8 son la fuente de verdad** para el
código de reglas de Silver — están 1:1 con las entradas del archivo
`servicio-normalizacion/reglas_negocio/<slug>.py` correspondiente.

## 3. Reglas de negocio de Silver (nuevo)

Código nuevo en `servicio-normalizacion/reglas_negocio/`:

- `__init__.py` — nota de la estructura
- `catalogo.py` — 8 fórmulas genéricas que sirven a cualquier tenant:
  `suma_periodo`, `promedio_periodo`, `conteo_periodo`, `top_n`,
  `tasa_periodo`, `suma_atributo_entidades`,
  `entidades_con_atributo_bajo`, `agrupado_por_metadata`,
  `entidades_inactivas`. **Cada función consulta a tabla sin calificar
  esquema** (`events`, no `<slug>.events`) — asume que `conectar_tenant`
  fijó el `search_path` al esquema del cliente.
- `tienda_prueba.py` / `tenant_002.py` / `tenant_003.py` /
  `tenant_004.py` / `tenant_005.py` — un archivo por tenant, con la lista
  `REGLAS` (dict `key`/`fn`/`params`). Cada `key` es un indicador de la
  sección 8 de la biblia correspondiente.
- `runner.py` — corre las reglas de un tenant en secuencia, persiste en
  `<esquema>.indicadores` con `ON CONFLICT ... DO UPDATE` que respeta el
  índice único con `COALESCE` (`idx_indicadores_unico` de migración 007).
  Un error en una regla puntual **no revierte** las demás (docs/19
  sección 6).

**Lo que sigue pendiente de código** (no cubierto en esta sesión):
- Envolver `normalizar_a_silver()` como endpoint `POST /normalizar` en
  `servicio-normalizacion/main.py` — hoy solo hay `/aterrizar` (B2 de
  `docs/23`)
- Encadenar la Etapa B (llamar `runner.ejecutar_reglas`) al final del
  endpoint `/normalizar` (B6)
- Validación de tipo (`tipos_esperados` en `GRAMATICA_MAPEO`) + `sanitizar_texto` (B3)
- Validar `slug` contra `compartido.tenants` antes de escribir (B8)

## 4. Capacidades semilla (Silver→Gold, nuevo)

**Migración 010_capacidades_tenants_dummy.sql** (renumerada de 009 el
2026-09-05 al mergear con Daniel — `008` ya estaba tomado por su
`008_tenant_users_compartido.sql`):
- Crea las tablas `capacidades` + ALTERs de `solicitudes_pendientes` y
  `conversations` en cada esquema `tenant_002..005` de `nymoflow_core`
- Crea `resultados` en cada esquema `tenant_002..005` de `nymoflow_gold`
- Siembra **UNA sola capacidad activa** por tenant, con `plan_ejecucion`
  mínimo (operación `agregar` sobre `events`, misma estructura que las 5
  ya validadas de tienda_prueba en migración 009 — riesgo bajo)
- El resto de las capacidades se aprenden del uso vía
  `capacidades_propuestas` cuando un cliente pregunta algo nuevo (docs/16
  sección "aprobación admin")

**Migración 009 (tienda_prueba, antes 008)** ya existe — la 010 depende
de que 009 ya haya corrido para que el patrón esté consolidado.

## 5. Qué debe correr Daniel en el servidor (orden explícito)

Suma al plan de `docs/23`, no lo reemplaza — el orden Fase A → B → C se
mantiene.

**Antes de correr nada**: git pull para traer todo lo de esta sesión.
La tarea programada de Sergio (`sincronizar_diario.py`, PC de Sergio)
sube los nuevos archivos a Drive automáticamente en su próxima corrida —
si no ha pasado y quieres forzar, Sergio puede correrla a mano.

**A cerrar de Fase A** (independiente de este documento):
1. A7 — reconfigurar credenciales de Postgres de n8n por base + búsqueda
   `tenant_users` en 2 pasos (`docs/18` paso 8)
2. A8 — 3 ramas de Google Drive faltantes: `tenant_003`/`004` "File
   Updated", `tenant_005` "File Created" (`docs/18` paso 9)

**Con Fase A cerrada, arrancar Fase B**:
3. **B1**: aplicar `migraciones/007_diccionario_e_indicadores.sql` a
   `nymoflow_core` (sección core) y `nymoflow_silver` (sección silver) —
   **por ahora solo esquema `tienda_prueba`**; los dummies no necesitan
   `indicadores` hasta que se activen sus reglas de negocio en el
   servidor (`docs/20` paso 1)
4. **B4**: `ALTER TABLE tienda_prueba.raw_ingestions ADD COLUMN
   error_mensaje TEXT` en `nymoflow_bronze` (`docs/20` paso 6)
5. **B7**: crear rol `servicio_normalizacion` con GRANTs acotados
   (`docs/20` paso 7)
6. **B2/B5/B6/B8** — Sergio debe cerrar el código antes: (a) endpoint
   `POST /normalizar` en `servicio-normalizacion/main.py`, (b)
   `sanitizar_texto`/`_limpiar_numerico` en `ingesta.py`, (c) validar
   slug contra `compartido.tenants`. El código de `reglas_negocio/` que
   sí quedó listo en esta sesión se importa desde el runner cuando `B6`
   encadene.
7. **B9**: nodo "HTTP Request" nuevo en n8n, después del `/aterrizar`,
   llamando a `/normalizar` (`docs/20` — implícito en la sección
   "encadenar")

**Con Fase B validada, arrancar Fase C**:
8. Aplicar `migraciones/009_capacidades_gold.sql` — la sección
   `nymoflow_core` contra esa base y la sección `nymoflow_gold` contra
   esa base. **Reemplazar `<uuid-tienda-de-prueba>` con
   `4ef67a3b-431b-4037-bd90-f610e2cb1117`** antes de correr (o cambiarlo
   a `INSERT ... SELECT id FROM compartido.tenants WHERE slug='tienda_prueba'`
   — igual patrón que 010).
9. Aplicar `migraciones/010_capacidades_tenants_dummy.sql` — sección
   `nymoflow_core` y sección `nymoflow_gold` por separado.
10. Sergio o Daniel activan `reglas_negocio/<slug>.py` de los tenants
    dummy cuando quieran empezar a poblar `indicadores` de esos tenants
    (solo si tienen datos ya en Silver; hasta ese momento las reglas
    corren pero no encuentran filas).

## 6. Impacto sobre lo que Daniel ya validó (analizado antes de tocar)

Lo que sí cambia:
- **tenant_002 en Bronze real (ya cargado, 7021 filas)**: la próxima
  corrida de Drive Trigger va a cargar OTRA vez las ~8000 nuevas — es
  aditivo, no destructivo. Bronze acumula (las viejas quedan
  `processed=false` como historial). Cuando Bronze→Silver arranque,
  procesa solo las no procesadas.
- `simular_dia.py` va a seguir agregando "días" con el generador
  sintético viejo (nombres tipo "Gaseosa", "Jabón") — esos nombres no
  están en el catálogo nuevo, la coherencia interna del tenant se rompe
  después de la primera corrida. **Pendiente**: adaptar `simular_dia.py`
  para que reuse el mapa de productos de UCI/Northwind/Hotel Booking (no
  se hizo en esta sesión).

Lo que **NO cambia**:
- `tenant_001 / tienda_prueba` — no está en `ARCHIVOS_POR_TENANT` de
  `drive_upload.py`, sus 2 entities / 5 events / 6 conversations en
  `nymoflow_*.tienda_prueba.*` se preservan intactos.
- Rama 1/4 de Drive de Daniel (`tenant_002` Drive Trigger) — sigue
  funcionando, solo verá archivos actualizados.
- `ingesta.py` / servicio-normalizacion — el código es agnóstico al
  contenido; el `proponer_mapeo` va a reclasificar las columnas nuevas
  contra el diccionario, exactamente el ejercicio real.
- Migraciones anteriores (005/006/007/008) — este cambio agrega, no
  modifica.

## 7. Casos "no previstos" para probar al final (Sergio con Daniel)

Cada BIBLIA.md sección 9 lista casos borde por tenant. Al conectar el
sistema completo, probar por lo menos:
- Una pregunta ambigua por tenant (`cómo va la tienda`) — debe pedir
  precisión, no inventar
- Una pregunta fuera de catálogo por tenant — debe generar una
  `capacidad_propuesta` para revisión admin (docs/16 sección
  "aprobación admin"), no responder mal
- Una acción de escritura (cambio de prioridad de pedido en tenant_003;
  agendar cita en tenant_004) — debe pedir confirmación explícita
- Un cross-tenant: verificar que un mensaje desde un teléfono no
  registrado en `tenant_users` no se atribuya al tenant equivocado.
  Recordatorio: la identificación del tenant sale de `tenant_users.phone`
  contra el número entrante; el WhatsApp de NymoFlow es único para todos
  los tenants.
