"""Punto de entrada de la tarea programada (Programador de tareas de
Windows) — corre una vez al día y le agrega a cada tenant dummy los
días de calendario reales que hayan pasado desde la última corrida, y
sube el resultado a GitHub.

Por qué no alcanza con "correr simular_dia.py --dias 1" en el
Programador de tareas: si el PC estuvo apagado (por ejemplo, un fin de
semana), esa corrida diaria simplemente no ocurre — y con el diseño
anterior de `simular_dia.py` (que simulaba "hoy + offset", offsets
relativos al momento en que se corre) esos días quedaban perdidos para
siempre, no recuperados después. Este script en cambio guarda la fecha
del último día ya simulado en `.ultima_ejecucion`, y la próxima vez que
el PC prenda y la tarea corra, simula uno por uno todos los días de
calendario que falten hasta hoy — nunca se saltea un día porque la
máquina estaba apagada.

Primera corrida (sin `.ultima_ejecucion` todavía): asume que el último
día cubierto fue ayer, para no generar de golpe meses de historial de
una sola vez.

Además de los archivos de datos, cada corrida le agrega una entrada a
`RESUMEN.md` — un resumen en texto plano de qué pasó ese día en cada
tenant (ventas, devoluciones, cancelados...). Sirve para saber "qué pasó
hoy" sin depender de que exista una base de Postgres consumiendo estos
archivos todavía — esa integración (Drive → `ingesta.py` → Postgres) es
trabajo de Daniel, fuera del alcance de este script.

Uso: python sincronizar_diario.py
"""

import subprocess
from datetime import date, timedelta
from pathlib import Path

import drive_upload
from simular_dia import SIMULADORES

CARPETA = Path(__file__).parent
RAIZ_REPO = CARPETA.parent
MARCA = CARPETA / ".ultima_ejecucion"
LOG = CARPETA / "sincronizar_diario.log"
RESUMEN = CARPETA / "RESUMEN.md"

NOMBRES_TENANT = {
    "tenant_002": "Minimercado La Colonial",
    "tenant_003": "Transportes El Dorado",
    "tenant_004": "Spa & Estética Bella Vida",
    "tenant_005": "Comercializadora San José",
}


def _log(mensaje: str) -> None:
    linea = f"[{date.today().isoformat()}] {mensaje}"
    print(linea)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(linea + "\n")


def _ultimo_dia_cubierto() -> date:
    if MARCA.exists():
        return date.fromisoformat(MARCA.read_text().strip())
    return date.today() - timedelta(days=1)


def _dias_pendientes() -> list[date]:
    ultimo = _ultimo_dia_cubierto()
    faltan = (date.today() - ultimo).days
    return [ultimo + timedelta(days=i) for i in range(1, faltan + 1)]


def _git(*args: str) -> subprocess.CompletedProcess:
    resultado = subprocess.run(
        ["git", *args], cwd=RAIZ_REPO, capture_output=True, text=True
    )
    if resultado.returncode != 0:
        _log(f"git {' '.join(args)} FALLÓ: {resultado.stderr.strip()}")
        raise SystemExit(1)
    return resultado


def main() -> None:
    dias = _dias_pendientes()
    if not dias:
        _log("nada pendiente, ya está al día")
        return

    _log(f"desatrasando {len(dias)} día(s): {dias[0].isoformat()} a {dias[-1].isoformat()}")

    _git("pull", "--ff-only")

    if not RESUMEN.exists():
        RESUMEN.write_text(
            "# Resumen diario del laboratorio\n\n"
            "Qué pasó cada día en los 4 tenants dummy, en texto plano — sin "
            "necesidad de abrir un Excel ni de que exista todavía una base de "
            "Postgres consumiendo estos archivos (eso es integración de "
            "Daniel, ver `docs/13`). Se genera solo, vía `sincronizar_diario.py`.\n"
        )

    for fecha in dias:
        lineas_resumen = [f"\n## {fecha.isoformat()}\n"]
        for tenant, simulador in SIMULADORES.items():
            _, detalle = simulador(fecha)
            nombre = NOMBRES_TENANT[tenant]
            _log(f"  {tenant} {fecha.isoformat()}: {detalle}")
            lineas_resumen.append(f"- **{nombre}** (`{tenant}`): {detalle}\n")
        with open(RESUMEN, "a", encoding="utf-8") as f:
            f.writelines(lineas_resumen)
        MARCA.write_text(fecha.isoformat())

    try:
        subidos = drive_upload.subir_datos_tenants()
        for item in subidos:
            _log(f"  Drive: {item}")
    except Exception as error:
        _log(f"Drive FALLÓ (sigue con git de todas formas): {error}")

    _git(
        "add",
        "laboratorio-tenants/tenant_002",
        "laboratorio-tenants/tenant_003",
        "laboratorio-tenants/tenant_004",
        "laboratorio-tenants/tenant_005",
        "laboratorio-tenants/.ultima_ejecucion",
        "laboratorio-tenants/RESUMEN.md",
    )
    sin_cambios = subprocess.run(
        ["git", "diff", "--cached", "--quiet"], cwd=RAIZ_REPO
    ).returncode == 0
    if sin_cambios:
        _log("sin cambios para commitear (raro, pero no es error)")
        return

    _git(
        "commit",
        "-m",
        f"Datos simulados laboratorio: {dias[0].isoformat()} a {dias[-1].isoformat()}\n\n"
        "Generado automáticamente por sincronizar_diario.py",
    )
    _git("push")
    _log("push OK")


if __name__ == "__main__":
    main()
