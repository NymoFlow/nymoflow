-- Migración 004 — puntero al archivo original en raw_ingestions
-- (ver docs/17-etapa-ingesta-capa-bronze.md y docs/18-runbook-capa-bronze-daniel.md)
--
-- Se aplica en la base `nymoflow_bronze` (única base donde vive
-- raw_ingestions). Hasta ahora `raw_ingestions.raw_payload` guarda cada
-- fila ya leída de un Excel/CSV (laboratorio-tenants/ingesta.py,
-- _aterrizar_crudo), pero el archivo original (el .xlsx/.pdf/foto tal
-- cual llegó) no se guarda en ningún lado — se lee y se descarta. Esta
-- columna guarda el puntero al objeto subido al bucket (MinIO local,
-- decisión 2026-08-26 -- ver docs/18 paso 5 -- creado ahí), no el
-- archivo en sí.
--
-- SUPERADA por migraciones/006_aprovisionar_tienda_prueba.sql (2026-08-25):
-- cuando se escribió esta migración, el esquema de Tienda de Prueba en la
-- estructura de 4 bases todavía no existía, así que este ALTER TABLE iba
-- a aplicarse sobre él una vez creado. Para cuando se aplicó de verdad,
-- migraciones/006 ya incluía `archivo_url` directo en el `CREATE TABLE`
-- de `tienda_prueba.raw_ingestions` (igual que ya hacía con los tenants
-- dummy) -- correr esta migración después de la 006 falla con
-- "column already exists". Se conserva el archivo por historia (explica
-- por qué existe la columna) pero NO se ejecuta contra la estructura de
-- 4 bases -- ver docs/18 paso 6 (marcado eliminado).
--
-- Totalmente aditiva, ninguna columna ni tabla existente se borra.

BEGIN;

ALTER TABLE raw_ingestions
  ADD COLUMN archivo_url TEXT;

COMMIT;
