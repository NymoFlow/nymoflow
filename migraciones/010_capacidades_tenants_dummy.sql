-- Migración 010 — Aprovisiona las tablas de capacidades para los 4
-- tenants dummy (tenant_002..tenant_005) y siembra 1 capacidad semilla
-- por tenant, derivada de la Biblia del cliente de ese tenant
-- (laboratorio-tenants/tenant_00X/BIBLIA.md, sección 8).
--
-- Renumerada de 009 a 010 el 2026-09-05 al mergear con el trabajo de
-- Daniel: `008` ya estaba tomado por `008_tenant_users_compartido.sql`,
-- lo que corrió a esta migración (antes 009) y a `009_capacidades_gold.sql`
-- (antes 008) un número cada una.
--
-- Ámbito y criterio (mismo que migraciones/009):
-- - Cada capacidad vive en el esquema del CLIENTE en nymoflow_core, no
--   en `compartido` (docs/11 sección 5).
-- - Cada `resultados` vive en el esquema del CLIENTE en nymoflow_gold.
-- - `capacidades_propuestas`, `perfil_observaciones` y `capacidad_ejecuciones`
--   solo se crean acá si ese tenant las va a usar de verdad -- por ahora,
--   solo `capacidades` + `resultados` + los ALTER de solicitudes/conversations,
--   lo mínimo para que el motor pueda ejecutar una capacidad.
-- - **Solo 1 capacidad semilla por tenant**: el diseño real es que el
--   resto se aprenden del uso (capacidades_propuestas se llena cuando un
--   cliente pregunta algo nuevo y el LLM la sugiere -- docs/16 sección
--   "aprobación admin"). Sembrar más capacidades sin haberlas probado
--   arriesga insertar `plan_ejecucion` malformados (el bug real de la
--   auditoría 2026-08-11: un plan mal genera KeyError sin capturar).
-- - UUIDs de tenants se consultan de compartido.tenants -- no se
--   codifican duros como en 009, porque los dummies tienen UUIDs
--   aleatorios que no queremos que la migración conozca.
--
-- Repetir esta misma estructura por cada tenant nuevo que necesite
-- capacidades. tenant_001 (tienda_prueba) ya está cubierto por 009.

-- ========== nymoflow_core (esquemas tenant_002..005) ==========
-- (conectar con: psql -U n8n_flow -d nymoflow_core)

DO $$
BEGIN
  IF current_database() != 'nymoflow_core' THEN
    RAISE EXCEPTION 'Esta sección es solo para nymoflow_core -- conectado a % -- correr la sección nymoflow_gold ahí en vez de esta', current_database();
  END IF;
END $$;

-- Crea la tabla capacidades por tenant dummy -- misma estructura exacta
-- que tienda_prueba en 008. Un bucle DO evita repetir 4 veces el mismo
-- DDL (y evita divergencia entre esquemas).
DO $$
DECLARE
  tenant_slug TEXT;
BEGIN
  FOREACH tenant_slug IN ARRAY ARRAY['tenant_002','tenant_003','tenant_004','tenant_005'] LOOP
    EXECUTE format($f$
      CREATE TABLE %I.capacidades (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id UUID NOT NULL,
        vertical TEXT,
        nombre_tecnico TEXT NOT NULL,
        descripcion_para_clasificar TEXT NOT NULL,
        descripcion_canonica TEXT NOT NULL,
        parametros_schema JSONB,
        datos_requeridos JSONB,
        plan_ejecucion JSONB NOT NULL,
        tipo_ejecucion TEXT NOT NULL DEFAULT 'lectura',
        rol_minimo TEXT NOT NULL DEFAULT 'empleado',
        status TEXT NOT NULL DEFAULT 'en_observacion',
        origen TEXT NOT NULL DEFAULT 'humano',
        version INT NOT NULL DEFAULT 1,
        ejemplos_solicitudes TEXT[],
        riesgos TEXT,
        activo BOOLEAN NOT NULL DEFAULT true,
        created_at TIMESTAMPTZ DEFAULT now()
      );
      CREATE INDEX %I ON %I.capacidades(tenant_id, status);
    $f$, tenant_slug, 'idx_' || tenant_slug || '_capacidades_tenant_status', tenant_slug);

    -- ALTERs que 008 hace en tienda_prueba: enlazar solicitudes y
    -- conversaciones con la capacidad que las resolvió. Necesarios
    -- para el motor de ejecución (mismo criterio de 008).
    EXECUTE format($f$
      ALTER TABLE %I.solicitudes_pendientes
        ADD COLUMN parametros JSONB,
        ADD COLUMN capacidad_id UUID REFERENCES %I.capacidades(id);
    $f$, tenant_slug, tenant_slug);

    EXECUTE format($f$
      ALTER TABLE %I.conversations
        ADD COLUMN trace JSONB;
    $f$, tenant_slug);
  END LOOP;
END $$;

-- Capacidades semilla -- una por tenant, la más obvia de su Biblia.
-- Uso `plan_ejecucion` mínimo y probado (operacion "agregar" tabla
-- "events", igual estructura que las de 008), sin agrupar_rankear ni
-- combinar -- el motor ya sabe correr ese patrón, riesgo bajo.

-- tenant_002 (Minimercado La Colonial): "ventas del mes"
INSERT INTO tenant_002.capacidades
  (tenant_id, nombre_tecnico, descripcion_para_clasificar, descripcion_canonica,
   parametros_schema, datos_requeridos, plan_ejecucion, status, origen,
   ejemplos_solicitudes)
SELECT id, 'ventas_mes',
       'total de ventas o facturación de un mes',
       'Total de ventas del mes: número de líneas, unidades e ingresos',
       '{"periodo": {"enum":["mes_actual","mes_pasado"], "default":"mes_actual"}}'::jsonb,
       '{"event_type":"venta","campos":["quantity","amount"]}'::jsonb,
       '{"pasos":[{"id":"resumen","operacion":"agregar","tabla":"events","filtro_event_type":"venta","ventana_dias_default":30,"requiere_entidad":false,"agregaciones":[{"campo":"*","funcion":"count","como":"numero_de_ventas"},{"campo":"quantity","funcion":"sum","como":"unidades_vendidas"},{"campo":"amount","funcion":"sum","como":"ingresos_totales"}]}]}'::jsonb,
       'activa', 'humano',
       ARRAY['cuánto vendí este mes','ventas del mes','total del mes']
FROM compartido.tenants WHERE slug = 'tenant_002';

-- tenant_003 (Transportes El Dorado): "pedidos por estado hoy"
INSERT INTO tenant_003.capacidades
  (tenant_id, nombre_tecnico, descripcion_para_clasificar, descripcion_canonica,
   parametros_schema, datos_requeridos, plan_ejecucion, status, origen,
   ejemplos_solicitudes)
SELECT id, 'pedidos_hoy',
       'estado de los pedidos del día -- cuántos entregados, pendientes, en tránsito',
       'Resumen de pedidos del día: totales por estado',
       '{}'::jsonb,
       '{"event_type":"pedido","campos":["quantity"]}'::jsonb,
       '{"pasos":[{"id":"resumen","operacion":"agregar","tabla":"events","filtro_event_type":"pedido","ventana_dias_default":1,"requiere_entidad":false,"agregaciones":[{"campo":"*","funcion":"count","como":"total_pedidos"},{"campo":"quantity","funcion":"sum","como":"unidades_totales"}]}]}'::jsonb,
       'activa', 'humano',
       ARRAY['pedidos entregados hoy','estado de pedidos','cuántos pedidos hay']
FROM compartido.tenants WHERE slug = 'tenant_003';

-- tenant_004 (Spa & Estética Bella Vida): "citas de hoy"
INSERT INTO tenant_004.capacidades
  (tenant_id, nombre_tecnico, descripcion_para_clasificar, descripcion_canonica,
   parametros_schema, datos_requeridos, plan_ejecucion, status, origen,
   ejemplos_solicitudes)
SELECT id, 'citas_hoy',
       'agenda del día -- cuántas citas hay hoy, cuánto se facturó',
       'Resumen de citas del día: total de citas e ingresos',
       '{}'::jsonb,
       '{"event_type":"cita","campos":["amount"]}'::jsonb,
       '{"pasos":[{"id":"resumen","operacion":"agregar","tabla":"events","filtro_event_type":"cita","ventana_dias_default":1,"requiere_entidad":false,"agregaciones":[{"campo":"*","funcion":"count","como":"total_citas"},{"campo":"amount","funcion":"sum","como":"ingresos_dia"}]}]}'::jsonb,
       'activa', 'humano',
       ARRAY['cuántas citas hoy','agenda de hoy','cuánto facturé hoy']
FROM compartido.tenants WHERE slug = 'tenant_004';

-- tenant_005 (Comercializadora San José): "ventas del mes"
-- (misma capacidad conceptual que tenant_002; el `plan_ejecucion` es
-- idéntico -- lo que cambia por tenant es la biblia y los datos, no la
-- forma de agregar, ese es el punto de que capacidades sean genéricas)
INSERT INTO tenant_005.capacidades
  (tenant_id, nombre_tecnico, descripcion_para_clasificar, descripcion_canonica,
   parametros_schema, datos_requeridos, plan_ejecucion, status, origen,
   ejemplos_solicitudes)
SELECT id, 'ventas_mes',
       'total de ventas o movimientos de venta del mes en la distribuidora',
       'Total de ventas del mes: número de movimientos, unidades e importes',
       '{"periodo": {"enum":["mes_actual","mes_pasado"], "default":"mes_actual"}}'::jsonb,
       '{"event_type":"movimiento","campos":["quantity","amount"]}'::jsonb,
       '{"pasos":[{"id":"resumen","operacion":"agregar","tabla":"events","filtro_event_type":"movimiento","ventana_dias_default":30,"requiere_entidad":false,"agregaciones":[{"campo":"*","funcion":"count","como":"total_movimientos"},{"campo":"quantity","funcion":"sum","como":"unidades"},{"campo":"amount","funcion":"sum","como":"importe_total"}]}]}'::jsonb,
       'activa', 'humano',
       ARRAY['cuánto vendimos este mes','ventas mensuales','total del mes']
FROM compartido.tenants WHERE slug = 'tenant_005';

-- ========== nymoflow_gold (esquemas tenant_002..005) ==========
-- (conectar con: psql -U n8n_flow -d nymoflow_gold)

DO $$
BEGIN
  IF current_database() != 'nymoflow_gold' THEN
    RAISE EXCEPTION 'Esta sección es solo para nymoflow_gold -- conectado a %', current_database();
  END IF;
END $$;

DO $$
DECLARE
  tenant_slug TEXT;
BEGIN
  FOREACH tenant_slug IN ARRAY ARRAY['tenant_002','tenant_003','tenant_004','tenant_005'] LOOP
    EXECUTE format($f$
      CREATE TABLE %I.resultados (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id UUID NOT NULL,
        capacidad_id UUID NOT NULL,
        parametros_usados JSONB,
        entity_id UUID,
        resultado JSONB NOT NULL,
        generado_por TEXT NOT NULL,
        generado_at TIMESTAMPTZ DEFAULT now(),
        ultima_consulta_at TIMESTAMPTZ,
        veces_consultado INT NOT NULL DEFAULT 0
      );
      CREATE UNIQUE INDEX %I ON %I.resultados (
        tenant_id, capacidad_id, parametros_usados,
        COALESCE(entity_id, '00000000-0000-0000-0000-000000000000'::uuid)
      );
    $f$, tenant_slug, 'idx_' || tenant_slug || '_resultados_unico', tenant_slug);
  END LOOP;
END $$;

-- ========== Nota para agregar más capacidades ==========
-- Nuevas capacidades por tenant se crean:
-- 1. Automáticamente vía `capacidades_propuestas` cuando un cliente
--    pregunta algo nuevo y el servicio-razonamiento sugiere una capacidad
--    (docs/16 sección "aprobación admin" -- requiere revisar y activar).
-- 2. Manualmente vía INSERT si un admin decide sembrar una capacidad de
--    entrada (mismo patrón que las 5 de tienda_prueba en 009 y las 4
--    semilla de acá). En este caso, validar el `plan_ejecucion` contra
--    servicio-razonamiento/motor_ejecucion.py antes de confiar en él --
--    un plan mal formado tira KeyError sin capturar (bug real de
--    auditoría 2026-08-11).
