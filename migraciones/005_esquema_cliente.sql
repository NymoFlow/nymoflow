-- Migración 005 — un esquema por cliente, dentro de la base única
-- `nymoflow`, + la columna que le hacía falta a `tenants` para saber a
-- qué esquema corresponde cada uno.
-- (ver docs/17-etapa-ingesta-capa-raw.md y docs/18-runbook-capa-raw-daniel.md)
--
-- Reemplaza el diseño anterior de 4 bases separadas por capa del medallón
-- — se descartó por complejidad innecesaria para el tamaño real del
-- proyecto. Una sola base, un esquema por cliente.

BEGIN;

ALTER TABLE tenants ADD COLUMN slug TEXT UNIQUE;
-- Nullable por ahora — se llena para "Tienda de Prueba" al aplicar
-- docs/18 paso 2, y para cada dummy al aplicar docs/18 paso 3.

CREATE SCHEMA IF NOT EXISTS tienda_prueba;
CREATE SCHEMA IF NOT EXISTS tenant_002;
CREATE SCHEMA IF NOT EXISTS tenant_003;
CREATE SCHEMA IF NOT EXISTS tenant_004;
CREATE SCHEMA IF NOT EXISTS tenant_005;

COMMIT;

-- Después de esto: docs/18 paso 2 mueve las tablas de Tienda de Prueba de
-- `public` a `tienda_prueba` (ya tiene datos reales); docs/18 paso 3 crea
-- las tablas nuevas, vacías, en los 4 esquemas dummy.
