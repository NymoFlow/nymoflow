# Cliente ficticio — Minimercado La Colonial (tenant_002)

> Documento interno del laboratorio. Cliente 100% ficticio, construido sobre
> datos reales del dataset público **UCI Online Retail** (541k transacciones
> de una tienda británica de accesorios/regalos, 2010-2011). El personaje y
> el rubro son ficticios; los patrones (volúmenes, cancelaciones, huecos,
> curva Pareto) vienen del dataset real.
>
> Sirve para responder "sin adivinar" — cuando el sistema pregunte cómo se
> ve la ingesta o qué indicadores calcular, este archivo es la fuente.

## 1. Quién es (persona que atiende el negocio)

**Ana María Restrepo**, 42 años, dueña. Antes trabajaba en compras de una
cadena de tiendas grande, se independizó hace 4 años. Ella misma pasa las
ventas al Excel al final del día — a veces su hija adolescente le ayuda
con "eso del computador" los fines de semana. Escribe apurada, con typos,
sin mayúsculas, mezcla emojis en preguntas cortas.

## 2. Qué hace (giro del negocio)

Tienda de barrio de **accesorios, decoración y regalos** — velas, portavelas,
tazas, adornos, papelería, bolsos pequeños, textiles. Ni ropa ni comida.
Público mixto: mamás comprando detalles para regalo, jóvenes buscando
decoración de cuarto, empresas pidiendo souvenirs corporativos (~10% del
volumen). Precio ticket promedio ~$137.000 COP.

## 3. Dónde está

Barrio Laureles, Medellín. Local a la calle de ~40 m², dos empleadas más
Ana María. Vitrina que rota cada 2 semanas.

## 4. Qué tiene (datos que entrega)

- **`productos.xlsx`** — 2 hojas:
  - *Hoja1*: notas sueltas del día ("pedir mas gaseosa para el finde",
    "Miguel debe $45.000", "llamar al proveedor de aceite"). No es catálogo,
    es libreta.
  - *Hoja2*: catálogo real, ~118 SKUs con columnas `SKU / Nombre / Categoria
    / PrecioUnitario / CostoUnitario`. Precios en COP redondeados a 100.
    Categorías: Iluminación, Cocina, Papelería, Decoración, Bolsos, Textil,
    Varios.
- **`ventas.xlsx`** — ~8000 líneas de venta del último año (2025-09-04 →
  2026-09-04), columnas `Fecha / Producto / SKU / Cantidad / Total`. Incluye
  ~117 cancelaciones (cantidades negativas). Frecuencia real: crece día a día,
  Ana María lo actualiza en la noche.

Ambos archivos llegan a Google Drive (carpeta `NymoFlow - Laboratorio /
tenant_002`). n8n ya tiene armada la rama de este tenant y ya está cargando
a Bronze (verificado 2026-08-28, 7021 filas iniciales).

## 5. Qué tipo de negocio (volumen y patrones)

- ~22 líneas de venta / día
- Fin de semana ~1.8× de un día entre semana (patrón Pareto real: el 20% de
  los productos concentra ~65% del volumen)
- Diciembre pico (regalos de fin de año) — datos originales de UCI marcan
  el mismo patrón, se conserva
- Cancelaciones ~1.5% de las líneas (cliente devuelve, o cobro doble por
  error)
- Descripciones con typos y variaciones (mismo producto anotado con
  mayúsculas distintas, tildes ausentes)

## 6. Por qué contrató a Flow

*"Yo llevo mis ventas en un excel, pero cuando el contador me pide 'cuánto
vendiste el mes pasado' o quiero saber si vale la pena traer más portavelas,
me toca ponerme a sacar cuentas a mano media hora. Quiero preguntarle a un
bot 'cómo estoy vendiendo' y que me diga en un mensaje."*

## 7. Preguntas típicas por WhatsApp

Formulaciones reales que Ana María manda (variaciones de forma incluidas):

1. `cuánto vendí ayer?`
2. `ventas del mes` / `cuanto llevo del mes` / `cómo van las ventas hoy`
3. `mi producto que mas se vende?` / `top productos`
4. `cuánto llevo de la categoría decoración este mes`
5. `cuántas devoluciones esta semana?`
6. `voy mejor o peor que la semana pasada?`
7. `cuánto stock tengo de portavelas` (busca por nombre parcial)
8. `margen del producto P0042` (precio − costo)
9. `productos que casi no venden` (los que están abajo en el ranking)
10. `cuánto me deja la categoría bolsos vs iluminación`

## 8. Indicadores que le importan (que Silver debe calcular)

| Clave | Definición | Fuente |
|---|---|---|
| `ventas_dia` | Suma de `Total` del día actual, entidades vendidas | `events` (evento = venta) |
| `ventas_mes_actual` | Suma de `Total` del mes en curso | `events` |
| `ventas_mes_anterior` | Comparativo mensual | `events` |
| `top_productos_unidades_30d` | Ranking por cantidad, últimos 30 días | `events` + `entities` |
| `top_productos_ingresos_30d` | Ranking por Total, últimos 30 días | `events` + `entities` |
| `ventas_por_categoria_30d` | Agrupado por `entities.attributes.categoria` | `events` + `entities` |
| `tasa_cancelaciones_7d` | % líneas con cantidad<0 / total, últimos 7 días | `events` |
| `stock_actual_por_producto` | `entities.attributes.stock` (hoy en el catálogo) | `entities` |
| `margen_producto` | `PrecioUnitario` − `CostoUnitario` | `entities.attributes` |
| `productos_baja_rotacion` | Los N productos con menor `Cantidad` sumada 30d | `events` + `entities` |

## 9. Casos borde para probar al final (con Daniel)

- Pregunta ambigua: `cómo va la tienda?` — debe pedir precisión, no inventar
- Pregunta fuera de catálogo: `cuánto le pago al arriendo?` — no hay datos,
  debe decir "no tengo esa información" (no calcularlo mal)
- Pregunta con typo severo: `kuanto bende de portabelas` — debe entender
- Nombre parcial con múltiples matches: `cuánto stock de vela?` — hay
  muchos productos con "vela", debe listar o pedir precisión
- Referencia a una promoción que la dueña anotó en Hoja1 pero no está en
  el catálogo — debe detectar que no es un dato estructurado
