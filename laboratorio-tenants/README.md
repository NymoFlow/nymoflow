# Laboratorio de tenants (dummy)

Este laboratorio existe para poder probar `ingesta.py` (y todo lo que viene
después: capacidades, análisis proactivo, acciones controladas) contra
varios negocios distintos **antes** de conectar clientes reales — sin eso,
lo único que existe es `tenant_001`, y cualquier decisión de arquitectura
quedaría probada contra un solo caso. Ver `docs/11-mvp-capacidades-ejecutores.md`
y `docs/13-plan-de-trabajo-mvp.md` (Fase 5).

Son **5 tenants en total**: 1 real + 4 dummies. Cada uno tiene su propia
carpeta acá (`tenant_00X/`).

> **Actualizado 2026-09-04**: los 4 dummies dejaron de tener datos sintéticos
> con nombres inventados ("Gaseosa", "Jabón"...). Ahora usan **datasets
> públicos reales**: UCI Online Retail (002), Northwind (003 y 005),
> Hotel Booking Demand (004). Cada tenant tiene su `BIBLIA.md` con la
> persona ficticia, las preguntas que hace por WhatsApp y los indicadores
> que le importan. Ver `docs/24-laboratorio-datos-reales-y-reglas.md`.

## tenant_001 — Tienda de Prueba (el único que NO es dummy)

El piloto real. Y su respuesta a "¿cómo entrega sus datos?" es distinta de
raíz a la de los otros 4: no entrega ningún archivo — la dueña escribe
directo por WhatsApp y esa conversación **es** el dato, en tiempo real. Por
eso no tiene carpeta de Drive ni archivos acá: mezclarlo con el modelo de
"archivo que alguien exporta y sube" sería inventarle un canal que no usa.
Ver `tenant_001/LEEME.md`.

## Los 4 dummies — quién es el cliente y cómo entrega sus datos

No alcanza con que los números parezcan reales — importa igual de cuánto
cómo llegarían esos datos en la vida real, porque **eso** es lo que
`ingesta.py` tiene que sobrevivir. Cada uno se pensó como una persona
concreta, no una fila de una tabla:

**`tenant_002` — Minimercado La Colonial** (retail de barrio, mismo rubro
que el piloto real). Quien lleva las cuentas es el dueño mismo, o su
hijo/pareja que "le entiende a los computadores" — no hay empleado
administrativo. El catálogo (`productos.xlsx`) casi no cambia, así que vive
en un Excel que se arma una vez y se olvida; pero, como en cualquier Excel
de tienda real, la tabla de productos no está en la primera pestaña —
"Hoja1" tiene notas sueltas del día a día (qué falta pedir, quién debe
plata), y el catálogo real está en "Hoja2", sin que a nadie se le ocurra
ordenarlo. Las ventas si crecen día a día en `ventas.xlsx`.

**`tenant_003` — Transportes El Dorado** (logística/repuestos). Acá sí hay
alguien a cargo (un encargado de bodega/despacho, no el dueño) porque un
error de verdad cuesta plata — pedido perdido, entrega equivocada. Por eso
es el más disciplinado de los 4: actualiza su planilla al cierre de cada
jornada, entre semana, con poco movimiento el fin de semana. Es también el
único con estado mutable en sus pedidos (`pendiente` → `en_transito` →
`entregado`), necesario para la acción controlada de la Fase 6 (cambiar la
prioridad de un pedido).

**`tenant_004` — Spa & Estética Bella Vida** (servicios, sin inventario
físico). La agenda se lleva a mano o por WhatsApp mientras se atiende al
cliente por teléfono — de ahí que el desorden se concentre en los datos de
contacto (teléfonos mal anotados, el mismo cliente registrado dos veces con
el nombre distinto), no en los servicios, que siempre son los mismos pocos.
Pico viernes/sábado, como cualquier agenda de belleza real. Y antes de que
alguien pase la semana al Excel, existe `notas_agenda.txt` — texto suelto
sin ninguna columna, exactamente como quedaría escrito en el momento.

**`tenant_005` — Comercializadora San José** (retail/distribuidora, el caso
"peor fuente de datos" a propósito, con DOS flujos de datos separados). Es
la única de las 4 sin nadie dedicado a los datos: alguien de sistemas o
contabilidad corre, cada tanto, un reporte de un ERP de escritorio viejo
que no sabe traer "solo lo nuevo desde la última vez" — por eso **no**
manda un archivo que crece cada día como los otros tres. Manda un export
nuevo, con nombre nuevo, cada ~2 semanas (`ERP_export_carga_inicial_<fecha>.csv`
la primera vez, `ERP_export_corte_<fecha>.csv` cada corte siguiente) y a
veces el rango se solapa un par de días con el anterior, porque nadie lleva
un control exacto de qué se exportó la vez pasada. Es también, a propósito,
el más sucio en el contenido: columnas abreviadas, fecha `DD/MM/AAAA`,
mayúsculas mezcladas en el tipo de movimiento, importes en cero o negativos
sin explicación. Aparte de eso — y es un flujo totalmente distinto, no el
mismo dato en otro formato — **recibe facturas de compra de sus propios
proveedores en PDF** (`facturas_compra/*.pdf`), cada proveedor con su
propio formato de factura (nombres de columna, encabezados y wording
distintos entre sí). Es el caso exacto que `docs/taller-pdf-a-tabla.md`
vende comercialmente (15-30 facturas PDF/semana) — y que `ingesta.py` hoy
no sabe leer en absoluto.

| | Nombre | Qué genera hoy | Cadencia real |
|---|---|---|---|
| `tenant_002` | Minimercado La Colonial | `productos.xlsx` (2 hojas, catálogo en la 2ª) + `ventas.xlsx` | Ventas: diario. Catálogo: prácticamente nunca. |
| `tenant_003` | Transportes El Dorado | `inventario.csv` + `pedidos.csv` | Diario, entre semana. |
| `tenant_004` | Spa & Estética Bella Vida | `clientes.csv` + `ventas.xlsx` + `notas_agenda.txt` (texto libre) | Diario, más fuerte vie/sáb. |
| `tenant_005` | Comercializadora San José | `inventario.xlsx` + `ERP_export_carga_inicial_*.csv` / `ERP_export_corte_*.csv` + `facturas_compra/*.pdf` | ERP: cortes cada ~14 días. Facturas: esporádicas, un proveedor a la vez. |

## Cómo se ven los datos (no son ruido parejo)

- **Curva de popularidad (Pareto)**: unos pocos productos/servicios concentran
  la mayoría de las ventas, como en cualquier catálogo real.
- **Patrón semanal por rubro**: fin de semana fuerte en la tienda y el spa,
  entre semana fuerte en logística y en la distribuidora.
- **Errores de captura reales**: campos vacíos, devoluciones, pedidos
  cancelados, clientes duplicados por typo, y en `tenant_005` además
  mayúsculas mezcladas e importes en cero/negativos.
- **Errores de estructura y de formato** (no solo de valores): la segunda
  hoja oculta de `tenant_002`, los cortes con nombre de archivo distinto de
  `tenant_005`, `notas_agenda.txt` (texto libre sin columnas) en `tenant_004`,
  y las facturas de proveedor en PDF de `tenant_005` — ninguno de estos
  formatos tiene hoy un parser en `ingesta.py` (solo sabe leer CSV/XLSX
  tabulares desde la fila 0).

Ver `datos_comunes.py` para las funciones que generan este comportamiento, y
`perfiles.json` para el resumen corto en formato de datos (nombre/rubro/
descripción de cada uno).

## Cómo se generan y mantienen

- **`generar_datos.py`** — carga inicial. Se corre una sola vez (o cuando se
  quiere reiniciar el historial desde cero); genera 365 días de historial
  hacia atrás desde hoy.
- **`simular_dia.py`** — agrega un día de datos nuevos. Para `tenant_002`,
  `tenant_003` y `tenant_004` es literal (una fila más). Para `tenant_005`
  la función no hace nada casi todos los días, y cada ~14 días genera un
  archivo de corte nuevo — ver `DIAS_ENTRE_CORTES_ERP` en el código.
- **`sincronizar_diario.py`** — el que corre solo, todos los días, vía una
  tarea programada de Windows (`NymoFlow-SincronizarLaboratorio`, en la PC de
  Sergio). Le agrega a los 4 dummies los días de calendario reales que hayan
  pasado desde la última corrida (si el PC estuvo apagado, se desatrasa),
  sube el resultado a Google Drive y lo sube a GitHub.
- **`drive_upload.py`** — sube (o actualiza) los archivos de cada tenant a su
  carpeta en el Drive de `nymo.admin@gmail.com` (carpeta raíz "NymoFlow -
  Laboratorio"). Ya conectado y probado — ver `autorizar_drive.py` para la
  autorización de una sola vez.
- **`validar_realismo.py`** — le pone números concretos a "¿esto parece un
  negocio real?" (concentración de popularidad, patrón semanal, tasas de
  huecos/errores).

## Pendiente, a propósito no resuelto todavía

- `tenant_003`: en la realidad llegarían 2-3 archivos por bodega
  (Norte/Sur/Central) a consolidar, no uno solo ya unificado.
- `tenant_004`: en la realidad la agenda se resume una vez por semana (lote
  del lunes), no fila por fila cada día.
- Ningún parser de `ingesta.py` sabe leer todavía `notas_agenda.txt` ni los
  PDF de `facturas_compra/` — eso es intencional (exponer el hueco), pero
  construir esos parsers es trabajo aparte, no de esta sesión.
