-- Migración 004 — puntero al archivo original en raw_ingestions
-- (ver docs/17-etapa-ingesta-capa-bronze.md y docs/18-runbook-capa-bronze-daniel.md)
--
-- Se aplica en la base `nymoflow_bronze` (única base donde vive
-- raw_ingestions). Hasta ahora `raw_ingestions.raw_payload` guarda cada
-- fila ya leída de un Excel/CSV (laboratorio-tenants/ingesta.py,
-- _aterrizar_crudo), pero el archivo original (el .xlsx/.pdf/foto tal
-- cual llegó) no se guarda en ningún lado — se lee y se descarta. Esta
-- columna guarda el puntero al objeto subido a Backblaze B2 (bucket
-- creado en docs/18 paso 5), no el archivo en sí.
--
-- Se aplica así (con SET search_path) solo para Tienda de Prueba
-- (docs/18 paso 6) — su esquema ya existía antes de esta columna. Los
-- tenants dummy no la necesitan aparte: su `raw_ingestions` ya nace con
-- `archivo_url` incluida, dentro del CREATE TABLE del paso 4.
--
-- Totalmente aditiva, ninguna columna ni tabla existente se borra.

BEGIN;

ALTER TABLE raw_ingestions
  ADD COLUMN archivo_url TEXT;

COMMIT;
