"""Adaptador: UCI Online Retail -> tenant_002 (Minimercado La Colonial).

El dataset original es de una tienda británica de accesorios/regalos (541k
filas, dic-2010 a dic-2011). Este script recorta a lo que un minorista de
barrio manejaría (~120 SKUs, ~7k ventas de 365 días) y lo reformatea a las
columnas exactas que tenant_002 ya usa hoy (productos.xlsx con 2 hojas,
ventas.xlsx con Fecha/Producto/SKU/Cantidad/Total), preservando el ruido
real del dataset: cancelaciones, descripciones inconsistentes, huecos.

El rubro conceptual sigue siendo "minorista al público" (mismo perfil de
compra que un minimercado: transacciones pequeñas, muchos clientes, unos
pocos productos concentran el volumen). El contenido específico son
accesorios/regalos porque es lo público disponible sin credenciales.
"""

import random
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.utils.dataframe import dataframe_to_rows

random.seed(2026)  # reproducible

CARPETA = Path(__file__).parent
DESTINO = CARPETA.parent / "tenant_002"
GBP_A_COP = 5000  # aproximado, para dar precios en el orden de magnitud colombiano

# Categorías del rubro (accesorios/regalos), asignadas por heurística de
# palabras clave sobre la Description original — evita el "todo va a
# 'Otros'".
CATEGORIAS = {
    "Iluminación": ["light", "candle", "lantern", "lamp", "torch"],
    "Cocina": ["mug", "cup", "bowl", "plate", "tea", "coffee", "kitchen", "bakery", "cake"],
    "Papelería": ["card", "notebook", "pen", "paper", "envelope", "gift tag", "wrap"],
    "Decoración": ["heart", "hanging", "frame", "sign", "wall", "clock", "decoration", "ornament"],
    "Bolsos": ["bag", "purse", "wallet", "tote"],
    "Textil": ["cushion", "cover", "napkin", "cloth", "towel"],
}

def _categorizar(descripcion: str) -> str:
    d = descripcion.lower()
    for cat, palabras in CATEGORIAS.items():
        if any(p in d for p in palabras):
            return cat
    return "Varios"

def _limpiar_descripcion(desc: str) -> str:
    # el dataset viene en mayúsculas; lo dejo en título para que se lea
    # como catálogo de tienda real, pero conservo variaciones para que el
    # ruido real siga estando
    return desc.strip().title()

def main() -> None:
    print("Leyendo UCI Online Retail...")
    df = pd.read_excel(CARPETA / "online_retail.xlsx")
    print(f"  {len(df):,} filas de origen")

    # 1. Selección de productos: top 120 por unidades netas (ventas - cancelaciones)
    df["Description"] = df["Description"].fillna("").astype(str).str.strip()
    df = df[df["Description"] != ""]
    df = df[~df["StockCode"].astype(str).str.contains("POST|BANK|DOT|M|CRUK|PADS|AMAZON", case=False, na=False)]
    unidades_por_producto = df.groupby(["StockCode", "Description"])["Quantity"].sum().reset_index()
    unidades_por_producto = unidades_por_producto[unidades_por_producto["Quantity"] > 0]
    top_productos = unidades_por_producto.sort_values("Quantity", ascending=False).head(120)
    print(f"  {len(top_productos)} productos seleccionados (top por unidades netas)")

    # 2. Catálogo: DataFrame limpio con las columnas exactas de tenant_002
    #    (SKU, Nombre, Categoria, PrecioUnitario, CostoUnitario)
    catalogo_filas = []
    for _, prod in top_productos.iterrows():
        # PrecioUnitario: promedio real de UnitPrice para ese StockCode, no cero, GBP -> COP
        precios = df.loc[
            (df["StockCode"] == prod["StockCode"]) & (df["UnitPrice"] > 0),
            "UnitPrice",
        ]
        if precios.empty:
            continue
        precio_gbp = precios.median()
        precio_cop = int(round(precio_gbp * GBP_A_COP / 100) * 100)  # redondeo a 100 COP
        costo_cop = int(round(precio_cop * random.uniform(0.55, 0.75) / 100) * 100)  # margen 25-45%
        catalogo_filas.append({
            "SKU": f"P{int(prod['StockCode']) if str(prod['StockCode']).isdigit() else hash(prod['StockCode']) % 9999:04d}"
                   if not str(prod["StockCode"]).isdigit() else f"P{int(prod['StockCode']):05d}",
            "Nombre": _limpiar_descripcion(prod["Description"]),
            "Categoria": _categorizar(prod["Description"]),
            "PrecioUnitario": precio_cop,
            "CostoUnitario": costo_cop,
        })
    catalogo = pd.DataFrame(catalogo_filas).drop_duplicates(subset=["SKU"]).reset_index(drop=True)
    # Reindexar SKU a P0001..P0120 para simplicidad y consistencia con lo que ya
    # había en el laboratorio
    catalogo["SKU"] = [f"P{i:04d}" for i in range(1, len(catalogo) + 1)]
    print(f"  Catálogo final: {len(catalogo)} productos")

    # 3. Ventas: transacciones reales del UCI filtradas a los productos seleccionados,
    #    con cancelaciones incluidas (Quantity negativa)
    mapa_stock_a_sku = dict(zip(top_productos["StockCode"], catalogo["SKU"]))
    ventas_raw = df[df["StockCode"].isin(top_productos["StockCode"])].copy()
    ventas_raw["SKU"] = ventas_raw["StockCode"].map(mapa_stock_a_sku)
    ventas_raw = ventas_raw.dropna(subset=["SKU"])

    # Traer los nombres desde el catálogo (título), no el bruto en mayúsculas
    mapa_sku_a_nombre = dict(zip(catalogo["SKU"], catalogo["Nombre"]))
    mapa_sku_a_precio = dict(zip(catalogo["SKU"], catalogo["PrecioUnitario"]))

    # Muestreo: el dataset original tiene 500k+ filas, un minorista de
    # barrio maneja ~7-8k ventas/año -> muestrear al orden de magnitud
    ventas_raw = ventas_raw.sample(n=min(8000, len(ventas_raw)), random_state=2026)
    ventas_raw = ventas_raw.sort_values("InvoiceDate")

    # Reasignar las fechas a los últimos 365 días desde hoy (2026-09-04),
    # preservando la distribución temporal relativa (compresión lineal
    # del rango original a 365 días)
    fecha_min = ventas_raw["InvoiceDate"].min()
    fecha_max = ventas_raw["InvoiceDate"].max()
    total_dias_origen = (fecha_max - fecha_min).days or 1
    hoy = pd.Timestamp("2026-09-04")
    inicio_destino = hoy - pd.Timedelta(days=365)

    def _remapear_fecha(fecha_original):
        proporcion = (fecha_original - fecha_min).days / total_dias_origen
        return (inicio_destino + pd.Timedelta(days=int(proporcion * 365))).date()

    ventas_raw["Fecha"] = ventas_raw["InvoiceDate"].apply(_remapear_fecha)

    ventas = pd.DataFrame({
        "Fecha": ventas_raw["Fecha"],
        "Producto": ventas_raw["SKU"].map(mapa_sku_a_nombre),
        "SKU": ventas_raw["SKU"],
        "Cantidad": ventas_raw["Quantity"].astype(int),
        "Total": (ventas_raw["Quantity"] * ventas_raw["SKU"].map(mapa_sku_a_precio)).astype(int),
    }).sort_values("Fecha").reset_index(drop=True)
    print(f"  Ventas: {len(ventas)} filas ({(ventas['Cantidad'] < 0).sum()} cancelaciones)")

    # 4. Escribir productos.xlsx con la Hoja1 caótica (notas del día a día) +
    #    Hoja2 catálogo -- mismo patrón que tenía el laboratorio
    wb = Workbook()
    hoja1 = wb.active
    hoja1.title = "Hoja1"
    hoja1["A1"] = "pedir mas gaseosa para el finde"
    hoja1["A2"] = "recordar pagar arriendo"
    hoja1["A4"] = "Miguel debe $45.000 (anotado 12/07)"
    hoja1["A6"] = "llamar al proveedor de aceite - subieron el precio"
    hoja1["A7"] = "cambiar el cartel de la vitrina"

    hoja2 = wb.create_sheet("Hoja2")
    for fila in dataframe_to_rows(catalogo, index=False, header=True):
        hoja2.append(fila)

    ruta_productos = DESTINO / "productos.xlsx"
    wb.save(ruta_productos)
    print(f"  Escrito {ruta_productos}")

    # 5. Escribir ventas.xlsx
    ruta_ventas = DESTINO / "ventas.xlsx"
    ventas.to_excel(ruta_ventas, index=False)
    print(f"  Escrito {ruta_ventas}")

    print("\nResumen:")
    print(f"  Rango de fechas ventas: {ventas['Fecha'].min()} -> {ventas['Fecha'].max()}")
    print(f"  Categorías del catálogo: {catalogo['Categoria'].value_counts().to_dict()}")
    print(f"  Ticket promedio: ${int(ventas['Total'].mean()):,}")


if __name__ == "__main__":
    main()
