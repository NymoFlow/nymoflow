# Cliente ficticio — Comercializadora San José (tenant_005)

> Documento interno del laboratorio. Cliente ficticio construido sobre el
> dataset público **Northwind** (77 productos, 8 categorías, 29 proveedores,
> 830 pedidos — mayorista de alimentos). Comparte el dataset base con
> tenant_003 (logística) pero **ve otra parte del negocio**: en vez de
> pedidos con estado, ve el catálogo, los proveedores, y los movimientos
> como sale un ERP viejo. Facturas PDF de proveedores son sintéticas
> (generadas con `fpdf2` a partir de los `Suppliers` reales de Northwind).
>
> Este es a propósito **el caso "peor fuente de datos"** del laboratorio:
> ERP con formato sucio y flujos separados (CSV + PDFs).

## 1. Quién es

**Andrés Ospina**, 33 años, encargado de sistemas — o mejor dicho "el que
sabe sacar reportes" en una empresa donde nadie más se acerca al ERP. No
es su prioridad; corre los reportes cuando alguien los pide o cada 2
semanas para el gerente. Escribe formal, mensajes largos con detalle
técnico ("necesito el consolidado del corte del 15 al 30").

## 2. Qué hace

Comercializadora mayorista de productos de consumo — compra a proveedores
(Beverages, Condiments, Dairy, etc.) y le vende a supermercados y tiendas
grandes. No atiende público directo. Depósitos con rotación alta, márgenes
bajos, volumen alto.

## 3. Dónde está

Barranquilla, 2 bodegas propias (D1 y D2) y una tercera arrendada (D3).

## 4. Qué tiene (datos que entrega — DOS flujos separados)

**Flujo 1 — Export de ERP (`ERP_export_carga_inicial_<fecha>.csv`)**
- Formato **sucio** a propósito: columnas abreviadas (`COD_ART`, `DESC_ART`,
  `FEC_MOV`, `CANT`, `IMPORTE`, `TIPO_MOV`), fechas en `DD/MM/AAAA`, tipo
  de movimiento con mayúsculas mezcladas (`vta`/`VTA`/`Vta` en la misma
  columna), 2% de importes en cero o negativos sin explicación.
- 2155 movimientos por corte, ~77 productos únicos (`ART0001` a `ART0077`).
- Frecuencia: **NO diario**. Cada ~14 días alguien corre un export nuevo
  del ERP → llega un archivo con **nombre nuevo** cada vez
  (`ERP_export_corte_2026-09-18.csv` la próxima vez).
- Se puede solapar con el corte anterior (Andrés no sabe con precisión
  desde cuándo exportó).
- **También hay `inventario.xlsx`** — 77 artículos con columnas `Articulo /
  Stock / Deposito`, cargue completo, no delta.

**Flujo 2 — Facturas de proveedores (`facturas_compra/*.pdf`)**
- 8 facturas de 3 proveedores distintos, cada proveedor con su propio
  formato de factura:
  - `factura_comercial_*.pdf`: encabezado grande + tabla clara + total
  - `factura_distribuidora_*.pdf`: dos columnas emisor/receptor + tabla
    con IVA discriminado
  - `factura_suministros_*.pdf`: sin tabla, texto libre en párrafos
- Llegan por correo, Andrés las guarda en la carpeta. Frecuencia
  esporádica.
- **`ingesta.py` hoy NO sabe leer PDF** — es la carpeta objetivo del
  taller "PDF a tabla" (`docs/taller-pdf-a-tabla.md`).

n8n aún no tiene armada la rama de este tenant (Fase A punto A8, rama
4/4 pendiente; **esta rama en particular necesita evento "File Created"
en vez de "File Updated"** porque cada corte llega con nombre nuevo).

## 5. Qué tipo de negocio (volumen y patrones)

- ~150 movimientos / día laborable
- 3 categorías dominantes en Beverages/Confections/Dairy (~50% del
  volumen combinado)
- Rotación alta en algunas categorías, muy baja en otras (perecederos
  vs no perecederos)
- ~40 artículos con `IMPORTE <= 0` en cada corte de 2155 (2%) — el ERP
  viejo mete estas líneas por errores de captura no explicados

## 6. Por qué contrató a Flow

*"Yo cada 15 días saco reportes del ERP y me toca cruzarlos a mano con
las facturas que van llegando por correo. Si el gerente me pregunta
'cuánto le compramos a Suministros el mes pasado', me toca abrir 4 PDFs
y una hoja de cálculo. Quiero preguntar por WhatsApp y que ustedes hagan
ese cruce."*

## 7. Preguntas típicas por WhatsApp

1. `cuánto vendimos este mes en total`
2. `stock del ART0042` (por código exacto)
3. `artículos por debajo del stock mínimo` (asume ReorderLevel)
4. `cuánto le compramos a suministros el mes pasado` (requiere leer PDFs)
5. `líneas con importe negativo del último corte` (auditoría de calidad)
6. `categorías más vendidas`
7. `movimientos del ART0011 este mes`
8. `productos que no rotan (0 ventas en 30 días)`
9. `total facturado a proveedor "New Orleans Cajun Delights" este año`
10. `procesar la última factura de comercial` — **acción**, disparar el
    parseo del PDF y traerlo a Silver

## 8. Indicadores que le importan (que Silver debe calcular)

| Clave | Definición | Fuente |
|---|---|---|
| `ventas_mes` | Suma `IMPORTE` positivo del mes | `events` |
| `stock_actual_por_articulo` | `entities.attributes.stock` | `entities` |
| `articulos_bajo_stock` | Stock < ReorderLevel (`attributes.reorder_level`) | `entities` |
| `rotacion_categoria_30d` | Ventas por categoría en unidades, últimos 30d | `events` + `entities` |
| `productos_sin_rotacion_30d` | Productos con 0 movimientos últimos 30d | `events` + `entities` |
| `movimientos_anomalos_ultimo_corte` | `IMPORTE <= 0` del corte más reciente | `events` |
| `compras_por_proveedor_mes` | Suma facturas del mes agrupado por proveedor | `events` (facturas) |
| `total_por_proveedor_ytd` | Suma acumulada del año | `events` |
| `alerta_solapamiento_cortes` | Detectar si dos cortes traen las mismas fechas | `raw_ingestions` |

## 9. Casos borde para probar al final

- Corte nuevo que se solapa con el anterior (Andrés no filtró bien las
  fechas) → sistema debe detectarlo, no duplicar movimientos
- Línea con `IMPORTE=0` — ¿es una promoción legítima o un error del ERP?
  → sistema debe listarlas aparte para revisión, no ignorarlas
- Formato de fecha `DD/MM/AAAA` interpretado como `MM/DD/AAAA` — bug
  clásico si no se declara explícito
- Factura PDF con formato nunca antes visto → sistema debe reconocer
  "no puedo parsear esta factura, requiere revisión manual"
- Pregunta que cruza los dos flujos ("cuánto compré vs cuánto vendí este
  mes") — CSV del ERP + PDFs de proveedores, dos fuentes distintas
- Pregunta por un `COD_ART` que existe en ERP pero no en `inventario.xlsx`
  (desincronía real) → decir "está en movimientos pero no en catálogo"
