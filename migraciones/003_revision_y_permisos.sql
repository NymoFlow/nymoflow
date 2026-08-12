-- Migración 003 — cierra 2 gaps encontrados en la auditoría de arquitectura
-- del 2026-08-11 (ver docs/16-revision-arquitectura-mvp.md):
--
-- 1. Una capacidad que nace de un mensaje real de cliente se ejecutaba y se
--    promovía a 'en_observacion' SIN que ningún humano la revisara —
--    admin_cli.py solo cubría propuestas de análisis proactivo del admin.
--    Se agrega `pendiente_notificacion_admin` para poder listarlas y que el
--    admin apruebe/rechace después, sin bloquear la respuesta al cliente.
-- 2. Una acción (tipo_ejecucion='accion') no tenía forma de verificar
--    permisos en el código — se agrega el soporte de trazabilidad de esa
--    revisión (`revisado_por`/`revisado_at` ya existían en
--    capacidades_propuestas, ahora también en `capacidades` para cuando se
--    revisa una ya promovida).
--
-- También agrega `intentos_ambiguos` a solicitudes_pendientes — corta el
-- bucle donde un cliente que intenta cambiar de tema a mitad de una
-- confirmación quedaba atrapado repitiendo la pregunta vieja hasta que
-- expirara (30 min) — ver main.py::resolver_confirmacion.
--
-- Totalmente aditiva, ninguna columna ni tabla existente se borra.

BEGIN;

ALTER TABLE capacidades
  ADD COLUMN pendiente_notificacion_admin BOOLEAN NOT NULL DEFAULT false,
  ADD COLUMN revisado_por UUID REFERENCES tenant_users(id),
  ADD COLUMN revisado_at TIMESTAMPTZ;

ALTER TABLE solicitudes_pendientes
  ADD COLUMN intentos_ambiguos INT NOT NULL DEFAULT 0;

COMMIT;
