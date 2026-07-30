-- NymoFlow — schema canónico
-- Debe mantenerse idéntico a la sección 3 de docs/06-arquitectura-tecnica.md —
-- ese documento explica el porqué de cada tabla (capas Bronze/Silver/Gold,
-- módulos de capacidad); este archivo es la versión ejecutable.
--
-- Estado en la base real del servidor (`nymoflow`, ver BITACORA.md) al
-- 2026-07-30: todo lo de más abajo está aplicado, EXCEPTO lo marcado
-- explícitamente como "pendiente de migrar" — agregado por Sergio después
-- del primer despliegue, no se ha vuelto a tocar la base en vivo todavía.

-- ============================================================
-- Bronze — aterrizaje crudo (pendiente de migrar a la base real)
-- ============================================================
-- Todo lo que entra (documento, fila de Excel, respuesta de una API) se
-- guarda aquí primero, sin transformar. Si cambia la lógica de extracción
-- después, se reprocesa el crudo sin haber perdido el dato original.
CREATE TABLE raw_ingestions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  source TEXT NOT NULL,              -- 'whatsapp_doc', 'gmail', 'excel_upload', 'dian_sync'
  raw_payload JSONB NOT NULL,        -- el dato tal cual llegó, sin tocar
  processed BOOLEAN DEFAULT false,
  processed_into_event_id UUID REFERENCES events(id),
  received_at TIMESTAMPTZ DEFAULT now()
);

-- ============================================================
-- Silver — modelo canónico (aplicado en la base real)
-- ============================================================

CREATE TABLE tenants (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name TEXT NOT NULL,
  whatsapp_phone_id TEXT UNIQUE NOT NULL,
  vertical TEXT NOT NULL,        -- 'retail', 'ganaderia', 'servicios', 'contabilidad', 'prestamos'
  business_rules JSONB,          -- umbrales y tono, por cliente
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE entities (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  entity_type TEXT NOT NULL,     -- 'producto', 'lote_ganado', 'prestamo', 'cliente_contable'...
  name TEXT NOT NULL,
  attributes JSONB,
  created_at TIMESTAMPTZ DEFAULT now(),
  UNIQUE (tenant_id, id)          -- pendiente de migrar: habilita la FK compuesta de entity_relations
);

CREATE TABLE events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  entity_id UUID REFERENCES entities(id),
  event_type TEXT NOT NULL,      -- 'venta','compra','pesaje','pago','cuota_vencida', ...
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
  role TEXT,                     -- 'dueño', 'empleado'
  is_admin BOOLEAN DEFAULT false -- pendiente de migrar: NymoFlow como tenant cero, ver sección 11 de la arquitectura
);

CREATE TABLE source_mappings (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  source_name TEXT,              -- 'excel_ventas_mensual'
  column_map JSONB               -- {"producto":"Col_B","cantidad":"Col_D","fecha":"Col_A"}
);

-- Relaciones/jerarquías entre entidades del mismo tenant. No es un árbol
-- estricto (no hay una sola columna parent_id en entities) para permitir
-- que una entidad participe en más de una relación con distintos tipos
-- (ej. una cuenta contable que es "cuenta_de" un cliente Y "categoria_de"
-- un tipo de gasto a la vez).
-- La FK es compuesta (tenant_id, id) contra entities para que Postgres
-- rechace de raíz cualquier relación que cruce de un tenant a otro —
-- pendiente de migrar, la base real hoy usa FK simple contra entities(id).
CREATE TABLE entity_relations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  parent_entity_id UUID NOT NULL,
  child_entity_id UUID NOT NULL,
  relation_type TEXT NOT NULL,   -- 'cuenta_de', 'sub_lote_de', 'categoria_de', 'sucursal_de'
  created_at TIMESTAMPTZ DEFAULT now(),
  FOREIGN KEY (tenant_id, parent_entity_id) REFERENCES entities(tenant_id, id),
  FOREIGN KEY (tenant_id, child_entity_id) REFERENCES entities(tenant_id, id)
);

-- Conexiones OAuth de cada tenant a servicios externos (Gmail, Google
-- Calendar, Outlook, etc.). El contenido en sí de un correo o una cita
-- agendada NO tiene tabla propia: se guarda como una fila más en `events`
-- (event_type 'correo_recibido', 'cita_agendada'), usando `metadata` para
-- lo que no aplica a otros verticales — mismo patrón genérico del resto
-- del schema. Esta tabla solo guarda la autorización para poder llamar la
-- API. access_token/refresh_token van cifrados con pgcrypto
-- (pgp_sym_encrypt), nunca en texto plano. La llave vive en
-- TENANT_INTEGRATIONS_ENC_KEY (.env del servidor), nunca en la base.
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE tenant_integrations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  provider TEXT NOT NULL,          -- 'gmail', 'google_calendar', 'outlook'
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
CREATE INDEX idx_entity_relations_parent ON entity_relations(tenant_id, parent_entity_id);
CREATE INDEX idx_entity_relations_child ON entity_relations(tenant_id, child_entity_id);
CREATE INDEX idx_tenant_integrations_tenant ON tenant_integrations(tenant_id);
CREATE UNIQUE INDEX idx_tenant_integrations_unique ON tenant_integrations(tenant_id, provider, account_email);
