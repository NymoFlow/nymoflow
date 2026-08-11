"""Simula la llegada de datos nuevos día a día, para cada tenant de
laboratorio — comprime N días de evolución en una sola corrida.

Ver docs/13-plan-de-trabajo-mvp.md Fase 6. No reemplaza generar_datos.py
(esa es la carga inicial, una sola vez) — este script se corre después,
tantas veces como "días" se quieran simular, y cada corrida AGREGA filas
nuevas a los archivos que ya existen (ventas/pedidos/movimientos nuevos),
nunca borra ni reescribe lo anterior.

Uso:
    python simular_dia.py --tenant tenant_002               # simula 1 día
    python simular_dia.py --tenant tenant_003 --dias 5       # simula 5 días seguidos
    python simular_dia.py --todos --dias 3                   # los 4 tenants, 3 días cada uno

Cada corrida imprime un resumen de qué se agregó (para poder ver "qué
cambió" entre un día y el siguiente, tal como se pidió en el diseño).
"""

import argparse
import csv
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).parent

NOMBRES_PRODUCTO = ["Gaseosa", "Jabón", "Papas", "Leche", "Arroz", "Aceite", "Galletas", "Detergente", "Café", "Azúcar", "Pasta", "Atún", "Cereal", "Yogurt", "Agua"]
MARCAS = ["A", "B", "C", "Premium", "Clásico"]
NOMBRES = ["Ana", "Carlos", "María", "Luis", "Sofía", "Jorge", "Laura", "Pedro", "Camila", "Andrés"]
APELLIDOS = ["Gómez", "Rodríguez", "Martínez", "López", "García", "Pérez"]
SERVICIOS = ["Corte de cabello", "Manicure", "Masaje", "Depilación", "Tinte", "Peinado"]


def dia_simulado(offset: int) -> str:
    return (date.today() + timedelta(days=offset)).isoformat()


def simular_tenant_002(offset: int) -> int:
    carpeta = RAIZ / "tenant_002"
    productos = pd.read_excel(carpeta / "productos.xlsx").to_dict("records")
    ventas = pd.read_excel(carpeta / "ventas.xlsx")

    nuevas = []
    for _ in range(random.randint(8, 20)):
        producto = random.choice(productos)
        cantidad = random.randint(1, 6)
        nuevas.append({
            "Fecha": dia_simulado(offset), "Producto": producto["Nombre"], "SKU": producto["SKU"],
            "Cantidad": cantidad, "Total": round(cantidad * producto["PrecioUnitario"], -1),
        })

    pd.concat([ventas, pd.DataFrame(nuevas)], ignore_index=True).to_excel(carpeta / "ventas.xlsx", index=False)
    return len(nuevas)


def simular_tenant_003(offset: int) -> int:
    carpeta = RAIZ / "tenant_003"
    pedidos = pd.read_csv(carpeta / "pedidos.csv")
    productos = pedidos["producto"].unique().tolist()
    siguiente_id = len(pedidos) + 1

    nuevas = []
    for i in range(random.randint(5, 15)):
        nuevas.append({
            "pedido_id": f"PED-{siguiente_id + i:05d}",
            "cliente": f"{random.choice(NOMBRES)} {random.choice(APELLIDOS)}",
            "fecha": dia_simulado(offset),
            "producto": random.choice(productos),
            "cantidad": random.randint(1, 20),
            "estado": random.choice(["pendiente", "en_transito"]),  # los nuevos siempre arrancan sin entregar
            "prioridad": random.choice(["normal", "normal", "normal", "alta"]),
        })

    pd.concat([pedidos, pd.DataFrame(nuevas)], ignore_index=True).to_csv(carpeta / "pedidos.csv", index=False)
    return len(nuevas)


def simular_tenant_004(offset: int) -> int:
    carpeta = RAIZ / "tenant_004"
    clientes = pd.read_csv(carpeta / "clientes.csv").to_dict("records")
    ventas = pd.read_excel(carpeta / "ventas.xlsx")

    nuevas = []
    for _ in range(random.randint(6, 16)):
        cliente = random.choice(clientes)
        nuevas.append({
            "Fecha": dia_simulado(offset), "Cliente": cliente["nombre"], "ClienteID": cliente["cliente_id"],
            "Servicio": random.choice(SERVICIOS), "Valor": round(random.uniform(15000, 120000), -3),
        })

    pd.concat([ventas, pd.DataFrame(nuevas)], ignore_index=True).to_excel(carpeta / "ventas.xlsx", index=False)
    return len(nuevas)


def simular_tenant_005(offset: int) -> int:
    carpeta = RAIZ / "tenant_005"
    movimientos = pd.read_csv(carpeta / "ERP_export.csv")
    articulos = movimientos[["COD_ART", "DESC_ART"]].drop_duplicates().to_dict("records")

    nuevas = []
    for _ in range(random.randint(6, 15)):
        articulo = random.choice(articulos)
        nuevas.append({
            "COD_ART": articulo["COD_ART"], "DESC_ART": articulo["DESC_ART"],
            "FEC_MOV": (date.today() + timedelta(days=offset)).strftime("%d/%m/%Y"),
            "CANT": random.randint(1, 15), "IMPORTE": round(random.uniform(5000, 80000), 0),
            "TIPO_MOV": random.choice(["VTA", "VTA", "VTA", "DEV"]),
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
        for dia in range(1, args.dias + 1):
            agregadas = SIMULADORES[tenant](offset=dia)
            print(f"  día +{dia} ({dia_simulado(dia)}): {agregadas} filas nuevas")


if __name__ == "__main__":
    main()
