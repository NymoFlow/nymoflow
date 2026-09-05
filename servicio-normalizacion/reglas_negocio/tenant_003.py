"""Reglas de negocio de Silver — tenant_003 (Transportes El Dorado).

Derivadas 1:1 de la sección 8 de `laboratorio-tenants/tenant_003/BIBLIA.md`.
Logística de mercancías (bebidas, granos, perecederos) construida sobre
Northwind Orders. Pedidos con estado mutable, 3 bodegas.
"""

from . import catalogo

REGLAS = [
    # Pedidos por estado — pregunta 1 y 2 de la biblia
    {
        "key": "pedidos_por_estado_hoy",
        "fn": catalogo.agrupado_por_metadata,
        "params": {"entity_type": "pedido", "campo_metadata": "estado",
                   "metric": "quantity", "dias": 1},
    },
    {
        "key": "pedidos_por_estado_semana",
        "fn": catalogo.agrupado_por_metadata,
        "params": {"entity_type": "pedido", "campo_metadata": "estado",
                   "metric": "quantity", "dias": 7},
    },
    # Pedidos por bodega — pregunta 2 y 10
    {
        "key": "pedidos_por_bodega_semana",
        "fn": catalogo.agrupado_por_metadata,
        "params": {"entity_type": "pedido", "campo_metadata": "bodega",
                   "metric": "quantity", "dias": 7},
    },
    # Cancelaciones — pregunta 6
    {
        "key": "tasa_cancelacion_30d",
        "fn": catalogo.tasa_periodo,
        "params": {"entity_type": "pedido",
                   "numerador_filtro": {"estado": "cancelado"},
                   "dias": 30},
    },
    # Top productos pedidos — pregunta 7
    {
        "key": "top_productos_pedidos_30d",
        "fn": catalogo.top_n,
        "params": {"entity_type": "pedido", "ordenar_por": "quantity",
                   "dias": 30, "n": 10},
    },
    # Top clientes — pregunta 9
    # (usa `top_n` sobre entity_type=cliente si se modelan clientes como
    # entidades separadas; alternativa: `agrupado_por_metadata` sobre el
    # nombre_cliente en metadata. Se usa la segunda por simplicidad.)
    {
        "key": "top_clientes_volumen_7d",
        "fn": catalogo.agrupado_por_metadata,
        "params": {"entity_type": "pedido", "campo_metadata": "cliente",
                   "metric": "quantity", "dias": 7},
    },
    # Stock actual — pregunta implícita ("qué queda")
    {
        "key": "stock_actual_por_articulo",
        "fn": catalogo.suma_atributo_entidades,
        "params": {"entity_type": "producto", "atributo": "cantidad_disponible"},
    },
]

# Nota: `pedidos_vencidos` (requiredDate < hoy AND estado != entregado) y
# `tiempo_promedio_entrega_7d` (AVG(shippedDate - orderDate)) requieren
# fórmulas nuevas del catálogo — se agregarán cuando se pruebe con datos
# reales y se identifique el patrón exacto (evitar sobreingeniería del
# catálogo antes de que el uso real lo justifique).
