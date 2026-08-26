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

Cada uno también tiene la forma de un negocio real, no ruido uniforme:
pocos productos/servicios concentran la mayoría de las ventas (curva de
Pareto), hay días más fuertes que otros según el rubro, y aparecen los
huecos/errores de captura típicos de digitación manual (campos vacíos,
mismo producto tipeado dos veces distinto, devoluciones, pedidos
cancelados). tenant_005 además tiene las inconsistencias de un ERP
exportado sin limpiar (mayúsculas mezcladas, importes en cero o
negativos, código sin descripción) — es el caso a propósito más sucio
de los cuatro. Ver `datos_comunes.py` para las funciones que generan
este tipo de "ruido real".

Corre con: python generar_datos.py
"""

import csv
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from datos_comunes import (
    MARCAS,
    NOMBRES_PRODUCTO,
    SERVICIOS,
    con_probabilidad,
    fecha_con_pico,
    nombre_persona,
    pesos_pareto,
    quizas_vacio,
    variar_texto,
)

random.seed(42)  # mismo patrón/distribución cada corrida — lo que cambia entre corridas es HOY (sigue al calendario real), no el "ruido"

RAIZ = Path(__file__).parent
HOY = date.today()
INICIO_HISTORIAL = HOY - timedelta(days=365)

CATEGORIAS_RETAIL = ["Bebidas", "Aseo", "Snacks", "Lácteos", "Abarrotes"]


def generar_tenant_002() -> tuple[int, int]:
    """Retail, esquema y nombres de columnas distintos a tenant_001 — para
    probar que la ingesta mapea columnas diferentes al mismo modelo, no
    solo lee siempre las mismas. Pico de ventas el fin de semana (sábado
    y domingo), como cualquier tienda de barrio."""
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

    pesos = pesos_pareto(len(productos))
    ventas = []
    for _ in range(7000):
        producto = random.choices(productos, weights=pesos, k=1)[0]
        es_devolucion = con_probabilidad(0.015)
        cantidad = -random.randint(1, 3) if es_devolucion else random.randint(1, 6)
        ventas.append({
            "Fecha": fecha_con_pico(INICIO_HISTORIAL, HOY, dias_pico={5, 6}).isoformat(),
            "Producto": quizas_vacio(variar_texto(producto["Nombre"]), p=0.01),
            "SKU": quizas_vacio(producto["SKU"], p=0.015),
            "Cantidad": cantidad,
            "Total": round(cantidad * producto["PrecioUnitario"], -1),
        })

    # La tabla real de productos va en la segunda hoja, no la primera —
    # como el Excel real de un dueño de tienda, donde la primera pestaña
    # suele ser una nota suelta y la tabla queda en "Hoja2" sin que nadie
    # se moleste en reordenarla. Expone que ingesta.py hoy lee siempre la
    # hoja 0 sin preguntar si hay más.
    notas = pd.DataFrame({
        "Nota": [
            "pedir mas gaseosa para el finde",
            "recordar pagar arriendo",
            "",
            "Miguel debe $45.000 (anotado 12/07)",
        ]
    })
    with pd.ExcelWriter(carpeta / "productos.xlsx") as writer:
        notas.to_excel(writer, sheet_name="Hoja1", index=False, header=False)
        pd.DataFrame(productos).to_excel(writer, sheet_name="Hoja2", index=False)
    pd.DataFrame(ventas).to_excel(carpeta / "ventas.xlsx", index=False)
    return len(productos), len(ventas)


def generar_tenant_003() -> tuple[int, int]:
    """Logística — necesario para la acción controlada de la Fase 6
    (cambiar prioridad de un pedido). Entre semana se mueve más que el
    fin de semana (operación de bodega/transporte, no retail), y los
    pedidos grandes tienen más chance de terminar en prioridad alta —
    como pasaría en la operación real."""
    carpeta = RAIZ / "tenant_003"
    carpeta.mkdir(exist_ok=True)

    productos = [f"Repuesto-{i:03d}" for i in range(1, 61)]
    inventario = [
        {"producto": p, "cantidad_disponible": random.randint(0, 300), "ubicacion": random.choice(["Bodega Norte", "Bodega Sur", "Bodega Central"])}
        for p in productos
    ]

    pesos = pesos_pareto(len(productos))
    pedidos = []
    for i in range(1, 4001):
        producto = random.choices(productos, weights=pesos, k=1)[0]
        cantidad = random.randint(1, 20)
        cancelado = con_probabilidad(0.05)
        estado = "cancelado" if cancelado else random.choice(["pendiente", "en_transito", "entregado", "entregado", "entregado"])
        prioridad_alta = cantidad > 14 and con_probabilidad(0.6)
        pedidos.append({
            "pedido_id": f"PED-{i:05d}",
            "cliente": quizas_vacio(nombre_persona(), p=0.03),
            "fecha": fecha_con_pico(INICIO_HISTORIAL, HOY, dias_pico={0, 1, 2, 3, 4}).isoformat(),
            "producto": producto,
            "cantidad": cantidad,
            "estado": estado,
            "prioridad": "alta" if prioridad_alta else "normal",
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
    todo tenant tiene productos físicos. Pico viernes/sábado (agenda de
    spa real), con su porcentaje normal de cancelaciones e inasistencias,
    y algunos clientes duplicados por quedar registrados dos veces con
    el nombre levemente distinto (pasa siempre en recepción)."""
    carpeta = RAIZ / "tenant_004"
    carpeta.mkdir(exist_ok=True)

    clientes = []
    for i in range(1, 351):
        clientes.append({
            "cliente_id": f"C{i:04d}",
            "nombre": nombre_persona(),
            "telefono": quizas_vacio(f"3{random.randint(100000000, 199999999)}", p=0.03),
            "fecha_registro": (INICIO_HISTORIAL - timedelta(days=random.randint(0, 365))).isoformat(),
        })
    # ~2% de clientes duplicados: misma persona, otro cliente_id, nombre
    # levemente distinto — el típico registro repetido en recepción.
    for _ in range(7):
        original = random.choice(clientes[:344])
        clientes.append({
            "cliente_id": f"C{len(clientes) + 1:04d}",
            "nombre": variar_texto(original["nombre"], p=1.0),
            "telefono": original["telefono"],
            "fecha_registro": HOY.isoformat(),
        })

    pesos = pesos_pareto(len(SERVICIOS))
    ventas = []
    for _ in range(5000):
        cliente = random.choice(clientes)
        estado = random.choices(["completado", "cancelado", "no_show"], weights=[0.88, 0.08, 0.04], k=1)[0]
        ventas.append({
            "Fecha": fecha_con_pico(INICIO_HISTORIAL, HOY, dias_pico={4, 5}).isoformat(),
            "Cliente": cliente["nombre"],
            "ClienteID": cliente["cliente_id"],
            "Servicio": random.choices(SERVICIOS, weights=pesos, k=1)[0],
            "Valor": round(random.uniform(15000, 120000), -3) if estado != "no_show" else 0,
            "Estado": estado,
        })

    pd.DataFrame(ventas).to_excel(carpeta / "ventas.xlsx", index=False)
    with open(carpeta / "clientes.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["cliente_id", "nombre", "telefono", "fecha_registro"])
        writer.writeheader()
        writer.writerows(clientes)

    return len(clientes), len(ventas)


def generar_tenant_005() -> tuple[int, int]:
    """Export de ERP desordenado — a propósito el más sucio de los 4: no
    solo columnas abreviadas y fecha en otro formato, sino los problemas
    reales de un export sin limpiar (mayúsculas mezcladas en el tipo de
    movimiento, importes en cero o negativos sin explicación, artículos
    sin descripción, filas con fecha en blanco). Para probar normalización
    pesada en la ingesta (ver docs/13 Fase 5).

    Esta corrida es la CARGA INICIAL (el volcado histórico completo que
    alguien saca una sola vez al arrancar el piloto) — el archivo queda
    con la fecha de esta corrida en el nombre. Los cortes siguientes
    (cada ~15 días, ver `simular_dia.py`) llegan como archivos nuevos y
    separados, no como filas agregadas a este mismo archivo: un ERP viejo
    de escritorio no sabe traer "solo lo nuevo desde la última vez", así
    que cada corte es un export manual con su propio nombre."""
    carpeta = RAIZ / "tenant_005"
    carpeta.mkdir(exist_ok=True)

    articulos = [f"ART{i:04d}" for i in range(1, 91)]
    descripciones = {a: f"{random.choice(NOMBRES_PRODUCTO).upper()} {random.choice(MARCAS)}" for a in articulos}

    inventario = [
        {"Articulo": a, "Stock": random.randint(0, 500), "Deposito": random.choice(["D1", "D2"])}
        for a in articulos
    ]

    pesos = pesos_pareto(len(articulos))
    tipos_vta = ["VTA", "VTA", "vta", "Vta", "VTA"]
    tipos_dev = ["DEV", "dev", "Dev"]
    movimientos = []
    for _ in range(5000):
        articulo = random.choices(articulos, weights=pesos, k=1)[0]
        es_devolucion = con_probabilidad(0.08)
        importe = round(random.uniform(5000, 80000), 0)
        if es_devolucion:
            importe = -importe
        elif con_probabilidad(0.01):
            importe = 0  # movimiento cargado sin importe, pasa en exports reales
        movimientos.append({
            "COD_ART": articulo,
            "DESC_ART": quizas_vacio(descripciones[articulo], p=0.02),
            "FEC_MOV": quizas_vacio(fecha_con_pico(INICIO_HISTORIAL, HOY, dias_pico={0, 1, 2, 3, 4}).strftime("%d/%m/%Y"), p=0.015),
            "CANT": random.randint(1, 15),
            "IMPORTE": importe,
            "TIPO_MOV": random.choice(tipos_dev if es_devolucion else tipos_vta),
        })

    pd.DataFrame(inventario).to_excel(carpeta / "inventario.xlsx", index=False)
    with open(carpeta / f"ERP_export_carga_inicial_{HOY.isoformat()}.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["COD_ART", "DESC_ART", "FEC_MOV", "CANT", "IMPORTE", "TIPO_MOV"])
        writer.writeheader()
        writer.writerows(movimientos)
    (carpeta / ".ultimo_corte").write_text(HOY.isoformat())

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

    # Deja marcado HOY como "último día cubierto" — así sincronizar_diario.py
    # arranca el desatraso justo al día siguiente de esta carga inicial, sin
    # hueco ni superposición con el historial recién generado.
    (RAIZ / ".ultima_ejecucion").write_text(HOY.isoformat())
    print(f"\n.ultima_ejecucion = {HOY.isoformat()}")
