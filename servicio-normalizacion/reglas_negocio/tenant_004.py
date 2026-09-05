"""Reglas de negocio de Silver — tenant_004 (Spa & Estética Bella Vida).

Derivadas 1:1 de la sección 8 de `laboratorio-tenants/tenant_004/BIBLIA.md`.
Servicios sin inventario físico, agenda con estados
`completado / cancelado / no_asistio`, construido sobre Hotel Booking Demand.
"""

from . import catalogo

REGLAS = [
    # Volumen de citas — preguntas 1 y 2
    {
        "key": "citas_hoy",
        "fn": catalogo.conteo_periodo,
        "params": {"entity_type": "cita", "dias": 1},
    },
    {
        "key": "citas_semana",
        "fn": catalogo.conteo_periodo,
        "params": {"entity_type": "cita", "dias": 7},
    },
    # Ingresos — solo citas completadas (no cancelaciones ni no_asistio)
    # preguntas 2 y 3
    {
        "key": "ingresos_semana",
        "fn": catalogo.suma_periodo,
        "params": {"entity_type": "cita", "metric": "amount", "dias": 7,
                   "filtro_metadata": {"estado": "completado"}},
    },
    {
        "key": "ingresos_mes",
        "fn": catalogo.suma_periodo,
        "params": {"entity_type": "cita", "metric": "amount", "dias": 30,
                   "filtro_metadata": {"estado": "completado"}},
    },
    # Cancelaciones / no_asistio — preguntas 6 y 7
    {
        "key": "tasa_cancelacion_30d",
        "fn": catalogo.tasa_periodo,
        "params": {"entity_type": "cita",
                   "numerador_filtro": {"estado": "cancelado"},
                   "dias": 30},
    },
    {
        "key": "tasa_no_asistio_30d",
        "fn": catalogo.tasa_periodo,
        "params": {"entity_type": "cita",
                   "numerador_filtro": {"estado": "no_asistio"},
                   "dias": 30},
    },
    # Servicio más pedido — pregunta 8
    {
        "key": "servicio_mas_pedido_30d",
        "fn": catalogo.agrupado_por_metadata,
        "params": {"entity_type": "cita", "campo_metadata": "servicio",
                   "metric": "amount", "dias": 30},
    },
    # Clientes frecuentes y de alto valor — preguntas 4 y 5
    {
        "key": "top_clientes_frecuencia_30d",
        "fn": catalogo.top_n,
        "params": {"entity_type": "cliente", "ordenar_por": "quantity",
                   "dias": 30, "n": 10},
    },
    {
        "key": "top_clientes_gasto_30d",
        "fn": catalogo.top_n,
        "params": {"entity_type": "cliente", "ordenar_por": "amount",
                   "dias": 30, "n": 10},
    },
    # Clientes inactivos — pregunta 9
    {
        "key": "clientes_inactivos_90d",
        "fn": catalogo.entidades_inactivas,
        "params": {"entity_type": "cliente", "dias_sin_evento": 90},
    },
]
