-- Migración 006 — aprovisiona el esquema del cliente "Tienda de Prueba"
-- (slug: tienda_prueba) en las 4 bases nuevas. Es la plantilla de lo que
-- hay que repetir por cada cliente nuevo — ver la nota al final sobre por
-- qué esto tiene que volverse un script antes del segundo cliente real.
--
-- IMPORTANTE — consecuencia real de separar por base de datos, no un
-- detalle menor: las columnas `tenant_id` de cada tabla ya NO pueden
-- tener `REFERENCES tenants(id)` — `tenants` vive en `nymoflow_core`,
-- una base distinta, y Postgres no permite foreign keys entre bases.
-- La columna se conserva (no rompe el código que ya filtra por
-- tenant_id), pero pasa de ser una relación que la base garantiza a una
-- que la aplicación debe mantener correcta por convención — el esquema
-- ya hace la mayor parte de ese trabajo (todo lo de este cliente vive
-- físicamente separado), pero vale la pena que quede escrito así de
-- explícito y no como un detalle que se descubre después.
--
-- Corrolario, ejecutar UNA vez, en nymoflow_core.compartido, antes de lo
-- de abajo (si no existe todavía):
--   CREATE SCHEMA IF NOT EXISTS compartido;
--   CREATE TABLE compartido.tenants (
--     id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
--     slug TEXT UNIQUE NOT NULL,
--     name TEXT NOT NULL,
--     whatsapp_phone_id TEXT UNIQUE NOT NULL,
--     vertical TEXT NOT NULL,
--     business_rules JSONB,
--     limite_costo_mensual NUMERIC,
--     created_at TIMESTAMPTZ DEFAULT now()
--   );
--   CREATE TABLE compartido.catalogo_formulas (
--     id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
--     vertical TEXT NOT NULL,
--     nombre_tecnico TEXT NOT NULL,
--     descripcion_para_clasificar TEXT NOT NULL,
--     descripcion_canonica TEXT NOT NULL,
--     activo BOOLEAN NOT NULL DEFAULT true,
--     created_at TIMESTAMPTZ DEFAULT now()
--   );
--   INSERT INTO compartido.tenants (slug, name, whatsapp_phone_id, vertical, business_rules)
--   VALUES ('tienda_prueba', 'Tienda de Prueba', 'sandbox-twilio-piloto', 'retail', '{"tono":"cercano y directo"}')
--   RETURNING id;  -- guardar este UUID, se usa como tenant_id abajo en las 3 bases

-- ========== nymoflow_bronze ==========
-- (conectar con: psql -U n8n_flow -d nymoflow_bronze)

CREATE SCHEMA IF NOT EXISTS tienda_prueba;

CREATE TABLE tienda_prueba.raw_ingestions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,  -- ver nota de arriba: ya no lleva REFERENCES
  source TEXT NOT NULL,
  raw_payload JSONB NOT NULL,
  archivo_url TEXT,
  archivo_checksum TEXT,
  processed BOOLEAN DEFAULT false,
  processed_into_event_id UUID,
  received_at TIMESTAMPTZ DEFAULT now()
);

-- ========== nymoflow_silver ==========
-- (conectar con: psql -U n8n_flow -d nymoflow_silver)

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
-- Reservado — sin tablas todavía, se crean cuando se resuelva docs/17 sección 6
-- (Gold pasa de calculado al vuelo a precalculado, pendiente de coordinar con docs/11-13).

CREATE SCHEMA IF NOT EXISTS tienda_prueba;

-- ========== nymoflow_core ==========
-- (conectar con: psql -U n8n_flow -d nymoflow_core)

CREATE SCHEMA IF NOT EXISTS tienda_prueba;

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE tienda_prueba.tenant_users (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  phone TEXT UNIQUE NOT NULL,
  name TEXT,
  role TEXT,
  is_admin BOOLEAN DEFAULT false
);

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
  connected_by UUID REFERENCES tienda_prueba.tenant_users(id),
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
  propuesta TEXT NOT NULL,
  costo_estimado NUMERIC,
  status TEXT NOT NULL DEFAULT 'pendiente',
  created_at TIMESTAMPTZ DEFAULT now(),
  resolved_at TIMESTAMPTZ
);

-- ========== Nota para el segundo cliente en adelante ==========
-- Repetir las 4 secciones de arriba cambiando "tienda_prueba" por el
-- slug del cliente nuevo, en cada una de las 4 bases. A partir del
-- segundo cliente esto debe ser un script parametrizado (ej. una
-- plantilla .sql con `psql -v slug='...'` o un script Python que arme y
-- corra el DDL) — hacerlo a mano cada vez es exactamente el costo
-- operativo que ya se advirtió en docs/17 sección "Herramientas".
