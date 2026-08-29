-- NymoFlow — schema canónico
-- Debe mantenerse idéntico a la sección 3 de docs/06-arquitectura-tecnica.md —
-- ese documento explica el porqué de cada tabla (capas Bronze/Silver/Gold,
-- módulos de capacidad); este archivo es la versión ejecutable.
--
-- Estado en la base real del servidor (`nymoflow`, ver BITACORA.md) al
-- 2026-08-06: todo lo de más abajo está aplicado, incluidas las 4 mejoras
-- de Sergio (migradas el 2026-07-30, ver BITACORA.md Etapa 05) y las
-- tablas/columnas del rediseño del flujo (migradas el 2026-08-06, ver
-- BITACORA.md Etapa 08).

-- ============================================================
-- Silver — modelo canónico (aplicado en la base real)
-- ============================================================

CREATE TABLE tenants (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name TEXT NOT NULL,
  whatsapp_phone_id TEXT UNIQUE NOT NULL,
  vertical TEXT NOT NULL,        -- 'retail', 'ganaderia', 'servicios', 'logistica', 'contabilidad', 'prestamos'
  business_rules JSONB,          -- umbrales y tono, por cliente
  limite_costo_mensual NUMERIC,  -- tope de gasto en USD/mes; NULL = sin límite (tenant de prueba). Se compara contra SUM(conversations.costo_estimado) del mes antes de ejecutar una solicitud nueva — ver 06-arquitectura-tecnica.md sección 9.1
  created_at TIMESTAMPTZ DEFAULT now()
);

-- Necesaria para que el servicio de razonamiento (sección 9.1, paso 3)
-- pueda buscar una entidad por nombre tolerando tildes ("artículo A" vs
-- "Articulo A" guardado sin tilde) con unaccent(name) ILIKE unaccent(%s).
CREATE EXTENSION IF NOT EXISTS unaccent;

CREATE TABLE entities (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  entity_type TEXT NOT NULL,     -- 'producto', 'lote_ganado', 'prestamo', 'cliente_contable'...
  name TEXT NOT NULL,
  attributes JSONB,
  created_at TIMESTAMPTZ DEFAULT now(),
  UNIQUE (tenant_id, id)          -- habilita la FK compuesta de entity_relations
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

-- ============================================================
-- Bronze — aterrizaje crudo
-- ============================================================
-- Todo lo que entra (documento, fila de Excel, respuesta de una API) se
-- guarda aquí primero, sin transformar. Si cambia la lógica de extracción
-- después, se reprocesa el crudo sin haber perdido el dato original.
-- (Movida después de tenants/events: sus columnas las referencian por FK,
-- y CREATE TABLE no admite una referencia hacia adelante a una tabla que
-- todavía no existe — bug real encontrado el 2026-08-13 al correr este
-- archivo de punta a punta contra un Postgres limpio por primera vez.)
CREATE TABLE raw_ingestions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  source TEXT NOT NULL,              -- 'whatsapp_doc', 'gmail', 'excel_upload', 'dian_sync'
  raw_payload JSONB NOT NULL,        -- el dato tal cual llegó, sin tocar
  processed BOOLEAN DEFAULT false,
  processed_into_event_id UUID REFERENCES events(id),
  received_at TIMESTAMPTZ DEFAULT now()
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
  tipo_tarea TEXT,               -- 'programada', 'orden_usuario', 'solicitud_nueva' — ver 06-arquitectura-tecnica.md sección 9.1
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE tenant_users (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  phone TEXT UNIQUE NOT NULL,
  name TEXT,
  role TEXT,                     -- 'dueño', 'empleado'
  is_admin BOOLEAN DEFAULT false -- NymoFlow como tenant cero, ver sección 11 de la arquitectura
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
-- rechace de raíz cualquier relación que cruce de un tenant a otro.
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

-- Parte del rediseño del flujo (2026-08-04): cuando el
-- servicio de razonamiento (06-arquitectura-tecnica.md sección 9.1) recibe
-- una "solicitud nueva" (algo que el sistema no sabe hacer todavía), no
-- ejecuta de una — guarda aquí qué le propuso al cliente y espera que
-- confirme. Es la versión chica de "planeación": un registro de una sola
-- propuesta, no una tabla de pasos — si más adelante hace falta trackear
-- tareas de varios pasos, se le agregan columnas a esta misma tabla.
CREATE TABLE solicitudes_pendientes (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  user_phone TEXT NOT NULL,
  mensaje_original TEXT NOT NULL,
  tipo TEXT NOT NULL,                 -- 'conocida' o 'nueva' — con confirmar-siempre, también se guardan aquí las conocidas en espera de que el cliente confirme, no solo las nuevas
  nombre_tecnico_catalogo TEXT,       -- si tipo='conocida', qué fila de catalogo_formulas ejecutar al confirmar; NULL si tipo='nueva'
  entity_name TEXT,                   -- entidad mencionada por el cliente (producto, lote, etc.), tal cual la escribió — necesaria en el paso 3 para buscarla en Silver; NULL si la fórmula no requiere una entidad específica
  propuesta TEXT NOT NULL,            -- resumen mostrado al cliente para confirmar ("Entendí que quieres X, ¿es correcto?")
  costo_estimado NUMERIC,
  status TEXT NOT NULL DEFAULT 'pendiente',  -- 'pendiente', 'confirmada', 'rechazada', 'expirada'
  created_at TIMESTAMPTZ DEFAULT now(),
  resolved_at TIMESTAMPTZ
);

-- Catálogo de fórmulas Gold contra el que el
-- servicio de razonamiento clasifica cada mensaje (06-arquitectura-tecnica.md
-- sección 9.1, paso 1) y de donde saca el texto fijo para confirmar con el
-- cliente (paso 2) — decidido en debate de arquitectura para que agregar una
-- fórmula sea una fila nueva, no un cambio de código ni un texto embebido en
-- el prompt del servicio. Un vertical puede tener varias fórmulas; el par
-- (vertical, nombre_tecnico) es único.
CREATE TABLE catalogo_formulas (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  vertical TEXT NOT NULL,             -- mismo dominio que tenants.vertical: 'retail', 'ganaderia', 'servicios', 'logistica', 'contabilidad', 'prestamos'
  nombre_tecnico TEXT NOT NULL,       -- id interno usado por el servicio, ej. 'reporte_ventas', 'rotacion_inventario'
  descripcion_para_clasificar TEXT NOT NULL,  -- lo que ve el modelo barato al decidir cuál fórmula aplica al mensaje del cliente
  descripcion_canonica TEXT NOT NULL, -- texto fijo con el que se confirma al cliente ("Entendí que quieres {descripcion_canonica}, ¿confirmo?"), no se genera con modelo
  activo BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_entities_tenant ON entities(tenant_id);
CREATE INDEX idx_events_entity_date ON events(entity_id, event_date);
CREATE INDEX idx_events_tenant ON events(tenant_id);
CREATE INDEX idx_entity_relations_parent ON entity_relations(tenant_id, parent_entity_id);
CREATE INDEX idx_entity_relations_child ON entity_relations(tenant_id, child_entity_id);
CREATE INDEX idx_tenant_integrations_tenant ON tenant_integrations(tenant_id);
CREATE UNIQUE INDEX idx_tenant_integrations_unique ON tenant_integrations(tenant_id, provider, account_email);
CREATE INDEX idx_solicitudes_pendientes_tenant ON solicitudes_pendientes(tenant_id, status);
CREATE UNIQUE INDEX idx_catalogo_formulas_vertical_nombre ON catalogo_formulas(vertical, nombre_tecnico);
CREATE INDEX idx_catalogo_formulas_vertical_activo ON catalogo_formulas(vertical, activo);
