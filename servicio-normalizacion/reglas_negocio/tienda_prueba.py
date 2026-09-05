"""Reglas de negocio de Silver — tenant `tienda_prueba` (piloto real).

Cliente real, escribe por WhatsApp. Este archivo precalcula en `indicadores`
los agregados que ya usan las capacidades de Gold hoy (rotacion_inventario,
reporte_ventas, producto_mas_vendido, estado_inventario, margen_producto —
ver `servicio-razonamiento/motor_ejecucion.py`) — así Gold puede leer del
indicador precalculado en vez de recomputar cada vez.

Los indicadores acá salen del uso real observado en `conversations` del
servidor (2026-07-30 en adelante) y del catálogo de retail original.
"""

from . import catalogo

REGLAS = [
    {
        "key": "ventas_dia",
        "fn": catalogo.suma_periodo,
        "params": {"entity_type": "producto", "metric": "amount", "dias": 1},
    },
    {
        "key": "ventas_mes",
        "fn": catalogo.suma_periodo,
        "params": {"entity_type": "producto", "metric": "amount", "dias": 30},
    },
    {
        "key": "top_productos_unidades_30d",
        "fn": catalogo.top_n,
        "params": {"entity_type": "producto", "ordenar_por": "quantity", "dias": 30, "n": 5},
    },
    {
        "key": "stock_total",
        "fn": catalogo.suma_atributo_entidades,
        "params": {"entity_type": "producto", "atributo": "inventario_actual"},
    },
]
