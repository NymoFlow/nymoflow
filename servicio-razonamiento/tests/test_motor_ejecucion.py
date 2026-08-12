"""Pruebas de regresión del motor de ejecución (planes declarativos, sin
catálogo de ejecutores) contra los resultados conocidos de las capacidades
del piloto (BITACORA.md, 2026-08-06). No requieren base de datos real.

Correr con: pytest servicio-razonamiento/tests/test_motor_ejecucion.py -v
"""

from datetime import date, datetime

import pytest

import motor_ejecucion as motor


class CursorFalso:
    def __init__(self, respuestas):
        self._respuestas = respuestas  # misma lista que ConexionFalsa — se comparte y se consume

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def execute(self, query, valores=None):
        pass

    def fetchone(self):
        # Sin envolver: el llamador controla la forma (dict tipo
        # RealDictCursor, o tupla para un cursor plano) según qué use el
        # código real en ese punto.
        return self._respuestas.pop(0)

    def fetchall(self):
        return self._respuestas.pop(0)


class ConexionFalsa:
    def __init__(self, respuestas):
        self._respuestas = respuestas

    def cursor(self, cursor_factory=None):
        return CursorFalso(self._respuestas)

    def commit(self):
        pass  # el paso 'actualizar' hace commit propio (es el único de escritura)


# ---------------------------------------------------------------------------
# reporte_ventas — un solo paso "agregar"
# ---------------------------------------------------------------------------

PLAN_REPORTE_VENTAS = {
    "pasos": [
        {
            "id": "resumen", "operacion": "agregar", "tabla": "events", "filtro_event_type": "venta",
            "ventana_dias_param": "periodo", "ventana_dias_default": 30, "requiere_entidad": False,
            "agregaciones": [
                {"campo": "*", "funcion": "count", "como": "numero_de_ventas"},
                {"campo": "quantity", "funcion": "sum", "como": "unidades_vendidas"},
                {"campo": "amount", "funcion": "sum", "como": "ingresos_totales"},
            ],
        }
    ]
}


def test_reporte_ventas_un_solo_paso():
    conn = ConexionFalsa([{"numero_de_ventas": 4, "unidades_vendidas": 7.0, "ingresos_totales": 160000.0}])
    resultado = motor.ejecutar_plan(conn, "tenant-x", PLAN_REPORTE_VENTAS, {"periodo": "mes_actual"})
    assert resultado["resumen"]["numero_de_ventas"] == 4
    assert resultado["resumen"]["ingresos_totales"] == 160000.0


# ---------------------------------------------------------------------------
# rotacion_inventario — dos pasos "agregar" + dos "combinar" encadenados
# BITACORA.md 2026-08-06: 3 unidades vendidas en 90 días, inventario 40.
# ---------------------------------------------------------------------------

PLAN_ROTACION = {
    "pasos": [
        {"id": "vendido", "operacion": "agregar", "tabla": "events", "filtro_event_type": "venta", "requiere_entidad": True, "ventana_dias_default": 90, "agregaciones": [{"campo": "quantity", "funcion": "sum", "como": "unidades_vendidas"}]},
        {"id": "inventario", "operacion": "agregar", "tabla": "entities", "requiere_entidad": True, "leer_atributos": [{"campo": "inventario_actual", "como": "inventario_actual"}]},
        {"id": "rotacion_mensual", "operacion": "combinar", "formula": "escala", "operandos": ["vendido.unidades_vendidas"], "constante": 1 / 3},
        {"id": "dias_de_inventario_restante", "operacion": "combinar", "formula": "ratio_escalado", "operandos": ["inventario.inventario_actual", "vendido.unidades_vendidas"], "constante": 90},
    ]
}


def test_rotacion_inventario_coincide_con_ejemplo_documentado():
    conn = ConexionFalsa([
        {"unidades_vendidas": 3.0},
        {"attributes": {"inventario_actual": 40}},
    ])
    resultado = motor.ejecutar_plan(conn, "tenant-x", PLAN_ROTACION, {}, entity_id="entidad-1")
    assert resultado["rotacion_mensual"] == 1.0
    assert resultado["dias_de_inventario_restante"] == 1200.0


# ---------------------------------------------------------------------------
# margen_producto — encadena un "combinar" que usa el resultado de otro
# "combinar" (costo_total_estimado -> margen_estimado).
# BITACORA.md 2026-08-06: 3 unidades, $150.000 ingresos, $90.000 costos, $60.000 margen.
# ---------------------------------------------------------------------------

PLAN_MARGEN = {
    "pasos": [
        {"id": "eventos", "operacion": "agregar", "tabla": "events", "filtro_event_type": "venta", "requiere_entidad": True, "ventana_dias_default": 90, "agregaciones": [{"campo": "quantity", "funcion": "sum", "como": "unidades"}, {"campo": "amount", "funcion": "sum", "como": "ingresos"}]},
        {"id": "producto", "operacion": "agregar", "tabla": "entities", "requiere_entidad": True, "leer_atributos": [{"campo": "costo_unitario", "como": "costo_unitario"}]},
        {"id": "costo_total_estimado", "operacion": "combinar", "formula": "producto", "operandos": ["eventos.unidades", "producto.costo_unitario"]},
        {"id": "margen_estimado", "operacion": "combinar", "formula": "resta", "operandos": ["eventos.ingresos", "costo_total_estimado"]},
    ]
}


def test_margen_producto_coincide_con_ejemplo_documentado():
    conn = ConexionFalsa([
        {"unidades": 3.0, "ingresos": 150000.0},
        {"attributes": {"costo_unitario": 30000}},
    ])
    resultado = motor.ejecutar_plan(conn, "tenant-x", PLAN_MARGEN, {}, entity_id="entidad-1")
    assert resultado["costo_total_estimado"] == 90000.0
    assert resultado["margen_estimado"] == 60000.0


def test_margen_producto_sin_costo_unitario_no_inventa_numero():
    conn = ConexionFalsa([
        {"unidades": 3.0, "ingresos": 150000.0},
        {"attributes": {}},  # sin costo_unitario registrado
    ])
    resultado = motor.ejecutar_plan(conn, "tenant-x", PLAN_MARGEN, {}, entity_id="entidad-1")
    assert resultado["costo_total_estimado"] is None
    assert resultado["margen_estimado"] is None  # se propaga, no se calcula con 0 implícito


# ---------------------------------------------------------------------------
# Validación de estructura — encadenamiento (el "Problema real 1" detectado
# en la sesión de diseño: un paso 'combinar' no puede referenciar un id que
# todavía no existe en ese punto del plan).
# ---------------------------------------------------------------------------

def test_validar_plan_rechaza_combinar_con_referencia_desconocida():
    plan_roto = {
        "pasos": [
            {"id": "a", "operacion": "combinar", "formula": "escala", "operandos": ["b.x"], "constante": 1},
        ]
    }
    with pytest.raises(motor.PlanInvalido):
        motor.validar_plan_estructura(plan_roto)


def test_validar_plan_rechaza_operacion_desconocida():
    with pytest.raises(motor.PlanInvalido):
        motor.validar_plan_estructura({"pasos": [{"id": "a", "operacion": "ejecutar_python_libre"}]})


def test_validar_plan_acepta_plan_bien_encadenado():
    motor.validar_plan_estructura(PLAN_ROTACION)  # no debe lanzar


# ---------------------------------------------------------------------------
# Validación en profundidad — encontrado por auditoría (2026-08-11): la
# versión anterior solo exigía que existiera la clave 'metrica'/'agregaciones'
# de primer nivel, sin exigir que tuvieran la forma correcta adentro. Eso
# dejaba pasar planes que revientan con KeyError sin capturar al ejecutar
# (no PlanInvalido, que sí atrapa main.py).
# ---------------------------------------------------------------------------

def test_validar_plan_rechaza_agrupar_rankear_con_metrica_incompleta():
    plan = {"pasos": [{"id": "a", "operacion": "agrupar_rankear", "filtro_event_type": "venta", "metrica": {"campo": "quantity"}}]}  # falta 'funcion'
    with pytest.raises(motor.PlanInvalido):
        motor.validar_plan_estructura(plan)


def test_validar_plan_rechaza_agregar_events_sin_agregaciones():
    plan = {"pasos": [{"id": "a", "operacion": "agregar", "tabla": "events", "filtro_event_type": "venta", "agregaciones": []}]}
    with pytest.raises(motor.PlanInvalido):
        motor.validar_plan_estructura(plan)


def test_validar_plan_rechaza_agregacion_sin_como():
    plan = {"pasos": [{"id": "a", "operacion": "agregar", "tabla": "events", "filtro_event_type": "venta", "agregaciones": [{"campo": "amount", "funcion": "sum"}]}]}  # falta 'como'
    with pytest.raises(motor.PlanInvalido):
        motor.validar_plan_estructura(plan)


def test_validar_plan_rechaza_agregar_entities_sin_leer_atributos():
    plan = {"pasos": [{"id": "a", "operacion": "agregar", "tabla": "entities", "requiere_entidad": True, "leer_atributos": []}]}
    with pytest.raises(motor.PlanInvalido):
        motor.validar_plan_estructura(plan)


# ---------------------------------------------------------------------------
# diferencia_consecutiva — el caso que motivó agregar esta operación
# ("cada cuántos días en promedio nos vuelve a comprar un cliente").
# ---------------------------------------------------------------------------

PLAN_RECOMPRA = {
    "pasos": [
        {"id": "frecuencia", "operacion": "diferencia_consecutiva", "filtro_event_type": "venta", "funcion_resumen": "avg"},
    ]
}


def test_diferencia_consecutiva_calcula_promedio():
    conn = ConexionFalsa([(45.5,)])
    resultado = motor.ejecutar_plan(conn, "tenant-x", PLAN_RECOMPRA, {})
    assert resultado["frecuencia"]["resultado"] == 45.5


# ---------------------------------------------------------------------------
# El bug real que motivó el rediseño de parámetros: "mes pasado"/"año
# pasado" usaban la misma ventana fija que "mes actual".
# ---------------------------------------------------------------------------

def test_resolver_rango_fechas_distingue_periodos():
    hoy = date.today()
    desde_actual, hasta_actual = motor._resolver_rango_fechas("mes_actual", 30)
    desde_pasado, hasta_pasado = motor._resolver_rango_fechas("mes_pasado", 30)
    desde_anio_pasado, hasta_anio_pasado = motor._resolver_rango_fechas("año_pasado", 30)

    assert desde_actual.month == hoy.month and desde_actual.day == 1
    assert hasta_pasado < desde_actual
    assert desde_anio_pasado.year == hoy.year - 1
    rangos = {(desde_actual, hasta_actual), (desde_pasado, hasta_pasado), (desde_anio_pasado, hasta_anio_pasado)}
    assert len(rangos) == 3


# ---------------------------------------------------------------------------
# Lista blanca — nunca se arma SQL con texto libre.
# ---------------------------------------------------------------------------

def test_agregar_rechaza_campo_no_permitido():
    plan = {"pasos": [{"id": "x", "operacion": "agregar", "tabla": "events", "filtro_event_type": "venta", "agregaciones": [{"campo": "costo_secreto; DROP TABLE events;", "funcion": "sum", "como": "y"}]}]}
    conn = ConexionFalsa([])
    with pytest.raises(motor.PlanInvalido):
        motor.ejecutar_plan(conn, "tenant-x", plan, {})


def test_combinar_rechaza_formula_no_permitida():
    plan = {
        "pasos": [
            {"id": "a", "operacion": "agregar", "tabla": "entities", "requiere_entidad": True, "leer_atributos": [{"campo": "x", "como": "x"}]},
            {"id": "b", "operacion": "combinar", "formula": "eval_codigo_arbitrario", "operandos": ["a.x"]},
        ]
    }
    conn = ConexionFalsa([{"attributes": {"x": 1}}])
    with pytest.raises(motor.PlanInvalido):
        motor.ejecutar_plan(conn, "tenant-x", plan, {}, entity_id="e1")


# ---------------------------------------------------------------------------
# serie_temporal — caso de "proyección de ventas" (solicitud nueva típica).
# ---------------------------------------------------------------------------

def test_validar_plan_rechaza_actualizar_campo_no_permitido():
    plan = {"pasos": [{"id": "x", "operacion": "actualizar", "tabla": "entities", "campo_attributes": "costo_unitario", "valor_fijo": "999"}]}
    with pytest.raises(motor.PlanInvalido):
        motor.validar_plan_estructura(plan)


def test_validar_plan_rechaza_actualizar_sin_valor():
    plan = {"pasos": [{"id": "x", "operacion": "actualizar", "tabla": "entities", "campo_attributes": "prioridad"}]}
    with pytest.raises(motor.PlanInvalido):
        motor.validar_plan_estructura(plan)


def test_validar_plan_rechaza_actualizar_sobre_events():
    plan = {"pasos": [{"id": "x", "operacion": "actualizar", "tabla": "events", "campo_attributes": "prioridad", "valor_fijo": "alta"}]}
    with pytest.raises(motor.PlanInvalido):
        motor.validar_plan_estructura(plan)


def test_validar_plan_acepta_actualizar_bien_formado():
    plan = {"pasos": [{"id": "x", "operacion": "actualizar", "tabla": "entities", "campo_attributes": "prioridad", "valor_fijo": "alta"}]}
    motor.validar_plan_estructura(plan)  # no debe lanzar


# ---------------------------------------------------------------------------
# actualizar — única operación de escritura (docs/12 escenario 6, acción
# controlada). Corregido 2026-08-11 tras la auditoría de arquitectura: antes
# el motor no tenía ninguna forma de escribir, así que la acción del piloto
# no se podía construir.
# ---------------------------------------------------------------------------

PLAN_SUBIR_PRIORIDAD = {
    "pasos": [
        {"id": "subir_prioridad", "operacion": "actualizar", "tabla": "entities", "campo_attributes": "prioridad", "valor_fijo": "alta", "requiere_entidad": True},
    ]
}

PLAN_CAMBIAR_ESTADO_DINAMICO = {
    "pasos": [
        {"id": "cambiar_estado", "operacion": "actualizar", "tabla": "entities", "campo_attributes": "estado", "valor_parametro": "nuevo_estado", "requiere_entidad": True},
    ]
}


def test_actualizar_con_valor_fijo():
    conn = ConexionFalsa([{"attributes": {"prioridad": "alta"}}])
    resultado = motor.ejecutar_plan(conn, "tenant-x", PLAN_SUBIR_PRIORIDAD, {}, entity_id="pedido-1")
    assert resultado["subir_prioridad"]["actualizado"] is True
    assert resultado["subir_prioridad"]["valor_nuevo"] == "alta"


def test_actualizar_con_valor_de_parametro():
    conn = ConexionFalsa([{"attributes": {"estado": "entregado"}}])
    resultado = motor.ejecutar_plan(
        conn, "tenant-x", PLAN_CAMBIAR_ESTADO_DINAMICO, {"nuevo_estado": "entregado"}, entity_id="pedido-1",
    )
    assert resultado["cambiar_estado"]["valor_nuevo"] == "entregado"


def test_actualizar_falla_si_falta_el_parametro_en_tiempo_de_ejecucion():
    conn = ConexionFalsa([])  # nunca debería llegar a tocar la base
    with pytest.raises(motor.PlanInvalido):
        motor.ejecutar_plan(conn, "tenant-x", PLAN_CAMBIAR_ESTADO_DINAMICO, {}, entity_id="pedido-1")


def test_actualizar_falla_sin_entidad_resuelta():
    conn = ConexionFalsa([])
    with pytest.raises(motor.PlanInvalido):
        motor.ejecutar_plan(conn, "tenant-x", PLAN_SUBIR_PRIORIDAD, {}, entity_id=None)


def test_actualizar_falla_si_la_entidad_no_existe_para_el_tenant():
    conn = ConexionFalsa([None])  # RETURNING no devolvió fila -- tenant_id/id no coincidieron
    with pytest.raises(motor.PlanInvalido):
        motor.ejecutar_plan(conn, "tenant-x", PLAN_SUBIR_PRIORIDAD, {}, entity_id="pedido-ajeno")


def test_serie_temporal_tendencia_lineal_proyecta_al_alza():
    plan = {"pasos": [{"id": "serie", "operacion": "serie_temporal", "campo": "amount", "filtro_event_type": "venta", "agrupar_por": "mes", "historial_periodos": 4, "proyectar_periodos": 2, "metodo_proyeccion": "tendencia_lineal"}]}
    conn = ConexionFalsa([
        [
            {"periodo": datetime(2026, 4, 1), "total": 100.0},
            {"periodo": datetime(2026, 5, 1), "total": 120.0},
            {"periodo": datetime(2026, 6, 1), "total": 140.0},
            {"periodo": datetime(2026, 7, 1), "total": 160.0},
        ]
    ])
    resultado = motor.ejecutar_plan(conn, "tenant-x", plan, {})
    assert len(resultado["serie"]["proyeccion"]) == 2
    assert resultado["serie"]["proyeccion"][0] > 160.0
