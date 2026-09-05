"""Reglas de negocio de Silver — tenant_005 (Comercializadora San José).

Derivadas 1:1 de la sección 8 de `laboratorio-tenants/tenant_005/BIBLIA.md`.
Distribuidora mayorista con dos flujos: ERP CSV (cortes cada 14 días,
formato sucio) + facturas PDF de proveedores. Construido sobre Northwind
(Products/Suppliers/Categories/Orders — mismo dataset base que tenant_003
pero mira otra parte del negocio).
"""

from . import catalogo

REGLAS = [
    # Ventas — pregunta 1 (venta = movimiento con TIPO_MOV=vta, amount positivo)
    {
        "key": "ventas_mes",
        "fn": catalogo.suma_periodo,
        "params": {"entity_type": "articulo", "metric": "amount", "dias": 30,
                   "filtro_metadata": {"tipo_mov": "vta"}},
    },
    # Stock por artículo — pregunta 2 y 3 (necesita `reorder_level` para 3)
    {
        "key": "stock_total",
        "fn": catalogo.suma_atributo_entidades,
        "params": {"entity_type": "articulo", "atributo": "stock"},
    },
    {
        "key": "articulos_bajo_stock",
        "fn": catalogo.entidades_con_atributo_bajo,
        "params": {"entity_type": "articulo",
                   "atributo": "stock",
                   "umbral_atributo": "reorder_level"},
    },
    # Rotación por categoría — pregunta 6
    {
        "key": "rotacion_categoria_30d",
        "fn": catalogo.agrupado_por_metadata,
        "params": {"entity_type": "articulo", "campo_metadata": "categoria",
                   "metric": "quantity", "dias": 30},
    },
    # Productos sin rotación — pregunta 8
    {
        "key": "productos_sin_rotacion_30d",
        "fn": catalogo.entidades_inactivas,
        "params": {"entity_type": "articulo", "dias_sin_evento": 30},
    },
    # Movimientos anómalos — pregunta 5 (importes <= 0, auditoría de calidad)
    # Se implementa como conteo con filtro; el detalle se saca on-demand
    # desde Gold porque no cabe en un solo indicador
    {
        "key": "cantidad_movimientos_anomalos_ultimo_corte",
        "fn": catalogo.conteo_periodo,
        "params": {"entity_type": "articulo", "dias": 14,
                   "filtro_metadata": {"anomalo": "true"}},
    },
    # Compras por proveedor — pregunta 4 y 9
    # Requiere modelar `factura` como entidad separada con
    # `metadata.proveedor` — cuando lleguen los PDFs a Silver
    {
        "key": "compras_por_proveedor_mes",
        "fn": catalogo.agrupado_por_metadata,
        "params": {"entity_type": "factura", "campo_metadata": "proveedor",
                   "metric": "amount", "dias": 30},
    },
    {
        "key": "compras_por_proveedor_ytd",
        "fn": catalogo.agrupado_por_metadata,
        "params": {"entity_type": "factura", "campo_metadata": "proveedor",
                   "metric": "amount", "dias": 365},
    },
]
