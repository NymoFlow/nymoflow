"""Servicio de razonamiento — reemplaza los antiguos nodos 5-9 del flujo de n8n.

Diseño completo: ../docs/06-arquitectura-tecnica.md sección 9.1.

Hecho hasta ahora:
- Paso 0: revisar si hay una solicitud pendiente de confirmación para ese
  tenant + número de teléfono. Si la hay, este mensaje se trata como la
  respuesta del cliente a esa confirmación (paso 2b). Si quedó abierta más
  de MINUTOS_EXPIRACION_SOLICITUD, se marca 'expirada' y no cuenta —
  si no, un mensaje nuevo sin relación se interpretaría como respuesta a
  una pregunta vieja.
- Paso 1: si no hay pendiente, clasificar el mensaje contra las fórmulas
  activas de catalogo_formulas del vertical del tenant, con un modelo barato.
- Paso 2a: guardar la propuesta en solicitudes_pendientes y responder al
  cliente pidiendo confirmación — con el término canónico del catálogo si es
  conocida, o citando la solicitud si es nueva.
- Paso 2b: si el cliente confirma o rechaza, marcar solicitudes_pendientes
  y responder. Si la respuesta es ambigua, se le vuelve a preguntar sin
  cambiar el status.
- Paso 3: si confirma una solicitud conocida, ejecutar de verdad — buscar la
  entidad en Silver si la fórmula la necesita, traer eventos, calcular en
  Gold (código fijo, no IA) y redactar la respuesta final con Claude. Las 5
  fórmulas del catálogo de retail están implementadas: rotacion_inventario,
  reporte_ventas, producto_mas_vendido, estado_inventario, margen_producto.
  Si una solicitud "nueva" se confirma, no se ejecuta sola (no hay fórmula
  determinística que aplicar) — queda documentada en solicitudes_pendientes
  como pendiente de construcción manual, según el diseño (fuera del alcance
  del piloto automatizar esto).
- Control de gasto por tenant: antes de ejecutar (conocida o nueva
  confirmada), revisa tenants.limite_costo_mensual contra el gasto real del
  mes en conversations.costo_estimado. Si ya se pasó, bloquea y avisa en vez
  de ejecutar. Si no, ejecuta y agrega un aviso corto a la respuesta cada vez
  que el consumo del mes cruza un nuevo múltiplo de 20% del límite. El costo
  de cada interacción se calcula acumulando el uso real (tokens) de todas las
  llamadas a Claude que hace el servicio en esa interacción, y se devuelve en
  la respuesta para que el nodo 11 de n8n lo persista en conversations
  (todavía no existe ese nodo — el control funciona igual desde ya, solo que
  hoy no hay historial real que sumar).

Falta: que n8n llame a este servicio (paso 4) y guarde el costo devuelto en
conversations (nodos 10-11) — recién ahí el control de gasto tiene datos
reales de meses anteriores contra qué comparar.
"""

import json
import os
from datetime import date, timedelta

import anthropic
import psycopg2
import psycopg2.extras
from fastapi import FastAPI
from pydantic import BaseModel

MODELO_CLASIFICACION = "claude-haiku-4-5"
MODELO_REDACCION = "claude-sonnet-5"

# USD por millón de tokens — sticker price público, no el intro price
# temporal, para que el estimado no cambie solo cuando venza una promoción.
PRECIOS_POR_MILLON = {
    "claude-haiku-4-5": {"input": 1.00, "output": 5.00},
    "claude-sonnet-5": {"input": 3.00, "output": 15.00},
}

MINUTOS_EXPIRACION_SOLICITUD = 30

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
    pueden ser hasta 3 llamadas distintas)."""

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
    # Antes de buscar, vencer cualquier solicitud que quedó abierta demasiado
    # tiempo — si no, un mensaje nuevo sin relación con la pregunta vieja se
    # interpreta como respuesta a esa pregunta en vez de clasificarse de cero.
    expirar_solicitudes_viejas(conn, tenant_id, user_phone)

    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            """
            SELECT id, tipo, nombre_tecnico_catalogo, entity_name, mensaje_original,
                   propuesta, costo_estimado, created_at
            FROM solicitudes_pendientes
            WHERE tenant_id = %s AND user_phone = %s AND status = 'pendiente'
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (tenant_id, user_phone),
        )
        fila = cur.fetchone()
        return dict(fila) if fila else None


def obtener_formulas_activas(conn, vertical: str) -> list[dict]:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            """
            SELECT nombre_tecnico, descripcion_para_clasificar, descripcion_canonica
            FROM catalogo_formulas
            WHERE vertical = %s AND activo = true
            """,
            (vertical,),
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


def buscar_eventos(conn, entity_id: str, event_type: str, dias: int) -> list[dict]:
    cutoff = date.today() - timedelta(days=dias)
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            "SELECT quantity, amount, event_date FROM events "
            "WHERE entity_id = %s AND event_type = %s AND event_date >= %s",
            (entity_id, event_type, cutoff),
        )
        return [dict(row) for row in cur.fetchall()]


def buscar_eventos_tenant(conn, tenant_id: str, event_type: str, dias: int) -> list[dict]:
    cutoff = date.today() - timedelta(days=dias)
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            "SELECT quantity, amount, event_date FROM events "
            "WHERE tenant_id = %s AND event_type = %s AND event_date >= %s",
            (tenant_id, event_type, cutoff),
        )
        return [dict(row) for row in cur.fetchall()]


def buscar_ranking_ventas(conn, tenant_id: str, dias: int, limite: int = 5) -> list[dict]:
    cutoff = date.today() - timedelta(days=dias)
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            """
            SELECT e.name, SUM(ev.quantity) AS unidades_vendidas, SUM(ev.amount) AS ingresos
            FROM events ev
            JOIN entities e ON e.id = ev.entity_id
            WHERE ev.tenant_id = %s AND ev.event_type = 'venta' AND ev.event_date >= %s
            GROUP BY e.name
            ORDER BY unidades_vendidas DESC
            LIMIT %s
            """,
            (tenant_id, cutoff, limite),
        )
        return [dict(row) for row in cur.fetchall()]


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


def calcular_rotacion_inventario(eventos: list[dict], inventario_actual) -> dict:
    dias = 90
    total_vendido = float(sum(e["quantity"] or 0 for e in eventos))
    rotacion_mensual = total_vendido / (dias / 30)
    dias_de_inventario = (
        round(inventario_actual / (total_vendido / dias))
        if total_vendido and inventario_actual is not None
        else None
    )
    return {
        "unidades_vendidas_ultimos_90_dias": total_vendido,
        "rotacion_mensual": round(rotacion_mensual, 2),
        "inventario_actual": inventario_actual,
        "dias_de_inventario_restante": dias_de_inventario,
    }


def calcular_reporte_ventas(eventos: list[dict]) -> dict:
    return {
        "numero_de_ventas": len(eventos),
        "unidades_vendidas": float(sum(e["quantity"] or 0 for e in eventos)),
        "ingresos_totales": float(sum(e["amount"] or 0 for e in eventos)),
    }


def calcular_producto_mas_vendido(ranking: list[dict]) -> dict:
    return {
        "ranking": [
            {
                "producto": fila["name"],
                "unidades_vendidas": float(fila["unidades_vendidas"] or 0),
                "ingresos": float(fila["ingresos"] or 0),
            }
            for fila in ranking
        ]
    }


def calcular_estado_inventario(entidad: dict) -> dict:
    atributos = entidad["attributes"] or {}
    return {
        "producto": entidad["name"],
        "inventario_actual": atributos.get("inventario_actual"),
    }


def calcular_margen_producto(eventos: list[dict], costo_unitario) -> dict:
    unidades = float(sum(e["quantity"] or 0 for e in eventos))
    ingresos = float(sum(e["amount"] or 0 for e in eventos))
    costo_total = unidades * costo_unitario
    return {
        "unidades_vendidas": unidades,
        "ingresos": ingresos,
        "costo_unitario": costo_unitario,
        "costo_total_estimado": costo_total,
        "margen_estimado": ingresos - costo_total,
    }


def clasificar_mensaje(vertical: str, texto: str, formulas: list[dict], costos: AcumuladorCosto) -> dict:
    catalogo_texto = "\n".join(
        f"- {f['nombre_tecnico']}: {f['descripcion_para_clasificar']}" for f in formulas
    )

    system = (
        "Eres el clasificador del servicio de razonamiento de NymoFlow, para "
        f"un cliente del vertical {vertical}. Estas son las tareas conocidas "
        f"que el sistema puede resolver:\n{catalogo_texto}\n\n"
        "Analiza el mensaje del cliente. Si menciona una entidad específica "
        "(producto, lote, cliente, cuenta), extraé su nombre tal cual la "
        "escribió el cliente."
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
                                "Uno de los nombre_tecnico de la lista de tareas "
                                "conocidas, o null si ninguna aplica al mensaje."
                            ),
                        },
                        "entity_name": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "Nombre de la entidad mencionada en el mensaje "
                                "(producto, lote, cliente, cuenta), tal cual la "
                                "escribió el cliente, o null si no menciona ninguna."
                            ),
                        },
                    },
                    "required": ["nombre_tecnico", "entity_name"],
                    "additionalProperties": False,
                },
            }
        },
    )
    costos.registrar(MODELO_CLASIFICACION, respuesta.usage)

    texto_respuesta = next(b.text for b in respuesta.content if b.type == "text")
    resultado = json.loads(texto_respuesta)

    nombre_tecnico = resultado["nombre_tecnico"]
    formula = next((f for f in formulas if f["nombre_tecnico"] == nombre_tecnico), None)

    return {
        "nombre_tecnico": nombre_tecnico,
        "entity_name": resultado["entity_name"],
        "descripcion_canonica": formula["descripcion_canonica"] if formula else None,
        "tipo": "conocida" if formula else "nueva",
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
        f"responder la fórmula '{nombre_tecnico}' — no las recalcules ni inventes "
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


def ejecutar_formula(
    conn, pendiente: dict, tenant_id: str, vertical: str, business_rules: dict | None, costos: AcumuladorCosto
) -> str:
    nombre_tecnico = pendiente["nombre_tecnico_catalogo"]

    if nombre_tecnico == "rotacion_inventario":
        entidad = buscar_entidad(conn, tenant_id, pendiente["entity_name"])
        if not entidad:
            return f'No encontré ninguna entidad llamada "{pendiente["entity_name"]}" en tu negocio.'
        eventos = buscar_eventos(conn, entidad["id"], "venta", dias=90)
        inventario_actual = (entidad["attributes"] or {}).get("inventario_actual")
        metricas = calcular_rotacion_inventario(eventos, inventario_actual)
    elif nombre_tecnico == "reporte_ventas":
        eventos = buscar_eventos_tenant(conn, tenant_id, "venta", dias=30)
        metricas = calcular_reporte_ventas(eventos)
    elif nombre_tecnico == "producto_mas_vendido":
        ranking = buscar_ranking_ventas(conn, tenant_id, dias=30)
        metricas = calcular_producto_mas_vendido(ranking)
    elif nombre_tecnico == "estado_inventario":
        entidad = buscar_entidad(conn, tenant_id, pendiente["entity_name"])
        if not entidad:
            return f'No encontré ninguna entidad llamada "{pendiente["entity_name"]}" en tu negocio.'
        metricas = calcular_estado_inventario(entidad)
    elif nombre_tecnico == "margen_producto":
        entidad = buscar_entidad(conn, tenant_id, pendiente["entity_name"])
        if not entidad:
            return f'No encontré ninguna entidad llamada "{pendiente["entity_name"]}" en tu negocio.'
        costo_unitario = (entidad["attributes"] or {}).get("costo_unitario")
        if costo_unitario is None:
            return f'No tengo el costo unitario registrado para "{entidad["name"]}", así que no puedo calcular el margen todavía.'
        eventos = buscar_eventos(conn, entidad["id"], "venta", dias=90)
        metricas = calcular_margen_producto(eventos, costo_unitario)
    else:
        return "Esa fórmula todavía no está implementada en el servicio — la agregamos pronto."

    return redactar_respuesta(vertical, nombre_tecnico, metricas, business_rules, pendiente["mensaje_original"], costos)


def proponer_y_confirmar(conn, mensaje: MensajeEntrante, clasificacion: dict) -> dict:
    if clasificacion["tipo"] == "conocida":
        propuesta = f"Entendí que quieres {clasificacion['descripcion_canonica']}, ¿confirmo?"
    else:
        # TODO: estimar costo real de una solicitud nueva; por ahora sin costo_estimado.
        propuesta = (
            f'Entendí que quieres: "{mensaje.text}". Esto no es algo que el '
            "sistema resuelve todavía de forma automática. ¿Confirmas que "
            "quieres que lo revisemos?"
        )

    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            """
            INSERT INTO solicitudes_pendientes
                (tenant_id, user_phone, mensaje_original, tipo, nombre_tecnico_catalogo, entity_name, propuesta)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                mensaje.tenant_id,
                mensaje.user_phone,
                mensaje.text,
                clasificacion["tipo"],
                clasificacion["nombre_tecnico"],
                clasificacion["entity_name"],
                propuesta,
            ),
        )
        solicitud_id = cur.fetchone()["id"]
    conn.commit()

    return {"paso": "propuesta_enviada", "solicitud_id": str(solicitud_id), "respuesta": propuesta}


def resolver_confirmacion(conn, pendiente: dict, mensaje: MensajeEntrante, costos: AcumuladorCosto) -> dict:
    resultado = interpretar_confirmacion(mensaje.text, costos)

    if resultado == "ambiguo":
        # No se cambia el status — se le vuelve a preguntar.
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

    # resultado == "confirma" — bloqueo duro antes de gastar en la parte cara (ejecutar_formula).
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
        respuesta = ejecutar_formula(conn, pendiente, mensaje.tenant_id, mensaje.vertical, mensaje.business_rules, costos)
    else:
        # Nueva confirmada: no hay fórmula determinística que ejecutar sola.
        # Queda documentada acá mismo (ya está en solicitudes_pendientes con
        # el mensaje original) para que el equipo la revise y la construya
        # manualmente — a propósito fuera del alcance del piloto automatizar
        # solicitudes genuinamente nuevas.
        respuesta = (
            "¡Listo, confirmado! Esto todavía no lo resuelve el sistema solo — "
            "lo anoté para que el equipo lo revise directamente contigo. Te "
            "contactamos pronto."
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
    try:
        pendiente = buscar_solicitud_pendiente(conn, mensaje.tenant_id, mensaje.user_phone)
        if pendiente:
            resultado = resolver_confirmacion(conn, pendiente, mensaje, costos)
        else:
            formulas = obtener_formulas_activas(conn, mensaje.vertical)
            clasificacion = clasificar_mensaje(mensaje.vertical, mensaje.text, formulas, costos)
            resultado = proponer_y_confirmar(conn, mensaje, clasificacion)

        resultado.setdefault("costo_estimado", round(costos.total_usd, 6))
        return resultado
    finally:
        conn.close()
