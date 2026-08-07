"""Servicio de razonamiento — reemplaza los antiguos nodos 5-9 del flujo de n8n.

Diseño completo: ../docs/06-arquitectura-tecnica.md sección 9.1.

Hecho hasta ahora:
- Paso 0: revisar si hay una solicitud pendiente de confirmación para ese
  tenant + número de teléfono. Si la hay, este mensaje se trata como la
  respuesta del cliente a esa confirmación (paso 2b).
- Paso 1: si no hay pendiente, clasificar el mensaje contra las fórmulas
  activas de catalogo_formulas del vertical del tenant, con un modelo barato.
- Paso 2a: guardar la propuesta en solicitudes_pendientes y responder al
  cliente pidiendo confirmación — con el término canónico del catálogo si es
  conocida, o citando la solicitud si es nueva.
- Paso 2b: si el cliente confirma o rechaza, marcar solicitudes_pendientes
  y responder. Si la respuesta es ambigua, se le vuelve a preguntar sin
  cambiar el status.

Falta (próximo paso): paso 3, ejecutar la fórmula si el cliente confirma
(consultar Silver, calcular en Gold, redactar con Claude), y el control de
gasto por tenant (tenants.limite_costo_mensual).
"""

import json
import os

import anthropic
import psycopg2
import psycopg2.extras
from fastapi import FastAPI
from pydantic import BaseModel

MODELO_CLASIFICACION = "claude-haiku-4-5"

app = FastAPI(title="NymoFlow — Servicio de razonamiento")
anthropic_client = anthropic.Anthropic()  # lee ANTHROPIC_API_KEY del entorno


class MensajeEntrante(BaseModel):
    tenant_id: str
    vertical: str
    user_phone: str
    text: str


def conectar_db():
    return psycopg2.connect(
        host=os.environ["DB_HOST"],
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
    )


def buscar_solicitud_pendiente(conn, tenant_id: str, user_phone: str) -> dict | None:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            """
            SELECT id, tipo, nombre_tecnico_catalogo, propuesta, costo_estimado, created_at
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


def clasificar_mensaje(vertical: str, texto: str, formulas: list[dict]) -> dict:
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


def interpretar_confirmacion(texto: str) -> str:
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

    texto_respuesta = next(b.text for b in respuesta.content if b.type == "text")
    return json.loads(texto_respuesta)["resultado"]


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
                (tenant_id, user_phone, mensaje_original, tipo, nombre_tecnico_catalogo, propuesta)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                mensaje.tenant_id,
                mensaje.user_phone,
                mensaje.text,
                clasificacion["tipo"],
                clasificacion["nombre_tecnico"],
                propuesta,
            ),
        )
        solicitud_id = cur.fetchone()["id"]
    conn.commit()

    return {"paso": "propuesta_enviada", "solicitud_id": str(solicitud_id), "respuesta": propuesta}


def resolver_confirmacion(conn, pendiente: dict, texto_respuesta: str) -> dict:
    resultado = interpretar_confirmacion(texto_respuesta)

    if resultado == "ambiguo":
        # No se cambia el status — se le vuelve a preguntar.
        return {
            "paso": "confirmacion_ambigua",
            "solicitud_id": str(pendiente["id"]),
            "respuesta": f"No entendí bien tu respuesta. {pendiente['propuesta']}",
        }

    if resultado == "confirma":
        nuevo_status = "confirmada"
        # Paso 3 (ejecutar la fórmula) todavía no implementado.
        respuesta = "¡Listo, confirmado! Ya te aviso con el resultado."
    else:
        nuevo_status = "rechazada"
        respuesta = "Entendido, no lo hago. Avisame si necesitas algo más."

    with conn.cursor() as cur:
        cur.execute(
            "UPDATE solicitudes_pendientes SET status = %s, resolved_at = now() WHERE id = %s",
            (nuevo_status, pendiente["id"]),
        )
    conn.commit()

    return {"paso": nuevo_status, "solicitud_id": str(pendiente["id"]), "respuesta": respuesta}


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/procesar")
def procesar(mensaje: MensajeEntrante) -> dict:
    conn = conectar_db()
    try:
        pendiente = buscar_solicitud_pendiente(conn, mensaje.tenant_id, mensaje.user_phone)
        if pendiente:
            return resolver_confirmacion(conn, pendiente, mensaje.text)

        formulas = obtener_formulas_activas(conn, mensaje.vertical)
        clasificacion = clasificar_mensaje(mensaje.vertical, mensaje.text, formulas)
        return proponer_y_confirmar(conn, mensaje, clasificacion)
    finally:
        conn.close()
