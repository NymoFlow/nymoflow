-- Migración 008 — tenant_users vuelve a ser compartida (nymoflow_core.compartido),
-- no una tabla por esquema de cliente. Corrección de arquitectura, decisión
-- de sesión 2026-09-03 (ver docs/17 sección "Quién orquesta" y docs/18 paso 8).
--
-- Por qué: decisión de negocio -- un solo número de WhatsApp compartido
-- para todos los clientes (no uno por cliente, sale más caro y más
-- operación), identificando de quién es el mensaje por el teléfono de
-- QUIEN ESCRIBE, no por a qué número le escribieron. Eso significa que
-- "Buscar tenant" (nodo de n8n) necesita poder preguntar "¿de quién es
-- este teléfono?" SIN saber antes a qué cliente pertenece -- y Postgres
-- no permite parametrizar el nombre de un esquema (`$1` sirve para
-- valores, nunca para identificadores). Con tenant_users por esquema, esa
-- pregunta no se puede responder con una sola consulta estática; haría
-- falta SQL armado dinámicamente (con el mismo riesgo de inyección que
-- ingesta.py ya blinda a mano con _SLUG_VALIDO, ver conectar_tenant()) y
-- sin ningún segundo cliente real contra el cual probar esa ruta hoy.
--
-- tenant_users no es dato de negocio sensible como ventas/inventario --
-- es un directorio de routing (quién puede preguntar y de qué cliente es
-- cada uno), mismo criterio que ya aplica a compartido.tenants. Moverlo
-- a compartido resuelve el problema de raíz: vuelve a ser una sola
-- consulta estática, sin SQL dinámico.
--
-- Aplicar contra nymoflow_core. tenant_integrations.connected_by (FK a
-- tenant_users) tenía 0 filas al momento de esta migración -- no hay
-- datos que perder ahí, solo se corrige la referencia.

BEGIN;

CREATE TABLE compartido.tenant_users (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL REFERENCES compartido.tenants(id),
  phone TEXT UNIQUE NOT NULL,
  name TEXT,
  role TEXT,
  is_admin BOOLEAN DEFAULT false
);

INSERT INTO compartido.tenant_users (id, tenant_id, phone, name, role, is_admin)
SELECT id, tenant_id, phone, name, role, is_admin FROM tienda_prueba.tenant_users;

ALTER TABLE tienda_prueba.tenant_integrations
  DROP CONSTRAINT tenant_integrations_connected_by_fkey;
ALTER TABLE tienda_prueba.tenant_integrations
  ADD CONSTRAINT tenant_integrations_connected_by_fkey
    FOREIGN KEY (connected_by) REFERENCES compartido.tenant_users(id);

DROP TABLE tienda_prueba.tenant_users;

COMMIT;

-- Nota para clientes nuevos en adelante: migraciones/006 (la plantilla de
-- aprovisionamiento) ya no crea `<cliente>.tenant_users` -- un cliente
-- nuevo solo agrega sus filas a compartido.tenant_users directamente, no
-- crea tabla nueva. Ver migraciones/006, sección nymoflow_core, ya
-- corregida.
