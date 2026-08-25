-- Migración 005 — 4 bases de datos por capa (bronze/silver/gold/core), en
-- vez de esquemas dentro de una sola base `nymoflow`.
-- (ver docs/17-etapa-ingesta-capa-raw.md secciones 1-2 y docs/18-runbook-capa-raw-daniel.md)
--
-- Reemplaza el enfoque de la migración 005 anterior (esquemas dentro de
-- `nymoflow`) — esa versión nunca se aplicó a ningún servidor, se
-- reemplaza directamente, no se apila.
--
-- CREATE DATABASE no puede correr dentro de una transacción — por eso
-- este archivo no lleva BEGIN/COMMIT, cada sentencia es su propia
-- transacción implícita.

CREATE DATABASE nymoflow_bronze OWNER n8n_flow;
CREATE DATABASE nymoflow_silver OWNER n8n_flow;
CREATE DATABASE nymoflow_gold   OWNER n8n_flow;
CREATE DATABASE nymoflow_core   OWNER n8n_flow;

-- La base `nymoflow` original queda tal cual (no se borra) hasta migrar
-- los datos reales del cliente de prueba a la estructura nueva (docs/18 paso 4).
