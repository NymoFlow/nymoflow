"""Simula la llegada de datos nuevos día a día, para cada tenant de
laboratorio — agrega un día real de datos a la vez.

Ver docs/13-plan-de-trabajo-mvp.md Fase 6. No reemplaza generar_datos.py
(esa es la carga inicial, una sola vez) — este script se corre después,
tantas veces como "días" se quieran simular, y cada corrida AGREGA filas
nuevas a los archivos que ya existen (ventas/pedidos/movimientos nuevos),
nunca borra ni reescribe lo anterior. Usa la misma popularidad desigual,
patrón semanal y ruido de captura (campos vacíos, devoluciones,
cancelaciones) que `generar_datos.py` — un día simulado no debería verse
más limpio que la carga inicial.

Cada función recibe la fecha exacta a simular (no un offset relativo a
"hoy") — así `sincronizar_diario.py` puede desatrasar varios días de
calendario reales (si el PC estuvo apagado) pasando cada fecha
puntual, y este script no necesita saber nada de eso.

Uso manual (para pruebas — simula días futuros a partir de hoy):
    python simular_dia.py --tenant tenant_002               # simula 1 día
    python simular_dia.py --tenant tenant_003 --dias 5       # simula 5 días seguidos
    python simular_dia.py --todos --dias 3                   # los 4 tenants, 3 días cada uno

Cada corrida imprime un resumen de qué se agregó (para poder ver "qué
cambió" entre un día y el siguiente, tal como se pidió en el diseño).
"""

import argparse
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from datos_comunes import (
    SERVICIOS,
    con_probabilidad,
    nombre_persona,
    pesos_pareto,
    quizas_vacio,
    variar_texto,
)

RAIZ = Path(__file__).parent


def simular_tenant_002(fecha: date) -> tuple[int, str]:
    carpeta = RAIZ / "tenant_002"
    # El catálogo real vive en "Hoja2" (ver generar_datos.py) — a diferencia
    # de ingesta.py, que es lo que se está probando, este script sí necesita
    # leer el catálogo de verdad para poder seguir generando ventas.
    productos = pd.read_excel(carpeta / "productos.xlsx", sheet_name="Hoja2").to_dict("records")
    ventas = pd.read_excel(carpeta / "ventas.xlsx")

    volumen = random.randint(35, 55) if fecha.weekday() in (5, 6) else random.randint(15, 30)
    pesos = pesos_pareto(len(productos))
    nuevas = []
    for _ in range(volumen):
        producto = random.choices(productos, weights=pesos, k=1)[0]
        es_devolucion = con_probabilidad(0.015)
        cantidad = -random.randint(1, 3) if es_devolucion else random.randint(1, 6)
        nuevas.append({
            "Fecha": fecha.isoformat(),
            "Producto": quizas_vacio(variar_texto(producto["Nombre"]), p=0.01),
            "SKU": quizas_vacio(producto["SKU"], p=0.015),
            "Cantidad": cantidad,
            "Total": round(cantidad * producto["PrecioUnitario"], -1),
        })

    pd.concat([ventas, pd.DataFrame(nuevas)], ignore_index=True).to_excel(carpeta / "ventas.xlsx", index=False)
    devoluciones = sum(1 for v in nuevas if v["Cantidad"] < 0)
    return len(nuevas), f"{len(nuevas)} ventas nuevas ({devoluciones} devoluciones)"


def simular_tenant_003(fecha: date) -> tuple[int, str]:
    carpeta = RAIZ / "tenant_003"
    pedidos = pd.read_csv(carpeta / "pedidos.csv")
    productos = pedidos["producto"].unique().tolist()
    siguiente_id = len(pedidos) + 1

    volumen = random.randint(3, 10) if fecha.weekday() >= 5 else random.randint(12, 25)
    pesos = pesos_pareto(len(productos))
    nuevas = []
    for i in range(volumen):
        producto = random.choices(productos, weights=pesos, k=1)[0]
        cantidad = random.randint(1, 20)
        prioridad_alta = cantidad > 14 and con_probabilidad(0.6)
        nuevas.append({
            "pedido_id": f"PED-{siguiente_id + i:05d}",
            "cliente": quizas_vacio(nombre_persona(), p=0.03),
            "fecha": fecha.isoformat(),
            "producto": producto,
            "cantidad": cantidad,
            "estado": random.choice(["pendiente", "en_transito"]),  # los nuevos siempre arrancan sin entregar
            "prioridad": "alta" if prioridad_alta else "normal",
        })

    pd.concat([pedidos, pd.DataFrame(nuevas)], ignore_index=True).to_csv(carpeta / "pedidos.csv", index=False)
    alta = sum(1 for p in nuevas if p["prioridad"] == "alta")
    return len(nuevas), f"{len(nuevas)} pedidos nuevos ({alta} con prioridad alta)"


def simular_tenant_004(fecha: date) -> tuple[int, str]:
    carpeta = RAIZ / "tenant_004"
    clientes = pd.read_csv(carpeta / "clientes.csv").to_dict("records")
    ventas = pd.read_excel(carpeta / "ventas.xlsx")

    volumen = random.randint(14, 24) if fecha.weekday() in (4, 5) else random.randint(5, 12)
    pesos = pesos_pareto(len(SERVICIOS))
    nuevas = []
    for _ in range(volumen):
        cliente = random.choice(clientes)
        estado = random.choices(["completado", "cancelado", "no_show"], weights=[0.88, 0.08, 0.04], k=1)[0]
        nuevas.append({
            "Fecha": fecha.isoformat(),
            "Cliente": cliente["nombre"],
            "ClienteID": cliente["cliente_id"],
            "Servicio": random.choices(SERVICIOS, weights=pesos, k=1)[0],
            "Valor": round(random.uniform(15000, 120000), -3) if estado != "no_show" else 0,
            "Estado": estado,
        })

    pd.concat([ventas, pd.DataFrame(nuevas)], ignore_index=True).to_excel(carpeta / "ventas.xlsx", index=False)
    cancelados = sum(1 for v in nuevas if v["Estado"] == "cancelado")
    no_show = sum(1 for v in nuevas if v["Estado"] == "no_show")
    return len(nuevas), f"{len(nuevas)} citas nuevas ({cancelados} canceladas, {no_show} no-show)"


DIAS_ENTRE_CORTES_ERP = 14


def simular_tenant_005(fecha: date) -> tuple[int, str]:
    """A diferencia de los otros 3, acá NO se agrega una fila por día — un
    ERP viejo de escritorio no sabe traer "solo lo nuevo desde la última
    vez". Alguien corre un export manual cada ~14 días, y ese export sale
    como un ARCHIVO NUEVO (nombre con la fecha del corte), no como filas
    pegadas al mismo CSV de siempre. La mayoría de los días esta función
    no hace nada — silencio real, no ruido diario artificial."""
    carpeta = RAIZ / "tenant_005"
    marca = carpeta / ".ultimo_corte"
    ultimo_corte = date.fromisoformat(marca.read_text().strip())

    if (fecha - ultimo_corte).days < DIAS_ENTRE_CORTES_ERP:
        dias_para_proximo = DIAS_ENTRE_CORTES_ERP - (fecha - ultimo_corte).days
        return 0, f"sin corte hoy (próximo en ~{dias_para_proximo} días)"

    archivo_previo = sorted(carpeta.glob("ERP_export_*.csv"))[-1]
    articulos = pd.read_csv(archivo_previo)[["COD_ART", "DESC_ART"]].drop_duplicates().to_dict("records")

    # Nadie lleva un control exacto de qué rango se exportó la vez
    # pasada — a veces el corte arranca 1-3 días antes de lo debido
    # (movimientos repetidos entre un export y el siguiente, como pasa
    # de verdad con este tipo de reportes armados a mano).
    inicio_periodo = ultimo_corte - timedelta(days=random.randint(0, 3))
    dias_del_periodo = (fecha - inicio_periodo).days

    pesos = pesos_pareto(len(articulos))
    tipos_vta = ["VTA", "VTA", "vta", "Vta", "VTA"]
    tipos_dev = ["DEV", "dev", "Dev"]
    nuevas = []
    for _ in range(dias_del_periodo * random.randint(8, 16)):
        articulo = random.choices(articulos, weights=pesos, k=1)[0]
        es_devolucion = con_probabilidad(0.08)
        importe = round(random.uniform(5000, 80000), 0)
        if es_devolucion:
            importe = -importe
        elif con_probabilidad(0.01):
            importe = 0
        fecha_mov = inicio_periodo + timedelta(days=random.randint(0, dias_del_periodo))
        nuevas.append({
            "COD_ART": articulo["COD_ART"],
            "DESC_ART": quizas_vacio(articulo["DESC_ART"], p=0.02),
            "FEC_MOV": quizas_vacio(fecha_mov.strftime("%d/%m/%Y"), p=0.015),
            "CANT": random.randint(1, 15),
            "IMPORTE": importe,
            "TIPO_MOV": random.choice(tipos_dev if es_devolucion else tipos_vta),
        })

    archivo_nuevo = carpeta / f"ERP_export_corte_{fecha.isoformat()}.csv"
    pd.DataFrame(nuevas).to_csv(archivo_nuevo, index=False)
    marca.write_text(fecha.isoformat())
    devoluciones = sum(1 for m in nuevas if m["TIPO_MOV"].strip().upper() == "DEV")
    return len(nuevas), f"corte nuevo ({archivo_nuevo.name}): {len(nuevas)} movimientos ({devoluciones} devoluciones)"


SIMULADORES = {
    "tenant_002": simular_tenant_002,
    "tenant_003": simular_tenant_003,
    "tenant_004": simular_tenant_004,
    "tenant_005": simular_tenant_005,
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tenant", choices=SIMULADORES.keys())
    parser.add_argument("--todos", action="store_true")
    parser.add_argument("--dias", type=int, default=1)
    args = parser.parse_args()

    if not args.tenant and not args.todos:
        parser.error("indicá --tenant tenant_00X o --todos")

    tenants = list(SIMULADORES.keys()) if args.todos else [args.tenant]

    for tenant in tenants:
        print(f"\n{tenant}:")
        for offset in range(1, args.dias + 1):
            fecha = date.today() + timedelta(days=offset)
            _, detalle = SIMULADORES[tenant](fecha)
            print(f"  día +{offset} ({fecha.isoformat()}): {detalle}")


if __name__ == "__main__":
    main()
