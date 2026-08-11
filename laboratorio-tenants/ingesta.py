"""Ingesta: CSV/XLSX → entities/events (Silver) → tenant_data_dictionary.

Cierra el hueco entre "los archivos se generan/actualizan" (generar_datos.py,
simular_dia.py) y "el servicio de razonamiento puede verlos" — hasta ahora
nada cargaba esos archivos a Postgres.

No hay detección automática de columnas por IA en esta primera versión —
cada tenant tiene un MAPEO explícito (mismo concepto que
`source_mappings.column_map`, ya en el schema): qué columna de origen es
cada campo canónico. Es deliberado: mezclar "detectar estructura sola" con
"cargar los datos" habría hecho esto imposible de probar sin una base real.

Idempotente para entidades (no duplica si se corre dos veces — busca por
`attributes.external_id` antes de insertar). Para eventos, la carga diaria
usa `--desde-fecha` para traer solo lo nuevo, no reprocesar el archivo
completo cada vez.

Uso:
    python ingesta.py --tenant tenant_002 --tenant-id <uuid-real-en-postgres>                     # carga histórica completa
    python ingesta.py --tenant tenant_002 --tenant-id <uuid> --desde-fecha 2026-08-12              # solo eventos nuevos desde esa fecha

Requiere las mismas variables de entorno que servicio-razonamiento/main.py
(DB_HOST, DB_NAME, DB_USER, DB_PASSWORD).
"""

import argparse
import os
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import psycopg2
import psycopg2.extras

RAIZ = Path(__file__).parent

# canónico -> columna de origen. "attributes.X" guarda X en el JSONB de la
# entidad. Para eventos, "event_date"/"quantity"/"amount" son columnas
# reales de `events`; lo demás cae en `metadata`.
MAPEOS = {
    "tenant_002": {
        "productos.xlsx": {
            "tipo": "entidad", "entity_type": "producto", "id_columna": "SKU",
            "columnas": {"name": "Nombre", "attributes.categoria": "Categoria",
                         "attributes.precio_unitario": "PrecioUnitario", "attributes.costo_unitario": "CostoUnitario"},
        },
        "ventas.xlsx": {
            "tipo": "evento", "event_type": "venta", "entidad_columna": "SKU",
            "columnas": {"event_date": "Fecha", "quantity": "Cantidad", "amount": "Total"},
        },
    },
    "tenant_003": {
        "inventario.csv": {
            "tipo": "entidad", "entity_type": "repuesto", "id_columna": "producto",
            "columnas": {"name": "producto", "attributes.inventario_actual": "cantidad_disponible", "attributes.ubicacion": "ubicacion"},
        },
        "pedidos.csv": {
            "tipo": "evento", "event_type": "pedido", "entidad_columna": "producto",
            "columnas": {"event_date": "fecha", "quantity": "cantidad"},
            "metadata_columnas": ["cliente", "estado", "prioridad", "pedido_id"],
        },
    },
    "tenant_004": {
        "clientes.csv": {
            "tipo": "entidad", "entity_type": "cliente", "id_columna": "cliente_id",
            "columnas": {"name": "nombre", "attributes.telefono": "telefono"},
        },
        "ventas.xlsx": {
            "tipo": "evento", "event_type": "servicio_prestado", "entidad_columna": "ClienteID",
            "columnas": {"event_date": "Fecha", "amount": "Valor"},
            "metadata_columnas": ["Servicio"],
        },
    },
    "tenant_005": {
        "inventario.xlsx": {
            "tipo": "entidad", "entity_type": "articulo", "id_columna": "Articulo",
            "columnas": {"name": "Articulo", "attributes.inventario_actual": "Stock", "attributes.deposito": "Deposito"},
        },
        "ERP_export.csv": {
            "tipo": "evento", "event_type": "movimiento", "entidad_columna": "COD_ART",
            "columnas": {"event_date": "FEC_MOV", "quantity": "CANT", "amount": "IMPORTE"},
            "formato_fecha": "%d/%m/%Y",  # el ERP viejo usa DD/MM/AAAA, no ISO — normalización real, no cosmética
            "metadata_columnas": ["TIPO_MOV"],
        },
    },
}


def _limpiar(valor):
    return None if pd.isna(valor) else valor


def normalizar_entidades(df: pd.DataFrame, mapeo: dict) -> list[dict]:
    """Pura — sin DB, fácil de probar. Fila cruda -> dict listo para `entities`."""
    resultado = []
    for _, fila in df.iterrows():
        attributes = {}
        name = None
        for campo, col_origen in mapeo["columnas"].items():
            valor = _limpiar(fila[col_origen])
            if campo == "name":
                name = str(valor) if valor is not None else None
            elif campo.startswith("attributes."):
                attributes[campo.split(".", 1)[1]] = valor
        resultado.append({
            "entity_type": mapeo["entity_type"],
            "external_id": str(fila[mapeo["id_columna"]]),
            "name": name,
            "attributes": attributes,
        })
    return resultado


def normalizar_eventos(df: pd.DataFrame, mapeo: dict, desde_fecha: date | None = None) -> list[dict]:
    """Pura — sin DB. Parsea la fecha en el formato real de cada fuente
    (el ERP desordenado usa DD/MM/AAAA, no ISO) y filtra por desde_fecha si
    se pasa, para que la carga diaria no reprocese todo el histórico."""
    formato_fecha = mapeo.get("formato_fecha")
    col_fecha = mapeo["columnas"]["event_date"]
    col_entidad = mapeo["entidad_columna"]

    resultado = []
    for _, fila in df.iterrows():
        fecha_cruda = str(fila[col_fecha])
        fecha = datetime.strptime(fecha_cruda, formato_fecha).date() if formato_fecha else date.fromisoformat(fecha_cruda)

        if desde_fecha and fecha < desde_fecha:
            continue

        evento = {
            "event_type": mapeo["event_type"],
            "entidad_external_id": str(fila[col_entidad]),
            "event_date": fecha.isoformat(),
            "metadata": {c: _limpiar(fila[c]) for c in mapeo.get("metadata_columnas", [])},
        }
        for campo, col_origen in mapeo["columnas"].items():
            if campo != "event_date":
                evento[campo] = _limpiar(fila[col_origen])
        resultado.append(evento)
    return resultado


def _actualizar_diccionario(conn, tenant_id: str, entity_type: str, columnas_map: dict) -> None:
    with conn.cursor() as cur:
        for campo in columnas_map:
            if not campo.startswith("attributes."):
                continue
            cur.execute(
                """
                INSERT INTO tenant_data_dictionary (tenant_id, entity_type, campo, status)
                VALUES (%s, %s, %s, 'confirmado')
                ON CONFLICT (tenant_id, entity_type, campo) DO NOTHING
                """,
                (tenant_id, entity_type, campo.split(".", 1)[1]),
            )
    conn.commit()


def cargar_archivo(conn, tenant_id: str, ruta: Path, mapeo: dict, desde_fecha: date | None) -> dict:
    """Requiere conexión real a Postgres — NO se probó contra una base real
    en esta sesión (sin acceso), solo la normalización pura de arriba tiene
    pruebas automatizadas. Antes de confiar en esto, correrlo contra la
    base de desarrollo (Fase 2 del plan)."""
    df = pd.read_excel(ruta) if ruta.suffix == ".xlsx" else pd.read_csv(ruta)

    if mapeo["tipo"] == "entidad":
        filas = normalizar_entidades(df, mapeo)
        nuevas = 0
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            for f in filas:
                cur.execute(
                    "SELECT id FROM entities WHERE tenant_id=%s AND entity_type=%s AND attributes->>'external_id'=%s",
                    (tenant_id, f["entity_type"], f["external_id"]),
                )
                if cur.fetchone():
                    continue  # ya existe -- idempotente, no duplica en corridas repetidas
                cur.execute(
                    "INSERT INTO entities (tenant_id, entity_type, name, attributes) VALUES (%s,%s,%s,%s)",
                    (tenant_id, f["entity_type"], f["name"], psycopg2.extras.Json({**f["attributes"], "external_id": f["external_id"]})),
                )
                nuevas += 1
        conn.commit()
        _actualizar_diccionario(conn, tenant_id, mapeo["entity_type"], mapeo["columnas"])
        return {"tipo": "entidad", "nuevas": nuevas, "procesadas": len(filas)}

    # tipo == "evento"
    filas = normalizar_eventos(df, mapeo, desde_fecha)
    insertados = 0
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        for f in filas:
            cur.execute(
                "SELECT id FROM entities WHERE tenant_id=%s AND attributes->>'external_id'=%s",
                (tenant_id, f["entidad_external_id"]),
            )
            entidad = cur.fetchone()
            if not entidad:
                continue  # la entidad todavía no se cargó -- cargar entidades siempre antes que eventos
            cur.execute(
                "INSERT INTO events (tenant_id, entity_id, event_type, event_date, quantity, amount, metadata) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (tenant_id, entidad["id"], f["event_type"], f["event_date"],
                 f.get("quantity"), f.get("amount"), psycopg2.extras.Json(f["metadata"])),
            )
            insertados += 1
    conn.commit()
    return {"tipo": "evento", "insertados": insertados, "procesadas": len(filas)}


def cargar_tenant(conn, tenant_id: str, carpeta: str, desde_fecha: date | None = None) -> None:
    mapeos_tenant = MAPEOS[carpeta]
    ruta = RAIZ / carpeta

    # Entidades primero -- los eventos necesitan poder encontrarlas por external_id.
    for archivo, mapeo in mapeos_tenant.items():
        if mapeo["tipo"] == "entidad":
            r = cargar_archivo(conn, tenant_id, ruta / archivo, mapeo, desde_fecha)
            print(f"  {archivo}: {r['nuevas']} entidades nuevas ({r['procesadas']} procesadas)")
    for archivo, mapeo in mapeos_tenant.items():
        if mapeo["tipo"] == "evento":
            r = cargar_archivo(conn, tenant_id, ruta / archivo, mapeo, desde_fecha)
            print(f"  {archivo}: {r['insertados']} eventos insertados ({r['procesadas']} procesadas)")


def conectar_db():
    return psycopg2.connect(
        host=os.environ["DB_HOST"], dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"], password=os.environ["DB_PASSWORD"],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--tenant", required=True, choices=MAPEOS.keys())
    parser.add_argument("--tenant-id", required=True, help="UUID real del tenant en Postgres")
    parser.add_argument("--desde-fecha", type=date.fromisoformat, default=None)
    args = parser.parse_args()

    conn = conectar_db()
    try:
        print(f"Cargando {args.tenant}...")
        cargar_tenant(conn, args.tenant_id, args.tenant, args.desde_fecha)
    finally:
        conn.close()
