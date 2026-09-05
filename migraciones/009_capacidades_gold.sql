-- Migración 009 — Etapa 3 (Silver → Gold): capacidades, perfil del
-- cliente, log de ejecución y la tabla de resultados en Gold.
--
-- Renumerada de 008 a 009 el 2026-09-05 al mergear con el trabajo de
-- Daniel: `008` ya estaba tomado por `008_tenant_users_compartido.sql`
-- (aplicada contra el servidor real). Esa migración también mueve
-- `tenant_users` de `tienda_prueba` a `compartido` -- la referencia a
-- `tienda_prueba.tenant_users(id)` de abajo se corrige a
-- `compartido.tenant_users(id)` por lo mismo.
-- Ver docs/21-etapa-silver-gold.md y docs/22-runbook-silver-gold-daniel.md.
--
-- IMPORTANTE — a diferencia de migraciones/006/007, esta SÍ carga datos
-- reales desde el arranque: las 5 capacidades que hoy sirven de verdad
-- al piloto de Tienda de Prueba (docs/11 sección 5, BITACORA.md Etapa 08)
-- nunca llegaron a migrarse de `catalogo_formulas` (nombre viejo, en la
-- base `nymoflow` de un solo esquema) a `capacidades` con `plan_ejecucion`
-- -- migraciones/002_capacidades.sql quedó escrita pero, según BITACORA,
-- nunca corrió contra el servidor real. Esta migración no depende de que
-- 002 haya corrido: inserta las 5 capacidades directo, con el mismo
-- `plan_ejecucion` ya validado que trae 002 (misma lógica que corre hoy
-- en producción, no se reinventa nada).
--
-- Corrección respecto al boceto anterior de docs/21: `capacidades` vive
-- en el esquema del CLIENTE (nymoflow_core.<cliente>), nunca en
-- `compartido` -- cada capacidad es de un solo tenant, nunca compartida
-- entre tenants del mismo rubro (docs/11 sección 5, comentario explícito
-- en la columna tenant_id).
--
-- Aplicar por cada esquema de cliente ya aprovisionado. Hoy: solo
-- tienda_prueba tiene capacidades reales -- los tenants dummy no las
-- necesitan (mismo criterio que tenant_data_dictionary/indicadores en
-- migraciones/007, se agregan solo cuando un cliente las necesita).

-- ========== nymoflow_core (esquema tienda_prueba) ==========
-- (conectar con: psql -U n8n_flow -d nymoflow_core)
--
-- Guardia real, no solo un comentario: sin esto, correr el archivo
-- completo contra la base equivocada NO falla solo -- las tablas de
-- abajo no tienen referencias cruzadas entre secciones que lo impidan,
-- así que se crearían igual del lado equivocado (bug encontrado en
-- auditoría 2026-08-25: el mismo defecto ya existía sin corregir en
-- migraciones/006/007, que usaban el mismo patrón de "una sección falla
-- sola" sin verificarlo de verdad).

DO $$
BEGIN
  IF current_database() != 'nymoflow_core' THEN
    RAISE EXCEPTION 'Esta sección es solo para nymoflow_core -- conectado a % -- correr la sección nymoflow_gold de este archivo ahí en vez de esta', current_database();
  END IF;
END $$;

CREATE TABLE tienda_prueba.capacidades (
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
CREATE INDEX idx_capacidades_tenant_status ON tienda_prueba.capacidades(tenant_id, status);

-- Las 5 capacidades reales del piloto -- mismo plan_ejecucion que
-- migraciones/002_capacidades.sql, solo insertadas directo en la
-- estructura nueva en vez de ALTER+UPDATE sobre catalogo_formulas.
-- <uuid-tienda-de-prueba> = el mismo UUID real usado en docs/18 paso 2.
INSERT INTO tienda_prueba.capacidades
  (tenant_id, nombre_tecnico, descripcion_para_clasificar, descripcion_canonica,
   parametros_schema, datos_requeridos, plan_ejecucion, status, origen)
VALUES
('<uuid-tienda-de-prueba>', 'reporte_ventas', 'reporte o resumen de ventas de un periodo', 'Resumen de ventas: número de ventas, unidades e ingresos totales del periodo',
 '{"periodo": {"enum": ["mes_actual","mes_pasado","trimestre_actual","año_actual","año_pasado"], "default": "mes_actual"}}'::jsonb,
 '{"event_type": "venta", "campos": ["quantity", "amount"]}'::jsonb,
 '{"pasos": [{"id": "resumen", "operacion": "agregar", "tabla": "events", "filtro_event_type": "venta", "ventana_dias_param": "periodo", "ventana_dias_default": 30, "requiere_entidad": false, "agregaciones": [{"campo": "*", "funcion": "count", "como": "numero_de_ventas"}, {"campo": "quantity", "funcion": "sum", "como": "unidades_vendidas"}, {"campo": "amount", "funcion": "sum", "como": "ingresos_totales"}]}]}'::jsonb,
 'activa', 'humano'),

('<uuid-tienda-de-prueba>', 'estado_inventario', 'cuánto inventario queda de un producto', 'Inventario actual de un producto puntual',
 '{}'::jsonb,
 '{"entity_type": "producto", "atributos": ["inventario_actual"]}'::jsonb,
 '{"pasos": [{"id": "inventario", "operacion": "agregar", "tabla": "entities", "requiere_entidad": true, "leer_atributos": [{"campo": "inventario_actual", "como": "inventario_actual"}]}]}'::jsonb,
 'activa', 'humano'),

('<uuid-tienda-de-prueba>', 'producto_mas_vendido', 'top productos más vendidos de un periodo', 'Ranking de los 5 productos más vendidos por unidades, con sus ingresos',
 '{"periodo": {"enum": ["mes_actual","mes_pasado"], "default": "mes_actual"}}'::jsonb,
 '{"event_type": "venta", "campos": ["quantity", "amount"]}'::jsonb,
 '{"pasos": [{"id": "top5", "operacion": "agrupar_rankear", "filtro_event_type": "venta", "ventana_dias_param": "periodo", "ventana_dias_default": 30, "metrica": {"campo": "quantity", "funcion": "sum"}, "metricas_extra": [{"campo": "amount", "funcion": "sum", "como": "ingresos"}], "orden": "desc", "limite": 5}]}'::jsonb,
 'activa', 'humano'),

('<uuid-tienda-de-prueba>', 'rotacion_inventario', 'debería comprar más de un producto, rotación de inventario', 'Rotación mensual y días de inventario restante de un producto',
 '{}'::jsonb,
 '{"event_type": "venta", "entity_type": "producto", "atributos": ["inventario_actual"]}'::jsonb,
 '{"pasos": [{"id": "vendido", "operacion": "agregar", "tabla": "events", "filtro_event_type": "venta", "requiere_entidad": true, "ventana_dias_default": 90, "agregaciones": [{"campo": "quantity", "funcion": "sum", "como": "unidades_vendidas"}]}, {"id": "inventario", "operacion": "agregar", "tabla": "entities", "requiere_entidad": true, "leer_atributos": [{"campo": "inventario_actual", "como": "inventario_actual"}]}, {"id": "rotacion_mensual", "operacion": "combinar", "formula": "escala", "operandos": ["vendido.unidades_vendidas"], "constante": 0.3333333333333333}, {"id": "dias_de_inventario_restante", "operacion": "combinar", "formula": "ratio_escalado", "operandos": ["inventario.inventario_actual", "vendido.unidades_vendidas"], "constante": 90}]}'::jsonb,
 'activa', 'humano'),

('<uuid-tienda-de-prueba>', 'margen_producto', 'margen o ganancia estimada de un producto', 'Margen estimado de un producto: ingresos menos costo estimado',
 '{}'::jsonb,
 '{"event_type": "venta", "entity_type": "producto", "atributos": ["costo_unitario"]}'::jsonb,
 '{"pasos": [{"id": "eventos", "operacion": "agregar", "tabla": "events", "filtro_event_type": "venta", "requiere_entidad": true, "ventana_dias_default": 90, "agregaciones": [{"campo": "quantity", "funcion": "sum", "como": "unidades"}, {"campo": "amount", "funcion": "sum", "como": "ingresos"}]}, {"id": "producto", "operacion": "agregar", "tabla": "entities", "requiere_entidad": true, "leer_atributos": [{"campo": "costo_unitario", "como": "costo_unitario"}]}, {"id": "costo_total_estimado", "operacion": "combinar", "formula": "producto", "operandos": ["eventos.unidades", "producto.costo_unitario"]}, {"id": "margen_estimado", "operacion": "combinar", "formula": "resta", "operandos": ["eventos.ingresos", "costo_total_estimado"]}]}'::jsonb,
 'activa', 'humano');

CREATE TABLE tienda_prueba.capacidades_propuestas (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  mensaje_original TEXT,
  origen_propuesta TEXT NOT NULL DEFAULT 'solicitud_cliente',  -- 'solicitud_cliente' | 'analisis_proactivo_admin'
  objetivo TEXT NOT NULL,
  intencion_normalizada TEXT NOT NULL,
  plan_calculo TEXT NOT NULL,
  parametros_schema JSONB,
  datos_requeridos JSONB,
  entidades_involucradas JSONB,
  plan_ejecucion_propuesto JSONB,
  resultado_esperado TEXT,
  riesgos TEXT,
  validaciones_necesarias TEXT,
  tipo_ejecucion TEXT NOT NULL DEFAULT 'lectura',
  status TEXT NOT NULL DEFAULT 'pendiente_revision',
  revisado_por UUID REFERENCES compartido.tenant_users(id),
  revisado_at TIMESTAMPTZ,
  capacidad_id UUID REFERENCES tienda_prueba.capacidades(id),
  created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX idx_capacidades_propuestas_tenant_status ON tienda_prueba.capacidades_propuestas(tenant_id, status);

CREATE TABLE tienda_prueba.perfil_observaciones (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  observacion JSONB NOT NULL,   -- observacion->>'tipo': 'identidad_negocio' | 'objetivo_negocio' | 'patron_observado' (docs/21 sección 2)
  origen TEXT NOT NULL,          -- 'agente' | 'manual'
  confianza NUMERIC,
  status TEXT NOT NULL DEFAULT 'propuesta',  -- 'propuesta' | 'confirmada' | 'descartada'
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE tienda_prueba.capacidad_ejecuciones (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  capacidad_id UUID NOT NULL REFERENCES tienda_prueba.capacidades(id),
  disparado_por TEXT NOT NULL,   -- 'evento_silver' | 'schedule' | 'bajo_demanda' -- mismo vocabulario que resultados.generado_por, a propósito
  parametros JSONB,
  duracion_ms INT,
  filas_resultado INT,
  error TEXT,
  created_at TIMESTAMPTZ DEFAULT now()
);

-- Columnas que migraciones/002 ya había diseñado para enlazar
-- solicitudes/conversaciones con la capacidad que las resolvió --
-- migraciones/006 creó estas tablas sin ellas porque en ese momento
-- capacidades todavía no existía en la estructura nueva.
ALTER TABLE tienda_prueba.solicitudes_pendientes
  ADD COLUMN parametros JSONB,
  ADD COLUMN capacidad_id UUID REFERENCES tienda_prueba.capacidades(id);

ALTER TABLE tienda_prueba.conversations
  ADD COLUMN trace JSONB;

-- ========== nymoflow_gold (esquema tienda_prueba) ==========
-- (conectar con: psql -U n8n_flow -d nymoflow_gold)

DO $$
BEGIN
  IF current_database() != 'nymoflow_gold' THEN
    RAISE EXCEPTION 'Esta sección es solo para nymoflow_gold -- conectado a % -- correr la sección nymoflow_core de este archivo ahí en vez de esta', current_database();
  END IF;
END $$;

CREATE TABLE tienda_prueba.resultados (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  capacidad_id UUID NOT NULL,   -- de nymoflow_core -- sin FK real, bases distintas (igual que tenant_id, docs/18 paso 2)
  parametros_usados JSONB,
  entity_id UUID,               -- NULL cuando el resultado es del negocio completo, no de una entidad puntual
  resultado JSONB NOT NULL,
  generado_por TEXT NOT NULL,   -- 'evento_silver' | 'schedule' | 'bajo_demanda'
  generado_at TIMESTAMPTZ DEFAULT now(),
  ultima_consulta_at TIMESTAMPTZ,
  veces_consultado INT NOT NULL DEFAULT 0
);

-- UNIQUE normal sobre entity_id NO deduplica: en Postgres NULL nunca es
-- igual a otro NULL para un índice único, así que las capacidades sin
-- dimensión de entidad (reporte_ventas, producto_mas_vendido -- entity_id
-- siempre NULL) insertarían una fila nueva en cada recálculo en vez de
-- actualizar la existente, justo la duplicación que se quería evitar
-- (encontrado en auditoría 2026-08-25). COALESCE con un UUID fijo hace
-- que todas las filas "sin entidad" sí choquen entre sí en el índice.
CREATE UNIQUE INDEX idx_resultados_unico ON tienda_prueba.resultados (
  tenant_id, capacidad_id, parametros_usados,
  COALESCE(entity_id, '00000000-0000-0000-0000-000000000000'::uuid)
);

-- ========== Nota para el segundo cliente en adelante ==========
-- capacidades/capacidades_propuestas/perfil_observaciones/capacidad_ejecuciones
-- y resultados se crean cuando ese cliente arranca el proceso de la
-- sección 2 de docs/21 (identidad+objetivos) -- no son parte obligatoria
-- del aprovisionamiento inicial (migraciones/006), a diferencia de
-- entities/events/raw_ingestions, que sí lo son desde el primer dato.
