"""Motor de ejecución — intérprete interno de los planes declarativos que
cada capacidad trae en su columna `plan_ejecucion`.

No existe ningún catálogo de "ejecutores" del que la IA elija. Cada
capacidad compone su propio plan (una lista de pasos) la primera vez que se
necesita — este módulo es el único código que sabe traducir esos pasos a
consultas reales contra Postgres. Ver docs/11-mvp-capacidades-ejecutores.md
sección 2.

Un plan es {"pasos": [ {id, operacion, ...}, ... ]}. Cada paso se ejecuta en
orden, acumulando resultados en un contexto por `id` — un paso "combinar"
puede referenciar el resultado de cualquier paso anterior (por `id`, o
`id.campo` si ese paso devolvió varios valores).

Operaciones soportadas (el "vocabulario" del plan — fijo y descrito acá,
nunca una tabla consultable):
- agregar: filtra events (por tipo, rango de fechas vía parámetro "periodo",
  entidad opcional) o lee atributos de una entity, y agrega (sum/avg/count/
  max/min) sobre campos permitidos.
- agrupar_rankear: agrupa events por entidad, agrega una métrica, ordena y
  limita (top N).
- serie_temporal: bucketiza events por periodo calendario y, opcionalmente,
  proyecta N periodos (promedio_movil | tendencia_lineal).
- diferencia_consecutiva: para cada entidad, diferencia en días entre
  eventos consecutivos, resumida con una función — resuelve preguntas de
  frecuencia/recurrencia sin necesitar código nuevo.
- combinar: toma resultados de pasos anteriores y los combina con una
  fórmula de lista blanca (resta, ratio, ratio_escalado, porcentaje,
  escala, producto).
- actualizar: ÚNICA operación de escritura (docs/12 escenario 6, acciones
  tipo_ejecucion='accion') — cambia un atributo de una entity, restringido
  a una lista blanca fija de campos (CAMPOS_ATTRIBUTES_ACTUALIZABLES), con
  el valor tomado de un parámetro en tiempo de ejecución o fijo en el
  plan. Nunca toca otra tabla, nunca permite un nombre de campo arbitrario.

Regla de seguridad no negociable: `tenant_id` y `entity_id` SIEMPRE los pasa
el llamador (nunca vienen dentro del plan ni de nada que el modelo
controle), y todo nombre de campo/función que se interpola en SQL se valida
contra una lista blanca antes de usarse — este módulo nunca arma SQL a
partir de texto libre generado por un modelo. Antes de ejecutar un paso
'actualizar', quien llama a `ejecutar_plan` es responsable de verificar
permisos (`capacidades.rol_minimo` contra el usuario) — este módulo no
conoce usuarios, solo ejecuta lo que ya se autorizó.
"""

from datetime import date, timedelta

import psycopg2.extras

FUNCIONES_AGREGACION_PERMITIDAS = {"sum", "avg", "count", "max", "min"}
CAMPOS_EVENTS_PERMITIDOS = {"quantity", "amount"}
FORMULAS_COMBINAR_PERMITIDAS = {"resta", "ratio", "ratio_escalado", "porcentaje", "escala", "producto"}
OPERACIONES_PERMITIDAS = {
    "agregar", "agrupar_rankear", "serie_temporal", "diferencia_consecutiva", "combinar", "actualizar",
}

# Lista blanca explícita de qué atributo de una entity se puede escribir —
# a propósito chica y a mano, no "cualquier campo que el plan pida". Ampliar
# esto es una decisión de producto (qué se deja mutar por una acción), no
# un detalle técnico — nunca se infiere de lo que Sonnet proponga.
CAMPOS_ATTRIBUTES_ACTUALIZABLES = {"prioridad", "estado"}

CAMPOS_REQUERIDOS_POR_OPERACION = {
    "agregar": ["tabla"],
    "agrupar_rankear": ["filtro_event_type", "metrica"],
    "serie_temporal": ["campo", "filtro_event_type"],
    "diferencia_consecutiva": ["filtro_event_type"],
    "combinar": ["formula", "operandos"],
    "actualizar": ["tabla", "campo_attributes"],
}


class PlanInvalido(ValueError):
    """El plan no respeta la lista blanca o la estructura esperada — nunca
    se ejecuta SQL con esto."""


def _validar_campo_event(campo: str, permitir_asterisco: bool = False) -> str:
    if permitir_asterisco and campo == "*":
        return "*"
    if campo not in CAMPOS_EVENTS_PERMITIDOS:
        raise PlanInvalido(f"campo de events no permitido: {campo}")
    return campo


def _validar_funcion(funcion: str) -> str:
    if funcion not in FUNCIONES_AGREGACION_PERMITIDAS:
        raise PlanInvalido(f"función no permitida: {funcion}")
    return funcion


def _validar_alias(alias: str) -> str:
    if not alias or not alias.replace("_", "").isalnum() or not alias[0].isalpha():
        raise PlanInvalido(f"alias no válido: {alias}")
    return alias


def validar_plan_estructura(plan: dict) -> None:
    """Valida la FORMA del plan sin ejecutarlo contra la base — atrapa
    planes inválidos o mal encadenados antes de guardarlos, no solo antes
    de correrlos.

    Tiene que validar en profundidad, no solo las claves de primer nivel:
    una auditoría encontró que la versión anterior solo exigía que
    existiera 'metrica' en un paso 'agrupar_rankear' sin exigir que
    'metrica' tuviera 'campo'/'funcion' adentro — eso dejaba pasar planes
    que después revientan con un KeyError sin capturar en el momento de
    ejecutar (_paso_agregar/_paso_agrupar_rankear indexan esas claves
    directo, sin .get()). Un plan diseñado por Sonnet para una capacidad
    nueva es exactamente el caso con más probabilidad de venir incompleto,
    así que esta validación es la única red real antes de tocar Postgres."""
    if not isinstance(plan, dict) or "pasos" not in plan or not plan["pasos"]:
        raise PlanInvalido("el plan necesita al menos un paso en 'pasos'")

    ids_conocidos: set[str] = set()
    for paso in plan["pasos"]:
        operacion = paso.get("operacion")
        if operacion not in OPERACIONES_PERMITIDAS:
            raise PlanInvalido(f"operación no permitida: {operacion}")
        if "id" not in paso:
            raise PlanInvalido("todo paso necesita 'id'")

        faltantes = [c for c in CAMPOS_REQUERIDOS_POR_OPERACION[operacion] if c not in paso]
        if faltantes:
            raise PlanInvalido(f"paso '{paso.get('id')}' ({operacion}) le faltan campos: {faltantes}")

        if operacion == "agregar":
            tabla = paso["tabla"]
            if tabla == "events":
                if "filtro_event_type" not in paso:
                    raise PlanInvalido(f"paso '{paso['id']}' (agregar sobre events) necesita 'filtro_event_type'")
                agregaciones = paso.get("agregaciones") or []
                if not agregaciones:
                    raise PlanInvalido(f"paso '{paso['id']}' (agregar sobre events) necesita al menos una agregación")
                for agg in agregaciones:
                    if not all(k in agg for k in ("campo", "funcion", "como")):
                        raise PlanInvalido(f"paso '{paso['id']}': cada agregación necesita 'campo', 'funcion' y 'como'")
            elif tabla == "entities":
                atributos = paso.get("leer_atributos") or []
                if not atributos:
                    raise PlanInvalido(f"paso '{paso['id']}' (agregar sobre entities) necesita 'leer_atributos'")
                for atributo in atributos:
                    if not all(k in atributo for k in ("campo", "como")):
                        raise PlanInvalido(f"paso '{paso['id']}': cada atributo necesita 'campo' y 'como'")
            else:
                raise PlanInvalido(f"paso '{paso['id']}': tabla no soportada: {tabla}")

        elif operacion == "agrupar_rankear":
            metrica = paso.get("metrica")
            if not isinstance(metrica, dict) or "campo" not in metrica or "funcion" not in metrica:
                raise PlanInvalido(f"paso '{paso['id']}' (agrupar_rankear) necesita 'metrica' con 'campo' y 'funcion'")
            for extra in paso.get("metricas_extra", []):
                if not all(k in extra for k in ("campo", "funcion", "como")):
                    raise PlanInvalido(f"paso '{paso['id']}': cada métrica extra necesita 'campo', 'funcion' y 'como'")

        elif operacion == "combinar":
            for ruta in paso["operandos"]:
                referencia = ruta.split(".")[0]
                if referencia not in ids_conocidos:
                    raise PlanInvalido(
                        f"paso 'combinar' ({paso['id']}) referencia un id desconocido o que "
                        f"todavía no existe en el plan: {referencia}"
                    )

        elif operacion == "actualizar":
            if paso["tabla"] != "entities":
                raise PlanInvalido(f"paso '{paso['id']}' (actualizar): tabla no soportada para escritura: {paso['tabla']}")
            if paso["campo_attributes"] not in CAMPOS_ATTRIBUTES_ACTUALIZABLES:
                raise PlanInvalido(f"paso '{paso['id']}': campo de escritura no permitido: {paso['campo_attributes']}")
            if "valor_parametro" not in paso and "valor_fijo" not in paso:
                raise PlanInvalido(f"paso '{paso['id']}' (actualizar) necesita 'valor_parametro' o 'valor_fijo'")

        ids_conocidos.add(paso["id"])


def _resolver_rango_fechas(periodo: str | None, ventana_dias_default: int) -> tuple[date, date]:
    hoy = date.today()

    if periodo == "mes_actual":
        return hoy.replace(day=1), hoy
    if periodo == "mes_pasado":
        ultimo_dia_mes_pasado = hoy.replace(day=1) - timedelta(days=1)
        return ultimo_dia_mes_pasado.replace(day=1), ultimo_dia_mes_pasado
    if periodo == "trimestre_actual":
        return hoy - timedelta(days=90), hoy
    if periodo == "trimestre_pasado":
        return hoy - timedelta(days=180), hoy - timedelta(days=90)
    if periodo == "año_actual":
        return hoy.replace(month=1, day=1), hoy
    if periodo == "año_pasado":
        return date(hoy.year - 1, 1, 1), date(hoy.year - 1, 12, 31)

    return hoy - timedelta(days=ventana_dias_default), hoy


def _paso_agregar(conn, tenant_id: str, paso: dict, parametros: dict | None, entity_id: str | None):
    tabla = paso["tabla"]

    if tabla == "entities":
        if not entity_id:
            raise PlanInvalido("paso 'agregar' sobre entities requiere una entidad resuelta")
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("SELECT attributes FROM entities WHERE tenant_id = %s AND id = %s", (tenant_id, entity_id))
            fila = cur.fetchone()
        atributos = (fila["attributes"] or {}) if fila else {}
        return {c["como"]: atributos.get(c["campo"]) for c in paso.get("leer_atributos", [])}

    if tabla != "events":
        raise PlanInvalido(f"tabla no soportada: {tabla}")

    periodo = (parametros or {}).get(paso.get("ventana_dias_param", "periodo"))
    desde, hasta = _resolver_rango_fechas(periodo, paso.get("ventana_dias_default", 30))

    condiciones = ["tenant_id = %s", "event_type = %s", "event_date >= %s", "event_date <= %s"]
    valores = [tenant_id, paso["filtro_event_type"], desde, hasta]
    if paso.get("requiere_entidad") and entity_id:
        condiciones.append("entity_id = %s")
        valores.append(entity_id)

    columnas = []
    for agg in paso["agregaciones"]:
        funcion = _validar_funcion(agg["funcion"])
        campo = _validar_campo_event(agg["campo"], permitir_asterisco=(funcion == "count"))
        alias = _validar_alias(agg["como"])
        columnas.append(f"{funcion}({campo}) AS {alias}")

    query = f"SELECT {', '.join(columnas)} FROM events WHERE {' AND '.join(condiciones)}"
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(query, valores)
        fila = cur.fetchone()
    return {k: (float(v) if v is not None else 0.0) for k, v in dict(fila).items()}


def _paso_agrupar_rankear(conn, tenant_id: str, paso: dict, parametros: dict | None):
    periodo = (parametros or {}).get(paso.get("ventana_dias_param", "periodo"))
    desde, hasta = _resolver_rango_fechas(periodo, paso.get("ventana_dias_default", 30))

    metrica = paso["metrica"]
    funcion = _validar_funcion(metrica["funcion"])
    campo = _validar_campo_event(metrica["campo"])

    columnas_extra = []
    for extra in paso.get("metricas_extra", []):
        f = _validar_funcion(extra["funcion"])
        c = _validar_campo_event(extra["campo"])
        alias = _validar_alias(extra["como"])
        columnas_extra.append(f"{f}(ev.{c}) AS {alias}")
    select_extra = (", " + ", ".join(columnas_extra)) if columnas_extra else ""

    orden = "DESC" if paso.get("orden", "desc") == "desc" else "ASC"
    limite = int(paso.get("limite", 5))

    query = f"""
        SELECT e.name AS nombre, {funcion}(ev.{campo}) AS metrica_orden {select_extra}
        FROM events ev
        JOIN entities e ON e.id = ev.entity_id
        WHERE ev.tenant_id = %s AND ev.event_type = %s AND ev.event_date >= %s AND ev.event_date <= %s
        GROUP BY e.name
        ORDER BY metrica_orden {orden}
        LIMIT %s
    """
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(query, (tenant_id, paso["filtro_event_type"], desde, hasta, limite))
        filas = [dict(f) for f in cur.fetchall()]
    return {"ranking": filas}


def _paso_serie_temporal(conn, tenant_id: str, paso: dict):
    campo = _validar_campo_event(paso["campo"])
    agrupar_por = paso.get("agrupar_por", "mes")
    trunc = {"dia": "day", "semana": "week", "mes": "month"}.get(agrupar_por, "month")
    historial_meses = paso.get("historial_periodos", 6)

    query = f"""
        SELECT date_trunc(%s, event_date) AS periodo, sum({campo}) AS total
        FROM events
        WHERE tenant_id = %s AND event_type = %s
          AND event_date >= (CURRENT_DATE - (%s || ' months')::interval)
        GROUP BY periodo
        ORDER BY periodo
    """
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(query, (trunc, tenant_id, paso["filtro_event_type"], historial_meses))
        filas = [dict(f) for f in cur.fetchall()]

    serie = [float(f["total"] or 0) for f in filas]
    periodos_a_proyectar = paso.get("proyectar_periodos", 0)
    metodo = paso.get("metodo_proyeccion", "promedio_movil")
    proyeccion: list[float] = []

    if periodos_a_proyectar and serie:
        if metodo == "promedio_movil":
            promedio = sum(serie) / len(serie)
            proyeccion = [round(promedio, 2)] * periodos_a_proyectar
        elif metodo == "tendencia_lineal":
            n = len(serie)
            x_prom = (n - 1) / 2
            y_prom = sum(serie) / n
            numerador = sum((i - x_prom) * (y - y_prom) for i, y in enumerate(serie))
            denominador = sum((i - x_prom) ** 2 for i in range(n)) or 1
            pendiente = numerador / denominador
            intercepto = y_prom - pendiente * x_prom
            proyeccion = [round(intercepto + pendiente * (n + i), 2) for i in range(periodos_a_proyectar)]
        else:
            raise PlanInvalido(f"método de proyección no permitido: {metodo}")

    return {
        "historico": [{"periodo": f["periodo"].date().isoformat(), "valor": float(f["total"] or 0)} for f in filas],
        "proyeccion": proyeccion,
        "unidad_periodo": agrupar_por,
    }


def _paso_diferencia_consecutiva(conn, tenant_id: str, paso: dict):
    """Para cada entidad, diferencia en días entre cada evento y el
    anterior — resuelve preguntas como 'cada cuánto recompra un cliente en
    promedio' sin necesitar código nuevo fuera de este módulo."""
    funcion = _validar_funcion(paso.get("funcion_resumen", "avg"))

    query = f"""
        SELECT {funcion}(diff_dias) AS resultado FROM (
          SELECT entity_id,
                 event_date - LAG(event_date) OVER (PARTITION BY entity_id ORDER BY event_date) AS diff_dias
          FROM events
          WHERE tenant_id = %s AND event_type = %s
        ) sub
        WHERE diff_dias IS NOT NULL
    """
    with conn.cursor() as cur:
        cur.execute(query, (tenant_id, paso["filtro_event_type"]))
        fila = cur.fetchone()
    valor = fila[0] if fila else None
    return {"resultado": float(valor) if valor is not None else None}


def _paso_actualizar(conn, tenant_id: str, paso: dict, parametros: dict | None, entity_id: str | None):
    """Única operación de escritura. `entity_id` lo resuelve el llamador
    (main.py, buscando por `entity_name` contra `entities` con el mismo
    aislamiento por tenant que toda lectura) — este módulo nunca decide a
    qué entidad le escribe, solo ejecuta contra la que ya se resolvió."""
    if not entity_id:
        raise PlanInvalido("paso 'actualizar' requiere una entidad resuelta")
    if paso["tabla"] != "entities":
        raise PlanInvalido(f"tabla no soportada para escritura: {paso['tabla']}")

    campo = paso["campo_attributes"]
    if campo not in CAMPOS_ATTRIBUTES_ACTUALIZABLES:
        raise PlanInvalido(f"campo de escritura no permitido: {campo}")

    if "valor_fijo" in paso:
        valor = paso["valor_fijo"]
    else:
        valor = (parametros or {}).get(paso["valor_parametro"])
        if valor is None:
            raise PlanInvalido(f"falta el parámetro '{paso['valor_parametro']}' para actualizar '{campo}'")

    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            """
            UPDATE entities
            SET attributes = jsonb_set(COALESCE(attributes, '{}'::jsonb), %s::text[], to_jsonb(%s::text))
            WHERE tenant_id = %s AND id = %s
            RETURNING attributes
            """,
            ([campo], str(valor), tenant_id, entity_id),
        )
        fila = cur.fetchone()
    if not fila:
        raise PlanInvalido("la entidad a actualizar no existe para este tenant")
    conn.commit()
    return {"actualizado": True, "campo": campo, "valor_nuevo": valor}


def _extraer_valor(contexto: dict, ruta: str):
    actual = contexto
    for parte in ruta.split("."):
        actual = actual[parte]
    return actual


def _paso_combinar(contexto: dict, paso: dict):
    formula = paso["formula"]
    if formula not in FORMULAS_COMBINAR_PERMITIDAS:
        raise PlanInvalido(f"fórmula no permitida: {formula}")

    operandos = [_extraer_valor(contexto, ruta) for ruta in paso["operandos"]]
    if any(operando is None for operando in operandos):
        # Falta un dato de origen (ej. un atributo no registrado) —
        # propagar None, nunca calcular con un 0 implícito.
        return None

    a = operandos[0]
    b = operandos[1] if len(operandos) > 1 else None
    constante = paso.get("constante", 1)

    if formula == "resta":
        return a - b
    if formula == "ratio":
        return round(a / b, 4) if b else None
    if formula == "ratio_escalado":
        return round((a / b) * constante, 2) if b else None
    if formula == "porcentaje":
        return round((a / b) * 100, 2) if b else None
    if formula == "escala":
        return round(a * constante, 2)
    if formula == "producto":
        return round(a * b, 2)


def ejecutar_plan(conn, tenant_id: str, plan: dict, parametros: dict | None, entity_id: str | None = None) -> dict:
    """Corre un plan completo, paso a paso, contra datos reales. Devuelve
    un dict {id_del_paso: resultado} con todo lo calculado — redactar la
    respuesta final decide qué de esto mostrarle al cliente."""
    validar_plan_estructura(plan)

    contexto: dict = {}
    for paso in plan["pasos"]:
        operacion = paso["operacion"]

        if operacion == "agregar":
            resultado = _paso_agregar(conn, tenant_id, paso, parametros, entity_id)
        elif operacion == "agrupar_rankear":
            resultado = _paso_agrupar_rankear(conn, tenant_id, paso, parametros)
        elif operacion == "serie_temporal":
            resultado = _paso_serie_temporal(conn, tenant_id, paso)
        elif operacion == "diferencia_consecutiva":
            resultado = _paso_diferencia_consecutiva(conn, tenant_id, paso)
        elif operacion == "actualizar":
            resultado = _paso_actualizar(conn, tenant_id, paso, parametros, entity_id)
        else:  # "combinar"
            resultado = _paso_combinar(contexto, paso)

        contexto[_validar_alias(paso["id"])] = resultado

    return contexto
