"""Adaptador: Northwind (parte distribuidora) -> tenant_005 (Comercializadora San José).

Northwind es el modelo canónico de una distribuidora mayorista (Products,
Suppliers, Categories). Este script arma el esquema completo de tenant_005:

- `inventario.xlsx` — catálogo limpio (columnas Articulo/Stock/Deposito),
  desde products + reglas de depósito por categoría
- `ERP_export_carga_inicial_<fecha>.csv` — export "sucio" (COD_ART, DESC_ART,
  FEC_MOV DD/MM/AAAA, CANT, IMPORTE, TIPO_MOV mayúsculas mezcladas), tal
  como saldría de un ERP viejo — datos reales de order_details
- `facturas_compra/*.pdf` — 8 facturas de proveedores reales (Suppliers de
  Northwind), formato distinto entre proveedores (comercial/
  distribuidora/suministros) para exponer el hueco de PDF-a-tabla

**Uso legítimo del mismo dataset base que tenant_003**: Northwind cubre
tanto logística (Orders/Shipping) como distribución (Products/Suppliers).
Cada tenant ve una "vista" distinta del negocio, no un dato distinto —
igual que en un ERP real donde varias áreas leen el mismo maestro.
"""

import random
import unicodedata
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from fpdf import FPDF

random.seed(2026)

CARPETA = Path(__file__).parent / "northwind"
DESTINO = Path(__file__).parent.parent / "tenant_005"
USD_A_COP = 4000
HOY = date(2026, 9, 4)


# 3 proveedores del negocio -> mapeados a 3 categorías de Northwind
PROVEEDORES = {
    "comercial": [1, 5],   # Beverages, Grains/Cereals
    "distribuidora": [2, 4, 8],  # Condiments, Dairy, Seafood
    "suministros": [3, 6, 7],   # Confections, Meat, Produce
}


def _quitar_tildes(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))


def _fecha_ddmmaaaa(f: date) -> str:
    return f.strftime("%d/%m/%Y")


def _tipo_mov() -> str:
    """El TIPO_MOV real del ERP viene con mayúsculas mezcladas por
    inconsistencias de captura -- lo replico tal cual."""
    return random.choice(["vta", "VTA", "Vta"])


def main() -> None:
    print("Leyendo Northwind...")
    products = pd.read_csv(CARPETA / "products.csv")
    suppliers = pd.read_csv(CARPETA / "suppliers.csv")
    categories = pd.read_csv(CARPETA / "categories.csv")
    orders = pd.read_csv(CARPETA / "orders.csv")
    details = pd.read_csv(CARPETA / "order_details.csv")

    mapa_categoria = dict(zip(categories["categoryID"], categories["categoryName"]))
    mapa_proveedor = dict(zip(suppliers["supplierID"], suppliers["companyName"]))

    # 1. inventario.xlsx — 90 filas del catálogo con las columnas exactas
    #    del laboratorio (Articulo, Stock, Deposito). Uso `productName`
    #    para el nombre del producto y roto por categoría para los depósitos.
    inv_filas = []
    for i, prod in products.iterrows():
        cod = f"ART{i + 1:04d}"
        stock = int(prod["unitsInStock"]) if prod["unitsInStock"] > 0 else random.randint(5, 50)
        deposito = f"D{(prod['categoryID'] % 3) + 1}"
        inv_filas.append({
            "Articulo": cod,
            "Stock": stock,
            "Deposito": deposito,
        })
    inventario = pd.DataFrame(inv_filas)
    ruta_inv = DESTINO / "inventario.xlsx"
    inventario.to_excel(ruta_inv, index=False)
    print(f"  Escrito {ruta_inv} ({len(inventario)} artículos)")

    # 2. ERP_export_carga_inicial_<fecha>.csv — versión "sucia" con las
    #    columnas exactas del laboratorio, datos reales de Northwind
    #    order_details, con remapeo de fecha a los últimos 365 días.
    mapa_cod = {row["productID"]: f"ART{i + 1:04d}" for i, row in products.reset_index(drop=True).iterrows()}
    mapa_nombre = dict(zip(products["productID"], products["productName"]))

    fecha_min_orig = pd.Timestamp("1996-07-04")
    fecha_max_orig = pd.Timestamp("1998-05-06")
    inicio_dest = HOY - timedelta(days=365)

    detalles_full = details.merge(orders[["orderID", "orderDate"]], on="orderID")
    detalles_full["fecha_remapeada"] = detalles_full["orderDate"].apply(
        lambda t: inicio_dest + timedelta(days=int(
            max(0.0, min(1.0, (pd.Timestamp(t) - fecha_min_orig).days / (fecha_max_orig - fecha_min_orig).days)) * 365
        ))
    )

    erp_filas = []
    for _, row in detalles_full.iterrows():
        # importes en cero o negativos ocasionales (el ERP viejo mete estas líneas
        # sin explicación -- 2% de las filas, mismo criterio de "ruido real")
        precio = row["unitPrice"] * row["quantity"] * USD_A_COP
        if random.random() < 0.02:
            precio = random.choice([0, -precio])

        nombre = mapa_nombre.get(row["productID"], "?")
        # A veces con tilde, a veces sin (variación real del catálogo)
        if random.random() < 0.3:
            nombre = _quitar_tildes(nombre)

        erp_filas.append({
            "COD_ART": mapa_cod.get(row["productID"], "ART????"),
            "DESC_ART": nombre.upper() if random.random() < 0.4 else nombre,
            "FEC_MOV": _fecha_ddmmaaaa(row["fecha_remapeada"].date() if hasattr(row["fecha_remapeada"], "date") else row["fecha_remapeada"]),
            "CANT": int(row["quantity"]),
            "IMPORTE": float(precio),
            "TIPO_MOV": _tipo_mov(),
        })

    erp = pd.DataFrame(erp_filas)
    # Borrar los ERP viejos antes de escribir el nuevo (el laboratorio
    # espera un archivo por corte, y "carga_inicial_<fecha>" es la primera)
    for viejo in DESTINO.glob("ERP_export_*.csv"):
        viejo.unlink()
    ruta_erp = DESTINO / f"ERP_export_carga_inicial_{HOY.isoformat()}.csv"
    erp.to_csv(ruta_erp, index=False)
    print(f"  Escrito {ruta_erp} ({len(erp)} movimientos)")

    # Actualizar .ultimo_corte
    (DESTINO / ".ultimo_corte").write_text(HOY.isoformat())

    # 3. facturas_compra/*.pdf — 8 facturas de 3 proveedores reales de
    #    Northwind. Formato distinto por proveedor (comercial/distribuidora/
    #    suministros) para exponer el hueco de PDF-a-tabla.
    dir_facturas = DESTINO / "facturas_compra"
    for viejo in dir_facturas.glob("*.pdf"):
        viejo.unlink()

    facturas_a_generar = [
        ("comercial", date(2025, 11, 27), 46509),
        ("comercial", date(2026, 1, 8), 69638),
        ("comercial", date(2026, 6, 3), 31643),
        ("distribuidora", date(2025, 12, 19), 18392),
        ("distribuidora", date(2026, 5, 29), 27342),
        ("distribuidora", date(2026, 7, 13), 30969),
        ("suministros", date(2025, 10, 19), 49117),
        ("suministros", date(2026, 4, 17), 28726),
    ]

    for tipo_prov, fecha_fac, num in facturas_a_generar:
        _generar_factura_pdf(tipo_prov, fecha_fac, num, products, suppliers,
                             mapa_categoria, mapa_proveedor, mapa_cod, dir_facturas)
    print(f"  Escritas {len(facturas_a_generar)} facturas PDF en {dir_facturas}")

    print("\nResumen tenant_005:")
    print(f"  Categorías en inventario: {inventario['Deposito'].value_counts().to_dict()}")
    print(f"  ERP: {len(erp)} filas, {(erp['IMPORTE'] <= 0).sum()} con importe <= 0")
    print(f"  TIPO_MOV: {erp['TIPO_MOV'].value_counts().to_dict()}")


def _generar_factura_pdf(tipo_prov, fecha_fac, num, products, suppliers,
                          mapa_categoria, mapa_proveedor, mapa_cod, dir_facturas):
    """Genera un PDF de factura con el formato característico de cada tipo
    de proveedor -- los 3 formatos son deliberadamente distintos entre sí
    para exponer que no hay un parser único de facturas PDF."""
    cat_ids = PROVEEDORES[tipo_prov]
    prods_del_prov = products[products["categoryID"].isin(cat_ids)]
    # Elegir 3-8 items al azar
    items = prods_del_prov.sample(min(random.randint(3, 8), len(prods_del_prov)), random_state=num)

    # Escoger un proveedor real de Northwind que provea alguna de estas categorías
    sup_id = int(items.iloc[0]["supplierID"])
    nombre_proveedor = mapa_proveedor.get(sup_id, "Proveedor Desconocido")
    fila_prov = suppliers[suppliers["supplierID"] == sup_id].iloc[0]

    pdf = FPDF()
    pdf.add_page()

    if tipo_prov == "comercial":
        # Formato "comercial": encabezado grande, tabla simple, subtotal + total
        pdf.set_font("Helvetica", "B", 16)
        pdf.cell(0, 10, nombre_proveedor, ln=True)
        pdf.set_font("Helvetica", "", 10)
        pdf.cell(0, 6, f"{fila_prov['address']}, {fila_prov['city']}, {fila_prov['country']}", ln=True)
        pdf.cell(0, 6, f"Tel: {fila_prov['phone']}", ln=True)
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, f"FACTURA COMERCIAL No. {num}", ln=True)
        pdf.set_font("Helvetica", "", 10)
        pdf.cell(0, 6, f"Fecha: {fecha_fac.strftime('%d/%m/%Y')}", ln=True)
        pdf.ln(4)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(30, 7, "Codigo", border=1)
        pdf.cell(90, 7, "Descripcion", border=1)
        pdf.cell(20, 7, "Cant", border=1, align="R")
        pdf.cell(30, 7, "Total", border=1, align="R", ln=True)
        pdf.set_font("Helvetica", "", 9)
        subtotal = 0
        for _, item in items.iterrows():
            cant = random.randint(5, 40)
            precio = int(item["unitPrice"] * cant * USD_A_COP)
            subtotal += precio
            pdf.cell(30, 6, mapa_cod.get(item["productID"], "-"), border=1)
            pdf.cell(90, 6, _quitar_tildes(str(item["productName"])), border=1)
            pdf.cell(20, 6, str(cant), border=1, align="R")
            pdf.cell(30, 6, f"${precio:,}", border=1, align="R", ln=True)
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(140, 8, "TOTAL", align="R")
        pdf.cell(30, 8, f"${subtotal:,}", align="R", ln=True)

    elif tipo_prov == "distribuidora":
        # Formato "distribuidora": encabezado con logo textual, dos columnas
        # (emisor/receptor), tabla con más columnas (unidad, precio_unit, iva)
        pdf.set_font("Helvetica", "B", 18)
        pdf.cell(0, 10, f"[{_quitar_tildes(nombre_proveedor).upper()}]", ln=True, align="C")
        pdf.set_font("Helvetica", "I", 10)
        pdf.cell(0, 6, "Distribucion mayorista - envios a nivel nacional", ln=True, align="C")
        pdf.ln(4)
        pdf.set_font("Helvetica", "", 10)
        pdf.cell(90, 6, f"Emisor: {_quitar_tildes(nombre_proveedor)}", border=1)
        pdf.cell(90, 6, "Receptor: COMERCIALIZADORA SAN JOSE", border=1, ln=True)
        pdf.cell(90, 6, f"Direccion: {fila_prov['address']}", border=1)
        pdf.cell(90, 6, "NIT: 900123456-7", border=1, ln=True)
        pdf.ln(4)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 7, f"FACTURA DE VENTA {num}   /   {fecha_fac.strftime('%d-%m-%Y')}", ln=True)
        pdf.ln(2)
        pdf.set_font("Helvetica", "B", 9)
        for h, w in [("Ref", 20), ("Producto", 70), ("Und", 15), ("Cant", 15), ("Precio Und", 25), ("IVA", 15), ("Total", 25)]:
            pdf.cell(w, 6, h, border=1, align="C")
        pdf.ln()
        pdf.set_font("Helvetica", "", 8)
        for _, item in items.iterrows():
            cant = random.randint(10, 60)
            precio_und = int(item["unitPrice"] * USD_A_COP)
            iva = int(precio_und * cant * 0.19)
            total = precio_und * cant + iva
            for texto, w, align in [
                (mapa_cod.get(item["productID"], "-"), 20, "L"),
                (_quitar_tildes(str(item["productName"])), 70, "L"),
                (str(item["quantityPerUnit"]).split(" ")[-1][:5], 15, "L"),
                (str(cant), 15, "R"),
                (f"${precio_und:,}", 25, "R"),
                (f"${iva:,}", 15, "R"),
                (f"${total:,}", 25, "R"),
            ]:
                pdf.cell(w, 5, texto, border=1, align=align)
            pdf.ln()

    else:  # suministros
        # Formato "suministros": todo en dos columnas, sin tabla clara,
        # más rústico -- el caso "peor" de PDF a tabla
        pdf.set_font("Times", "B", 14)
        pdf.cell(0, 10, "SUMINISTROS INDUSTRIALES S.A.S.", ln=True)
        pdf.set_font("Times", "", 10)
        pdf.multi_cell(0, 5, f"Proveedor autorizado: {_quitar_tildes(nombre_proveedor)}\n{fila_prov['address']}, {fila_prov['city']}")
        pdf.ln(3)
        pdf.set_font("Times", "B", 12)
        pdf.cell(0, 8, f"Remision de mercancia No. {num}", ln=True)
        pdf.set_font("Times", "", 10)
        pdf.cell(0, 6, f"Fecha de emision: {fecha_fac.strftime('%B %d, %Y')}", ln=True)
        pdf.ln(4)
        pdf.set_font("Times", "", 10)
        subtotal = 0
        for _, item in items.iterrows():
            cant = random.randint(3, 25)
            precio = int(item["unitPrice"] * cant * USD_A_COP)
            subtotal += precio
            pdf.multi_cell(0, 5,
                f"Item: {_quitar_tildes(str(item['productName']))}  |  "
                f"Codigo interno: {mapa_cod.get(item['productID'], '-')}\n"
                f"Cantidad entregada: {cant}   -   Valor total: $ {precio:,}"
            )
            pdf.ln(1)
        pdf.ln(2)
        pdf.set_font("Times", "B", 11)
        pdf.cell(0, 7, f"VALOR TOTAL DE LA REMISION: $ {subtotal:,}", ln=True)

    ruta = dir_facturas / f"factura_{tipo_prov}_{fecha_fac.isoformat()}_{num}.pdf"
    pdf.output(str(ruta))


if __name__ == "__main__":
    main()
