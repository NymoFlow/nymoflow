# Cliente ficticio — Transportes El Dorado (tenant_003)

> Documento interno del laboratorio. Cliente ficticio construido sobre el
> dataset público **Northwind** (830 pedidos, 77 productos, 91 clientes,
> 3 shippers — mayorista de alimentos 1996-1998). El personaje y el rubro
> concreto son ficticios; los patrones de pedidos, estados de despacho y
> tiempos vienen del dataset real.
>
> Cambio de foco respecto a la primera versión del laboratorio (que
> planteaba "repuestos"): con Northwind el catálogo real son alimentos y
> perecederos, entonces El Dorado pasa a ser una empresa de **logística de
> mercancías**, no de repuestos. Rubro logístico se mantiene.

## 1. Quién es

**Carlos Mendoza**, 38 años, encargado de bodega y despacho — no es el
dueño, es el operativo que responde por errores costosos (pedido perdido,
entrega equivocada = plata que hay que reponer). Escribe formal, mensajes
directos, sin emojis, gramática correcta. Está pendiente del WhatsApp
entre 7am y 6pm de lunes a viernes.

## 2. Qué hace

Empresa de logística mediana — mueve mercancía (bebidas, granos,
perecederos, lácteos, carnes, condimentos) desde 3 bodegas a clientes
mayoristas nacionales. No vende, solo transporta y almacena por cuenta de
sus clientes. Cobra por pedido despachado + tarifa de bodegaje mensual.

## 3. Dónde está

Bogotá, con bodegas satélite en Cali (Bodega Sur), Bucaramanga (Bodega
Norte) y una central en Bogotá (Bodega Central).

## 4. Qué tiene (datos que entrega)

- **`inventario.csv`** — 77 productos con columnas `producto /
  cantidad_disponible / ubicacion`. Cargue completo cada vez, no delta.
- **`pedidos.csv`** — 2155 líneas de pedido, columnas `pedido_id / cliente
  / fecha / producto / cantidad / estado / prioridad`.
  - `estado`: `pendiente` / `en_transito` / `entregado` / `cancelado` —
    derivado de fechas reales (orderDate/requiredDate/shippedDate del
    Northwind), no inventado. **Estado mutable** (un mismo pedido cambia
    a lo largo de su ciclo) → necesario para la acción controlada de la
    Fase 6.
  - `prioridad`: `alta` / `normal` — derivada de si el pedido tenía
    descuento o freight alto (cliente clave o pedido caro).
- Frecuencia: actualizados al cierre de cada jornada, lunes a viernes.
  Fin de semana con poco movimiento.

Todavía **falta** que Daniel arme la rama de Drive de este tenant en n8n
(está pendiente en A8, la rama 2/4).

## 5. Qué tipo de negocio (volumen y patrones)

- ~7-8 pedidos / día laborable, ~2 pedidos / día en fin de semana
- Estados típicos: 93% entregado / 3.4% pendiente / 3.4% en tránsito /
  ~0% cancelado (dataset original tiene pocas cancelaciones)
- 3 bodegas con reparto: Norte 31 productos, Sur 27, Central 19
- Prioridad alta ~68% de los pedidos (mayoristas grandes son la mayoría)

## 6. Por qué contrató a Flow

*"Yo tengo un excel con todos los pedidos y otro con el inventario, pero
si el dueño me pregunta 'cuántos pedidos hay atrasados' o 'cuál cliente
mueve más', me toca sentarme a filtrar. Necesito preguntar por WhatsApp
'pedidos vencidos hoy' y que me diga en un mensaje, sin abrir el excel."*

## 7. Preguntas típicas por WhatsApp

1. `pedidos entregados hoy?`
2. `pedidos pendientes por bodega`
3. `estado del pedido PED-10248-042`
4. `pedidos vencidos` (requiredDate < hoy y estado != entregado)
5. `tiempo promedio de entrega esta semana`
6. `cuántos cancelados este mes`
7. `qué producto se pidió más este mes`
8. `cambiar prioridad del pedido PED-10248-042 a alta` — **acción de
   escritura, tipo_ejecucion='accion'**, requiere confirmación explícita
9. `qué cliente pidió más volumen la semana pasada`
10. `qué bodega despachó más pedidos este mes`

## 8. Indicadores que le importan (que Silver debe calcular)

| Clave | Definición | Fuente |
|---|---|---|
| `pedidos_por_estado_hoy` | Conteo agrupado por `estado`, filtrado por `fecha=hoy` | `events` |
| `pedidos_por_estado_semana` | Idem últimos 7 días | `events` |
| `pedidos_por_bodega` | Conteo por `entities.attributes.bodega` | `events` + `entities` |
| `pedidos_vencidos` | Con `requiredDate < hoy` y `estado != entregado` | `events` |
| `tiempo_promedio_entrega_7d` | AVG(shippedDate − orderDate) últimos 7 días | `events` |
| `tasa_cancelacion_30d` | Cancelados / total, últimos 30 días | `events` |
| `top_productos_pedidos_30d` | Ranking por cantidad, últimos 30 días | `events` + `entities` |
| `top_clientes_volumen_7d` | Ranking por cantidad total, últimos 7 días | `events` |
| `stock_actual` | `entities.attributes.stock` | `entities` |

## 9. Casos borde para probar al final

- Pregunta con número de pedido inexistente → decir "no encontré ese
  pedido", no inventar
- Acción de escritura (cambio de prioridad) sin confirmación explícita
  → NO ejecutar, pedir "¿confirmo?"
- Cambio de prioridad de un pedido `entregado` → debe rechazar, no tiene
  sentido cambiar prioridad de algo ya cerrado
- "cuántos pedidos hay del cliente Juan" con typo en el nombre → debe
  intentar match parcial o pedir precisión
- Pregunta con concepto no modelado ("cuál es el flete promedio") → hoy
  no está en el dato, debe decir "no tengo esa información"
