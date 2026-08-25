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


def simular_tenant_002(fecha: date) -> int:
    carpeta = RAIZ / "tenant_002"
    productos = pd.read_excel(carpeta / "productos.xlsx").to_dict("records")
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
    return len(nuevas)


def simular_tenant_003(fecha: date) -> int:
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
    return len(nuevas)


def simular_tenant_004(fecha: date) -> int:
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
    return len(nuevas)


def simular_tenant_005(fecha: date) -> int:
    carpeta = RAIZ / "tenant_005"
    movimientos = pd.read_csv(carpeta / "ERP_export.csv")
    articulos = movimientos[["COD_ART", "DESC_ART"]].drop_duplicates().to_dict("records")

    volumen = random.randint(3, 8) if fecha.weekday() >= 5 else random.randint(8, 16)
    pesos = pesos_pareto(len(articulos))
    tipos_vta = ["VTA", "VTA", "vta", "Vta", "VTA"]
    tipos_dev = ["DEV", "dev", "Dev"]
    nuevas = []
    for _ in range(volumen):
        articulo = random.choices(articulos, weights=pesos, k=1)[0]
        es_devolucion = con_probabilidad(0.08)
        importe = round(random.uniform(5000, 80000), 0)
        if es_devolucion:
            importe = -importe
        elif con_probabilidad(0.01):
            importe = 0
        nuevas.append({
            "COD_ART": articulo["COD_ART"],
            "DESC_ART": quizas_vacio(articulo["DESC_ART"], p=0.02),
            "FEC_MOV": quizas_vacio(fecha.strftime("%d/%m/%Y"), p=0.015),
            "CANT": random.randint(1, 15),
            "IMPORTE": importe,
            "TIPO_MOV": random.choice(tipos_dev if es_devolucion else tipos_vta),
        })

    pd.concat([movimientos, pd.DataFrame(nuevas)], ignore_index=True).to_csv(carpeta / "ERP_export.csv", index=False)
    return len(nuevas)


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
            agregadas = SIMULADORES[tenant](fecha)
            print(f"  día +{offset} ({fecha.isoformat()}): {agregadas} filas nuevas")


if __name__ == "__main__":
    main()
