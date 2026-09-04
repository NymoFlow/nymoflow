"""Pruebas del corte de bucle en confirmaciones ambiguas repetidas y de
`tiene_permiso()` — sin base de datos ni API de Claude reales.

Motivo (docs/16-revision-arquitectura-mvp.md, pedido explícito de
revisión): antes de este arreglo, cada mensaje nuevo se interpretaba
primero como respuesta a la solicitud pendiente. Si el cliente en
realidad ya había cambiado de tema, `interpretar_confirmacion()` lo
marcaba "ambiguo" una y otra vez, y el sistema repetía la misma pregunta
vieja hasta que la solicitud expiraba sola a los 30 minutos — se sentía
como que el agente "se puso loco" o "quedó en bucle". Ahora, después de
`MAX_INTENTOS_AMBIGUOS` respuestas ambiguas seguidas, se abandona la
solicitud vieja y el mensaje actual se reclasifica de cero.

Correr con: pytest servicio-razonamiento/tests/test_bucle_confirmacion.py -v
"""

import os
import sys
from pathlib import Path

# main.py exige ANTHROPIC_API_KEY al importarse (construye el cliente de
# Anthropic a nivel de módulo) aunque estas pruebas nunca llamen a la API
# de verdad — se mockean clasificar_mensaje/interpretar_confirmacion.
os.environ.setdefault("ANTHROPIC_API_KEY", "sk-ant-test-fake-key-para-pruebas")

sys.path.insert(0, str(Path(__file__).parent.parent))
import main  # noqa: E402


class CursorFalso:
    def __init__(self, ejecutadas):
        self._ejecutadas = ejecutadas

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def execute(self, query, valores=None):
        self._ejecutadas.append((query.strip().split()[0], valores))

    def fetchone(self):
        return {"id": "fake-id"}  # alcanza para todo INSERT/UPDATE ... RETURNING id de este módulo

    def fetchall(self):
        return []


class ConexionFalsa:
    def __init__(self):
        self.ejecutadas: list[tuple[str, object]] = []
        self.commits = 0

    def cursor(self, cursor_factory=None):
        return CursorFalso(self.ejecutadas)

    def commit(self):
        self.commits += 1


def _mensaje(text: str) -> "main.MensajeEntrante":
    return main.MensajeEntrante(tenant_id="tenant-x", tenant_slug="tenant_x", vertical="retail", user_phone="573000000000", text=text)


# ---------------------------------------------------------------------------
# Corte de bucle
# ---------------------------------------------------------------------------

def test_ambiguo_bajo_el_limite_repite_la_pregunta_sin_reclasificar(monkeypatch):
    monkeypatch.setattr(main, "interpretar_confirmacion", lambda texto, costos: "ambiguo")
    conn = ConexionFalsa()
    pendiente = {
        "id": "sol-1", "tipo": "conocida",
        "propuesta": "Entendí que quieres el resumen de ventas, ¿confirmo?",
        "intentos_ambiguos": 0,
    }

    resultado = main.resolver_confirmacion(conn, pendiente, _mensaje("no sé"), main.AcumuladorCosto(), {})

    assert resultado["paso"] == "confirmacion_ambigua"
    assert "resumen de ventas" in resultado["respuesta"]
    updates = [q for q, _v in conn.ejecutadas if q == "UPDATE"]
    assert len(updates) == 1  # solo actualizó el contador, no expiró nada


def test_ambiguo_repetido_corta_el_bucle_y_reclasifica_de_cero(monkeypatch):
    """El caso real que motivó el arreglo: un cliente que intenta cambiar de
    tema a mitad de una confirmación no debe quedar atrapado repitiendo la
    pregunta vieja."""
    monkeypatch.setattr(main, "interpretar_confirmacion", lambda texto, costos: "ambiguo")
    monkeypatch.setattr(main, "obtener_capacidades_activas", lambda conn, tenant_id: [])
    monkeypatch.setattr(
        main, "clasificar_mensaje",
        lambda vertical, texto, capacidades, costos: {
            "nombre_tecnico": None, "capacidad_id": None, "entity_name": None,
            "parametros": {}, "descripcion_canonica": None, "tipo": "nueva",
        },
    )
    conn = ConexionFalsa()
    pendiente = {
        "id": "sol-1", "tipo": "conocida",
        "propuesta": "Entendí que quieres el resumen de ventas, ¿confirmo?",
        "intentos_ambiguos": main.MAX_INTENTOS_AMBIGUOS - 1,
    }

    resultado = main.resolver_confirmacion(
        conn, pendiente, _mensaje("en realidad quiero preguntar otra cosa"), main.AcumuladorCosto(), {},
    )

    # Ya no repite la pregunta vieja -- abandonó la solicitud y propuso una
    # confirmación nueva sobre el mensaje actual.
    assert resultado["paso"] == "propuesta_enviada"
    assert "resumen de ventas" not in resultado["respuesta"]
    # La solicitud vieja se marcó 'expirada' explícitamente, no se dejó
    # pendiente esperando el timeout de 30 minutos.
    updates_expira = [v for q, v in conn.ejecutadas if q == "UPDATE" and v and v[0] == "sol-1"]
    assert len(updates_expira) == 1
    assert conn.commits >= 2  # al menos: expirar la vieja + guardar la propuesta nueva


def test_ambiguo_repetido_no_reclasifica_si_todavia_no_llega_al_limite(monkeypatch):
    """Con MAX_INTENTOS_AMBIGUOS - 2 intentos previos, un ambiguo más NO debe
    alcanzar el límite todavía (evita que el corte de bucle sea demasiado
    agresivo y abandone la pregunta original al primer 'no entendí')."""
    monkeypatch.setattr(main, "interpretar_confirmacion", lambda texto, costos: "ambiguo")
    conn = ConexionFalsa()
    pendiente = {
        "id": "sol-1", "tipo": "conocida",
        "propuesta": "Entendí que quieres el resumen de ventas, ¿confirmo?",
        "intentos_ambiguos": 0,
    }
    assert main.MAX_INTENTOS_AMBIGUOS >= 2  # si esto cambiara a 1, esta prueba deja de tener sentido

    resultado = main.resolver_confirmacion(conn, pendiente, _mensaje("mmm"), main.AcumuladorCosto(), {})
    assert resultado["paso"] == "confirmacion_ambigua"


# ---------------------------------------------------------------------------
# tiene_permiso — verificación de rol antes de ejecutar una acción
# ---------------------------------------------------------------------------

def test_tiene_permiso_admin_siempre_pasa():
    assert main.tiene_permiso("dueño", {"role": "empleado", "is_admin": True}) is True


def test_tiene_permiso_empleado_no_alcanza_para_accion_de_dueno():
    assert main.tiene_permiso("dueño", {"role": "empleado", "is_admin": False}) is False


def test_tiene_permiso_dueno_alcanza_para_accion_de_dueno():
    assert main.tiene_permiso("dueño", {"role": "dueño", "is_admin": False}) is True


def test_tiene_permiso_sin_rol_minimo_default_empleado():
    assert main.tiene_permiso(None, {"role": "empleado", "is_admin": False}) is True


def test_tiene_permiso_usuario_desconocido_no_pasa_accion_de_dueno():
    assert main.tiene_permiso("dueño", {"role": None, "is_admin": False}) is False
