-- Migración 002 — capacidades con plan de ejecución propio
-- Ver docs/11-mvp-capacidades-ejecutores.md para el diseño completo.
--
-- No existe ninguna tabla de "ejecutores" ni catálogo compartido — cada
-- capacidad trae su propio `plan_ejecucion` (JSONB), compuesto de cero por
-- Sonnet la primera vez que se necesita. `servicio-razonamiento/
-- motor_ejecucion.py` es el único código que sabe interpretar cualquier
-- plan de forma segura; no es una tabla consultable ni algo de lo que la
-- IA "elige una opción".
--
-- Totalmente aditiva: ninguna columna ni tabla existente se borra, y las 5
-- filas actuales de catalogo_formulas se conservan (solo cambian de tabla
-- por el rename) y quedan funcionalmente idénticas una vez migradas a
-- plan_ejecucion.
--
-- IMPORTANTE — todavía NO aplicada al servidor real. Antes de aplicar en
-- producción: (1) pg_dump --schema-only de respaldo, como ya es la
-- práctica de este proyecto (ver BITACORA.md Etapa 05); (2) correr primero
-- contra una base de desarrollo/staging (ver docs/13-plan-de-trabajo-mvp.md
-- Fase 2); (3) aplicar en una sola transacción.

BEGIN;

-- ============================================================
-- 1. catalogo_formulas → capacidades (rename + columnas nuevas)
-- ============================================================
ALTER TABLE catalogo_formulas RENAME TO capacidades;

-- tenant_id se agrega nullable y se rellena más abajo (para las 5 filas
-- existentes) antes de dejarlo NOT NULL — cada capacidad pertenece a UN
-- tenant, nunca es compartida entre tenants del mismo vertical (cada
-- negocio es distinto aunque compartan rubro). `vertical` se conserva como
-- columna informativa, ya no filtra la clasificación.
ALTER TABLE capacidades
  ADD COLUMN tenant_id UUID REFERENCES tenants(id),
  ADD COLUMN parametros_schema JSONB,
  ADD COLUMN datos_requeridos JSONB,
  ADD COLUMN plan_ejecucion JSONB,       -- se deja NOT NULL más abajo, tras el backfill
  ADD COLUMN tipo_ejecucion TEXT NOT NULL DEFAULT 'lectura',
  ADD COLUMN rol_minimo TEXT NOT NULL DEFAULT 'empleado',
  -- status: 'en_observacion' (recién creada) | 'activa' (madura) | 'retirada'.
  -- El control de calidad formal (cuándo se gradúa) queda fuera de
  -- alcance por ahora, decisión explícita de la sesión de diseño.
  ADD COLUMN status TEXT NOT NULL DEFAULT 'en_observacion',
  ADD COLUMN origen TEXT NOT NULL DEFAULT 'humano',  -- 'humano' | 'ia_asistida'
  ADD COLUMN version INT NOT NULL DEFAULT 1,
  ADD COLUMN ejemplos_solicitudes TEXT[],
  -- Limitaciones que Sonnet identificó al diseñar la capacidad (ej. "esto
  -- mide recurrencia de producto, no de cliente, porque no hay entidad
  -- cliente en los datos"). No se le muestra al cliente en la respuesta
  -- (redactar_respuesta no tiene ese matiz en su diseño, a propósito, para
  -- no meter tecnicismos en el mensaje) pero tiene que quedar visible acá
  -- y en el trace para que se pueda revisar — encontrado por auditoría
  -- 2026-08-11: antes esta información se generaba y se perdía.
  ADD COLUMN riesgos TEXT;

-- Migrar las 5 capacidades existentes a un plan_ejecucion propio. La
-- lógica de cálculo es la misma que ya corre en producción — ver
-- docs/11 sección 5 y servicio-razonamiento/motor_ejecucion.py para la
-- correspondencia exacta de cada "operacion" del plan.

UPDATE capacidades SET
  parametros_schema = '{"periodo": {"enum": ["mes_actual","mes_pasado","trimestre_actual","año_actual","año_pasado"], "default": "mes_actual"}}'::jsonb,
  datos_requeridos = '{"event_type": "venta", "campos": ["quantity", "amount"]}'::jsonb,
  plan_ejecucion = '{
    "pasos": [
      {"id": "resumen", "operacion": "agregar", "tabla": "events", "filtro_event_type": "venta",
       "ventana_dias_param": "periodo", "ventana_dias_default": 30, "requiere_entidad": false,
       "agregaciones": [
         {"campo": "*", "funcion": "count", "como": "numero_de_ventas"},
         {"campo": "quantity", "funcion": "sum", "como": "unidades_vendidas"},
         {"campo": "amount", "funcion": "sum", "como": "ingresos_totales"}
       ]}
    ]
  }'::jsonb
WHERE nombre_tecnico = 'reporte_ventas';

UPDATE capacidades SET
  parametros_schema = '{}'::jsonb,
  datos_requeridos = '{"entity_type": "producto", "atributos": ["inventario_actual"]}'::jsonb,
  plan_ejecucion = '{
    "pasos": [
      {"id": "inventario", "operacion": "agregar", "tabla": "entities", "requiere_entidad": true,
       "leer_atributos": [{"campo": "inventario_actual", "como": "inventario_actual"}]}
    ]
  }'::jsonb
WHERE nombre_tecnico = 'estado_inventario';

UPDATE capacidades SET
  parametros_schema = '{"periodo": {"enum": ["mes_actual","mes_pasado"], "default": "mes_actual"}}'::jsonb,
  datos_requeridos = '{"event_type": "venta", "campos": ["quantity", "amount"]}'::jsonb,
  plan_ejecucion = '{
    "pasos": [
      {"id": "top5", "operacion": "agrupar_rankear", "filtro_event_type": "venta",
       "ventana_dias_param": "periodo", "ventana_dias_default": 30,
       "metrica": {"campo": "quantity", "funcion": "sum"},
       "metricas_extra": [{"campo": "amount", "funcion": "sum", "como": "ingresos"}],
       "orden": "desc", "limite": 5}
    ]
  }'::jsonb
WHERE nombre_tecnico = 'producto_mas_vendido';

UPDATE capacidades SET
  parametros_schema = '{}'::jsonb,
  datos_requeridos = '{"event_type": "venta", "entity_type": "producto", "atributos": ["inventario_actual"]}'::jsonb,
  plan_ejecucion = '{
    "pasos": [
      {"id": "vendido", "operacion": "agregar", "tabla": "events", "filtro_event_type": "venta",
       "requiere_entidad": true, "ventana_dias_default": 90,
       "agregaciones": [{"campo": "quantity", "funcion": "sum", "como": "unidades_vendidas"}]},
      {"id": "inventario", "operacion": "agregar", "tabla": "entities", "requiere_entidad": true,
       "leer_atributos": [{"campo": "inventario_actual", "como": "inventario_actual"}]},
      {"id": "rotacion_mensual", "operacion": "combinar", "formula": "escala",
       "operandos": ["vendido.unidades_vendidas"], "constante": 0.3333333333333333},
      {"id": "dias_de_inventario_restante", "operacion": "combinar", "formula": "ratio_escalado",
       "operandos": ["inventario.inventario_actual", "vendido.unidades_vendidas"], "constante": 90}
    ]
  }'::jsonb
WHERE nombre_tecnico = 'rotacion_inventario';

UPDATE capacidades SET
  parametros_schema = '{}'::jsonb,
  datos_requeridos = '{"event_type": "venta", "entity_type": "producto", "atributos": ["costo_unitario"]}'::jsonb,
  plan_ejecucion = '{
    "pasos": [
      {"id": "eventos", "operacion": "agregar", "tabla": "events", "filtro_event_type": "venta",
       "requiere_entidad": true, "ventana_dias_default": 90,
       "agregaciones": [{"campo": "quantity", "funcion": "sum", "como": "unidades"}, {"campo": "amount", "funcion": "sum", "como": "ingresos"}]},
      {"id": "producto", "operacion": "agregar", "tabla": "entities", "requiere_entidad": true,
       "leer_atributos": [{"campo": "costo_unitario", "como": "costo_unitario"}]},
      {"id": "costo_total_estimado", "operacion": "combinar", "formula": "producto",
       "operandos": ["eventos.unidades", "producto.costo_unitario"]},
      {"id": "margen_estimado", "operacion": "combinar", "formula": "resta",
       "operandos": ["eventos.ingresos", "costo_total_estimado"]}
    ]
  }'::jsonb
WHERE nombre_tecnico = 'margen_producto';

-- Las 5 capacidades existentes se construyeron para "Tienda de Prueba"
-- específicamente (no para "cualquier retail") — quedan asignadas a ese
-- tenant, y ya probadas en producción, así que arrancan 'activa' (no
-- 'en_observacion', que es para las nuevas de acá en adelante).
UPDATE capacidades
SET tenant_id = (SELECT id FROM tenants WHERE whatsapp_phone_id = 'sandbox-twilio-piloto'),
    status = 'activa'
WHERE tenant_id IS NULL;

ALTER TABLE capacidades ALTER COLUMN tenant_id SET NOT NULL;
ALTER TABLE capacidades ALTER COLUMN plan_ejecucion SET NOT NULL;

-- Las 5 capacidades originales no tenían riesgos identificados por ningún
-- diseño automático (las construyó un humano) — se deja NULL a propósito.

CREATE INDEX idx_capacidades_tenant_status ON capacidades(tenant_id, status);

-- Verificación: las 5 deben quedar con plan y tenant asignados.
DO $$
DECLARE
  faltantes INT;
BEGIN
  SELECT count(*) INTO faltantes FROM capacidades WHERE plan_ejecucion IS NULL OR tenant_id IS NULL;
  IF faltantes > 0 THEN
    RAISE EXCEPTION 'Migración incompleta: % capacidades sin plan_ejecucion o tenant asignado', faltantes;
  END IF;
END $$;

-- ============================================================
-- 2. Capacidades propuestas (generadas por Sonnet — ver docs/11 sección 6)
-- ============================================================
CREATE TABLE capacidades_propuestas (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  mensaje_original TEXT,  -- NULL cuando origen_propuesta='analisis_proactivo_admin'
  -- 'solicitud_cliente' (mensaje real sin match, se ejecuta y promueve
  -- sola en el momento) | 'analisis_proactivo_admin' (el admin pidió
  -- sugerencias antes de que un cliente las pida — sí espera aprobación).
  origen_propuesta TEXT NOT NULL DEFAULT 'solicitud_cliente',
  objetivo TEXT NOT NULL,
  intencion_normalizada TEXT NOT NULL,
  -- Explicación en lenguaje claro, paso a paso, de cómo se resolvería la
  -- solicitud. Se genera siempre, tenga o no un plan_ejecucion válido.
  plan_calculo TEXT NOT NULL,
  parametros_schema JSONB,
  datos_requeridos JSONB,
  entidades_involucradas JSONB,
  plan_ejecucion_propuesto JSONB,  -- NULL si el plan que devolvió el modelo no validó estructuralmente
  resultado_esperado TEXT,
  riesgos TEXT,
  validaciones_necesarias TEXT,
  tipo_ejecucion TEXT NOT NULL DEFAULT 'lectura',
  status TEXT NOT NULL DEFAULT 'pendiente_revision',  -- pendiente_revision | aprobada | rechazada
  revisado_por UUID REFERENCES tenant_users(id),
  revisado_at TIMESTAMPTZ,
  capacidad_id UUID REFERENCES capacidades(id),
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_capacidades_propuestas_tenant_status ON capacidades_propuestas(tenant_id, status);

-- ============================================================
-- 3. Diccionario de datos por tenant
-- ============================================================
CREATE TABLE tenant_data_dictionary (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  entity_type TEXT NOT NULL,
  campo TEXT NOT NULL,
  descripcion TEXT,
  fuente TEXT,
  status TEXT NOT NULL DEFAULT 'confirmado',  -- 'sugerido' (autodetectado) | 'confirmado'
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE UNIQUE INDEX idx_tenant_data_dictionary_unico ON tenant_data_dictionary(tenant_id, entity_type, campo);

-- ============================================================
-- 4. Extensiones aditivas a tablas existentes
-- ============================================================
ALTER TABLE solicitudes_pendientes
  ADD COLUMN parametros JSONB,
  ADD COLUMN capacidad_id UUID REFERENCES capacidades(id);

-- Backfill: enlazar las solicitudes ya resueltas a su capacidad por
-- nombre, para no perder trazabilidad histórica de las pruebas ya corridas.
UPDATE solicitudes_pendientes sp
SET capacidad_id = c.id
FROM capacidades c
WHERE sp.nombre_tecnico_catalogo = c.nombre_tecnico
  AND sp.capacidad_id IS NULL;

ALTER TABLE conversations
  ADD COLUMN trace JSONB;

ALTER TABLE source_mappings
  ADD COLUMN tipo TEXT DEFAULT 'archivo',        -- 'archivo' | 'conector' | 'api'
  ADD COLUMN status TEXT DEFAULT 'confirmado',   -- 'propuesto' | 'confirmado' | 'revocado'
  ADD COLUMN ultima_sincronizacion TIMESTAMPTZ;

COMMIT;
