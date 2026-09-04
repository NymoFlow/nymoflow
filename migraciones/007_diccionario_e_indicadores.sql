-- Migración 007 — dos tablas que faltaban para cerrar Etapa 2 (Bronze → Silver,
-- ver docs/19-etapa-bronze-silver.md y docs/20-runbook-bronze-silver-daniel.md):
--
-- 1. `tenant_data_dictionary` (nymoflow_core, esquema del cliente) — el
--    catálogo de campos que `laboratorio-tenants/ingesta.py` ya usa hoy
--    (`_actualizar_diccionario`), pero que nunca se creó en la estructura
--    de 4 bases nueva (migración 006) — solo existía en la base vieja
--    `nymoflow`, esquema `public`.
--
-- 2. `indicadores` (nymoflow_silver, esquema del cliente) — tabla nueva,
--    Etapa B de docs/19 sección 4: reglas de negocio/indicadores por
--    tenant (promedios, totales, top-N), una sola tabla genérica en vez
--    de una tabla nueva por cada indicador que se agregue.
--
-- Aplicar por cada esquema de cliente ya aprovisionado. `indicadores`
-- (Etapa B, reglas de negocio) sí es opcional -- solo hace falta cuando
-- el cliente tiene al menos una regla pedida. `tenant_data_dictionary`
-- **no** es opcional para ningún cliente que vaya a normalizar archivos
-- tabulares -- corrección 2026-09-04: se había asumido que los 4 tenants
-- dummy "no la necesitan todavía" (solo prueba de ingesta), pero
-- `normalizar_a_silver()` la requiere sin condición para cualquier
-- archivo tipo entidad -- encontrado probando `/normalizar` en vivo
-- contra `tenant_003` real (`docs/23` tarea B10), ya aplicada a los 4.
-- Repetir esta migración por cada cliente nuevo, mismo criterio que
-- migración 006 -- la sección de `tenant_data_dictionary` siempre, la de
-- `indicadores` solo si aplica.
--
-- ADVERTENCIA (mismo bug que ya se encontró en 006, ver su propio
-- encabezado): este archivo NO tiene \connect/\c entre secciones.
-- Correrlo completo contra una sola base (ej. psql -d nymoflow_core <
-- este_archivo) NO falla en la sección de Silver -- la crea igual,
-- silenciosamente, en la base equivocada. Extraer cada sección y correr
-- SOLO esa contra su base -- docs/20 trae el comando (awk) que hace esa
-- extracción, aplicado ya contra el servidor real el 2026-09-04.

-- ========== nymoflow_core (esquema tienda_prueba) ==========
-- (conectar con: psql -U n8n_flow -d nymoflow_core)

CREATE TABLE tienda_prueba.tenant_data_dictionary (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  entity_type TEXT NOT NULL,
  campo TEXT NOT NULL,
  status TEXT NOT NULL,  -- 'sugerido' | 'confirmado'
  created_at TIMESTAMPTZ DEFAULT now(),
  UNIQUE (tenant_id, entity_type, campo)
);

-- ========== nymoflow_silver (esquema tienda_prueba) ==========
-- (conectar con: psql -U n8n_flow -d nymoflow_silver)

CREATE TABLE tienda_prueba.indicadores (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  indicador_key TEXT NOT NULL,
  periodo_inicio DATE,
  periodo_fin DATE,
  entity_id UUID REFERENCES tienda_prueba.entities(id),
  valor NUMERIC,
  detalle JSONB,
  calculado_at TIMESTAMPTZ DEFAULT now(),
  UNIQUE (tenant_id, indicador_key, periodo_inicio, periodo_fin, entity_id)
);

-- ========== Nota para el segundo cliente en adelante ==========
-- Mismo criterio que migración 006: repetir las 2 secciones de arriba
-- cambiando "tienda_prueba" por el slug del cliente nuevo. `indicadores`
-- solo hace falta crearla cuando ese cliente tenga al menos una regla de
-- negocio pedida (docs/19 sección 4) — no es un paso obligatorio de
-- onboarding como sí lo son las tablas de migración 006.
