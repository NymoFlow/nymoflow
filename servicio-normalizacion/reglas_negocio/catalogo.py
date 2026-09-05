"""Catálogo de fórmulas reutilizables — funciones genéricas que sirven
para cualquier tenant. Ninguna sabe de un cliente en particular.

Cada función:
- Recibe una conexión de Postgres (`conn`) a `nymoflow_silver`, con
  `search_path` ya fijado al esquema del cliente por `conectar_tenant()`
  (ver `laboratorio-tenants/ingesta.py`). Por eso las consultas van a
  `events` y `entities` sin calificar esquema.
- Recibe el `tenant_id` (UUID) para filtrar, defensa en profundidad
  aunque el `search_path` ya lo asegure.
- Devuelve un valor puntual (float / int / str) o un dict con `detalle`
  para indicadores que no son un solo número (top_n, distribución).
- Nunca escribe — el `runner` (o el llamador) hace el `INSERT` en
  `indicadores`.

**Ojo con las fechas**: `event_date` es de tipo `DATE`, no `TIMESTAMPTZ`.
Los filtros por "últimos N días" se hacen con `event_date >= CURRENT_DATE
- N * INTERVAL '1 day'`, no con `NOW()`.
"""

from datetime import date
from typing import Any


# ==========================================================
# Fórmulas de agregación temporal
# ==========================================================

def suma_periodo(conn, tenant_id: str, entity_type: str | None, metric: str, dias: int,
                 filtro_metadata: dict | None = None) -> float | None:
    """Suma de `metric` (columna numérica de events, típicamente `amount` o
    `quantity`) en los últimos `dias` días. Filtra por `entity_type` si se
    pasa (útil para tenants con varias entidades: producto vs cliente).

    `filtro_metadata` opcional: dict `{"campo": "valor"}` que se traduce a
    `metadata->>'campo' = 'valor'` — usado por ejemplo para "solo eventos
    con estado=completado".
    """
    with conn.cursor() as cur:
        cond = ["e.tenant_id = %s", "e.event_date >= CURRENT_DATE - %s * INTERVAL '1 day'"]
        args: list[Any] = [tenant_id, dias]
        if entity_type is not None:
            cond.append("en.entity_type = %s")
            args.append(entity_type)
        if filtro_metadata:
            for campo, valor in filtro_metadata.items():
                cond.append(f"e.metadata->>'{campo}' = %s")
                args.append(valor)

        sql = f"""
            SELECT SUM(e.{metric}) FROM events e
            JOIN entities en ON en.id = e.entity_id
            WHERE {' AND '.join(cond)}
        """
        cur.execute(sql, args)
        r = cur.fetchone()
        return float(r[0]) if r and r[0] is not None else None


def promedio_periodo(conn, tenant_id: str, entity_type: str | None, metric: str,
                     dias: int) -> float | None:
    """Promedio simple de `metric` en el rango — cuando lo que importa es
    el valor por evento, no la suma total."""
    with conn.cursor() as cur:
        cond = ["e.tenant_id = %s", "e.event_date >= CURRENT_DATE - %s * INTERVAL '1 day'"]
        args: list[Any] = [tenant_id, dias]
        if entity_type is not None:
            cond.append("en.entity_type = %s")
            args.append(entity_type)
        sql = f"""
            SELECT AVG(e.{metric}) FROM events e
            JOIN entities en ON en.id = e.entity_id
            WHERE {' AND '.join(cond)}
        """
        cur.execute(sql, args)
        r = cur.fetchone()
        return float(r[0]) if r and r[0] is not None else None


def conteo_periodo(conn, tenant_id: str, entity_type: str | None, dias: int,
                   filtro_metadata: dict | None = None) -> int:
    """Número de eventos en el rango — para KPIs como 'citas hoy' o
    'pedidos entregados este mes'."""
    with conn.cursor() as cur:
        cond = ["e.tenant_id = %s", "e.event_date >= CURRENT_DATE - %s * INTERVAL '1 day'"]
        args: list[Any] = [tenant_id, dias]
        if entity_type is not None:
            cond.append("en.entity_type = %s")
            args.append(entity_type)
        if filtro_metadata:
            for campo, valor in filtro_metadata.items():
                cond.append(f"e.metadata->>'{campo}' = %s")
                args.append(valor)
        sql = f"""
            SELECT COUNT(*) FROM events e
            JOIN entities en ON en.id = e.entity_id
            WHERE {' AND '.join(cond)}
        """
        cur.execute(sql, args)
        return int(cur.fetchone()[0] or 0)


def top_n(conn, tenant_id: str, entity_type: str, ordenar_por: str,
          dias: int, n: int = 5, filtro_metadata: dict | None = None) -> dict:
    """Top N entidades por suma de `ordenar_por` (típicamente `quantity`
    para 'los que más se vendieron por unidades' o `amount` para 'los que
    más facturaron'). Devuelve dict con `detalle` (lista de entidades) —
    se guarda en `indicadores.detalle` (JSONB), no en `valor` (NUMERIC),
    porque no es un solo número."""
    with conn.cursor() as cur:
        cond = ["e.tenant_id = %s",
                "en.entity_type = %s",
                "e.event_date >= CURRENT_DATE - %s * INTERVAL '1 day'"]
        args: list[Any] = [tenant_id, entity_type, dias]
        if filtro_metadata:
            for campo, valor in filtro_metadata.items():
                cond.append(f"e.metadata->>'{campo}' = %s")
                args.append(valor)
        sql = f"""
            SELECT en.id, en.name, SUM(e.{ordenar_por}) as total
            FROM events e JOIN entities en ON en.id = e.entity_id
            WHERE {' AND '.join(cond)}
            GROUP BY en.id, en.name
            ORDER BY total DESC NULLS LAST
            LIMIT %s
        """
        cur.execute(sql, [*args, n])
        return {"detalle": [
            {"entity_id": str(row[0]), "nombre": row[1], "total": float(row[2] or 0)}
            for row in cur.fetchall()
        ]}


def tasa_periodo(conn, tenant_id: str, entity_type: str | None,
                 numerador_filtro: dict, dias: int) -> float | None:
    """Tasa (0..1) — filas que cumplen `numerador_filtro` sobre el total
    del rango. Ejemplo: `tasa_cancelacion_30d` con
    `numerador_filtro={"estado": "cancelado"}`."""
    total = conteo_periodo(conn, tenant_id, entity_type, dias)
    if total == 0:
        return None
    match = conteo_periodo(conn, tenant_id, entity_type, dias, numerador_filtro)
    return match / total


# ==========================================================
# Fórmulas sobre entidades (no eventos)
# ==========================================================

def suma_atributo_entidades(conn, tenant_id: str, entity_type: str, atributo: str) -> float | None:
    """Suma de un atributo JSONB numérico a través de todas las entidades
    del tipo — para 'stock total actual' u otros agregados sobre el
    catálogo (no sobre movimientos).

    Ejemplo: `suma_atributo_entidades(conn, tid, 'producto', 'stock')`
    devuelve la suma de `attributes.stock` de todos los productos.
    """
    with conn.cursor() as cur:
        sql = """
            SELECT SUM((attributes->>%s)::numeric) FROM entities
            WHERE tenant_id = %s AND entity_type = %s
              AND attributes ? %s
        """
        cur.execute(sql, [atributo, tenant_id, entity_type, atributo])
        r = cur.fetchone()
        return float(r[0]) if r and r[0] is not None else None


def entidades_con_atributo_bajo(conn, tenant_id: str, entity_type: str,
                                 atributo: str, umbral_atributo: str) -> dict:
    """Entidades donde `attributes.<atributo>` < `attributes.<umbral_atributo>`.
    Ejemplo: productos con `stock < reorder_level` — usado para el KPI
    `articulos_bajo_stock` de tenant_005."""
    with conn.cursor() as cur:
        sql = """
            SELECT id, name,
                   (attributes->>%s)::numeric as valor,
                   (attributes->>%s)::numeric as umbral
            FROM entities
            WHERE tenant_id = %s AND entity_type = %s
              AND attributes ? %s AND attributes ? %s
              AND (attributes->>%s)::numeric < (attributes->>%s)::numeric
            ORDER BY (attributes->>%s)::numeric ASC
        """
        cur.execute(sql, [atributo, umbral_atributo,
                          tenant_id, entity_type,
                          atributo, umbral_atributo,
                          atributo, umbral_atributo,
                          atributo])
        return {"detalle": [
            {"entity_id": str(row[0]), "nombre": row[1], "valor": float(row[2]),
             "umbral": float(row[3])}
            for row in cur.fetchall()
        ]}


# ==========================================================
# Fórmulas de segmentación
# ==========================================================

def agrupado_por_metadata(conn, tenant_id: str, entity_type: str | None,
                          campo_metadata: str, metric: str, dias: int) -> dict:
    """Agrupa eventos por un campo de `metadata` y suma `metric`. Sirve
    para 'ventas por categoría', 'pedidos por bodega', 'ingresos por
    servicio' — todo lo del tipo "distribución agrupada"."""
    with conn.cursor() as cur:
        cond = ["e.tenant_id = %s",
                "e.event_date >= CURRENT_DATE - %s * INTERVAL '1 day'",
                f"e.metadata->>'{campo_metadata}' IS NOT NULL"]
        args: list[Any] = [tenant_id, dias]
        if entity_type is not None:
            cond.append("en.entity_type = %s")
            args.append(entity_type)
        sql = f"""
            SELECT e.metadata->>'{campo_metadata}' as grupo, SUM(e.{metric}) as total
            FROM events e JOIN entities en ON en.id = e.entity_id
            WHERE {' AND '.join(cond)}
            GROUP BY grupo
            ORDER BY total DESC NULLS LAST
        """
        cur.execute(sql, args)
        return {"detalle": [
            {"grupo": row[0], "total": float(row[1] or 0)}
            for row in cur.fetchall()
        ]}


def entidades_inactivas(conn, tenant_id: str, entity_type: str, dias_sin_evento: int) -> dict:
    """Entidades que no tienen ningún evento en los últimos N días — para
    `clientes_inactivos_90d` de tenant_004, o `productos_sin_rotacion_30d`
    de tenant_005."""
    with conn.cursor() as cur:
        sql = """
            SELECT en.id, en.name,
                   (SELECT MAX(event_date) FROM events e
                    WHERE e.entity_id = en.id AND e.tenant_id = en.tenant_id) as ultimo_evento
            FROM entities en
            WHERE en.tenant_id = %s AND en.entity_type = %s
              AND NOT EXISTS (
                SELECT 1 FROM events e
                WHERE e.entity_id = en.id AND e.tenant_id = en.tenant_id
                  AND e.event_date >= CURRENT_DATE - %s * INTERVAL '1 day'
              )
            ORDER BY ultimo_evento DESC NULLS LAST
        """
        cur.execute(sql, [tenant_id, entity_type, dias_sin_evento])
        return {"detalle": [
            {"entity_id": str(row[0]), "nombre": row[1],
             "ultimo_evento": str(row[2]) if row[2] else None}
            for row in cur.fetchall()
        ]}
