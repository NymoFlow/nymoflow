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

  tenant_002  retail, otro esquema      -> productos.xlsx (2 hojas), ventas.xlsx
  tenant_003  logística                 -> inventario.csv, pedidos.csv
  tenant_004  servicios (sin inventario) -> clientes.csv, ventas.xlsx, notas_agenda.txt
  tenant_005  ERP desordenado           -> inventario.xlsx, ERP_export_*.csv, facturas_compra/*.pdf

No todo es CSV/Excel a propósito: `notas_agenda.txt` (tenant_004) es texto
libre sin columnas, y `facturas_compra/*.pdf` (tenant_005) son facturas de
proveedor en PDF, cada una con su propio formato — ninguno de los dos
formatos tiene un parser en `ingesta.py` hoy, y ese es el punto.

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

    _generar_notas_agenda_tenant_004(carpeta, clientes)
    return len(clientes), len(ventas)


def _generar_notas_agenda_tenant_004(carpeta: Path, clientes: list[dict]) -> None:
    """No todo en un negocio real es una tabla — antes de que alguien
    transcriba la semana al Excel, la agenda vive en notas sueltas
    (cuaderno o WhatsApp de la recepcionista). Este .txt es exactamente
    eso: texto libre, sin columnas, que `ingesta.py` no tiene forma de
    leer hoy (no es CSV ni Excel) — un caso real, no un adorno."""
    dias_semana = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado"]
    horas = ["9am", "10am", "10:30", "11am", "2pm", "3pm", "4:30", "5pm"]
    notas_sueltas = [
        "recordar comprar shampoo",
        "confirmar telefono, no contesta",
        "pidio que la llamemos mañana",
        "trajo su propio tinte",
        "",
        "reprogramar para la otra semana",
    ]

    lineas = ["AGENDA - semana (notas sueltas, pasar al excel el lunes)\n"]
    for dia in dias_semana:
        lineas.append(f"\n{dia}\n")
        for _ in range(random.randint(2, 5)):
            cliente = random.choice(clientes)
            hora = random.choice(horas)
            servicio = random.choice(["corte", "manicure", "masaje", "tinte", "depilacion", "peinado"])
            estado = random.choices(["", "CANCELO", "reprogramar"], weights=[0.85, 0.1, 0.05], k=1)[0]
            nota_extra = random.choice(notas_sueltas) if con_probabilidad(0.3) else ""
            partes = [f"- {cliente['nombre'].strip()} {servicio} {hora}"]
            if estado:
                partes.append(estado)
            if nota_extra:
                partes.append(f"({nota_extra})")
            lineas.append(" ".join(partes) + "\n")

    with open(carpeta / "notas_agenda.txt", "w", encoding="utf-8") as f:
        f.writelines(lineas)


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

    _generar_facturas_compra_tenant_005(carpeta, articulos, descripciones)
    return len(articulos), len(movimientos)


PROVEEDORES_TENANT_005 = [
    {"nombre": "Distribuidora del Valle S.A.S.", "nit": "900.123.456-7", "encabezado": "FACTURA DE VENTA No.", "col_desc": "DESCRIPCION", "col_cant": "CANT", "col_vunit": "VR. UNITARIO", "col_vtotal": "VR. TOTAL", "etiqueta_total": "TOTAL A PAGAR"},
    {"nombre": "Comercial Andina Ltda.", "nit": "800.987.654-3", "encabezado": "Factura No:", "col_desc": "Descripcion articulo", "col_cant": "Cant.", "col_vunit": "Valor unit", "col_vtotal": "Valor total", "etiqueta_total": "TOTAL"},
    {"nombre": "Suministros JR", "nit": "1.098.765.432", "encabezado": "Fact. de Venta #", "col_desc": "Item", "col_cant": "Cantidad", "col_vunit": "P. Unit", "col_vtotal": "Subtotal", "etiqueta_total": "Total factura"},
]


def _generar_facturas_compra_tenant_005(carpeta: Path, articulos: list[str], descripciones: dict[str, str]) -> int:
    """Facturas de COMPRA que la comercializadora recibe de sus propios
    proveedores — un flujo de datos separado del ERP_export (que es de
    SUS ventas propias). Cada proveedor usa su propio formato de factura
    (ni una hoja de cálculo, ni columnas consistentes entre sí) — este es
    justo el caso que `docs/taller-pdf-a-tabla.md` vende comercialmente
    (15-30 facturas PDF/semana), y que `ingesta.py` hoy no sabe leer en
    absoluto (no tiene ningún parser de PDF)."""
    from fpdf import FPDF

    carpeta_facturas = carpeta / "facturas_compra"
    carpeta_facturas.mkdir(exist_ok=True)

    total_facturas = 0
    for _ in range(8):
        proveedor = random.choice(PROVEEDORES_TENANT_005)
        fecha_factura = fecha_con_pico(INICIO_HISTORIAL, HOY, dias_pico={0, 1, 2, 3, 4})
        numero_factura = random.randint(10000, 99999)

        pdf = FPDF()
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 14)
        pdf.cell(0, 10, proveedor["nombre"], new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 10)
        pdf.cell(0, 6, f"NIT {proveedor['nit']}", new_x="LMARGIN", new_y="NEXT")
        pdf.cell(0, 6, f"{proveedor['encabezado']} {numero_factura}", new_x="LMARGIN", new_y="NEXT")
        pdf.cell(0, 6, f"Fecha: {fecha_factura.strftime('%d/%m/%Y')}", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(4)

        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(30, 7, "CODIGO", border=1)
        pdf.cell(70, 7, proveedor["col_desc"], border=1)
        pdf.cell(25, 7, proveedor["col_cant"], border=1)
        pdf.cell(30, 7, proveedor["col_vunit"], border=1)
        pdf.cell(30, 7, proveedor["col_vtotal"], border=1, new_x="LMARGIN", new_y="NEXT")

        pdf.set_font("Helvetica", "", 9)
        total_factura = 0
        for _ in range(random.randint(3, 8)):
            articulo = random.choice(articulos)
            cantidad = random.randint(5, 50)
            precio_unitario = round(random.uniform(4000, 60000), -2)
            subtotal = cantidad * precio_unitario
            total_factura += subtotal
            pdf.cell(30, 6, articulo, border=1)
            pdf.cell(70, 6, descripciones[articulo], border=1)
            pdf.cell(25, 6, str(cantidad), border=1)
            pdf.cell(30, 6, f"{precio_unitario:,.0f}", border=1)
            pdf.cell(30, 6, f"{subtotal:,.0f}", border=1, new_x="LMARGIN", new_y="NEXT")

        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 7, f"{proveedor['etiqueta_total']}: $ {total_factura:,.0f}")

        slug = proveedor["nombre"].split()[0].lower().strip(".")
        pdf.output(str(carpeta_facturas / f"factura_{slug}_{fecha_factura.isoformat()}_{numero_factura}.pdf"))
        total_facturas += 1

    return total_facturas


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
