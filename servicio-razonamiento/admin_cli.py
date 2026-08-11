"""CLI mínimo para que un admin revise capacidades_propuestas — sin UI,
sin SQL a mano.

Nota importante: las propuestas que nacen de un mensaje real de cliente
(origen_propuesta='solicitud_cliente') se ejecutan y se promueven solas en
el momento (ver `resolver_confirmacion` en main.py) — no quedan pendientes
acá, por diseño (docs/11 sección 2: "no hemos visto control de calidad,
por ahora se deja así"). Lo que este CLI revisa en la práctica son las
propuestas de la asesoría proactiva del admin (origen_propuesta=
'analisis_proactivo_admin'), que sí esperan aprobación explícita antes de
activarse.

Uso:
    python admin_cli.py listar [tenant_id]
    python admin_cli.py ver <propuesta_id>
    python admin_cli.py aprobar <propuesta_id> [revisado_por]
    python admin_cli.py rechazar <propuesta_id>

Requiere las mismas variables de entorno que main.py (DB_HOST, DB_NAME,
DB_USER, DB_PASSWORD) y ANTHROPIC_API_KEY (main.py la exige al importarse,
aunque este CLI no llame a Claude directamente).
"""

import json
import sys

import main as servicio


def listar(conn, tenant_id: str | None = None) -> None:
    query = (
        "SELECT id, tenant_id, mensaje_original, origen_propuesta, intencion_normalizada, "
        "plan_ejecucion_propuesto, status, created_at FROM capacidades_propuestas "
        "WHERE status = 'pendiente_revision'"
    )
    valores: list = []
    if tenant_id:
        query += " AND tenant_id = %s"
        valores.append(tenant_id)
    query += " ORDER BY created_at"

    with conn.cursor(cursor_factory=servicio.psycopg2.extras.RealDictCursor) as cur:
        cur.execute(query, valores)
        filas = cur.fetchall()

    if not filas:
        print("No hay propuestas pendientes de revisión.")
        return

    for f in filas:
        marca = "  [SIN PLAN VÁLIDO — no se puede aprobar todavía]" if not f["plan_ejecucion_propuesto"] else ""
        origen = "cliente" if f["origen_propuesta"] == "solicitud_cliente" else "análisis proactivo"
        print(f"{f['id']}  tenant={f['tenant_id']}  origen={origen}  intención={f['intencion_normalizada']}{marca}")
        if f["mensaje_original"]:
            print(f"   mensaje del cliente: {f['mensaje_original']}")


def ver(conn, propuesta_id: str) -> None:
    with conn.cursor(cursor_factory=servicio.psycopg2.extras.RealDictCursor) as cur:
        cur.execute("SELECT * FROM capacidades_propuestas WHERE id = %s", (propuesta_id,))
        fila = cur.fetchone()

    if not fila:
        print("No existe esa propuesta.")
        return

    print(f"objetivo: {fila['objetivo']}")
    print(f"intención: {fila['intencion_normalizada']}")
    print(f"\nplan_calculo:\n{fila['plan_calculo']}\n")
    if fila["plan_ejecucion_propuesto"]:
        print(f"plan_ejecucion:\n{json.dumps(fila['plan_ejecucion_propuesto'], ensure_ascii=False, indent=2)}")
    else:
        print("SIN PLAN VÁLIDO — ver el detalle del error al final de plan_calculo.")
    print(f"\nriesgos: {fila['riesgos']}")
    print(f"validaciones necesarias: {fila['validaciones_necesarias']}")
    print(f"tipo de ejecución: {fila['tipo_ejecucion']}")


def aprobar(conn, propuesta_id: str, revisado_por: str | None = None) -> None:
    try:
        capacidad_id = servicio.promover_capacidad(conn, propuesta_id, revisado_por)
    except ValueError as exc:
        print(f"No se pudo aprobar: {exc}")
        return
    print(f"Aprobada. Capacidad activa (en observación): {capacidad_id}")


def rechazar(conn, propuesta_id: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE capacidades_propuestas SET status = 'rechazada', revisado_at = now() WHERE id = %s",
            (propuesta_id,),
        )
    conn.commit()
    print("Rechazada.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    comando, args = sys.argv[1], sys.argv[2:]
    conn = servicio.conectar_db()
    try:
        if comando == "listar":
            listar(conn, args[0] if args else None)
        elif comando == "ver":
            ver(conn, args[0])
        elif comando == "aprobar":
            aprobar(conn, args[0], args[1] if len(args) > 1 else None)
        elif comando == "rechazar":
            rechazar(conn, args[0])
        else:
            print(__doc__)
    finally:
        conn.close()