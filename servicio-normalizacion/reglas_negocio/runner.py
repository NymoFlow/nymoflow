"""Runner de la Etapa B — corre las reglas de un tenant contra Postgres
y persiste el resultado en `<esquema>.indicadores`.

Se llama al final del endpoint `POST /normalizar` (docs/19 sección 2),
después de que la Etapa A dejó los `entities`/`events` en Silver. Errores
de una regla puntual se loguean y se saltan — nunca revierten lo que
Etapa A ya escribió (docs/19 sección 6).

El `INSERT ... ON CONFLICT` tiene que calzar exacto con el índice único
de `migraciones/007` (`idx_indicadores_unico`, con `COALESCE(entity_id,
'00000000-0000-0000-0000-000000000000'::uuid)`) — sin ese COALESCE, un
indicador sin entidad puntual como "ventas_mes" se duplicaría en cada
corrida en vez de actualizarse.
"""

import importlib
import json
import logging
from datetime import date, timedelta
from typing import Any

log = logging.getLogger(__name__)

# Fecha "sin entidad puntual" -- UUID cero que sí choca con sí mismo en
# el índice único (docs/19 sección 4, mismo criterio que resultados Gold)
UUID_NULO_INDICADOR = "00000000-0000-0000-0000-000000000000"


def cargar_reglas_de_tenant(slug: str) -> list[dict] | None:
    """Importa el módulo del tenant por slug y devuelve su lista REGLAS.
    Devuelve None si el tenant no tiene archivo — eso NO es un error,
    significa que ese tenant todavía no tiene reglas pedidas (docs/19)."""
    try:
        modulo = importlib.import_module(f"reglas_negocio.{slug}")
    except ModuleNotFoundError:
        log.info("Tenant %s no tiene reglas de negocio definidas -- se salta Etapa B", slug)
        return None
    if not hasattr(modulo, "REGLAS"):
        log.warning("Módulo reglas_negocio.%s existe pero no expone REGLAS", slug)
        return None
    return modulo.REGLAS


def calcular_periodo(dias: int) -> tuple[date, date]:
    """Devuelve `(periodo_inicio, periodo_fin)` para un indicador. `fin`
    siempre es hoy; `inicio` es hace `dias` días. Cuando `dias == 0` (KPI
    puntual sin ventana), inicio = fin = hoy."""
    hoy = date.today()
    return hoy - timedelta(days=max(0, dias - 1)), hoy


def _upsert_indicador(cur, tenant_id: str, key: str, periodo_ini: date,
                       periodo_fin: date, valor: float | None,
                       detalle: dict | None) -> None:
    """INSERT sobre `indicadores` con ON CONFLICT que respeta el índice
    único con COALESCE (`idx_indicadores_unico` de migración 007)."""
    detalle_json = json.dumps(detalle) if detalle is not None else None
    cur.execute(
        """
        INSERT INTO indicadores (tenant_id, indicador_key, periodo_inicio,
                                 periodo_fin, entity_id, valor, detalle,
                                 calculado_at)
        VALUES (%s, %s, %s, %s, NULL, %s, %s::jsonb, now())
        ON CONFLICT (tenant_id, indicador_key, periodo_inicio, periodo_fin,
                     COALESCE(entity_id, %s::uuid))
        DO UPDATE SET valor = EXCLUDED.valor,
                      detalle = EXCLUDED.detalle,
                      calculado_at = now()
        """,
        [tenant_id, key, periodo_ini, periodo_fin, valor, detalle_json,
         UUID_NULO_INDICADOR],
    )


def ejecutar_reglas(conn_silver, tenant_id: str, slug: str) -> dict[str, Any]:
    """Corre TODAS las reglas del tenant en secuencia. Devuelve un
    resumen con qué corrió y qué falló, sin romper si una regla puntual
    falla (docs/19 sección 6).

    `conn_silver` debe venir con `search_path = <slug>, public` ya fijado
    (por `conectar_tenant`), para que las reglas del catálogo consulten
    `events`/`entities`/`indicadores` sin calificar esquema.
    """
    reglas = cargar_reglas_de_tenant(slug)
    if reglas is None:
        return {"tenant": slug, "reglas_corridas": 0, "resultados": []}

    resultados = []
    for regla in reglas:
        key = regla["key"]
        fn = regla["fn"]
        params = regla.get("params", {})
        dias = params.get("dias") or params.get("dias_sin_evento") or 0
        periodo_ini, periodo_fin = calcular_periodo(dias)

        try:
            valor_bruto = fn(conn_silver, tenant_id=tenant_id, **params)
        except Exception as error:
            log.exception("Regla %s falló para tenant %s -- se salta", key, slug)
            resultados.append({"key": key, "status": "error", "error": str(error)})
            continue

        # Convención: si la fórmula devuelve dict con "detalle", va a
        # `indicadores.detalle` (JSONB) y `valor` queda NULL. Si devuelve
        # un escalar, va a `valor` y `detalle` queda NULL.
        if isinstance(valor_bruto, dict) and "detalle" in valor_bruto:
            valor, detalle = None, valor_bruto
        else:
            valor, detalle = valor_bruto, None

        with conn_silver.cursor() as cur:
            _upsert_indicador(cur, tenant_id, key, periodo_ini, periodo_fin,
                              valor, detalle)
        conn_silver.commit()

        resultados.append({
            "key": key,
            "status": "ok",
            "valor": valor,
            "tiene_detalle": detalle is not None,
        })

    log.info("Ejecutadas %d reglas de %s (%d ok, %d error)", len(reglas), slug,
             sum(1 for r in resultados if r["status"] == "ok"),
             sum(1 for r in resultados if r["status"] == "error"))
    return {"tenant": slug, "reglas_corridas": len(reglas), "resultados": resultados}
