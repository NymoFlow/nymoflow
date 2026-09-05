"""Reglas de negocio de Silver — tenant_002 (Minimercado La Colonial).

Derivadas 1:1 de la sección 8 de `laboratorio-tenants/tenant_002/BIBLIA.md`.
Cliente ficticio de retail con datos reales del UCI Online Retail —
accesorios/decoración/regalos. Ver la biblia para el detalle de qué
pregunta el cliente y por qué cada indicador existe.
"""

from . import catalogo

REGLAS = [
    # Ventas del período — para "cuánto vendí ayer/hoy/este mes"
    {
        "key": "ventas_dia",
        "fn": catalogo.suma_periodo,
        "params": {"entity_type": "producto", "metric": "amount", "dias": 1},
    },
    {
        "key": "ventas_semana",
        "fn": catalogo.suma_periodo,
        "params": {"entity_type": "producto", "metric": "amount", "dias": 7},
    },
    {
        "key": "ventas_mes",
        "fn": catalogo.suma_periodo,
        "params": {"entity_type": "producto", "metric": "amount", "dias": 30},
    },
    # Ranking de productos — "mi producto que más se vende", "top productos"
    {
        "key": "top_productos_unidades_30d",
        "fn": catalogo.top_n,
        "params": {"entity_type": "producto", "ordenar_por": "quantity",
                   "dias": 30, "n": 10},
    },
    {
        "key": "top_productos_ingresos_30d",
        "fn": catalogo.top_n,
        "params": {"entity_type": "producto", "ordenar_por": "amount",
                   "dias": 30, "n": 10},
    },
    # Ventas por categoría — "cuánto llevo de decoración"
    {
        "key": "ventas_por_categoria_30d",
        "fn": catalogo.agrupado_por_metadata,
        "params": {"entity_type": "producto", "campo_metadata": "categoria",
                   "metric": "amount", "dias": 30},
    },
    # Cancelaciones — "cuántas devoluciones esta semana"
    # (una venta es cancelación cuando `quantity < 0` en el evento; el
    # `metric` es `quantity` en negativo, se cuenta por conteo con filtro)
    {
        "key": "tasa_cancelaciones_7d",
        "fn": catalogo.tasa_periodo,
        "params": {"entity_type": "producto",
                   "numerador_filtro": {"tipo_venta": "cancelacion"},
                   "dias": 7},
    },
    # Baja rotación — "productos que casi no venden"
    {
        "key": "productos_sin_rotacion_30d",
        "fn": catalogo.entidades_inactivas,
        "params": {"entity_type": "producto", "dias_sin_evento": 30},
    },
]
