"""Generador de datos sintéticos para el laboratorio de 5 tenants.

Ver docs/11-mvp-capacidades-ejecutores.md y docs/13-plan-de-trabajo-mvp.md
(Fase 5). Volumen moderado y deliberado (decenas/cientos de filas, no
miles) — suficiente para probar relaciones, históricos, filtros y
agregaciones, sin inflar tiempo de generación/verificación sin aportar
señal arquitectónica real.

tenant_001 ("Tienda de Prueba") es el tenant real del piloto — no se
genera acá, ya existe en el servidor. Este script solo produce
tenant_002..tenant_005, cada uno con una estructura/fuente distinta a
propósito (ver docs/11 sección 12):

  tenant_002  retail, otro esquema     -> productos.xlsx, ventas.xlsx
  tenant_003  logística                -> inventario.csv, pedidos.csv
  tenant_004  servicios (sin inventario) -> clientes.csv, ventas.xlsx
  tenant_005  ERP desordenado          -> inventario.xlsx, ERP_export.csv

Corre con: python generar_datos.py
"""

import csv
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

random.seed(42)  # reproducible — correr de nuevo da los mismos datos

RAIZ = Path(__file__).parent
HOY = date(2026, 8, 11)
INICIO_HISTORIAL = HOY - timedelta(days=180)

CATEGORIAS_RETAIL = ["Bebidas", "Aseo", "Snacks", "Lácteos", "Abarrotes"]
NOMBRES_PRODUCTO = ["Gaseosa", "Jabón", "Papas", "Leche", "Arroz", "Aceite", "Galletas", "Detergente", "Café", "Azúcar", "Pasta", "Atún", "Cereal", "Yogurt", "Agua"]
MARCAS = ["A", "B", "C", "Premium", "Clásico"]
NOMBRES = ["Ana", "Carlos", "María", "Luis", "Sofía", "Jorge", "Laura", "Pedro", "Camila", "Andrés", "Valentina", "Diego", "Isabella", "Santiago", "Daniela"]
APELLIDOS = ["Gómez", "Rodríguez", "Martínez", "López", "García", "Pérez", "Sánchez", "Ramírez", "Torres", "Flórez"]


def fecha_aleatoria() -> date:
    dias = (HOY - INICIO_HISTORIAL).days
    return INICIO_HISTORIAL + timedelta(days=random.randint(0, dias))


def nombre_persona() -> str:
    return f"{random.choice(NOMBRES)} {random.choice(APELLIDOS)}"


def generar_tenant_002() -> tuple[int, int]:
    """Retail, esquema y nombres de columnas distintos a tenant_001 — para
    probar que la ingesta mapea columnas diferentes al mismo modelo,
    no solo lee siempre las mismas."""
    carpeta = RAIZ / "tenant_002"
    carpeta.mkdir(exist_ok=True)

    productos = []
    for i in range(1, 121):
        precio = round(random.uniform(2000, 45000), -2)
        productos.append({
            "SKU": f"P{i:04d}",
            "Nombre": f"{random.choice(NOMBRES_PRODUCTO)} {random.choice(MARCAS)}",
            "Categoria": random.choice(CATEGORIAS_RETAIL),
            "PrecioUnitario": precio,
            "CostoUnitario": round(precio * random.uniform(0.5, 0.75), -2),
        })

    ventas = []
    for _ in range(900):
        producto = random.choice(productos)
        cantidad = random.randint(1, 6)
        ventas.append({
            "Fecha": fecha_aleatoria().isoformat(),
            "Producto": producto["Nombre"],
            "SKU": producto["SKU"],
            "Cantidad": cantidad,
            "Total": round(cantidad * producto["PrecioUnitario"], -1),
        })

    pd.DataFrame(productos).to_excel(carpeta / "productos.xlsx", index=False)
    pd.DataFrame(ventas).to_excel(carpeta / "ventas.xlsx", index=False)
    return len(productos), len(ventas)


def generar_tenant_003() -> tuple[int, int]:
    """Logística — necesario para la acción controlada de la Fase 6
    (cambiar prioridad de un pedido)."""
    carpeta = RAIZ / "tenant_003"
    carpeta.mkdir(exist_ok=True)

    productos = [f"Repuesto-{i:03d}" for i in range(1, 61)]
    inventario = [
        {"producto": p, "cantidad_disponible": random.randint(0, 300), "ubicacion": random.choice(["Bodega Norte", "Bodega Sur", "Bodega Central"])}
        for p in productos
    ]

    pedidos = []
    for i in range(1, 501):
        pedidos.append({
            "pedido_id": f"PED-{i:05d}",
            "cliente": nombre_persona(),
            "fecha": fecha_aleatoria().isoformat(),
            "producto": random.choice(productos),
            "cantidad": random.randint(1, 20),
            "estado": random.choice(["pendiente", "en_transito", "entregado", "entregado", "entregado"]),
            "prioridad": random.choice(["normal", "normal", "normal", "alta"]),
        })

    with open(carpeta / "inventario.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["producto", "cantidad_disponible", "ubicacion"])
        writer.writeheader()
        writer.writerows(inventario)

    with open(carpeta / "pedidos.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["pedido_id", "cliente", "fecha", "producto", "cantidad", "estado", "prioridad"])
        writer.writeheader()
        writer.writerows(pedidos)

    return len(productos), len(pedidos)


def generar_tenant_004() -> tuple[int, int]:
    """Servicios — sin inventario, para probar que el sistema no asume que
    todo tenant tiene productos físicos."""
    carpeta = RAIZ / "tenant_004"
    carpeta.mkdir(exist_ok=True)

    servicios = ["Corte de cabello", "Manicure", "Masaje", "Depilación", "Tinte", "Peinado", "Tratamiento capilar"]

    clientes = []
    for i in range(1, 201):
        clientes.append({
            "cliente_id": f"C{i:04d}",
            "nombre": nombre_persona(),
            "telefono": f"3{random.randint(100000000, 199999999)}",
            "fecha_registro": (INICIO_HISTORIAL - timedelta(days=random.randint(0, 365))).isoformat(),
        })

    ventas = []
    for _ in range(700):
        cliente = random.choice(clientes)
        ventas.append({
            "Fecha": fecha_aleatoria().isoformat(),
            "Cliente": cliente["nombre"],
            "ClienteID": cliente["cliente_id"],
            "Servicio": random.choice(servicios),
            "Valor": round(random.uniform(15000, 120000), -3),
        })

    pd.DataFrame(ventas).to_excel(carpeta / "ventas.xlsx", index=False)
    with open(carpeta / "clientes.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["cliente_id", "nombre", "telefono", "fecha_registro"])
        writer.writeheader()
        writer.writerows(clientes)

    return len(clientes), len(ventas)


def generar_tenant_005() -> tuple[int, int]:
    """Export de ERP desordenado — columnas crudas y abreviadas, fecha en
    formato distinto a propósito, para probar normalización pesada en la
    ingesta (ver docs/13 Fase 5)."""
    carpeta = RAIZ / "tenant_005"
    carpeta.mkdir(exist_ok=True)

    articulos = [f"ART{i:04d}" for i in range(1, 91)]
    descripciones = {a: f"{random.choice(NOMBRES_PRODUCTO).upper()} {random.choice(MARCAS)}" for a in articulos}

    inventario = [
        {"Articulo": a, "Stock": random.randint(0, 500), "Deposito": random.choice(["D1", "D2"])}
        for a in articulos
    ]

    movimientos = []
    for _ in range(600):
        articulo = random.choice(articulos)
        movimientos.append({
            "COD_ART": articulo,
            "DESC_ART": descripciones[articulo],
            "FEC_MOV": fecha_aleatoria().strftime("%d/%m/%Y"),  # DD/MM/AAAA, distinto al ISO de los otros tenants
            "CANT": random.randint(1, 15),
            "IMPORTE": round(random.uniform(5000, 80000), 0),
            "TIPO_MOV": random.choice(["VTA", "VTA", "VTA", "DEV"]),
        })

    pd.DataFrame(inventario).to_excel(carpeta / "inventario.xlsx", index=False)
    with open(carpeta / "ERP_export.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["COD_ART", "DESC_ART", "FEC_MOV", "CANT", "IMPORTE", "TIPO_MOV"])
        writer.writeheader()
        writer.writerows(movimientos)

    return len(articulos), len(movimientos)


if __name__ == "__main__":
    resultados = {
        "tenant_002 (retail, otro esquema)": generar_tenant_002(),
        "tenant_003 (logística)": generar_tenant_003(),
        "tenant_004 (servicios)": generar_tenant_004(),
        "tenant_005 (ERP desordenado)": generar_tenant_005(),
    }
    print("Datos sintéticos generados en laboratorio-tenants/:")
    for tenant, (entidades, eventos) in resultados.items():
        print(f"  {tenant}: {entidades} entidades, {eventos} eventos/movimientos")
