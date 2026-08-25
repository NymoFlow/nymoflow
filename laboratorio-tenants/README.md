# Laboratorio de tenants (dummy)

Este laboratorio existe para poder probar `ingesta.py` (y todo lo que viene
después: capacidades, análisis proactivo, acciones controladas) contra
varios negocios distintos **antes** de conectar clientes reales — sin eso,
lo único que existe es `tenant_001`, y cualquier decisión de arquitectura
quedaría probada contra un solo caso. Ver `docs/11-mvp-capacidades-ejecutores.md`
y `docs/13-plan-de-trabajo-mvp.md` (Fase 5).

Son **5 tenants en total**: 1 real + 4 dummies. Cada uno tiene su propia
carpeta acá (`tenant_00X/`).

## tenant_001 — Tienda de Prueba (el único que NO es dummy)

El piloto real — conversaciones de WhatsApp de verdad, datos reales en el
servidor. No se genera nada acá a propósito. Ver `tenant_001/LEEME.md`.

## Los 4 dummies

| | Nombre | Rubro | A qué se dedica | Qué genera | Por qué existe (qué prueba) |
|---|---|---|---|---|---|
| `tenant_002` | Minimercado La Colonial | Retail de barrio | Tienda de barrio que vende abarrotes/bebidas/aseo — mismo tipo de negocio que `tenant_001`, pero llevado por otra persona con su propio Excel. | `productos.xlsx` (120 productos) + `ventas.xlsx` (~7000 filas de historial, crece ~15-55/día) | Mismo rubro que el tenant real, pero con **otro esquema de columnas y su propio SKU** — prueba que la ingesta mapea columnas distintas al mismo modelo, no que solo sabe leer siempre las mismas. |
| `tenant_003` | Transportes El Dorado | Logística / repuestos | Bodega que despacha repuestos a pedido, con inventario por ubicación y pedidos que se priorizan. | `inventario.csv` (60 repuestos) + `pedidos.csv` (~4000 filas, crece ~12-25/día entre semana) | Necesario para la **acción controlada** (Fase 6: cambiar la prioridad de un pedido) — requiere que `pedido` sea una entidad con estado mutable, no un evento fijo. |
| `tenant_004` | Spa & Estética Bella Vida | Servicios | Spa de barrio: cortes, manicure, masajes — sin inventario físico que vender. | `clientes.csv` (~357 clientes) + `ventas.xlsx` (~5000 filas, crece ~5-24/día, más fuerte viernes/sábado) | Prueba que el sistema **no asume que todo tenant tiene productos físicos** — un negocio 100% de servicios tiene que funcionar igual de bien. |
| `tenant_005` | Comercializadora San José | Retail / distribuidora | Export crudo de un ERP viejo, sin limpiar — el caso "peor escenario" de fuente de datos. | `inventario.xlsx` (90 artículos) + `ERP_export.csv` (~5000 filas, crece ~8-16/día entre semana) | Columnas abreviadas (`COD_ART`, `FEC_MOV`...), fecha en formato `DD/MM/AAAA`, mayúsculas mezcladas, importes en cero o negativos — prueba **normalización pesada** en la ingesta (ver `docs/13` Fase 5). Es a propósito el más sucio de los 4. |

## Cómo se ven los datos (no son ruido parejo)

Los 4 dummies tienen la forma de negocios reales, no números al azar:

- **Curva de popularidad (Pareto)**: unos pocos productos/servicios concentran
  la mayoría de las ventas, como en cualquier catálogo real.
- **Patrón semanal por rubro**: fin de semana fuerte en la tienda y el spa,
  entre semana fuerte en logística y en la distribuidora.
- **Errores de captura reales**: campos vacíos, devoluciones, pedidos
  cancelados, clientes duplicados por typo, y en `tenant_005` además
  mayúsculas mezcladas e importes en cero/negativos.

Ver `datos_comunes.py` para las funciones que generan este comportamiento, y
`perfiles.json` para el resumen corto en formato de datos (nombre/rubro/
descripción de cada uno).

## Cómo se generan y mantienen

- **`generar_datos.py`** — carga inicial. Se corre una sola vez (o cuando se
  quiere reiniciar el historial desde cero); genera 365 días de historial
  hacia atrás desde hoy y dos formatos de archivo distintos por tenant.
- **`simular_dia.py`** — agrega un día de datos nuevos. Uso manual para
  pruebas puntuales (`--tenant tenant_00X --dias N`).
- **`sincronizar_diario.py`** — el que corre solo, todos los días, vía una
  tarea programada de Windows (`NymoFlow-SincronizarLaboratorio`, en la PC de
  Sergio). Le agrega a los 4 dummies los días de calendario reales que hayan
  pasado desde la última corrida (si el PC estuvo apagado, se desatrasa) y
  sube el resultado a GitHub automáticamente.
- **Subida a Google Drive** — todavía no está conectada (falta la credencial
  OAuth de `nymo.admin@gmail.com`); el paso está documentado en
  `docs/18-runbook-capa-bronze-daniel.md` paso 9. Por ahora la sincronización
  es solo por git.
