"""Ingesta: CSV/XLSX → raw_ingestions (Bronze) → entities/events (Silver) → tenant_data_dictionary.

Cierra el hueco entre "los archivos se generan/actualizan" (generar_datos.py,
simular_dia.py) y "el servicio de razonamiento puede verlos" — hasta ahora
nada cargaba esos archivos a Postgres.

**Corrección 2026-08-11 (docs/16 sección B.3/C.3)**: antes esto iba directo
de CSV/XLSX a `entities`/`events`, sin pasar por `raw_ingestions` — la
tabla existía en el schema pero ningún código la usaba, así que "mantener
origen y trazabilidad" no se cumplía de verdad. Ahora `cargar_archivo()`
aterriza cada fila cruda (`_aterrizar_crudo`) antes de normalizar.

**Decisión de sesión (2026-08-11), corrigiendo una versión anterior de este
archivo**: el agente (`proponer_mapeo`, Sonnet) es SIEMPRE quien arma el
mapeo, incluso para los 4 tenants de laboratorio — no hay atajo. Los
tenants de laboratorio existen para PROBAR que el agente construye el
modelo del cliente solo; dárselo ya armado a mano habría sido saltarse
justo lo que hay que validar.

`MAPEOS_REFERENCIA` (el mapeo escrito a mano para los 4 tenants conocidos)
se conserva, pero cambia de rol: ya no es un atajo que reemplaza al
agente — es la **referencia contra la que se compara** lo que el agente
propuso, para poder monitorear qué tan bien lo hizo (`comparar_mapeos()`).
Es lo mismo que un golden set le hace a la clasificación de capacidades,
aplicado acá a la estructura de datos.

`proponer_mapeo()` nunca "detecta y aplica en silencio" — el mapeo
propuesto queda marcado `status='sugerido'` en `tenant_data_dictionary`
(ese valor ya estaba previsto en el schema desde el diseño original) hasta
que alguien lo revise. Esto es lo que permite que el sistema reciba un
archivo con CUALQUIER estructura — necesario para que un cliente nuevo no
dependa de que un desarrollador le escriba el mapeo a mano.

**Corrección 2026-08-25 (docs/19 sección 1.1, docs/20 paso 2)**: Bronze,
Silver y Core son ahora 3 bases de datos físicas separadas — ninguna
conexión puede escribir en dos a la vez. Antes `cargar_archivo()` hacía
las dos cosas (aterrizar en Bronze y normalizar a Silver) con una sola
conexión; se separó en `aterrizar_en_bronze()` (solo `nymoflow_bronze`) y
`normalizar_a_silver()` (solo `nymoflow_silver`+`nymoflow_core`, nunca
toca Bronze). `cargar_archivo()` se conserva como conveniencia para el
laboratorio/CLI, encadenando las dos con conexiones distintas — en
`servicio-normalizacion` (producción, docs/20) son dos pasos HTTP
separados, no una sola llamada.

**Agregado 2026-08-28 (docs/17 Rama 2, docs/18 paso 7)**: `aterrizar_en_bronze()`
ahora sube el archivo original, tal cual, a un bucket (`_copiar_a_bucket()`)
ANTES de leerlo con pandas — hasta ahora se leía y se descartaba, sin
guardar el original en ningún lado. El bucket es MinIO local hoy (`docs/18`
paso 5); nombres de variable (`BUCKET_*`) y de función (`_copiar_a_bucket`,
no `_copiar_a_b2`) son genéricos a propósito, para que migrar a un
proveedor externo más adelante no toque este código, solo `.env`. Orden
importante: sube al bucket primero, inserta en Postgres después — si el
`INSERT` falla, el archivo ya está a salvo y se puede reintentar solo la
parte de Postgres.

Idempotente para entidades (no duplica si se corre dos veces — busca por
`attributes.external_id` antes de insertar). Para eventos, la carga diaria
usa `--desde-fecha` para traer solo lo nuevo, no reprocesar el archivo
completo cada vez.

Uso:
    python ingesta.py --tenant tenant_002 --tenant-id <uuid-real-en-postgres>                     # carga histórica completa
    python ingesta.py --tenant tenant_002 --tenant-id <uuid> --desde-fecha 2026-08-12              # solo eventos nuevos desde esa fecha
    python ingesta.py --tenant tenant_006 --tenant-id <uuid> --archivo /tmp/cualquiera.csv          # SOLO aterriza ese archivo en Bronze (flujo n8n, docs/18 paso 9) -- no normaliza a Silver

**Agregado 2026-08-29 (facturas de compra en PDF, `tenant_005`, mismos 8
campos que ya promete `docs/taller-pdf-a-tabla.md`)**: un archivo que no
es `.xlsx`/`.csv` (hoy: `.pdf`) no tiene filas que parsear con pandas —
`aterrizar_en_bronze()` lo detecta y aterriza en Bronze como **un**
registro de metadata (`_aterrizar_no_tabular()`: nombre, tipo, tamaño,
`sha256`), no como N filas. Decisión de arquitectura tomada en sesión,
explícita: **dos caminos posibles para Silver/Gold según el tipo de
documento** — "dato estructurable" (una factura con campos fijos, como
ésta) va a `entities`/`events`/`capacidades`, la misma tubería que ya
existe; "texto documental" abierto (candidato futuro: `notas_agenda.txt`
de `tenant_004`) necesitaría embeddings/vectorial/RAG, que hoy **no
existe en ningún lado del proyecto** y no se construye todavía — no hay
un solo documento real que lo necesite. Ver nota de decisión completa en
`docs/19` sección 10.

Para facturas (camino "estructurable"): `extraer_factura_pdf()` — mismo
patrón que `proponer_mapeo()` (Claude, salida con JSON schema, nunca se
aplica en silencio) pero la fuente es el documento completo, no columnas
— y `normalizar_factura_a_silver()` — crea/reusa el proveedor como
`entities.entity_type='proveedor'` (por NIT) y el evento de compra
(`events.event_type='compra'`), reusando el mismo modelo genérico de
Silver, sin tablas nuevas. `procesar_factura_compra()` encadena las 3
partes (Bronze, extracción, Silver), mismo rol que `cargar_archivo()`
para archivos tabulares.

Requiere DB_HOST, DB_USER, DB_PASSWORD (mismo servidor Postgres que
servicio-razonamiento/main.py, pero SIN DB_NAME -- desde la separación en
4 bases por capa, `dbname` se decide por función según qué capa toca,
nunca por variable de entorno, ver `conectar()`); BUCKET_ENDPOINT,
BUCKET_ACCESS_KEY, BUCKET_SECRET_KEY, BUCKET_NAME, BUCKET_USE_SSL (MinIO
local hoy, docs/18 paso 5 -- nombres genéricos para poder migrar a un
proveedor externo sin tocar código, ver `_cliente_bucket()`); y, solo
para el camino 2, ANTHROPIC_API_KEY.
"""

import argparse
import base64
import hashlib
import json
import os
import re
from datetime import date, datetime
from pathlib import Path

import boto3
import pandas as pd
import psycopg2
import psycopg2.extras

RAIZ = Path(__file__).parent

# canónico -> columna de origen. "attributes.X" guarda X en el JSONB de la
# entidad. Para eventos, "event_date"/"quantity"/"amount" son columnas
# reales de `events`; lo demás cae en `metadata`.
MAPEOS_REFERENCIA = {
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
        # Decisión de sesión (2026-08-11, docs/16 sección B.4/C.4): "pedido"
        # estaba mapeado como EVENTO (algo que pasó), pero la acción
        # controlada de Fase 6 (cambiar prioridad de un pedido) necesita que
        # sea ENTIDAD (algo con estado mutable) — motor_ejecucion.py solo
        # sabe escribir sobre `entities.attributes`, nunca sobre `events`.
        # Corregido acá: "producto"/"cantidad" pasan a ser atributos del
        # pedido en vez de columnas de evento; ya no hay relación con la
        # entidad "repuesto" vía entidad_columna (queda como atributo de
        # texto, no como FK) — es una limitación conocida y aceptable para
        # el alcance del piloto, no bloquea la acción de prioridad.
        "pedidos.csv": {
            "tipo": "entidad", "entity_type": "pedido", "id_columna": "pedido_id",
            "columnas": {
                "name": "pedido_id",
                "attributes.cliente": "cliente",
                "attributes.producto": "producto",
                "attributes.cantidad": "cantidad",
                "attributes.fecha_pedido": "fecha",
                "attributes.estado": "estado",
                "attributes.prioridad": "prioridad",
            },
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


MODELO_MAPEO = "claude-sonnet-5"

GRAMATICA_MAPEO = """
Un mapeo tiene esta forma exacta:
{
  "tipo": "entidad" | "evento",
  "entity_type": "<nombre en español, ej. 'producto', 'cliente', 'vendedor'>",
  "event_type": "<solo si tipo=evento, ej. 'venta', 'pedido'>",
  "id_columna": "<solo si tipo=entidad: columna que identifica cada fila de forma única>",
  "entidad_columna": "<solo si tipo=evento: columna que dice a qué entidad pertenece este evento>",
  "columnas": [{"campo_canonico": "<campo_canonico>", "columna_origen": "<columna_de_origen_exacta>"}, ...],
  "formato_fecha": "<código strptime si la fecha no es AAAA-MM-DD, ej. '%d/%m/%Y', o null>",
  "metadata_columnas": ["<columnas que no encajan en ningún campo canónico pero vale la pena guardar>"],
  "confianza": "alta" | "media" | "baja",
  "notas": "<qué te hizo dudar, si aplica>"
}
Campos canónicos válidos para "columnas":
- Si tipo=entidad: "name" (obligatorio) y "attributes.<lo que sea>" para cualquier otro atributo (ej. "attributes.precio_unitario").
- Si tipo=evento: "event_date" (obligatorio), "quantity", "amount" (numéricos, opcionales según el archivo).
"""


class MapeoInvalido(ValueError):
    pass


def validar_mapeo_estructura(mapeo: dict, columnas_reales: list[str]) -> None:
    """Pura — sin API ni DB. Rechaza un mapeo que referencia columnas que
    no existen en el archivo, o que le falta algo obligatorio — la misma
    idea que motor_ejecucion.validar_plan_estructura, aplicada acá."""
    if mapeo.get("tipo") not in ("entidad", "evento"):
        raise MapeoInvalido(f"tipo inválido: {mapeo.get('tipo')}")

    columnas_referenciadas = list(mapeo.get("columnas", {}).values()) + mapeo.get("metadata_columnas", [])
    if mapeo["tipo"] == "entidad":
        if "id_columna" not in mapeo:
            raise MapeoInvalido("mapeo de entidad necesita 'id_columna'")
        if "name" not in mapeo.get("columnas", {}):
            raise MapeoInvalido("mapeo de entidad necesita 'columnas.name'")
        columnas_referenciadas.append(mapeo["id_columna"])
    else:
        if "entidad_columna" not in mapeo:
            raise MapeoInvalido("mapeo de evento necesita 'entidad_columna'")
        if "event_date" not in mapeo.get("columnas", {}):
            raise MapeoInvalido("mapeo de evento necesita 'columnas.event_date'")
        columnas_referenciadas.append(mapeo["entidad_columna"])

    faltantes = [c for c in columnas_referenciadas if c not in columnas_reales]
    if faltantes:
        raise MapeoInvalido(f"el mapeo referencia columnas que no existen en el archivo: {faltantes}")


def proponer_mapeo(nombre_archivo: str, columnas: list[str], muestra: list[dict], costos=None) -> dict:
    """Sonnet propone cómo mapear un archivo sin mapeo conocido. Nunca se
    aplica en silencio — el llamador decide qué hacer con la propuesta
    (guardarla como 'sugerido' en tenant_data_dictionary, mostrársela a un
    admin, etc.). Requiere ANTHROPIC_API_KEY."""
    import anthropic

    client = anthropic.Anthropic()
    system = (
        "Sos quien diseña cómo importar un archivo de negocio (ventas, "
        "inventario, clientes, pedidos...) al modelo de datos de NymoFlow. "
        f"El modelo tiene solo dos formas: entidades (cosas con estado: "
        f"productos, clientes) y eventos (cosas que pasaron: ventas, "
        f"pedidos, movimientos). Analizá las columnas y la muestra de filas "
        f"que te paso, y proponé el mapeo con esta gramática exacta:\n{GRAMATICA_MAPEO}\n"
        "Si no estás seguro de algo, marcá 'confianza' como 'media' o "
        "'baja' y explicá la duda en 'notas' — no lo ocultes para que la "
        "propuesta se vea más limpia."
    )
    mensaje = f"Archivo: {nombre_archivo}\nColumnas: {columnas}\nMuestra de filas:\n{json.dumps(muestra, ensure_ascii=False, default=str, indent=2)}"

    respuesta = client.messages.create(
        model=MODELO_MAPEO,
        # 1024 se quedaba corto y cortaba el JSON a mitad de un string --
        # bug real encontrado 2026-09-04, junto con el de additionalProperties
        # (mismo intento fallido): la lista de pares para "columnas" es más
        # verbosa que el objeto plano original, y algunos archivos tienen
        # bastantes columnas -- 4096 da margen real, no es solo un número
        # más grande porque sí.
        max_tokens=4096,
        system=system,
        messages=[{"role": "user", "content": mensaje}],
        output_config={
            "format": {
                "type": "json_schema",
                "schema": {
                    "type": "object",
                    "properties": {
                        "tipo": {"type": "string", "enum": ["entidad", "evento"]},
                        "entity_type": {"type": "string"},
                        "event_type": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                        "id_columna": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                        "entidad_columna": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                        # Lista de pares, NO un objeto de claves libres --
                        # bug real encontrado 2026-09-04, primera vez que
                        # esta función corrió contra la API real de Claude
                        # (docs/13 Fase 5 ya lo marcaba pendiente). Primer
                        # intento, `{"type": "object"}` sin más: la API
                        # rechaza el schema completo ("additionalProperties
                        # must be explicitly set to false"). Segundo intento,
                        # `"additionalProperties": {"type": "string"}`
                        # (objeto tipado, sí válido en JSON Schema estándar):
                        # la API también lo rechaza -- a diferencia de
                        # OpenAI, Anthropic hoy NO soporta ninguna forma de
                        # objeto de claves libres en salida estructurada,
                        # solo "additionalProperties: false" a secas. No hay
                        # forma de pedirle un dict con claves dinámicas --
                        # se pide una lista de {campo_canonico, columna_origen}
                        # (schema totalmente cerrado) y se arma el dict acá
                        # abajo, en Python, después de recibir la respuesta.
                        "columnas": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "campo_canonico": {"type": "string"},
                                    "columna_origen": {"type": "string"},
                                },
                                "required": ["campo_canonico", "columna_origen"],
                                "additionalProperties": False,
                            },
                        },
                        "formato_fecha": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                        "metadata_columnas": {"type": "array", "items": {"type": "string"}},
                        "confianza": {"type": "string", "enum": ["alta", "media", "baja"]},
                        "notas": {"type": "string"},
                    },
                    "required": ["tipo", "entity_type", "event_type", "id_columna", "entidad_columna",
                                 "columnas", "formato_fecha", "metadata_columnas", "confianza", "notas"],
                    "additionalProperties": False,
                },
            }
        },
    )
    if costos is not None:
        costos.registrar(MODELO_MAPEO, respuesta.usage)

    mapeo = json.loads(next(b.text for b in respuesta.content if b.type == "text"))
    # La API devuelve "columnas" como lista de pares (ver nota del schema
    # arriba) -- se arma el dict acá, una sola vez, para que el resto del
    # código (validar_mapeo_estructura, normalizar_entidades/eventos,
    # comparar_mapeos, MAPEOS_REFERENCIA) siga viendo exactamente la misma
    # forma de siempre y no tenga que enterarse de esta limitación de la API.
    mapeo["columnas"] = {par["campo_canonico"]: par["columna_origen"] for par in mapeo["columnas"]}
    validar_mapeo_estructura(mapeo, columnas)  # revienta acá si Sonnet propuso algo que no calza, antes de guardarlo
    return mapeo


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


def _actualizar_diccionario(conn_core, tenant_id: str, entity_type: str, columnas_map: dict, status: str) -> None:
    """`tenant_data_dictionary` vive en `nymoflow_core` (docs/19 sección 1.1)
    — `conn_core` tiene que ser una conexión a esa base, nunca a Silver."""
    with conn_core.cursor() as cur:
        for campo in columnas_map:
            if not campo.startswith("attributes."):
                continue
            cur.execute(
                """
                INSERT INTO tenant_data_dictionary (tenant_id, entity_type, campo, status)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (tenant_id, entity_type, campo) DO NOTHING
                """,
                (tenant_id, entity_type, campo.split(".", 1)[1], status),
            )
    conn_core.commit()


def comparar_mapeos(propuesto: dict, referencia: dict) -> dict:
    """Compara lo que propuso el agente contra un mapeo de referencia
    conocido (escrito a mano en su momento) — para MONITOREAR qué tan bien
    lo hizo, nunca para reemplazar su decisión. Mismo espíritu que un
    golden set aplicado a estructura de datos en vez de a capacidades."""
    columnas_prop = set(propuesto.get("columnas", {}).items())
    columnas_ref = set(referencia.get("columnas", {}).items())
    return {
        "tipo_coincide": propuesto.get("tipo") == referencia.get("tipo"),
        "entity_type_coincide": propuesto.get("entity_type") == referencia.get("entity_type"),
        "campos_coincidentes": sorted(f"{k}={v}" for k, v in columnas_prop & columnas_ref),
        "campos_solo_el_agente": sorted(f"{k}={v}" for k, v in columnas_prop - columnas_ref),
        "campos_que_el_agente_no_encontro": sorted(f"{k}={v}" for k, v in columnas_ref - columnas_prop),
    }


def resolver_mapeo(carpeta: str, archivo: str, ruta: Path, costos=None) -> tuple[dict, str, dict | None]:
    """El agente (`proponer_mapeo`) SIEMPRE arma el mapeo — incluso para los
    4 tenants de laboratorio, que existen justamente para probar que lo
    hace bien solo (decisión de sesión 2026-08-11, corrigiendo un diseño
    anterior que le daba el mapeo ya hecho). Si hay un mapeo de referencia
    conocido para este archivo, se usa SOLO para comparar y monitorear —
    nunca para saltarse al agente. Devuelve (mapeo, origen, comparación_o_None)."""
    df = pd.read_excel(ruta) if ruta.suffix == ".xlsx" else pd.read_csv(ruta)
    muestra = df.head(5).to_dict("records")
    mapeo = proponer_mapeo(archivo, list(df.columns), muestra, costos)
    print(f"  [agente] confianza={mapeo['confianza']} — {mapeo['notas'] or '(sin notas)'}")

    comparacion = None
    referencia = MAPEOS_REFERENCIA.get(carpeta, {}).get(archivo)
    if referencia:
        comparacion = comparar_mapeos(mapeo, referencia)
        faltantes = comparacion["campos_que_el_agente_no_encontro"] or "ninguno"
        print(
            f"  [monitoreo vs. referencia] tipo coincide={comparacion['tipo_coincide']}, "
            f"entity_type coincide={comparacion['entity_type_coincide']}, "
            f"campos que el agente no encontró={faltantes}"
        )

    return mapeo, "automatico", comparacion


def _aterrizar_crudo(conn, tenant_id: str, source: str, df: pd.DataFrame, archivo_url: str | None = None) -> None:
    """Bronze (docs/06 sección 3.1, `raw_ingestions`) — corrige un gap real
    encontrado en la auditoría del 2026-08-11 (docs/16 sección B.3): esta
    tabla existía en el schema desde el principio pero ningún código la
    usaba, así que "mantener origen y trazabilidad" no se cumplía de
    verdad. Aterriza cada fila del archivo tal cual llegó, ANTES de
    normalizar — si más adelante cambia la lógica de mapeo, queda el crudo
    para reprocesar sin haber perdido el dato original.

    `archivo_url` (agregado 2026-08-28, docs/18 paso 7) es la clave que
    devolvió `_copiar_a_bucket()` — el puntero al archivo ORIGINAL en el
    bucket, no el contenido ya parseado que sí guarda `raw_payload`. Mismo
    valor para las N filas de un mismo archivo.

    Simplificación deliberada: se marca `processed=true` de una (esta
    carga es síncrona, no hay cola async todavía) y no se enlaza
    `processed_into_event_id` fila por fila — el join exacto crudo→evento
    normalizado no es necesario para cumplir "trazabilidad de origen", solo
    "que quede guardado lo que llegó".

    **Bug real encontrado 2026-08-28, probando A8 con un archivo real de
    Drive** (`tenant_002/ventas.xlsx`, celda de SKU vacía): sin pasar cada
    valor por `_limpiar()`, un `NaN` de pandas (celda vacía) llegaba tal
    cual a `json.dumps()`, que lo escribe como el literal `NaN` -- válido
    en Python, **no** es JSON válido, y Postgres rechaza el `INSERT` en la
    columna `jsonb` con "invalid input syntax for type json". Las pruebas
    nunca lo agarraron porque usan DataFrames sintéticos sin huecos --
    hizo falta un Excel real para que apareciera. `_limpiar()` ya existía
    (la usan `normalizar_entidades`/`normalizar_eventos`) pero acá, en
    Bronze, nunca se aplicaba -- correcto ahora: NaN/NaT se guardan como
    `null` en el JSON, que sí es válido."""
    filas = df.to_dict("records")
    with conn.cursor() as cur:
        for fila in filas:
            fila_limpia = {campo: _limpiar(valor) for campo, valor in fila.items()}
            cur.execute(
                "INSERT INTO raw_ingestions (tenant_id, source, raw_payload, archivo_url, processed) VALUES (%s, %s, %s, %s, true)",
                (tenant_id, source, psycopg2.extras.Json(fila_limpia, dumps=lambda v: json.dumps(v, default=str)), archivo_url),
            )
    conn.commit()


TIPOS_TABULARES = {".xlsx", ".csv"}


def _aterrizar_no_tabular(conn, tenant_id: str, source: str, ruta: Path, archivo_url: str) -> None:
    """Bronze para un archivo que NO tiene filas/columnas que parsear con
    pandas (hoy: `.pdf`) -- agregado 2026-08-29, encontrado en vivo
    probando A8 con una factura real (`tenant_005`). A diferencia de
    `_aterrizar_crudo()` (N filas, una por registro tabular), acá el
    documento completo es la unidad: **una** fila de metadata, no el
    contenido -- el contenido ya vive intacto en el bucket (`archivo_url`).
    `sha256` es lo que agrega valor real acá: detecta si el mismo archivo
    se subió dos veces (Drive reenvía, un proveedor manda la misma
    factura otra vez) sin tener que abrirlo."""
    contenido = ruta.read_bytes()
    payload = {
        "fileName": ruta.name,
        "contentType": {".pdf": "application/pdf"}.get(ruta.suffix.lower(), "application/octet-stream"),
        "size": len(contenido),
        "sha256": hashlib.sha256(contenido).hexdigest(),
    }
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO raw_ingestions (tenant_id, source, raw_payload, archivo_url, processed) VALUES (%s, %s, %s, %s, true)",
            (tenant_id, source, psycopg2.extras.Json(payload), archivo_url),
        )
    conn.commit()


def _cliente_bucket():
    """Cliente S3 apuntando al bucket configurado por `BUCKET_*` -- MinIO
    local hoy (docs/18 paso 5), migrable a un proveedor externo (B2/R2)
    sin tocar código, solo cambiando estas 5 variables de entorno."""
    usa_ssl = os.environ.get("BUCKET_USE_SSL", "true") == "true"
    return boto3.client(
        "s3",
        endpoint_url=f"{'https' if usa_ssl else 'http'}://{os.environ['BUCKET_ENDPOINT']}",
        aws_access_key_id=os.environ["BUCKET_ACCESS_KEY"],
        aws_secret_access_key=os.environ["BUCKET_SECRET_KEY"],
    )


def _copiar_a_bucket(ruta: Path, tenant_slug: str, fuente: str, cliente=None) -> str:
    """Sube el archivo original tal cual, SIN abrirlo, al bucket -- docs/17
    Rama 2: "Copia" (este paso) es un proceso separado de "Carga"
    (`aterrizar_en_bronze()`, que lo llama primero). `cliente` es
    inyectable a propósito -- sin esto, cada prueba de
    `aterrizar_en_bronze()` necesitaría un bucket real corriendo; con
    `cliente=None` (uso normal) arma uno real con `_cliente_bucket()`."""
    cliente = cliente or _cliente_bucket()
    clave = f"{tenant_slug}/{fuente}/{date.today().strftime('%Y-%m')}/{ruta.name}"
    cliente.upload_file(str(ruta), os.environ["BUCKET_NAME"], clave)
    return clave


def _descargar_de_bucket(clave: str, destino: Path, cliente=None) -> None:
    """Lo inverso de `_copiar_a_bucket()` -- agregado 2026-09-04 (docs/19,
    Etapa A/`servicio-normalizacion` `/normalizar`): la normalización a
    Silver recibe `archivo_url` (la clave que ya devolvió el aterrizaje
    en Bronze) y necesita el archivo real, no solo la clave, para poder
    mapearlo/parsearlo. `cliente` inyectable, mismo motivo que en
    `_copiar_a_bucket()` -- las pruebas no necesitan un bucket real."""
    cliente = cliente or _cliente_bucket()
    cliente.download_file(os.environ["BUCKET_NAME"], clave, str(destino))


def aterrizar_en_bronze(conn_bronze, tenant_id: str, tenant_slug: str, ruta: Path, cliente_bucket=None) -> pd.DataFrame | None:
    """Aterriza el archivo en Bronze (`raw_ingestions`) -- `conn_bronze`
    tiene que ser una conexión a `nymoflow_bronze`, y esta función nunca
    toca Silver ni Core (docs/19 sección 1.1). Para un archivo tabular
    (`.xlsx`/`.csv`) devuelve el DataFrame ya leído, para que
    `normalizar_a_silver()` no tenga que releer el archivo.

    **Agregado 2026-08-29**: para cualquier otro tipo (hoy: `.pdf`) no hay
    filas que devolver -- se aterriza como metadata de un solo documento
    (`_aterrizar_no_tabular()`) y devuelve `None`. El llamador (`servicio-
    normalizacion`, `procesar_factura_compra()`) decide qué hacer con eso
    según el tipo -- esta función no sabe nada de facturas ni de extracción,
    solo de aterrizar en Bronze.

    `tenant_slug` es nuevo (2026-08-28, docs/18 paso 7) -- antes esta
    función solo recibía `tenant_id` (UUID), pero la clave del bucket
    necesita el slug legible, no el UUID. Orden importante: sube al bucket
    ANTES de leer/insertar -- si el `INSERT` de abajo falla, el archivo ya
    quedó a salvo y se puede reintentar solo la parte de Postgres."""
    clave = _copiar_a_bucket(ruta, tenant_slug, ruta.stem, cliente_bucket)
    if ruta.suffix.lower() not in TIPOS_TABULARES:
        _aterrizar_no_tabular(conn_bronze, tenant_id, f"archivo:{ruta.name}", ruta, archivo_url=clave)
        return None
    df = pd.read_excel(ruta) if ruta.suffix == ".xlsx" else pd.read_csv(ruta)
    _aterrizar_crudo(conn_bronze, tenant_id, f"archivo:{ruta.name}", df, archivo_url=clave)
    return df


MODELO_EXTRACCION_FACTURA = "claude-sonnet-5"

# Los mismos 8 campos que docs/taller-pdf-a-tabla.md ya promete extraer a
# mano frente al cliente -- no se inventó una lista nueva acá.
GRAMATICA_FACTURA = """
{
  "numero_factura": "<string, o null si no aparece>",
  "fecha_emision": "<AAAA-MM-DD, o null si no aparece>",
  "nit_proveedor": "<string, o null si no aparece>",
  "nombre_proveedor": "<string, o null si no aparece>",
  "subtotal": "<number, o null si no aparece>",
  "iva": "<number, o null si no aparece>",
  "total": "<number, o null si no aparece>",
  "concepto": "<string breve, o null si no aparece>",
  "confianza": "alta" | "media" | "baja",
  "notas": "<qué te hizo dudar, si aplica>"
}
"""


class ExtraccionFacturaIncompleta(ValueError):
    pass


def _validar_extraccion_factura(extraccion: dict) -> None:
    """Pura -- sin DB. `events.event_date` es NOT NULL -- si Claude no
    encontró la fecha en el documento, mejor fallar acá con un mensaje
    claro que insertar un dato inventado o dejar que Postgres reviente con
    un error de columna. Mismo criterio que ya usa el resto del sistema
    (`motor_ejecucion.py`: "todavía no implementada" en vez de inventar
    un número)."""
    if not extraccion.get("fecha_emision"):
        raise ExtraccionFacturaIncompleta("no se encontró 'fecha_emision' en la factura -- no se puede crear el evento de compra sin fecha")
    if extraccion.get("total") is None:
        raise ExtraccionFacturaIncompleta("no se encontró 'total' en la factura")


def extraer_factura_pdf(ruta: Path, costos=None) -> dict:
    """Lee una factura de compra en PDF y extrae los mismos 8 campos que
    `docs/taller-pdf-a-tabla.md` ya promete a mano (número, fecha, NIT,
    proveedor, subtotal, IVA, total, concepto). Mismo espíritu que
    `proponer_mapeo()` -- Claude, salida con JSON schema, nunca se aplica
    en silencio -- pero la fuente acá es el documento completo, no
    columnas de un archivo tabular. Requiere ANTHROPIC_API_KEY."""
    import anthropic

    client = anthropic.Anthropic()
    pdf_b64 = base64.standard_b64encode(ruta.read_bytes()).decode("ascii")

    respuesta = client.messages.create(
        model=MODELO_EXTRACCION_FACTURA,
        max_tokens=1024,
        system=(
            "Sos quien extrae datos de facturas de compra en PDF para "
            "cargarlas a un sistema contable. Analizá el documento y "
            f"devolvé exactamente esta forma:\n{GRAMATICA_FACTURA}\n"
            "Si un campo no aparece en la factura, usá null -- nunca "
            "inventes un valor. Si algo genera duda (calidad de escaneo, "
            "campo ambiguo), marcá 'confianza' media/baja y explicá en "
            "'notas' -- no lo ocultes para que la extracción se vea más limpia."
        ),
        messages=[{
            "role": "user",
            "content": [
                {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": pdf_b64}},
                {"type": "text", "text": "Extraé los datos de esta factura."},
            ],
        }],
        output_config={
            "format": {
                "type": "json_schema",
                "schema": {
                    "type": "object",
                    "properties": {
                        "numero_factura": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                        "fecha_emision": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                        "nit_proveedor": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                        "nombre_proveedor": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                        "subtotal": {"anyOf": [{"type": "number"}, {"type": "null"}]},
                        "iva": {"anyOf": [{"type": "number"}, {"type": "null"}]},
                        "total": {"anyOf": [{"type": "number"}, {"type": "null"}]},
                        "concepto": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                        "confianza": {"type": "string", "enum": ["alta", "media", "baja"]},
                        "notas": {"type": "string"},
                    },
                    "required": ["numero_factura", "fecha_emision", "nit_proveedor", "nombre_proveedor",
                                 "subtotal", "iva", "total", "concepto", "confianza", "notas"],
                    "additionalProperties": False,
                },
            }
        },
    )
    if costos is not None:
        costos.registrar(MODELO_EXTRACCION_FACTURA, respuesta.usage)

    extraccion = json.loads(next(b.text for b in respuesta.content if b.type == "text"))
    _validar_extraccion_factura(extraccion)
    return extraccion


def normalizar_factura_a_silver(conn_silver, tenant_id: str, extraccion: dict) -> dict:
    """Traduce lo que devolvió `extraer_factura_pdf()` a Silver -- SIN
    tablas nuevas, reusando exactamente el mismo modelo genérico que ya
    usan los archivos tabulares: el proveedor es una `entities.entity_type
    ='proveedor'` (upsert por NIT, idempotente -- mismo criterio que
    `normalizar_entidades()`), y la compra un `events.event_type='compra'`
    enlazado a esa entidad, con lo que no encaja en columnas reales
    (`numero_factura`, `subtotal`, `iva`, `concepto`) en `metadata`.

    Así "cuánto le compré a este proveedor" o "cuánto gasté en insumos
    este mes" son preguntas que ya sabe responder el motor de capacidades
    existente, sumando `events.amount` -- no hace falta nada nuevo en Gold.

    Sin pruebas automatizadas todavía -- mismo estado honesto que
    `normalizar_a_silver()` (ver su docstring): requiere Postgres real,
    no se armó un fake de `fetchone()` para esto en esta sesión."""
    nit = extraccion.get("nit_proveedor") or "sin_nit"
    with conn_silver.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            "SELECT id FROM entities WHERE tenant_id=%s AND entity_type='proveedor' AND attributes->>'external_id'=%s",
            (tenant_id, nit),
        )
        proveedor = cur.fetchone()
        proveedor_nuevo = proveedor is None
        if proveedor_nuevo:
            cur.execute(
                "INSERT INTO entities (tenant_id, entity_type, name, attributes) VALUES (%s,'proveedor',%s,%s) RETURNING id",
                (tenant_id, extraccion.get("nombre_proveedor") or nit,
                 psycopg2.extras.Json({"external_id": nit, "nit": nit})),
            )
            proveedor = cur.fetchone()

        cur.execute(
            "INSERT INTO events (tenant_id, entity_id, event_type, event_date, amount, metadata) "
            "VALUES (%s,%s,'compra',%s,%s,%s)",
            (tenant_id, proveedor["id"], extraccion["fecha_emision"], extraccion["total"],
             psycopg2.extras.Json({
                 "numero_factura": extraccion.get("numero_factura"),
                 "nombre_proveedor": extraccion.get("nombre_proveedor"),
                 "subtotal": extraccion.get("subtotal"),
                 "iva": extraccion.get("iva"),
                 "concepto": extraccion.get("concepto"),
             })),
        )
    conn_silver.commit()
    return {"tipo": "compra", "proveedor_id": str(proveedor["id"]), "proveedor_nuevo": proveedor_nuevo}


def procesar_factura_compra(conn_bronze, conn_silver, tenant_id: str, tenant_slug: str, ruta: Path,
                             cliente_bucket=None, costos=None) -> dict:
    """Orquesta Bronze + extracción + Silver para una factura de compra en
    PDF -- mismo rol que `cargar_archivo()` cumple para archivos
    tabulares, cada paso con su propia conexión (docs/19 sección 1.1)."""
    aterrizar_en_bronze(conn_bronze, tenant_id, tenant_slug, ruta, cliente_bucket)  # None -- ver docstring
    extraccion = extraer_factura_pdf(ruta, costos)
    return normalizar_factura_a_silver(conn_silver, tenant_id, extraccion)


def normalizar_a_silver(conn_silver, conn_core, tenant_id: str, df: pd.DataFrame, mapeo: dict,
                         desde_fecha: date | None, origen_mapeo: str = "manual") -> dict:
    """Normaliza a Silver (`entities`/`events`) y actualiza el catálogo en
    Core -- `conn_silver`/`conn_core` tienen que ser conexiones a
    `nymoflow_silver`/`nymoflow_core`; esta función nunca inserta en
    `raw_ingestions` (Bronze), eso ya lo hizo `aterrizar_en_bronze()` antes
    (docs/19 sección 1.1). Requiere conexión real a Postgres -- NO se
    probó contra una base real en esta sesión (sin acceso), solo la
    normalización pura de arriba tiene pruebas automatizadas."""
    status_diccionario = "confirmado" if origen_mapeo == "manual" else "sugerido"

    if mapeo["tipo"] == "entidad":
        filas = normalizar_entidades(df, mapeo)
        nuevas = 0
        with conn_silver.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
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
        conn_silver.commit()
        _actualizar_diccionario(conn_core, tenant_id, mapeo["entity_type"], mapeo["columnas"], status_diccionario)
        return {"tipo": "entidad", "nuevas": nuevas, "procesadas": len(filas)}

    # tipo == "evento"
    filas = normalizar_eventos(df, mapeo, desde_fecha)
    insertados = 0
    with conn_silver.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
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
    conn_silver.commit()
    return {"tipo": "evento", "insertados": insertados, "procesadas": len(filas)}


def cargar_archivo(conn_bronze, conn_silver, conn_core, tenant_id: str, tenant_slug: str, ruta: Path, mapeo: dict,
                    desde_fecha: date | None, origen_mapeo: str = "manual", cliente_bucket=None) -> dict:
    """Conveniencia para el laboratorio/CLI: encadena aterrizaje + normalización,
    cada una con su conexión (nunca la misma para las dos). En
    `servicio-normalizacion` (producción, docs/20) estas dos llamadas son
    pasos HTTP separados, disparados por eventos distintos de n8n -- acá
    se encadenan en una sola función solo porque el CLI del laboratorio
    corre las dos cosas en la misma invocación.

    Defensivo (2026-08-29): `cargar_tenant()` solo lista `.csv`/`.xlsx` en
    la carpeta del tenant, así que esta función nunca debería recibir un
    archivo no tabular en la práctica -- pero si algún día pasa, mejor un
    mensaje claro acá que un `TypeError` de `normalizar_a_silver()`
    intentando iterar un `None` como si fuera un DataFrame."""
    df = aterrizar_en_bronze(conn_bronze, tenant_id, tenant_slug, ruta, cliente_bucket)
    if df is None:
        return {"tipo": "no_tabular", "nota": f"{ruta.name} no es tabular -- aterrizado en Bronze, sin normalizar (usar procesar_factura_compra() para facturas)"}
    return normalizar_a_silver(conn_silver, conn_core, tenant_id, df, mapeo, desde_fecha, origen_mapeo)


_SLUG_VALIDO = re.compile(r"^[a-z][a-z0-9_]*$")


def conectar(dbname: str):
    """Las 4 bases (bronze/silver/gold/core) viven en el mismo servidor
    Postgres, mismo host/usuario/password (migraciones/005) -- lo único
    que cambia por capa es `dbname`."""
    return psycopg2.connect(
        host=os.environ["DB_HOST"], dbname=dbname,
        user=os.environ["DB_USER"], password=os.environ["DB_PASSWORD"],
    )


def conectar_tenant(dbname: str, tenant_slug: str):
    """Conecta y fija `search_path` al esquema del cliente -- ninguna
    consulta de arriba necesita calificar tabla por esquema a mano
    (docs/19 sección 3, docs/20 paso 2). Valida el slug antes de
    interpolarlo en el SQL -- `SET search_path` no admite parámetros
    (`%s`) como los `INSERT`/`SELECT` de arriba, así que esta validación
    es la única defensa contra un slug con SQL suelto."""
    if not _SLUG_VALIDO.match(tenant_slug):
        raise ValueError(f"slug de tenant inválido: {tenant_slug!r}")
    conn = conectar(dbname)
    with conn.cursor() as cur:
        cur.execute(f"SET search_path TO {tenant_slug}, public")
    return conn


def cargar_tenant(tenant_id: str, tenant_slug: str, desde_fecha: date | None = None, costos=None) -> None:
    """Funciona para cualquier carpeta `laboratorio-tenants/<carpeta>/`, no
    solo las 4 ya conocidas en MAPEOS_REFERENCIA -- un tenant nuevo sin mapeo escrito a
    mano cae automáticamente en `resolver_mapeo()` -> `proponer_mapeo()`.
    `tenant_slug` es el nombre de la carpeta, que ya es el esquema del
    cliente en las 3 bases (docs/17). Abre una conexión por capa y las
    cierra al terminar -- nunca reutiliza una conexión entre capas."""
    ruta = RAIZ / tenant_slug
    archivos = sorted(f.name for f in ruta.iterdir() if f.suffix in (".csv", ".xlsx"))

    conn_bronze = conectar_tenant("nymoflow_bronze", tenant_slug)
    conn_silver = conectar_tenant("nymoflow_silver", tenant_slug)
    conn_core = conectar_tenant("nymoflow_core", tenant_slug)
    try:
        resueltos = [(archivo, *resolver_mapeo(tenant_slug, archivo, ruta / archivo, costos)) for archivo in archivos]

        # Entidades primero -- los eventos necesitan poder encontrarlas por external_id.
        for archivo, mapeo, origen, _comparacion in resueltos:
            if mapeo["tipo"] == "entidad":
                r = cargar_archivo(conn_bronze, conn_silver, conn_core, tenant_id, tenant_slug, ruta / archivo, mapeo, desde_fecha, origen)
                print(f"  {archivo} ({origen}): {r['nuevas']} entidades nuevas ({r['procesadas']} procesadas)")
        for archivo, mapeo, origen, _comparacion in resueltos:
            if mapeo["tipo"] == "evento":
                r = cargar_archivo(conn_bronze, conn_silver, conn_core, tenant_id, tenant_slug, ruta / archivo, mapeo, desde_fecha, origen)
                print(f"  {archivo} ({origen}): {r['insertados']} eventos insertados ({r['procesadas']} procesadas)")
    finally:
        conn_bronze.close()
        conn_silver.close()
        conn_core.close()


def aterrizar_archivo_unico(tenant_id: str, tenant_slug: str, ruta: Path) -> None:
    """Aterriza UN solo archivo en Bronze, en cualquier ruta -- no tiene
    que estar dentro de `laboratorio-tenants/<tenant_slug>/`. Esto es lo
    que llama n8n por CLI en el flujo por evento (docs/18 paso 9 punto 4):
    descarga un archivo nuevo a una ruta temporal y aterriza SOLO eso,
    nada de Silver -- `servicio-normalizacion` (docs/19/20) es quien
    dispara la normalización después, aparte, por HTTP. A propósito no
    devuelve nada de Silver/mapeo: aterrizar en Bronze no necesita saber
    cómo se va a normalizar el archivo, esa decisión es de la etapa
    siguiente."""
    conn_bronze = conectar_tenant("nymoflow_bronze", tenant_slug)
    try:
        aterrizar_en_bronze(conn_bronze, tenant_id, tenant_slug, ruta)
    finally:
        conn_bronze.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--tenant", required=True, help="nombre de la carpeta en laboratorio-tenants/ (cualquiera, no solo las 4 conocidas) -- también el esquema del cliente en las 3 bases")
    parser.add_argument("--tenant-id", required=True, help="UUID real del tenant en Postgres")
    parser.add_argument("--desde-fecha", type=date.fromisoformat, default=None)
    parser.add_argument("--archivo", type=Path, default=None,
                         help="si se pasa, aterriza SOLO este archivo en Bronze (ruta completa, puede estar fuera de laboratorio-tenants/) -- uso: flujo por evento vía n8n (docs/18 paso 9), NO normaliza a Silver. Si se omite, procesa toda la carpeta laboratorio-tenants/<tenant>/ de punta a punta (Bronze+Silver) -- uso: carga histórica/laboratorio")
    args = parser.parse_args()

    print(f"Cargando {args.tenant}...")
    if args.archivo:
        aterrizar_archivo_unico(args.tenant_id, args.tenant, args.archivo)
        print(f"  {args.archivo.name}: aterrizado en Bronze (normalización a Silver la dispara servicio-normalizacion aparte)")
    else:
        cargar_tenant(args.tenant_id, args.tenant, args.desde_fecha)
