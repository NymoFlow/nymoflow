-- NymoFlow — schema canónico
-- Fuente: inicio Proyecto/NymoFlow — Plan de arranque técnico.pdf (Etapa 05)
-- + entity_relations: tabla aditiva para jerarquías/relaciones entre entidades,
--   necesaria para verticales donde una entidad contiene o depende de otras
--   (ej. contable con clientes que a su vez tienen cuentas o sub-clientes,
--   ganadería con lotes que contienen animales individuales, retail con
--   categorías que contienen SKUs). No reemplaza nada del schema original,
--   solo se agrega.

CREATE TABLE tenants (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name TEXT NOT NULL,
  whatsapp_phone_id TEXT UNIQUE NOT NULL,
  vertical TEXT NOT NULL,        -- 'retail', 'ganaderia', 'servicios', 'contabilidad'
  business_rules JSONB,          -- umbrales y tono, por cliente
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE entities (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  entity_type TEXT NOT NULL,     -- 'producto', 'lote_ganado', 'cliente_contable', 'cuenta_contable'...
  name TEXT NOT NULL,
  attributes JSONB,
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  entity_id UUID REFERENCES entities(id),
  event_type TEXT NOT NULL,      -- 'venta','compra','pesaje','alimento','gasto', ...
  event_date DATE NOT NULL,
  event_time TIME,               -- opcional: hora del evento (citas de calendario, etc.)
  quantity NUMERIC,
  amount NUMERIC,
  metadata JSONB,
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE conversations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  user_phone TEXT,
  question TEXT,
  intent TEXT,
  entity_id UUID,
  computed_metrics JSONB,
  answer TEXT,
  tokens_input INTEGER,
  tokens_output INTEGER,
  costo_estimado NUMERIC,
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE tenant_users (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  phone TEXT UNIQUE NOT NULL,
  name TEXT,
  role TEXT                      -- 'dueño', 'empleado'
);

CREATE TABLE source_mappings (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  source_name TEXT,              -- 'excel_ventas_mensual'
  column_map JSONB               -- {"producto":"Col_B","cantidad":"Col_D","fecha":"Col_A"}
);

-- Tabla aditiva: relaciones/jerarquías entre entidades del mismo tenant.
-- No es un árbol estricto (no hay una sola columna parent_id en entities)
-- para permitir que una entidad participe en más de una relación con
-- distintos tipos (ej. una cuenta contable que es "cuenta_de" un cliente
-- Y "categoria_de" un tipo de gasto).
CREATE TABLE entity_relations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  parent_entity_id UUID REFERENCES entities(id),
  child_entity_id UUID REFERENCES entities(id),
  relation_type TEXT NOT NULL,   -- 'cuenta_de', 'sub_lote_de', 'categoria_de', 'sucursal_de'
  created_at TIMESTAMPTZ DEFAULT now()
);

-- Tabla aditiva: conexiones OAuth de cada tenant a servicios externos
-- (Gmail, Google Calendar, Outlook, etc.). El contenido en sí de un correo
-- o una cita agendada NO tiene tabla propia: se guarda como una fila más
-- en `events` (event_type 'correo_recibido', 'cita_agendada'), usando
-- `metadata` para lo que no aplica a otros verticales (hora, asistentes,
-- remitente) — mismo patrón genérico que ya usa el resto del schema.
-- Esta tabla solo guarda la autorización/token para poder llamar la API.
-- access_token/refresh_token quedan cifrados con pgcrypto (pgp_sym_encrypt),
-- nunca en texto plano. La llave vive en TENANT_INTEGRATIONS_ENC_KEY (.env
-- del servidor), nunca en la base de datos.
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE tenant_integrations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  provider TEXT NOT NULL,          -- 'gmail', 'google_calendar', 'outlook', 'microsoft_calendar'
  account_email TEXT,              -- cuenta conectada, para mostrarle al usuario qué autorizó
  access_token BYTEA,              -- pgp_sym_encrypt(token, :enc_key)
  refresh_token BYTEA,             -- pgp_sym_encrypt(token, :enc_key)
  token_expires_at TIMESTAMPTZ,
  scopes TEXT,
  status TEXT NOT NULL DEFAULT 'active',  -- 'active', 'revoked', 'expired'
  connected_by UUID REFERENCES tenant_users(id),
  created_at TIMESTAMPTZ DEFAULT now(),
  updated_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_entities_tenant ON entities(tenant_id);
CREATE INDEX idx_events_entity_date ON events(entity_id, event_date);
CREATE INDEX idx_events_tenant ON events(tenant_id);
CREATE INDEX idx_entity_relations_parent ON entity_relations(parent_entity_id);
CREATE INDEX idx_entity_relations_child ON entity_relations(child_entity_id);
CREATE INDEX idx_tenant_integrations_tenant ON tenant_integrations(tenant_id);
CREATE UNIQUE INDEX idx_tenant_integrations_unique ON tenant_integrations(tenant_id, provider, account_email);
