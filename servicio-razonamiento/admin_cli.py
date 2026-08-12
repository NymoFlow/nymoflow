"""CLI mínimo para que un admin revise capacidades_propuestas — sin UI,
sin SQL a mano.

Corrección 2026-08-11 (docs/16 sección C.2, migración 003): las propuestas
que nacen de un mensaje real de cliente (origen_propuesta=
'solicitud_cliente') se siguen ejecutando y promoviendo solas en el
momento — no tiene sentido hacer esperar al cliente una revisión que puede
tardar horas — pero YA NO quedan sin ningún control humano: la capacidad
resultante queda marcada `pendiente_notificacion_admin=true` y la
propuesta en `status='auto_promovida'` (no `'aprobada'`, que se reserva
para cuando un humano de verdad la revisó). `listar_nuevas`/`revisar` son
el camino para que el admin la apruebe, la rechace (la retira, deja de
usarse) o la deje así — sin bloquear la respuesta que el cliente ya
recibió.

`listar`/`ver`/`aprobar`/`rechazar` (los comandos originales) siguen
siendo el camino para propuestas de la asesoría proactiva del admin
(origen_propuesta='analisis_proactivo_admin'), que sí esperan aprobación
explícita ANTES de activarse — un flujo distinto y anterior en el tiempo,
no reemplazado por lo de arriba.

Uso:
    python admin_cli.py listar [tenant_id]
    python admin_cli.py ver <propuesta_id>
    python admin_cli.py aprobar <propuesta_id> [revisado_por]
    python admin_cli.py rechazar <propuesta_id>
    python admin_cli.py listar_nuevas [tenant_id]
    python admin_cli.py revisar <capacidad_id> aprobar|rechazar [revisado_por]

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


def listar_nuevas(conn, tenant_id: str | None = None) -> None:
    """Capacidades que ya se auto-promovieron (ya están respondiendo a
    clientes) y todavía nadie del equipo revisó — docs/16 sección C.2."""
    query = (
        "SELECT c.id, c.tenant_id, c.nombre_tecnico, c.descripcion_canonica, c.tipo_ejecucion, "
        "c.riesgos, c.created_at, cp.mensaje_original "
        "FROM capacidades c "
        "LEFT JOIN capacidades_propuestas cp ON cp.capacidad_id = c.id AND cp.status = 'auto_promovida' "
        "WHERE c.pendiente_notificacion_admin = true"
    )
    valores: list = []
    if tenant_id:
        query += " AND c.tenant_id = %s"
        valores.append(tenant_id)
    query += " ORDER BY c.created_at"

    with conn.cursor(cursor_factory=servicio.psycopg2.extras.RealDictCursor) as cur:
        cur.execute(query, valores)
        filas = cur.fetchall()

    if not filas:
        print("No hay capacidades nuevas pendientes de revisión.")
        return

    for f in filas:
        marca_accion = "  [ACCIÓN — escribe datos]" if f["tipo_ejecucion"] == "accion" else ""
        print(f"{f['id']}  tenant={f['tenant_id']}  '{f['nombre_tecnico']}'{marca_accion}")
        print(f"   ya responde así: {f['descripcion_canonica']}")
        if f["mensaje_original"]:
            print(f"   mensaje que la originó: {f['mensaje_original']}")
        if f["riesgos"]:
            print(f"   riesgos identificados por el diseño: {f['riesgos']}")


def revisar(conn, capacidad_id: str, decision: str, revisado_por: str | None = None) -> None:
    try:
        servicio.revisar_capacidad_auto_promovida(conn, capacidad_id, decision, revisado_por)
    except ValueError as exc:
        print(f"No se pudo revisar: {exc}")
        return
    if decision == "aprobar":
        print("Aprobada — sigue activa como estaba, ya no aparece en listar_nuevas.")
    else:
        print("Rechazada — retirada, no se vuelve a usar (una solicitud parecida se rediseña de cero la próxima vez).")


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
        elif comando == "listar_nuevas":
            listar_nuevas(conn, args[0] if args else None)
        elif comando == "revisar":
            revisar(conn, args[0], args[1], args[2] if len(args) > 2 else None)
        else:
            print(__doc__)
    finally:
        conn.close()