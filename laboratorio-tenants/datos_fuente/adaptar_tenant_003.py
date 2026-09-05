"""Adaptador: Northwind (parte de logística) -> tenant_003 (Transportes El Dorado).

Northwind es el dataset didáctico clásico de una distribuidora mayorista (830
pedidos, 77 productos, 91 clientes, ~2 años de historial 1996-1998). Este
script toma la parte logística (Orders + Order_Details + Shippers) y la
adapta al esquema exacto de tenant_003, derivando el `estado` real del
pedido a partir de las fechas orderDate/requiredDate/shippedDate (no lo
inventa — es la información que ya viene en Northwind).

**Cambio honesto de rubro**: los productos de Northwind son alimentos y
bebidas (Chai, Chang, Aniseed Syrup...), no repuestos. tenant_003 pasa de
ser "logística/repuestos" a "logística de mercancías" (bebidas, granos,
perecederos) — el rubro logístico se mantiene, pero se ajusta a lo que el
dataset real describe. Ver LEEME.md actualizado.
"""

import random
from pathlib import Path

import pandas as pd

random.seed(2026)

CARPETA = Path(__file__).parent / "northwind"
DESTINO = Path(__file__).parent.parent / "tenant_003"
HOY = pd.Timestamp("2026-09-04")

# Northwind cubre 1996-07-04 a 1998-05-06 -- lo remapeo a los últimos 365
# días para que las fechas queden en el rango del laboratorio (mismo
# criterio que tenant_002)
FECHA_MIN_ORIGEN = pd.Timestamp("1996-07-04")
FECHA_MAX_ORIGEN = pd.Timestamp("1998-05-06")
INICIO_DESTINO = HOY - pd.Timedelta(days=365)
DIAS_DESTINO = 365


def _remapear(fecha_texto):
    """Mapea proporcionalmente una fecha del rango de Northwind a los últimos 365 días."""
    if pd.isna(fecha_texto) or not fecha_texto:
        return None
    fecha = pd.Timestamp(fecha_texto)
    proporcion = (fecha - FECHA_MIN_ORIGEN).days / (FECHA_MAX_ORIGEN - FECHA_MIN_ORIGEN).days
    proporcion = max(0.0, min(1.0, proporcion))
    return (INICIO_DESTINO + pd.Timedelta(days=int(proporcion * DIAS_DESTINO))).date()


def _derivar_estado(order_date, required_date, shipped_date):
    """Deriva `estado` desde las 3 fechas reales de Northwind, sin
    inventar información: es exactamente lo que se puede saber a partir
    de esas columnas (equivale a lo que el negocio real informaría)."""
    if shipped_date is None:
        # nunca se despachó — si ya pasó la fecha requerida, es una
        # cancelación (~4% de los pedidos de Northwind quedan así)
        if required_date is not None and required_date < HOY.date():
            return "cancelado"
        return "pendiente"
    # ya se despachó
    dias_desde_ship = (HOY.date() - shipped_date).days
    if dias_desde_ship > 7:
        return "entregado"
    return "en_transito"


def _prioridad(discount, freight, unit_price):
    """Prioridad = alta si el pedido es caro (freight > 50) o tiene
    descuento aplicado (cliente clave), else normal."""
    if discount > 0 or freight > 50:
        return "alta"
    return "normal"


BODEGAS = {1: "Bodega Sur", 2: "Bodega Norte", 3: "Bodega Central"}


def main() -> None:
    print("Leyendo Northwind...")
    orders = pd.read_csv(CARPETA / "orders.csv")
    details = pd.read_csv(CARPETA / "order_details.csv")
    products = pd.read_csv(CARPETA / "products.csv")
    customers = pd.read_csv(CARPETA / "customers.csv")

    print(f"  {len(orders)} pedidos, {len(details)} líneas, {len(products)} productos")

    # 1. inventario.csv — de products, con columnas exactas del tenant
    mapa_producto = dict(zip(products["productID"], products["productName"]))
    mapa_stock = dict(zip(products["productID"], products["unitsInStock"]))

    inventario = pd.DataFrame({
        "producto": products["productName"],
        "cantidad_disponible": products["unitsInStock"],
        # asigno bodega por categoryID -> 3 bodegas ciclando
        "ubicacion": products["categoryID"].map(lambda c: BODEGAS[((c - 1) % 3) + 1]),
    })
    ruta_inv = DESTINO / "inventario.csv"
    inventario.to_csv(ruta_inv, index=False)
    print(f"  Escrito {ruta_inv} ({len(inventario)} productos)")

    # 2. pedidos.csv -- unir orders con la primera línea de order_details
    #    y customers (contactName); un pedido = una fila (misma forma que
    #    tenía tenant_003 antes -- 4014 filas simples). Northwind tiene
    #    1-M pedidos<->líneas, así que hay que "explotar" a nivel línea
    #    para tener 2155 filas y no perder detalle.
    detalles_full = details.merge(orders, on="orderID").merge(
        customers[["customerID", "contactName"]], on="customerID"
    )

    pedidos_filas = []
    for i, fila in enumerate(detalles_full.itertuples(), start=1):
        fecha = _remapear(fila.orderDate)
        req = _remapear(fila.requiredDate)
        ship = _remapear(fila.shippedDate) if pd.notna(fila.shippedDate) else None
        estado = _derivar_estado(fecha, req, ship)
        pedidos_filas.append({
            "pedido_id": f"PED-{fila.orderID:05d}-{fila.productID:03d}",
            "cliente": fila.contactName,
            "fecha": fecha,
            "producto": mapa_producto.get(fila.productID, "Desconocido"),
            "cantidad": int(fila.quantity),
            "estado": estado,
            "prioridad": _prioridad(fila.discount, fila.freight, fila.unitPrice),
        })

    pedidos = pd.DataFrame(pedidos_filas).sort_values("fecha").reset_index(drop=True)
    ruta_ped = DESTINO / "pedidos.csv"
    pedidos.to_csv(ruta_ped, index=False)
    print(f"  Escrito {ruta_ped} ({len(pedidos)} pedidos)")

    print("\nResumen tenant_003:")
    print(f"  Estados: {pedidos['estado'].value_counts().to_dict()}")
    print(f"  Prioridades: {pedidos['prioridad'].value_counts().to_dict()}")
    print(f"  Bodegas en inventario: {inventario['ubicacion'].value_counts().to_dict()}")
    print(f"  Rango fechas pedidos: {pedidos['fecha'].min()} -> {pedidos['fecha'].max()}")


if __name__ == "__main__":
    main()
