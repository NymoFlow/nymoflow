-- Migración 004 — puntero al archivo original en raw_ingestions
-- (ver docs/17-etapa-ingesta-capa-raw.md y docs/18-runbook-capa-raw-daniel.md)
--
-- Hasta ahora `raw_ingestions.raw_payload` guarda cada fila ya leída de un
-- Excel/CSV (laboratorio-tenants/ingesta.py, _aterrizar_crudo), pero el
-- archivo original (el .xlsx/.pdf/foto tal cual llegó) no se guarda en
-- ningún lado — se lee y se descarta. Estas 2 columnas guardan el puntero
-- al objeto subido a Backblaze B2 (docs/18 paso 4), no el archivo en sí.
--
-- Totalmente aditiva, ninguna columna ni tabla existente se borra.

BEGIN;

ALTER TABLE raw_ingestions
  ADD COLUMN archivo_url TEXT,
  ADD COLUMN archivo_checksum TEXT;

COMMIT;
