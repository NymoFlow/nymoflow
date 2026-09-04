"""Pruebas de la parte pura de ingesta.py (normalización y validación de
mapeos) — sin base de datos ni API de Claude real. `proponer_mapeo()`
(2026-09-04) sí tiene prueba, con el cliente de Anthropic mockeado —
cubre el armado del schema/la conversión de la respuesta, no la calidad
del mapeo que proponga Claude de verdad (eso solo se valida con la API
real, como ya pasó en sesión el 2026-09-04 y encontró un bug real de
schema). `cargar_archivo` (conexión real a Postgres) sigue sin probar acá
— ver docs/13-plan-de-trabajo-mvp.md Fase 2.

Correr con: pytest laboratorio-tenants/tests/test_ingesta.py -v
"""

import hashlib
import json
import sys
import types
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import ingesta


def test_normalizar_entidades_tenant_002():
    df = pd.DataFrame([{"SKU": "P0001", "Nombre": "Gaseosa A", "Categoria": "Bebidas", "PrecioUnitario": 3000, "CostoUnitario": 1800}])
    mapeo = ingesta.MAPEOS_REFERENCIA["tenant_002"]["productos.xlsx"]
    resultado = ingesta.normalizar_entidades(df, mapeo)
    assert resultado[0]["entity_type"] == "producto"
    assert resultado[0]["external_id"] == "P0001"
    assert resultado[0]["name"] == "Gaseosa A"
    assert resultado[0]["attributes"]["precio_unitario"] == 3000


def test_normalizar_eventos_erp_convierte_fecha_dd_mm_aaaa():
    # Caso real que motivó agregar formato_fecha al mapeo: el ERP viejo
    # usa DD/MM/AAAA, no ISO -- si esto no convierte bien, todo el resto
    # del sistema (que asume ISO) rompe silenciosamente.
    df = pd.DataFrame([{"COD_ART": "ART0001", "FEC_MOV": "19/03/2026", "CANT": 8, "IMPORTE": 66532.0, "TIPO_MOV": "VTA"}])
    mapeo = ingesta.MAPEOS_REFERENCIA["tenant_005"]["ERP_export.csv"]
    resultado = ingesta.normalizar_eventos(df, mapeo)
    assert resultado[0]["event_date"] == "2026-03-19"
    assert resultado[0]["quantity"] == 8


def test_normalizar_eventos_filtra_por_desde_fecha():
    df = pd.DataFrame([
        {"Fecha": "2026-08-01", "Cantidad": 1, "Total": 1000, "SKU": "P1", "Producto": "X"},
        {"Fecha": "2026-08-10", "Cantidad": 2, "Total": 2000, "SKU": "P1", "Producto": "X"},
    ])
    mapeo = ingesta.MAPEOS_REFERENCIA["tenant_002"]["ventas.xlsx"]
    resultado = ingesta.normalizar_eventos(df, mapeo, desde_fecha=date(2026, 8, 5))
    assert len(resultado) == 1
    assert resultado[0]["event_date"] == "2026-08-10"


# ---------------------------------------------------------------------------
# validar_mapeo_estructura — la validación que atrapa un mapeo mal armado
# (propio o propuesto por Sonnet) antes de intentar usarlo contra la base.
# ---------------------------------------------------------------------------

def test_validar_mapeo_acepta_mapeo_bien_formado():
    mapeo = {"tipo": "entidad", "entity_type": "producto", "id_columna": "SKU", "columnas": {"name": "Nombre"}}
    ingesta.validar_mapeo_estructura(mapeo, ["SKU", "Nombre", "Precio"])  # no debe lanzar


def test_validar_mapeo_rechaza_columna_inexistente():
    mapeo = {"tipo": "entidad", "entity_type": "producto", "id_columna": "SKU", "columnas": {"name": "ColumnaFantasma"}}
    with pytest.raises(ingesta.MapeoInvalido):
        ingesta.validar_mapeo_estructura(mapeo, ["SKU", "Nombre"])


def test_validar_mapeo_entidad_requiere_name():
    mapeo = {"tipo": "entidad", "entity_type": "producto", "id_columna": "SKU", "columnas": {}}
    with pytest.raises(ingesta.MapeoInvalido):
        ingesta.validar_mapeo_estructura(mapeo, ["SKU"])


def test_validar_mapeo_evento_requiere_event_date():
    mapeo = {"tipo": "evento", "event_type": "venta", "entidad_columna": "SKU", "columnas": {}}
    with pytest.raises(ingesta.MapeoInvalido):
        ingesta.validar_mapeo_estructura(mapeo, ["SKU"])


def test_validar_mapeo_rechaza_tipo_invalido():
    mapeo = {"tipo": "otra_cosa", "columnas": {}}
    with pytest.raises(ingesta.MapeoInvalido):
        ingesta.validar_mapeo_estructura(mapeo, [])


# ---------------------------------------------------------------------------
# proponer_mapeo -- Anthropic no soporta un objeto de claves libres en
# salida estructurada (bug real encontrado 2026-09-04, primera vez que
# esta función corrió contra la API real -- ver ingesta.py para el detalle
# completo). "columnas" se pide como lista de pares y se convierte a dict
# después -- esto prueba esa conversión, con el cliente de Anthropic
# mockeado (se importa de forma perezosa dentro de la función, así que
# alcanza con reemplazarlo en sys.modules antes de llamar).
# ---------------------------------------------------------------------------

class _BloqueTextoFalso:
    def __init__(self, text):
        self.type = "text"
        self.text = text


class _RespuestaClaudeFalsa:
    def __init__(self, contenido: dict):
        self.content = [_BloqueTextoFalso(json.dumps(contenido))]
        self.usage = None


def test_proponer_mapeo_convierte_columnas_de_lista_a_diccionario(monkeypatch):
    respuesta_cruda = {
        "tipo": "entidad", "entity_type": "producto", "event_type": None,
        "id_columna": "SKU", "entidad_columna": None,
        "columnas": [
            {"campo_canonico": "name", "columna_origen": "Nombre"},
            {"campo_canonico": "attributes.precio_unitario", "columna_origen": "Precio"},
        ],
        "formato_fecha": None, "metadata_columnas": [],
        "confianza": "alta", "notas": "",
    }

    class _MensajesFalsos:
        def create(self, **kwargs):
            return _RespuestaClaudeFalsa(respuesta_cruda)

    class _AnthropicFalso:
        def __init__(self):
            self.messages = _MensajesFalsos()

    monkeypatch.setitem(sys.modules, "anthropic", types.SimpleNamespace(Anthropic=_AnthropicFalso))

    mapeo = ingesta.proponer_mapeo("productos.xlsx", ["SKU", "Nombre", "Precio"], [{"SKU": "P1", "Nombre": "Café", "Precio": 3000}])

    # la forma final tiene que ser un dict normal -- exactamente lo mismo
    # que ya espera validar_mapeo_estructura/normalizar_entidades/MAPEOS_REFERENCIA,
    # aunque la API la haya devuelto como lista de pares
    assert mapeo["columnas"] == {"name": "Nombre", "attributes.precio_unitario": "Precio"}


# ---------------------------------------------------------------------------
# comparar_mapeos — el "golden set" del mapeo automático: monitorea qué tan
# bien lo hizo el agente contra un mapeo de referencia, nunca lo reemplaza
# (decisión de sesión 2026-08-11: el agente siempre arma el mapeo, incluso
# para los tenants de laboratorio, que existen para probar justo esto).
# ---------------------------------------------------------------------------

def test_comparar_mapeos_detecta_coincidencia_total():
    referencia = ingesta.MAPEOS_REFERENCIA["tenant_002"]["productos.xlsx"]
    resultado = ingesta.comparar_mapeos(referencia, referencia)
    assert resultado["tipo_coincide"] is True
    assert resultado["entity_type_coincide"] is True
    assert resultado["campos_que_el_agente_no_encontro"] == []


def test_comparar_mapeos_detecta_campo_faltante():
    referencia = {"tipo": "entidad", "entity_type": "producto", "columnas": {"name": "Nombre", "attributes.precio": "Precio"}}
    propuesto = {"tipo": "entidad", "entity_type": "producto", "columnas": {"name": "Nombre"}}  # el agente no vio "Precio"
    resultado = ingesta.comparar_mapeos(propuesto, referencia)
    assert resultado["campos_que_el_agente_no_encontro"] == ["attributes.precio=Precio"]


# ---------------------------------------------------------------------------
# tenant_003/pedidos.csv — corregido 2026-08-11 (docs/16 sección B.4/C.4):
# "pedido" pasó de evento a entidad, porque la acción controlada de Fase 6
# (cambiar prioridad) necesita algo con estado mutable, no algo que ya pasó.
# ---------------------------------------------------------------------------

def test_normalizar_entidades_tenant_003_pedido_como_entidad():
    df = pd.DataFrame([{
        "pedido_id": "PED-00001", "cliente": "Ana Gómez", "fecha": "2026-08-10",
        "producto": "Filtro de aceite", "cantidad": 3, "estado": "pendiente", "prioridad": "normal",
    }])
    mapeo = ingesta.MAPEOS_REFERENCIA["tenant_003"]["pedidos.csv"]
    resultado = ingesta.normalizar_entidades(df, mapeo)
    assert resultado[0]["entity_type"] == "pedido"
    assert resultado[0]["external_id"] == "PED-00001"
    assert resultado[0]["name"] == "PED-00001"
    assert resultado[0]["attributes"]["prioridad"] == "normal"
    assert resultado[0]["attributes"]["cliente"] == "Ana Gómez"


# ---------------------------------------------------------------------------
# _aterrizar_crudo — Bronze, corregido 2026-08-11 (docs/16 sección B.3/C.3):
# antes ningún código escribía en raw_ingestions.
# ---------------------------------------------------------------------------

class _CursorFalso:
    def __init__(self, consultas):
        self._consultas = consultas

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def execute(self, query, valores=None):
        self._consultas.append((query.strip().split()[0], valores))


class _ConexionFalsa:
    def __init__(self):
        self.consultas: list[tuple[str, object]] = []
        self.commits = 0

    def cursor(self, cursor_factory=None):
        return _CursorFalso(self.consultas)

    def commit(self):
        self.commits += 1


def test_aterrizar_crudo_inserta_una_fila_por_registro_del_archivo():
    df = pd.DataFrame([{"a": 1}, {"a": 2}, {"a": 3}])
    conn = _ConexionFalsa()
    ingesta._aterrizar_crudo(conn, "tenant-x", "archivo:prueba.csv", df)
    inserts = [q for q, _v in conn.consultas if q == "INSERT"]
    assert len(inserts) == 3
    assert conn.commits == 1


def test_aterrizar_crudo_convierte_nan_a_null_json_valido():
    # Bug real encontrado 2026-08-28 probando A8 con un archivo real de
    # Drive (tenant_002/ventas.xlsx, celda de SKU vacía): sin pasar por
    # _limpiar(), el NaN de pandas llegaba tal cual a json.dumps(), que lo
    # escribe como el literal Python `NaN` -- no es JSON válido, Postgres
    # rechazaba el INSERT con "invalid input syntax for type json". Los
    # DataFrames sintéticos de las otras pruebas nunca tienen huecos, por
    # eso esto no se detectó hasta probar contra un Excel real.
    df = pd.DataFrame([{"sku": float("nan"), "nombre": "Café Clásico"}])
    conn = _ConexionFalsa()
    ingesta._aterrizar_crudo(conn, "tenant-x", "archivo:ventas.xlsx", df)

    _, valores = conn.consultas[0]
    payload = valores[2]  # (tenant_id, source, raw_payload, archivo_url)
    assert payload.adapted["sku"] is None  # NaN -> None, nunca el float NaN

    contenido = payload.dumps(payload.adapted)
    assert "NaN" not in contenido  # el literal inválido no debe aparecer
    assert json.loads(contenido)["sku"] is None  # revienta si no es JSON válido de verdad


# ---------------------------------------------------------------------------
# Separación por capa (docs/19 sección 1.1, 2026-08-25): aterrizar_en_bronze
# y normalizar_a_silver usan conexiones distintas, cada una tocando solo su
# base -- ninguna conexión puede escribir en dos bases a la vez. Estas
# pruebas verifican que la separación es real, no solo un comentario.
# ---------------------------------------------------------------------------

def test_aterrizar_en_bronze_solo_usa_su_conexion(tmp_path, monkeypatch):
    monkeypatch.setenv("BUCKET_NAME", "nymoflow-raw")
    archivo = tmp_path / "prueba.csv"
    archivo.write_text("a,b\n1,2\n3,4\n")
    conn_bronze = _ConexionFalsa()
    cliente_bucket = _ClienteBucketFalso()
    df = ingesta.aterrizar_en_bronze(conn_bronze, "tenant-x", "tenant_002", archivo, cliente_bucket)
    assert len(df) == 2  # el DataFrame se devuelve para que normalizar_a_silver no relea el archivo
    inserts = [q for q, _v in conn_bronze.consultas if q == "INSERT"]
    assert len(inserts) == 2
    assert conn_bronze.commits == 1


# ---------------------------------------------------------------------------
# _copiar_a_bucket / aterrizar_en_bronze sube al bucket -- agregado
# 2026-08-28 (docs/17 Rama 2, docs/18 paso 5/7): antes el archivo original
# se leía y se descartaba, sin guardar copia en ningún lado. `cliente` es
# inyectable a propósito -- estas pruebas no necesitan un bucket real.
# ---------------------------------------------------------------------------

class _ClienteBucketFalso:
    def __init__(self, contenido_para_descargar: bytes = b""):
        self.subidas: list[tuple[str, str, str]] = []  # (ruta, bucket, clave)
        self.descargas: list[tuple[str, str]] = []  # (bucket, clave)
        self._contenido_para_descargar = contenido_para_descargar

    def upload_file(self, ruta, bucket, clave):
        self.subidas.append((ruta, bucket, clave))

    def download_file(self, bucket, clave, destino):
        self.descargas.append((bucket, clave))
        Path(destino).write_bytes(self._contenido_para_descargar)


def test_copiar_a_bucket_arma_la_clave_esperada_y_sube_el_archivo(tmp_path, monkeypatch):
    monkeypatch.setenv("BUCKET_NAME", "nymoflow-raw")
    archivo = tmp_path / "ventas.xlsx"
    archivo.write_text("contenido cualquiera")
    cliente = _ClienteBucketFalso()

    clave = ingesta._copiar_a_bucket(archivo, "tenant_002", "ventas", cliente)

    assert clave.startswith("tenant_002/ventas/")
    assert clave.endswith("/ventas.xlsx")
    assert len(cliente.subidas) == 1
    ruta_subida, bucket_subido, clave_subida = cliente.subidas[0]
    assert ruta_subida == str(archivo)
    assert bucket_subido == "nymoflow-raw"
    assert clave_subida == clave


def test_aterrizar_en_bronze_sube_al_bucket_antes_de_insertar(tmp_path, monkeypatch):
    monkeypatch.setenv("BUCKET_NAME", "nymoflow-raw")
    archivo = tmp_path / "prueba.csv"
    archivo.write_text("a,b\n1,2\n")
    conn_bronze = _ConexionFalsa()
    cliente_bucket = _ClienteBucketFalso()

    ingesta.aterrizar_en_bronze(conn_bronze, "tenant-x", "tenant_002", archivo, cliente_bucket)

    assert len(cliente_bucket.subidas) == 1  # el original se subió, no solo su contenido parseado
    _, _bucket, clave_subida = cliente_bucket.subidas[0]
    inserts = [v for q, v in conn_bronze.consultas if q == "INSERT"]
    assert all(valores[3] == clave_subida for valores in inserts)  # archivo_url es la posición 4 del INSERT (tenant_id, source, raw_payload, archivo_url, ...)


def test_descargar_de_bucket_pide_la_clave_correcta_y_escribe_el_contenido(tmp_path, monkeypatch):
    monkeypatch.setenv("BUCKET_NAME", "nymoflow-raw")
    cliente = _ClienteBucketFalso(contenido_para_descargar=b"contenido real del archivo")
    destino = tmp_path / "descargado.xlsx"

    ingesta._descargar_de_bucket("tenant_002/ventas/2026-08/ventas.xlsx", destino, cliente)

    assert cliente.descargas == [("nymoflow-raw", "tenant_002/ventas/2026-08/ventas.xlsx")]
    assert destino.read_bytes() == b"contenido real del archivo"


def test_conectar_tenant_rechaza_slug_invalido_antes_de_intentar_conectar():
    # Si esto no fallara acá, un slug con SQL suelto llegaría al f-string de
    # `SET search_path` sin pasar por parámetros (%s) -- la única defensa
    # posible es rechazarlo antes de tocar la conexión.
    with pytest.raises(ValueError):
        ingesta.conectar_tenant("nymoflow_bronze", "tienda; DROP TABLE tenants;--")


def test_conectar_tenant_valida_slug_antes_de_leer_variables_de_entorno(monkeypatch):
    # Un slug válido debe llegar hasta el intento real de conexión (que acá
    # falla por falta de DB_HOST, no por el slug) -- confirma que la
    # validación no bloquea slugs correctos ni se salta el paso de conectar.
    monkeypatch.delenv("DB_HOST", raising=False)
    with pytest.raises(KeyError):
        ingesta.conectar_tenant("nymoflow_bronze", "tienda_prueba")


# ---------------------------------------------------------------------------
# Archivos no tabulares (PDF) -- agregado 2026-08-29, encontrado en vivo
# probando A8 con una factura real de tenant_005: aterrizar_en_bronze()
# asumía que todo era CSV/XLSX y reventaba con un archivo binario.
# ---------------------------------------------------------------------------

def test_aterrizar_no_tabular_inserta_un_solo_registro_de_metadata(tmp_path):
    archivo = tmp_path / "factura.pdf"
    archivo.write_bytes(b"%PDF-1.4 contenido de prueba, no es un PDF real")
    conn = _ConexionFalsa()

    ingesta._aterrizar_no_tabular(conn, "tenant-x", "archivo:factura.pdf", archivo, archivo_url="tenant_005/factura/2026-08/factura.pdf")

    inserts = [v for q, v in conn.consultas if q == "INSERT"]
    assert len(inserts) == 1  # el documento completo es la unidad, no una fila por algo
    assert conn.commits == 1
    payload = inserts[0][2].adapted
    assert payload["fileName"] == "factura.pdf"
    assert payload["contentType"] == "application/pdf"
    assert payload["size"] == len(archivo.read_bytes())
    assert payload["sha256"] == hashlib.sha256(archivo.read_bytes()).hexdigest()


def test_aterrizar_en_bronze_pdf_devuelve_none_pero_igual_sube_al_bucket(tmp_path, monkeypatch):
    monkeypatch.setenv("BUCKET_NAME", "nymoflow-raw")
    archivo = tmp_path / "factura.pdf"
    archivo.write_bytes(b"contenido binario cualquiera")
    conn_bronze = _ConexionFalsa()
    cliente_bucket = _ClienteBucketFalso()

    df = ingesta.aterrizar_en_bronze(conn_bronze, "tenant-x", "tenant_005", archivo, cliente_bucket)

    assert df is None  # no hay filas que devolver -- no es tabular
    assert len(cliente_bucket.subidas) == 1  # el original sí se sube al bucket, igual que un tabular
    inserts = [q for q, _v in conn_bronze.consultas if q == "INSERT"]
    assert len(inserts) == 1  # una sola fila de metadata, no N filas


def test_cargar_archivo_no_revienta_con_un_archivo_no_tabular(tmp_path, monkeypatch):
    # Defensivo -- en la práctica cargar_tenant() nunca le pasa un PDF a
    # esta función (solo lista .csv/.xlsx), pero si algún día pasa, debe
    # devolver algo claro, no un TypeError iterando un DataFrame None.
    monkeypatch.setenv("BUCKET_NAME", "nymoflow-raw")
    archivo = tmp_path / "factura.pdf"
    archivo.write_bytes(b"contenido binario cualquiera")
    conn_bronze, conn_silver, conn_core = _ConexionFalsa(), _ConexionFalsa(), _ConexionFalsa()

    resultado = ingesta.cargar_archivo(conn_bronze, conn_silver, conn_core, "tenant-x", "tenant_005",
                                        archivo, mapeo={}, desde_fecha=None, cliente_bucket=_ClienteBucketFalso())

    assert resultado["tipo"] == "no_tabular"
    assert len(conn_silver.consultas) == 0  # normalizar_a_silver ni se llamó


# ---------------------------------------------------------------------------
# Extracción de facturas (Silver) -- validación pura, sin llamar a Claude.
# ---------------------------------------------------------------------------

def test_validar_extraccion_factura_acepta_extraccion_completa():
    extraccion = {"fecha_emision": "2026-04-17", "total": 63000, "nit_proveedor": "900123456"}
    ingesta._validar_extraccion_factura(extraccion)  # no debe lanzar


def test_validar_extraccion_factura_rechaza_sin_fecha():
    extraccion = {"fecha_emision": None, "total": 63000}
    with pytest.raises(ingesta.ExtraccionFacturaIncompleta):
        ingesta._validar_extraccion_factura(extraccion)


def test_validar_extraccion_factura_rechaza_sin_total():
    extraccion = {"fecha_emision": "2026-04-17", "total": None}
    with pytest.raises(ingesta.ExtraccionFacturaIncompleta):
        ingesta._validar_extraccion_factura(extraccion)
