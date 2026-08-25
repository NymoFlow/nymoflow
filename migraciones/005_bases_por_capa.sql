-- Migración 005 — 4 bases de datos por capa (bronze/silver/gold/core), no
-- esquemas dentro de una sola base `nymoflow`.
-- (ver docs/17-etapa-ingesta-capa-bronze.md secciones "Postgres" y
-- docs/18-runbook-capa-bronze-daniel.md paso 1)
--
-- CREATE DATABASE no puede correr dentro de una transacción — por eso
-- este archivo no lleva BEGIN/COMMIT, cada sentencia es su propia
-- transacción implícita.

CREATE DATABASE nymoflow_bronze OWNER n8n_flow;
CREATE DATABASE nymoflow_silver OWNER n8n_flow;
CREATE DATABASE nymoflow_gold   OWNER n8n_flow;
CREATE DATABASE nymoflow_core   OWNER n8n_flow;

-- La base `nymoflow` original queda tal cual (no se borra) hasta migrar
-- los datos reales del cliente de prueba a la estructura nueva (docs/18 paso 3).
