"""Pruebas de `conectar_core()`/`guardar_conversacion()` — agregado
2026-09-03 (docs/23, tarea sobre A7): `/procesar` ahora guarda la
conversación él mismo, en `nymoflow_core.<tenant_slug>.conversations`, en
vez de que lo haga un nodo Postgres de n8n con una consulta estática que
no puede apuntar a un esquema distinto según el tenant.

Sin base de datos real -- `conectar_core` se monkeypatchea para las
pruebas de `guardar_conversacion`; la validación de slug (la parte que sí
importa probar sin red) se prueba directo.

Correr con: pytest servicio-razonamiento/tests/test_guardar_conversacion.py -v
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("ANTHROPIC_API_KEY", "sk-ant-test-fake-key-para-pruebas")

sys.path.insert(0, str(Path(__file__).parent.parent))
import main  # noqa: E402


def test_conectar_core_rechaza_slug_con_sql_suelto():
    # Si esto no fallara acá, un slug malicioso llegaría al f-string de
    # `SET search_path` sin pasar por parámetros (%s) -- única defensa
    # posible, mismo criterio que laboratorio-tenants/ingesta.py.
    import pytest
    with pytest.raises(ValueError):
        main.conectar_core("tienda; DROP TABLE tenants;--")


def test_conectar_core_rechaza_slug_vacio():
    import pytest
    with pytest.raises(ValueError):
        main.conectar_core("")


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
        self.consultas = []
        self.commits = 0
        self.cerrada = False

    def cursor(self):
        return _CursorFalso(self.consultas)

    def commit(self):
        self.commits += 1

    def close(self):
        self.cerrada = True


def test_guardar_conversacion_inserta_con_los_valores_correctos(monkeypatch):
    conn_falsa = _ConexionFalsa()
    monkeypatch.setattr(main, "conectar_core", lambda slug: conn_falsa)

    main.guardar_conversacion("tienda_prueba", "tenant-x", "573000000000", "pregunta", "respuesta", 0.001234)

    inserts = [v for q, v in conn_falsa.consultas if q == "INSERT"]
    assert len(inserts) == 1
    assert inserts[0] == ("tenant-x", "573000000000", "pregunta", "respuesta", 0.001234)
    assert conn_falsa.commits == 1
    assert conn_falsa.cerrada is True  # la conexión se cierra siempre, incluso si algo falla después (finally)


def test_guardar_conversacion_no_revienta_si_falla_la_conexion(monkeypatch, capsys):
    # Best-effort a propósito (ver docstring del módulo, main.py): perder
    # el registro de una conversación no debería impedir que /procesar
    # termine y el cliente reciba su respuesta por WhatsApp.
    def _conectar_que_falla(slug):
        raise RuntimeError("Postgres no responde")

    monkeypatch.setattr(main, "conectar_core", _conectar_que_falla)

    main.guardar_conversacion("tienda_prueba", "tenant-x", "573000000000", "pregunta", "respuesta", 0.0)  # no debe lanzar

    salida = capsys.readouterr().out
    assert "guardar_conversacion" in salida
    assert "tienda_prueba" in salida
