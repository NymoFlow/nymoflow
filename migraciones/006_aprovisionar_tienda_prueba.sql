-- Migración 006 — aprovisiona el esquema del cliente "Tienda de Prueba"
-- (slug: tienda_prueba) en las 4 bases nuevas. Es la plantilla de lo que
-- hay que repetir por cada cliente nuevo (ver docs/18-runbook-capa-bronze-daniel.md
-- "Antes del segundo cliente real"). Los 4 tenants dummy (tenant_002 a
-- tenant_005) se crean vacíos, inline, en docs/18 paso 4 — no en este
-- archivo, porque no tienen datos reales que migrar.
--
-- IMPORTANTE — consecuencia real de separar por base de datos, no un
-- detalle menor: las columnas `tenant_id` de cada tabla ya NO pueden
-- tener `REFERENCES compartido.tenants(id)` — `tenants` vive en
-- `nymoflow_core`, una base distinta, y Postgres no permite foreign keys
-- entre bases. La columna se conserva (no rompe el código que ya filtra
-- por tenant_id), pero pasa de ser una relación que la base garantiza a
-- una que la aplicación debe mantener correcta por convención — el
-- esquema separado por cliente ya hace la mayor parte de ese trabajo de
-- aislamiento.
--
-- Requiere que docs/18 paso 2 ya haya corrido (compartido.tenants con la
-- fila de Tienda de Prueba y su UUID a mano), y migraciones/008 (tabla
-- compartido.tenant_users ya creada -- corrección 2026-09-03, tenant_users
-- ya no se crea por cliente, ver nota más abajo en la sección nymoflow_core).
--
-- ADVERTENCIA (encontrada ejecutando esto 2026-08-28, ver docs/18 paso 3
-- para el comando corregido): este archivo NO tiene ningún \connect/\c
-- entre secciones. Correrlo completo contra una sola base (ej. psql -d
-- nymoflow_bronze < este_archivo) NO falla en las secciones ajenas --
-- las crea igual, silenciosamente, en la base equivocada, porque no hay
-- FK entre bases que lo impida (ver nota de abajo). Hay que extraer cada
-- sección y correr SOLO esa contra su base -- docs/18 paso 3 trae el
-- comando (awk) que hace esa extracción.

-- ========== nymoflow_bronze ==========
-- (conectar con: psql -U n8n_flow -d nymoflow_bronze)
-- Guardia real, no solo un comentario -- ver nota de docs/22 sobre el
-- mismo defecto encontrado en migraciones/007/009 (auditoría 2026-08-25):
-- estas secciones no fallan solas del lado equivocado.
DO $$ BEGIN
  IF current_database() != 'nymoflow_bronze' THEN
    RAISE EXCEPTION 'Esta sección es solo para nymoflow_bronze -- conectado a %', current_database();
  END IF;
END $$;

CREATE SCHEMA IF NOT EXISTS tienda_prueba;

CREATE TABLE tienda_prueba.raw_ingestions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,  -- ver nota de arriba: ya no lleva REFERENCES
  source TEXT NOT NULL,
  raw_payload JSONB NOT NULL,
  archivo_url TEXT,
  processed BOOLEAN DEFAULT false,
  processed_into_event_id UUID,
  received_at TIMESTAMPTZ DEFAULT now()
);

-- ========== nymoflow_silver ==========
-- (conectar con: psql -U n8n_flow -d nymoflow_silver)
DO $$ BEGIN
  IF current_database() != 'nymoflow_silver' THEN
    RAISE EXCEPTION 'Esta sección es solo para nymoflow_silver -- conectado a %', current_database();
  END IF;
END $$;

CREATE SCHEMA IF NOT EXISTS tienda_prueba;

CREATE TABLE tienda_prueba.entities (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  entity_type TEXT NOT NULL,
  name TEXT NOT NULL,
  attributes JSONB,
  created_at TIMESTAMPTZ DEFAULT now(),
  UNIQUE (tenant_id, id)
);

CREATE TABLE tienda_prueba.events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  entity_id UUID REFERENCES tienda_prueba.entities(id),  -- misma base, FK sí se conserva
  event_type TEXT NOT NULL,
  event_date DATE NOT NULL,
  event_time TIME,
  quantity NUMERIC,
  amount NUMERIC,
  metadata JSONB,
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE tienda_prueba.entity_relations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  parent_entity_id UUID NOT NULL,
  child_entity_id UUID NOT NULL,
  relation_type TEXT NOT NULL,
  created_at TIMESTAMPTZ DEFAULT now(),
  FOREIGN KEY (tenant_id, parent_entity_id) REFERENCES tienda_prueba.entities(tenant_id, id),
  FOREIGN KEY (tenant_id, child_entity_id) REFERENCES tienda_prueba.entities(tenant_id, id)
);

CREATE INDEX idx_events_entity_date ON tienda_prueba.events(entity_id, event_date);

-- ========== nymoflow_gold ==========
-- (conectar con: psql -U n8n_flow -d nymoflow_gold)
-- Reservado al momento de escribir esto -- ver docs/21/migraciones/009
-- para las tablas reales (resultados), ya resueltas.
DO $$ BEGIN
  IF current_database() != 'nymoflow_gold' THEN
    RAISE EXCEPTION 'Esta sección es solo para nymoflow_gold -- conectado a %', current_database();
  END IF;
END $$;

CREATE SCHEMA IF NOT EXISTS tienda_prueba;

-- ========== nymoflow_core ==========
-- (conectar con: psql -U n8n_flow -d nymoflow_core)
DO $$ BEGIN
  IF current_database() != 'nymoflow_core' THEN
    RAISE EXCEPTION 'Esta sección es solo para nymoflow_core -- conectado a %', current_database();
  END IF;
END $$;

CREATE SCHEMA IF NOT EXISTS tienda_prueba;

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- tenant_users NO se crea acá -- corrección 2026-09-03 (migraciones/008,
-- docs/17 sección "Quién orquesta"): es compartida (compartido.tenant_users),
-- no una tabla por esquema de cliente -- así "Buscar tenant" (n8n) puede
-- preguntar "¿de quién es este teléfono?" con una sola consulta estática,
-- sin saber antes a qué cliente pertenece (necesario porque todos los
-- clientes escriben al mismo número de WhatsApp, decisión de negocio).
-- Un cliente nuevo solo agrega sus filas a compartido.tenant_users, nunca
-- crea tabla nueva.

CREATE TABLE tienda_prueba.source_mappings (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  source_name TEXT,
  column_map JSONB,
  tipo TEXT,
  status TEXT,
  ultima_sincronizacion TIMESTAMPTZ
);

CREATE TABLE tienda_prueba.tenant_integrations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  provider TEXT NOT NULL,
  account_email TEXT,
  access_token BYTEA,
  refresh_token BYTEA,
  token_expires_at TIMESTAMPTZ,
  scopes TEXT,
  status TEXT NOT NULL DEFAULT 'active',
  connected_by UUID REFERENCES compartido.tenant_users(id),  -- compartida, ver nota arriba
  created_at TIMESTAMPTZ DEFAULT now(),
  updated_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE tienda_prueba.conversations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  user_phone TEXT,
  question TEXT,
  intent TEXT,
  entity_id UUID,
  computed_metrics JSONB,
  answer TEXT,
  tokens_input INTEGER,
  tokens_output INTEGER,
  costo_estimado NUMERIC,
  tipo_tarea TEXT,
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE tienda_prueba.solicitudes_pendientes (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  user_phone TEXT NOT NULL,
  mensaje_original TEXT NOT NULL,
  tipo TEXT NOT NULL,
  nombre_tecnico_catalogo TEXT,
  entity_name TEXT,                   -- entidad mencionada por el cliente (producto, lote, etc.) -- la usa servicio-razonamiento/motor_ejecucion.py, se había quedado afuera de esta migración
  propuesta TEXT NOT NULL,
  costo_estimado NUMERIC,
  status TEXT NOT NULL DEFAULT 'pendiente',
  created_at TIMESTAMPTZ DEFAULT now(),
  resolved_at TIMESTAMPTZ
);

-- ========== Nota para el segundo cliente real en adelante ==========
-- Repetir las 4 secciones de arriba cambiando "tienda_prueba" por el
-- slug del cliente nuevo, en cada una de las 4 bases. A partir del
-- segundo cliente esto debe ser un script parametrizado (ej. una
-- plantilla .sql con `psql -v slug='...'` o un script Python que arme y
-- corra el DDL) — hacerlo a mano cada vez es exactamente el costo
-- operativo que ya se advirtió en docs/17 sección "Herramientas".
