"""Servicio de razonamiento — reemplaza los antiguos nodos 5-9 del flujo de n8n.

Diseño completo: ../docs/06-arquitectura-tecnica.md sección 9.1 (flujo base)
y ../docs/11-mvp-capacidades-ejecutores.md (modelo final de capacidades,
2026-08-11).

No existe ningún catálogo de "ejecutores" del que la IA elige. Cada
capacidad tiene su propio `plan_ejecucion` (JSONB) — una secuencia de pasos
declarativos compuesta de cero por Sonnet la primera vez que se necesita,
sin referencia a nada compartido. `motor_ejecucion.py` es el único código
que sabe interpretar cualquier plan de forma segura contra Postgres real.
Las 5 capacidades del piloto (retail) están migradas a este modelo (ver
migraciones/002_capacidades.sql) y deben seguir dando exactamente los
mismos resultados que antes.

Pasos, en orden:
- Paso 0: revisar solicitud pendiente de confirmación (expira a los
  MINUTOS_EXPIRACION_SOLICITUD minutos).
- Paso 1: si no hay pendiente, clasificar contra las capacidades del
  tenant (nunca compartidas por vertical) — extrae capacidad, entidad y
  parámetros (ej. periodo).
- Paso 2: confirmar la intención (solo intención, nunca el resultado) y
  guardar en solicitudes_pendientes.
- Paso 3 (capacidad conocida, confirma): ejecutar su plan propio vía
  `motor_ejecucion.ejecutar_plan` y redactar la respuesta con Claude.
- Paso 4 (solicitud nueva, confirma): `generar_propuesta_capacidad` le pide
  a Sonnet que diseñe, en una sola llamada, la capacidad completa —
  objetivo, parámetros y su plan de ejecución propio, pensando en la
  familia de solicitudes parecidas (principio de amplitud), no solo en la
  pregunta puntual. El plan se ejecuta de inmediato (no espera aprobación
  de nadie para responder al cliente) y la capacidad queda guardada
  (`status='en_observacion'`) para reutilizarse después.
"""

import json
import os
from datetime import date, timedelta

import anthropic
import psycopg2
import psycopg2.extras

from fastapi import FastAPI
from pydantic import BaseModel

import motor_ejecucion

MODELO_CLASIFICACION = "claude-haiku-4-5"
MODELO_REDACCION = "claude-sonnet-5"

# USD por millón de tokens — sticker price público, no el intro price
# temporal, para que el estimado no cambie solo cuando venza una promoción.
PRECIOS_POR_MILLON = {
    "claude-haiku-4-5": {"input": 1.00, "output": 5.00},
    "claude-sonnet-5": {"input": 3.00, "output": 15.00},
}

MINUTOS_EXPIRACION_SOLICITUD = 30

# Vocabulario de periodo que el clasificador puede extraer. Si en el futuro
# una capacidad necesita un eje de parámetro distinto (producto, cliente,
# vendedor, sucursal), este esquema se extiende — el mecanismo (JSONB en
# capacidades.parametros_schema / solicitudes_pendientes.parametros) ya lo
# soporta sin migrar nada.
PERIODOS_VALIDOS = [
    "mes_actual", "mes_pasado", "trimestre_actual", "trimestre_pasado",
    "año_actual", "año_pasado",
]

# Descripción de la gramática de planes que Sonnet puede usar al diseñar una
# capacidad nueva — no es un catálogo consultable, es la sintaxis fija del
# lenguaje declarativo que motor_ejecucion.py sabe interpretar (igual que
# describir las cláusulas de SQL no es "elegir de un menú de 4 SELECTs").
GRAMATICA_PLAN = """
Un plan de ejecución es {"pasos": [...]}. Cada paso tiene "id" (nombre único dentro del plan) y "operacion", una de:
- "agregar": tabla "events" (filtro_event_type, ventana_dias_param/ventana_dias_default, requiere_entidad, agregaciones: [{campo, funcion, como}] con funcion en sum/avg/count/max/min y campo en quantity/amount) o tabla "entities" (requiere_entidad, leer_atributos: [{campo, como}]).
- "agrupar_rankear": agrupa events por entidad (filtro_event_type, ventana_dias_param/default, metrica:{campo,funcion}, metricas_extra opcional, orden asc/desc, limite).
- "serie_temporal": bucketiza events por periodo (campo, filtro_event_type, agrupar_por: dia/semana/mes, historial_periodos, proyectar_periodos opcional, metodo_proyeccion: promedio_movil/tendencia_lineal).
- "diferencia_consecutiva": diferencia en días entre eventos consecutivos de la misma entidad, resumida (filtro_event_type, funcion_resumen: avg/sum/count/max/min) — para preguntas de frecuencia/recurrencia.
- "combinar": combina resultados de pasos anteriores por id (o id.campo si ese paso devuelve varios valores) con formula en resta/ratio/ratio_escalado/porcentaje/escala/producto, más "constante" opcional. Un paso "combinar" solo puede referenciar ids que ya aparecieron antes en la lista.
Los campos numéricos de events están limitados a "quantity" y "amount" — cualquier otro dato del negocio vive en entities.attributes y se lee con "agregar" sobre tabla "entities".
"""

app = FastAPI(title="NymoFlow — Servicio de razonamiento")
anthropic_client = anthropic.Anthropic()  # lee ANTHROPIC_API_KEY del entorno


class MensajeEntrante(BaseModel):
    tenant_id: str
    vertical: str
    user_phone: str
    text: str
    business_rules: dict | None = None


class AcumuladorCosto:
    """Suma el costo estimado de todas las llamadas a Claude hechas durante
    una sola interacción (clasificar + interpretar confirmación + redactar
    + diseñar una capacidad nueva pueden ser varias llamadas distintas)."""

    def __init__(self) -> None:
        self.total_usd = 0.0

    def registrar(self, modelo: str, uso) -> None:
        precios = PRECIOS_POR_MILLON[modelo]
        self.total_usd += (uso.input_tokens / 1_000_000) * precios["input"]
        self.total_usd += (uso.output_tokens / 1_000_000) * precios["output"]


def conectar_db():
    return psycopg2.connect(
        host=os.environ["DB_HOST"],
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
    )


def expirar_solicitudes_viejas(conn, tenant_id: str, user_phone: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE solicitudes_pendientes
            SET status = 'expirada', resolved_at = now()
            WHERE tenant_id = %s AND user_phone = %s AND status = 'pendiente'
              AND created_at < now() - (%s || ' minutes')::interval
            """,
            (tenant_id, user_phone, MINUTOS_EXPIRACION_SOLICITUD),
        )
    conn.commit()


def buscar_solicitud_pendiente(conn, tenant_id: str, user_phone: str) -> dict | None:
    expirar_solicitudes_viejas(conn, tenant_id, user_phone)

    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            """
            SELECT id, tipo, nombre_tecnico_catalogo, capacidad_id, entity_name,
                   parametros, mensaje_original, propuesta, costo_estimado, created_at
            FROM solicitudes_pendientes
            WHERE tenant_id = %s AND user_phone = %s AND status = 'pendiente'
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (tenant_id, user_phone),
        )
        fila = cur.fetchone()
        return dict(fila) if fila else None


def obtener_capacidades_activas(conn, tenant_id: str) -> list[dict]:
    """Capacidades del TENANT, nunca compartidas por vertical (cada negocio
    construye su propio conocimiento, aunque otro tenant del mismo rubro
    repita lo mismo). Incluye 'en_observacion' porque esas capacidades ya
    responden de verdad, solo que quedan marcadas para revisión extra."""
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            """
            SELECT id, nombre_tecnico, descripcion_para_clasificar, descripcion_canonica,
                   parametros_schema, plan_ejecucion, tipo_ejecucion, rol_minimo, status
            FROM capacidades
            WHERE tenant_id = %s AND activo = true AND status IN ('activa', 'en_observacion')
            """,
            (tenant_id,),
        )
        return [dict(row) for row in cur.fetchall()]


def obtener_capacidad_por_id(conn, tenant_id: str, capacidad_id) -> dict | None:
    # Filtra también por tenant_id, no solo por id — defensa en profundidad:
    # aunque hoy el capacidad_id que llega siempre viene ya acotado por
    # tenant (de obtener_capacidades_activas), esta función aislada no debe
    # depender de que el llamador nunca le pase un id ajeno (encontrado por
    # auditoría 2026-08-11).
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            "SELECT id, nombre_tecnico, plan_ejecucion, tipo_ejecucion, rol_minimo "
            "FROM capacidades WHERE id = %s AND tenant_id = %s",
            (capacidad_id, tenant_id),
        )
        fila = cur.fetchone()
        return dict(fila) if fila else None


def obtener_diccionario_datos(conn, tenant_id: str) -> list[dict]:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            "SELECT entity_type, campo, descripcion FROM tenant_data_dictionary WHERE tenant_id = %s",
            (tenant_id,),
        )
        return [dict(row) for row in cur.fetchall()]


def buscar_entidad(conn, tenant_id: str, entity_name: str | None) -> dict | None:
    if not entity_name:
        return None
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            "SELECT id, name, attributes FROM entities "
            "WHERE tenant_id = %s AND unaccent(name) ILIKE unaccent(%s) LIMIT 1",
            (tenant_id, f"%{entity_name}%"),
        )
        fila = cur.fetchone()
        return dict(fila) if fila else None


def gasto_mensual_tenant(conn, tenant_id: str) -> float:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT COALESCE(SUM(costo_estimado), 0) FROM conversations
            WHERE tenant_id = %s AND created_at >= date_trunc('month', now())
            """,
            (tenant_id,),
        )
        return float(cur.fetchone()[0])


def limite_costo_tenant(conn, tenant_id: str) -> float | None:
    with conn.cursor() as cur:
        cur.execute("SELECT limite_costo_mensual FROM tenants WHERE id = %s", (tenant_id,))
        fila = cur.fetchone()
        return float(fila[0]) if fila and fila[0] is not None else None


def clasificar_mensaje(vertical: str, texto: str, capacidades: list[dict], costos: AcumuladorCosto) -> dict:
    catalogo_texto = "\n".join(
        f"- {c['nombre_tecnico']}: {c['descripcion_para_clasificar']}" for c in capacidades
    )

    system = (
        "Eres el clasificador del servicio de razonamiento de NymoFlow, para "
        f"un cliente del vertical {vertical}. Estas son las capacidades "
        f"conocidas que el sistema puede resolver:\n{catalogo_texto}\n\n"
        "Analiza el mensaje del cliente. Si menciona una entidad específica "
        "(producto, lote, cliente, cuenta), extraé su nombre tal cual la "
        "escribió el cliente, o null si no menciona ninguna. Si el mensaje "
        "se refiere a un periodo de tiempo, clasificalo en uno de: "
        f"{', '.join(PERIODOS_VALIDOS)} — o null si no menciona ninguno "
        "(en ese caso se usa el periodo por defecto de la capacidad)."
    )

    respuesta = anthropic_client.messages.create(
        model=MODELO_CLASIFICACION,
        max_tokens=256,
        system=system,
        messages=[{"role": "user", "content": texto}],
        output_config={
            "format": {
                "type": "json_schema",
                "schema": {
                    "type": "object",
                    "properties": {
                        "nombre_tecnico": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "Uno de los nombre_tecnico de la lista de capacidades "
                                "conocidas, o null si ninguna aplica al mensaje."
                            ),
                        },
                        "entity_name": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": "Entidad mencionada, tal cual la escribió el cliente, o null.",
                        },
                        "parametros": {
                            "type": "object",
                            "properties": {
                                "periodo": {
                                    "anyOf": [{"type": "string", "enum": PERIODOS_VALIDOS}, {"type": "null"}],
                                },
                            },
                            "required": ["periodo"],
                            "additionalProperties": False,
                        },
                    },
                    "required": ["nombre_tecnico", "entity_name", "parametros"],
                    "additionalProperties": False,
                },
            }
        },
    )
    costos.registrar(MODELO_CLASIFICACION, respuesta.usage)

    resultado = json.loads(next(b.text for b in respuesta.content if b.type == "text"))

    nombre_tecnico = resultado["nombre_tecnico"]
    capacidad = next((c for c in capacidades if c["nombre_tecnico"] == nombre_tecnico), None)
    parametros = {k: v for k, v in resultado["parametros"].items() if v is not None}

    return {
        "nombre_tecnico": nombre_tecnico,
        "capacidad_id": capacidad["id"] if capacidad else None,
        "entity_name": resultado["entity_name"],
        "parametros": parametros,
        "descripcion_canonica": capacidad["descripcion_canonica"] if capacidad else None,
        "tipo": "conocida" if capacidad else "nueva",
    }


def interpretar_confirmacion(texto: str, costos: AcumuladorCosto) -> str:
    system = (
        "El cliente le está respondiendo a una pregunta de confirmación "
        "(sí/no) de un asistente de negocio. Determiná si su respuesta "
        "confirma, rechaza, o es ambigua (no queda claro cuál de las dos)."
    )

    respuesta = anthropic_client.messages.create(
        model=MODELO_CLASIFICACION,
        max_tokens=64,
        system=system,
        messages=[{"role": "user", "content": texto}],
        output_config={
            "format": {
                "type": "json_schema",
                "schema": {
                    "type": "object",
                    "properties": {
                        "resultado": {
                            "type": "string",
                            "enum": ["confirma", "rechaza", "ambiguo"],
                        }
                    },
                    "required": ["resultado"],
                    "additionalProperties": False,
                },
            }
        },
    )
    costos.registrar(MODELO_CLASIFICACION, respuesta.usage)

    texto_respuesta = next(b.text for b in respuesta.content if b.type == "text")
    return json.loads(texto_respuesta)["resultado"]


def redactar_respuesta(
    vertical: str,
    nombre_tecnico: str,
    metricas: dict,
    business_rules: dict | None,
    pregunta_original: str,
    costos: AcumuladorCosto,
) -> str:
    tono = (business_rules or {}).get("tono", "cercano y directo")
    system = (
        f"Eres el asistente de negocio de NymoFlow, para un cliente del vertical "
        f"{vertical}. Tono: {tono}. Ya se calcularon estas métricas reales para "
        f"responder la capacidad '{nombre_tecnico}' — no las recalcules ni inventes "
        f"otras: {json.dumps(metricas, ensure_ascii=False)}. Respondé la pregunta "
        "del cliente usando exactamente estos números, en 2-3 líneas, sin "
        "tecnicismos ni mencionar nombres de campos."
    )

    respuesta = anthropic_client.messages.create(
        model=MODELO_REDACCION,
        max_tokens=512,
        system=system,
        messages=[{"role": "user", "content": pregunta_original}],
    )
    costos.registrar(MODELO_REDACCION, respuesta.usage)
    return next(b.text for b in respuesta.content if b.type == "text")


def generar_propuesta_capacidad(conn, tenant_id: str, mensaje_original: str, costos: AcumuladorCosto) -> dict:
    """Cuando una solicitud es genuinamente nueva y el cliente confirmó,
    Sonnet diseña la capacidad completa en una sola llamada: objetivo,
    parámetros, y su propio plan de ejecución — compuesto de cero, sin
    elegir de ningún catálogo. Por el principio de amplitud, el plan debe
    pensar en la familia de solicitudes parecidas (dimensiones relevantes
    disponibles), no solo en la pregunta puntual que lo disparó."""
    diccionario = obtener_diccionario_datos(conn, tenant_id)
    datos_disponibles = "\n".join(
        f"- {d['entity_type']}.{d['campo']}: {d['descripcion'] or '(sin descripción)'}"
        for d in diccionario
    ) or "(sin datos documentados todavía para este tenant — sé conservador con lo que asumís que existe)"

    system = (
        "Eres el diseñador de capacidades del servicio de razonamiento de "
        "NymoFlow. Un cliente pidió algo que el sistema no sabe resolver "
        "todavía. Analizá la solicitud y diseñá cómo resolverla — nunca "
        "escribas código ni SQL, solo el plan declarativo descrito abajo.\n\n"
        f"Datos disponibles para este tenant:\n{datos_disponibles}\n\n"
        f"Gramática del plan de ejecución:\n{GRAMATICA_PLAN}\n\n"
        "Primero explicá en 'plan_calculo' cómo se resolvería esto, paso a "
        "paso, en lenguaje claro — lo lee un humano, no hace falta que sea "
        "técnico. Después armá 'plan_ejecucion' con esa misma lógica. "
        "Principio de amplitud: pensá en la familia de solicitudes "
        "parecidas, no solo en la pregunta puntual — si el negocio tiene "
        "dimensiones relevantes disponibles (producto, categoría, tienda), "
        "el plan debería traerlas, para que variantes futuras de esta misma "
        "pregunta se respondan sin rediseñar nada."
    )

    respuesta = anthropic_client.messages.create(
        model=MODELO_REDACCION,  # Sonnet — es diseño/razonamiento, no clasificación barata
        max_tokens=1536,
        system=system,
        messages=[{"role": "user", "content": mensaje_original}],
        output_config={
            "format": {
                "type": "json_schema",
                "schema": {
                    "type": "object",
                    "properties": {
                        "objetivo": {"type": "string"},
                        "intencion_normalizada": {"type": "string"},
                        "plan_calculo": {"type": "string"},
                        "parametros_schema": {"type": "object"},
                        "datos_requeridos": {"type": "object"},
                        "entidades_involucradas": {"type": "array", "items": {"type": "string"}},
                        "plan_ejecucion": {"type": "object"},
                        "resultado_esperado": {"type": "string"},
                        "riesgos": {"type": "string"},
                        "validaciones_necesarias": {"type": "string"},
                        "tipo_ejecucion": {"type": "string", "enum": ["lectura", "accion"]},
                    },
                    "required": [
                        "objetivo", "intencion_normalizada", "plan_calculo",
                        "parametros_schema", "datos_requeridos", "entidades_involucradas",
                        "plan_ejecucion", "resultado_esperado", "riesgos",
                        "validaciones_necesarias", "tipo_ejecucion",
                    ],
                    "additionalProperties": False,
                },
            }
        },
    )
    costos.registrar(MODELO_REDACCION, respuesta.usage)
    propuesta = json.loads(next(b.text for b in respuesta.content if b.type == "text"))

    # Nunca se confía ciegamente en que el plan que devolvió el modelo está
    # bien formado — se valida su estructura (y el encadenamiento entre
    # pasos) antes de guardarlo. Si no valida, queda sin plan ejecutable
    # (promover_capacidad lo bloquea) en vez de arriesgar una ejecución con
    # un plan roto.
    try:
        motor_ejecucion.validar_plan_estructura(propuesta["plan_ejecucion"])
    except motor_ejecucion.PlanInvalido as exc:
        propuesta["plan_calculo"] += f"\n\n[El plan generado no validó estructuralmente: {exc}]"
        propuesta["plan_ejecucion"] = None

    return propuesta


def guardar_capacidad_propuesta(
    conn, tenant_id: str, mensaje_original: str | None, propuesta: dict, origen_propuesta: str,
) -> str:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            """
            INSERT INTO capacidades_propuestas
                (tenant_id, mensaje_original, origen_propuesta, objetivo, intencion_normalizada,
                 plan_calculo, parametros_schema, datos_requeridos, entidades_involucradas,
                 plan_ejecucion_propuesto, resultado_esperado, riesgos, validaciones_necesarias,
                 tipo_ejecucion)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                tenant_id,
                mensaje_original,
                origen_propuesta,
                propuesta["objetivo"],
                propuesta["intencion_normalizada"],
                propuesta["plan_calculo"],
                psycopg2.extras.Json(propuesta.get("parametros_schema") or {}),
                psycopg2.extras.Json(propuesta.get("datos_requeridos") or {}),
                psycopg2.extras.Json(propuesta.get("entidades_involucradas") or []),
                psycopg2.extras.Json(propuesta["plan_ejecucion"]) if propuesta.get("plan_ejecucion") else None,
                propuesta.get("resultado_esperado"),
                propuesta.get("riesgos"),
                propuesta.get("validaciones_necesarias"),
                propuesta.get("tipo_ejecucion", "lectura"),
            ),
        )
        propuesta_id = cur.fetchone()["id"]
    conn.commit()
    return str(propuesta_id)


def promover_capacidad(conn, propuesta_id: str, revisado_por: str | None = None) -> str:
    """Única función que convierte una propuesta aprobada en una capacidad
    activa — la misma para cualquier caso, nunca un INSERT distinto por
    capacidad. Queda en 'en_observacion', nunca 'activa' directo."""
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("SELECT * FROM capacidades_propuestas WHERE id = %s", (propuesta_id,))
        propuesta = cur.fetchone()

    if not propuesta:
        raise ValueError(f"propuesta no encontrada: {propuesta_id}")
    if not propuesta["plan_ejecucion_propuesto"]:
        raise ValueError(
            "esta propuesta no tiene un plan de ejecución válido — revisar "
            "'plan_calculo' para ver qué falló y volver a generarla"
        )

    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            """
            INSERT INTO capacidades
                (tenant_id, vertical, nombre_tecnico, descripcion_para_clasificar, descripcion_canonica,
                 parametros_schema, datos_requeridos, plan_ejecucion, tipo_ejecucion,
                 status, origen, activo, riesgos)
            VALUES (
                %(tenant_id)s,
                (SELECT vertical FROM tenants WHERE id = %(tenant_id)s),
                %(nombre_tecnico)s, %(objetivo)s, %(descripcion_canonica)s,
                %(parametros_schema)s, %(datos_requeridos)s, %(plan_ejecucion)s,
                %(tipo_ejecucion)s, 'en_observacion', 'ia_asistida', true, %(riesgos)s
            )
            RETURNING id
            """,
            {
                "tenant_id": propuesta["tenant_id"],
                "nombre_tecnico": propuesta["intencion_normalizada"],
                "objetivo": propuesta["objetivo"],
                "descripcion_canonica": propuesta["resultado_esperado"] or propuesta["objetivo"],
                "parametros_schema": psycopg2.extras.Json(propuesta["parametros_schema"] or {}),
                "datos_requeridos": psycopg2.extras.Json(propuesta["datos_requeridos"] or {}),
                "plan_ejecucion": psycopg2.extras.Json(propuesta["plan_ejecucion_propuesto"]),
                "tipo_ejecucion": propuesta["tipo_ejecucion"],
                # Limitaciones que Sonnet identificó al diseñar esto (ej. "mide
                # producto, no cliente") — nunca se le mete al cliente en la
                # respuesta (redactar_respuesta no tiene ese matiz a propósito),
                # pero tiene que quedar visible acá para revisión — antes se
                # generaba y se perdía (encontrado por auditoría 2026-08-11).
                "riesgos": propuesta.get("riesgos"),
            },
        )
        capacidad_id = cur.fetchone()["id"]

        cur.execute(
            """
            UPDATE capacidades_propuestas
            SET status = 'aprobada', capacidad_id = %s, revisado_por = %s, revisado_at = now()
            WHERE id = %s
            """,
            (capacidad_id, revisado_por, propuesta_id),
        )
    conn.commit()
    return str(capacidad_id)


def ejecutar_capacidad(
    conn, pendiente: dict, tenant_id: str, vertical: str, business_rules: dict | None,
    costos: AcumuladorCosto, trace: dict,
) -> str:
    capacidad = obtener_capacidad_por_id(conn, tenant_id, pendiente["capacidad_id"]) if pendiente.get("capacidad_id") else None
    if not capacidad or not capacidad.get("plan_ejecucion"):
        trace["error_ejecucion"] = "capacidad sin plan de ejecución asignado"
        return "Esa capacidad todavía no está lista para ejecutarse — el equipo la revisa pronto."

    entity_id = None
    if pendiente.get("entity_name"):
        entidad = buscar_entidad(conn, tenant_id, pendiente["entity_name"])
        if not entidad:
            return f'No encontré ninguna entidad llamada "{pendiente["entity_name"]}" en tu negocio.'
        entity_id = entidad["id"]

    try:
        metricas = motor_ejecucion.ejecutar_plan(
            conn, tenant_id, capacidad["plan_ejecucion"], pendiente.get("parametros"), entity_id=entity_id,
        )
    except motor_ejecucion.PlanInvalido as exc:
        trace["error_ejecucion"] = str(exc)
        return "No pude calcular esto — hay un problema con cómo está definida esta capacidad. El equipo lo va a revisar."

    # margen_producto: si no hay costo_unitario registrado para la entidad,
    # el paso 'combinar' correspondiente devuelve None (motor_ejecucion
    # propaga datos faltantes, nunca calcula con un 0 implícito) — se
    # responde honesto en vez de redactar con un número inventado.
    if capacidad["nombre_tecnico"] == "margen_producto" and metricas.get("costo_total_estimado") is None:
        return 'No tengo el costo unitario registrado para este producto, así que no puedo calcular el margen todavía.'

    trace["datos_utilizados"] = {"plan_ejecucion": capacidad["plan_ejecucion"], "parametros": pendiente.get("parametros")}
    trace["ejecucion"] = {"metricas": metricas}

    return redactar_respuesta(
        vertical, capacidad["nombre_tecnico"], metricas, business_rules,
        pendiente["mensaje_original"], costos,
    )


def proponer_y_confirmar(conn, mensaje: MensajeEntrante, clasificacion: dict) -> dict:
    if clasificacion["tipo"] == "conocida":
        propuesta = f"Entendí que quieres {clasificacion['descripcion_canonica']}, ¿confirmo?"
    else:
        propuesta = (
            f'Entendí que quieres: "{mensaje.text}". ¿Confirmo para que lo resuelva?'
        )

    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            """
            INSERT INTO solicitudes_pendientes
                (tenant_id, user_phone, mensaje_original, tipo, nombre_tecnico_catalogo,
                 capacidad_id, entity_name, parametros, propuesta)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                mensaje.tenant_id,
                mensaje.user_phone,
                mensaje.text,
                clasificacion["tipo"],
                clasificacion["nombre_tecnico"],
                clasificacion["capacidad_id"],
                clasificacion["entity_name"],
                psycopg2.extras.Json(clasificacion.get("parametros") or {}),
                propuesta,
            ),
        )
        solicitud_id = cur.fetchone()["id"]
    conn.commit()

    return {"paso": "propuesta_enviada", "solicitud_id": str(solicitud_id), "respuesta": propuesta}


def resolver_confirmacion(conn, pendiente: dict, mensaje: MensajeEntrante, costos: AcumuladorCosto, trace: dict) -> dict:
    resultado = interpretar_confirmacion(mensaje.text, costos)

    if resultado == "ambiguo":
        return {
            "paso": "confirmacion_ambigua",
            "solicitud_id": str(pendiente["id"]),
            "respuesta": f"No entendí bien tu respuesta. {pendiente['propuesta']}",
        }

    if resultado == "rechaza":
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE solicitudes_pendientes SET status = 'rechazada', resolved_at = now() WHERE id = %s",
                (pendiente["id"],),
            )
        conn.commit()
        return {
            "paso": "rechazada",
            "solicitud_id": str(pendiente["id"]),
            "respuesta": "Entendido, no lo hago. Avisame si necesitas algo más.",
        }

    # resultado == "confirma" — bloqueo duro antes de gastar en la parte cara.
    limite = limite_costo_tenant(conn, mensaje.tenant_id)
    gasto_previo = gasto_mensual_tenant(conn, mensaje.tenant_id) if limite is not None else 0.0

    if limite is not None and gasto_previo >= limite:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE solicitudes_pendientes SET status = 'confirmada', resolved_at = now() WHERE id = %s",
                (pendiente["id"],),
            )
        conn.commit()
        return {
            "paso": "bloqueada_por_limite",
            "solicitud_id": str(pendiente["id"]),
            "respuesta": (
                f"Ya usaste tu plan de este mes (${gasto_previo:,.2f} de ${limite:,.2f}). "
                "Escríbeme si quieres ampliarlo."
            ),
        }

    if pendiente["tipo"] == "conocida":
        respuesta = ejecutar_capacidad(
            conn, pendiente, mensaje.tenant_id, mensaje.vertical, mensaje.business_rules, costos, trace,
        )
    else:
        # Nueva confirmada: Sonnet diseña la capacidad completa (objetivo +
        # plan de ejecución propio) y se ejecuta de inmediato — no espera
        # aprobación de nadie para responder al cliente. La capacidad queda
        # guardada 'en_observacion' para reutilizarse después.
        propuesta = generar_propuesta_capacidad(conn, mensaje.tenant_id, pendiente["mensaje_original"], costos)
        propuesta_id = guardar_capacidad_propuesta(
            conn, mensaje.tenant_id, pendiente["mensaje_original"], propuesta, origen_propuesta="solicitud_cliente",
        )
        trace["conocimiento_generado"] = {
            "tipo": "capacidad_propuesta",
            "propuesta_id": propuesta_id,
            "riesgos": propuesta.get("riesgos"),
        }

        if propuesta["plan_ejecucion"] is None:
            respuesta = (
                "Esto todavía no lo puedo resolver solo — lo anoté para que "
                "el equipo lo revise directamente contigo."
            )
        else:
            capacidad_id = promover_capacidad(conn, propuesta_id)
            trace["conocimiento_generado"]["capacidad_id"] = capacidad_id
            try:
                entity_id = None
                if propuesta.get("entidades_involucradas"):
                    entidad = buscar_entidad(conn, mensaje.tenant_id, propuesta["entidades_involucradas"][0])
                    entity_id = entidad["id"] if entidad else None
                metricas = motor_ejecucion.ejecutar_plan(
                    conn, mensaje.tenant_id, propuesta["plan_ejecucion"], {}, entity_id=entity_id,
                )
                trace["ejecucion"] = {"metricas": metricas}
                respuesta = redactar_respuesta(
                    mensaje.vertical, propuesta["intencion_normalizada"], metricas,
                    mensaje.business_rules, pendiente["mensaje_original"], costos,
                )
            except motor_ejecucion.PlanInvalido as exc:
                trace["error_ejecucion"] = str(exc)
                respuesta = (
                    "Diseñé cómo resolver esto pero hubo un problema al ejecutarlo — "
                    "el equipo lo va a revisar antes de que vuelva a funcionar."
                )

    if limite is not None:
        gasto_actualizado = gasto_previo + costos.total_usd
        umbral_previo = int((gasto_previo / limite) * 5)  # bandas de 20%: 0,1,2,3,4
        umbral_nuevo = int(min(gasto_actualizado / limite, 1.0) * 5)
        if umbral_nuevo > umbral_previo:
            respuesta += f" (llevas ${gasto_actualizado:,.2f} de ${limite:,.2f} este mes)"

    with conn.cursor() as cur:
        cur.execute(
            "UPDATE solicitudes_pendientes SET status = 'confirmada', resolved_at = now() WHERE id = %s",
            (pendiente["id"],),
        )
    conn.commit()

    return {
        "paso": "confirmada",
        "solicitud_id": str(pendiente["id"]),
        "respuesta": respuesta,
        "costo_estimado": round(costos.total_usd, 6),
    }


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/procesar")
def procesar(mensaje: MensajeEntrante) -> dict:
    costos = AcumuladorCosto()
    conn = conectar_db()
    trace: dict = {}
    try:
        pendiente = buscar_solicitud_pendiente(conn, mensaje.tenant_id, mensaje.user_phone)
        if pendiente:
            trace["interpretacion"] = {
                "tipo": "respuesta_a_confirmacion",
                "solicitud_pendiente_id": str(pendiente["id"]),
            }
            resultado = resolver_confirmacion(conn, pendiente, mensaje, costos, trace)
        else:
            capacidades = obtener_capacidades_activas(conn, mensaje.tenant_id)
            clasificacion = clasificar_mensaje(mensaje.vertical, mensaje.text, capacidades, costos)
            trace["interpretacion"] = {
                "tipo_solicitud": "consulta" if clasificacion["tipo"] == "conocida" else "solicitud_nueva",
                "intencion": clasificacion["nombre_tecnico"],
                "capacidad_candidata": clasificacion["nombre_tecnico"],
                "capacidad_id": str(clasificacion["capacidad_id"]) if clasificacion["capacidad_id"] else None,
                "parametros_extraidos": clasificacion["parametros"],
                "entidades_extraidas": [clasificacion["entity_name"]] if clasificacion["entity_name"] else [],
            }
            resultado = proponer_y_confirmar(conn, mensaje, clasificacion)

        resultado.setdefault("costo_estimado", round(costos.total_usd, 6))
        resultado["trace"] = trace
        return resultado
    finally:
        conn.close()
