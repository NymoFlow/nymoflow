# tenant_001 — Tienda de Prueba (el piloto real)

A diferencia de `tenant_002` a `tenant_005` (empresas dummy, con datos
sintéticos generados por `generar_datos.py`/`simular_dia.py` en este
mismo repo), **tenant_001 es el cliente piloto real**: gente de verdad
escribe por WhatsApp, y esos datos ya viven en el servidor — no se
fabrican acá, y por eso esta carpeta no tiene archivos de datos.

- **Dónde están sus datos de verdad**: Postgres, esquema `tienda_prueba`,
  repartido en 4 bases por capa (ver `docs/18-runbook-capa-bronze-daniel.md`,
  paso 3): `raw_ingestions` en `nymoflow_bronze`; `entities`, `events`,
  `entity_relations` en `nymoflow_silver`; `tenant_users`,
  `source_mappings`, `tenant_integrations`, `conversations`,
  `solicitudes_pendientes` en `nymoflow_core`.
- **Su fila en `tenants`**: `nymoflow_core.compartido.tenants`,
  `slug = 'tienda_prueba'`.
- **Por qué no se genera nada acá**: meterle datos sintéticos a este
  tenant se mezclaría con conversaciones reales de WhatsApp y rompería
  la única fuente de verdad que tenemos del piloto — es justo lo
  contrario de lo que busca el laboratorio de dummies.

Para ver sus datos reales hay que consultarlos directo en el servidor
(acceso SSH en `docs/15-runbook-servidor-daniel.md`), no acá.
