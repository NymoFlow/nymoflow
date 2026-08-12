# MVP de capacidades — arquitectura objetivo del piloto (agosto-septiembre 2026)

> Documento interno. Versión final de diseño (2026-08-11, tras varias correcciones de rumbo en sesión). Registra cómo evoluciona el servicio de razonamiento del piloto (`06-arquitectura-tecnica.md` sección 9.1) hacia un sistema que construye conocimiento del negocio de cada tenant, sin depender de que un desarrollador programe cada capacidad nueva. No reemplaza `10-arquitectura-objetivo-multiagente.md` (visión a 5 años) — es la versión concreta e implementable de una parte de esa visión. No usar este lenguaje frente al cliente — ver `reglas-de-escritura.md`.

**Decisión de calendario**: la meta del piloto se mueve de 2026-08-16 a **~2026-09-11** para construir esta arquitectura en vez de solo ampliar las 5 fórmulas actuales. **Pendiente: confirmar con Daniel** — ver el plan de trabajo (`docs/13-plan-de-trabajo-mvp.md`) para el detalle de qué cambia respecto a lo que él ya construyó.

---

## 1. Por qué este documento existe

`06-arquitectura-tecnica.md` sección 9.1 describe un servicio que clasifica mensajes contra un catálogo fijo (`catalogo_formulas`) que un desarrollador llena a mano con `INSERT`. Eso validó el flujo de punta a punta (`BITACORA.md`, Etapa 08), pero tiene un techo: cada capacidad nueva requiere programar y desplegar. El objetivo es que **el conocimiento del negocio de cada tenant crezca solo**, a partir de sus propias solicitudes, sin que un desarrollador tenga que intervenir para el caso común.

---

## 2. Principio de diseño central: cada capacidad tiene su propio plan de ejecución

**Corrección importante respecto a versiones anteriores de este documento**: no existe una tabla ni un catálogo de "ejecutores genéricos" del que las capacidades elijan una opción. Eso limitaba el sistema a un número fijo de formas de cálculo (se probó con 4, después con 7 — el problema no era el número, era la idea de un catálogo cerrado). El diseño correcto es:

```
CAPACIDAD
  objetivo, intención, parámetros que el usuario puede variar
  ↓
  PLAN DE EJECUCIÓN PROPIO — armado por la IA específicamente para
  esta capacidad, la primera vez que se necesita. No es una referencia
  a algo compartido; es propio de esta capacidad, guardado junto con ella.
```

Cuando Sonnet diseña una capacidad nueva, no elige de un menú — **compone de cero** los pasos que esa solicitud puntual necesita (qué filtrar, cómo agrupar, qué combinar) y ese plan queda guardado como parte de la capacidad. La reutilización pasa **a nivel de la capacidad completa**: si la misma pregunta (o una parecida) vuelve a llegar, se reconoce esa capacidad ya existente y se vuelve a correr su plan — no se recompone nada, y no hay ninguna tabla de "opciones disponibles" que consultar antes.

Por debajo, para poder ejecutar cualquier plan contra la base de datos real de forma segura, existe un intérprete de código fijo (una sola vez escrito, revisado) que sabe traducir un plan declarativo a consultas reales — pero esto es un detalle interno de implementación, invisible en el modelo de datos: **no hay tabla `ejecutores`, no hay "elegir 1 de N", no hay ningún número que limite las formas de cálculo posibles.** La IA nunca escribe código ni SQL directamente — arma el plan en JSON, y ese intérprete (no la IA) es quien lo convierte en una consulta real, con `tenant_id` siempre inyectado por el sistema, nunca por el plan.

### Principio de amplitud — una capacidad debe servir para varias variantes de la misma solicitud

Corrección de esta sesión: cuando Sonnet diseña el plan de una capacidad, debe pensar en **la familia de solicitudes parecidas**, no solo en la pregunta puntual que la disparó. Ejemplo: si el cliente pide "el reporte de ventas de julio" sin especificar más, el plan no debe calcular únicamente el total — debe traer las dimensiones relevantes disponibles (por producto, por categoría, por tienda, lo que aplique según los datos reales del tenant) y dejar que el paso final seleccione qué mostrar: si la solicitud especificó una columna/dimensión, se muestra solo esa; si no especificó nada, se muestra el resumen general (sin abrumar) pero los datos ya están calculados para poder responder variantes futuras ("¿y por tienda?", "¿y solo del producto X?") **sin crear una capacidad nueva cada vez**. Esto es lo que hace que una sola capacidad cubra de verdad una familia de solicitudes, no solo la redacción exacta que la originó.

### Confirmación — solo de intención, no de resultado

Se descartó (sesión 2026-08-11) un paso adicional de "mostrale el resultado al cliente y que confirme si es correcto" antes de guardar la capacidad como reutilizable. Queda solo la confirmación de intención (antes de ejecutar, como ya funciona hoy: *"Entendí que quieres X, ¿confirmo?"*). El formato de la respuesta (tabla, PDF, imagen) queda fuera de alcance del MVP — por ahora todo es texto dentro de la respuesta de WhatsApp.

---

## 3. Contraste con `10-arquitectura-objetivo-multiagente.md`

Sigue vigente el resto de la comparación de la versión anterior de este documento (dispatcher+agentes de dominio se posponen, memoria en capas, n8n acotado). Lo único que cambia es este punto: `10-...md` no llegó a especificar cómo se generan capacidades nuevas en detalle — este documento lo resuelve con "plan propio por capacidad", sin contradecir nada de lo ya decidido ahí.

---

## 4. GAP analysis

> **Nota (2026-08-11, posterior a esta tabla)**: la columna "Qué falta corregir" de abajo ya se ejecutó completa — ver `docs/13-plan-de-trabajo-mvp.md` Fase 1 para el estado real y los nombres de archivo actuales (`servicio-razonamiento/motor_ejecucion.py`, `migraciones/002_capacidades.sql` — los nombres viejos que aparecen en la columna izquierda, `ejecutores.py` y `002_capacidades_ejecutores.sql`, ya no existen en el repo, se describen acá solo como contraste histórico).

| Componente | Estado actual (código ya escrito en sesiones previas) | Qué falta corregir |
|---|---|---|
| `migraciones/002_capacidades_ejecutores.sql` | Crea una tabla `ejecutores` (catálogo de 4 primitivas) y `capacidades.ejecutor`/`ejecutor_spec` como referencia a esa tabla | **Reescribir**: eliminar tabla `ejecutores`; `capacidades` pasa a tener `plan_ejecucion JSONB` propio, sin FK a ningún catálogo |
| `servicio-razonamiento/ejecutores.py` | 4 funciones (`agregacion_filtrada`, `ranking`, `metrica_derivada`, `serie_temporal`) expuestas como si fueran "el menú" | **Reescribir** como intérprete interno de un plan declarativo — la forma en que ejecuta puede reutilizar buena parte de esta lógica (filtrar/agrupar/combinar ya están bien resueltos), pero deja de presentarse como catálogo seleccionable |
| `servicio-razonamiento/main.py` — `generar_propuesta_capacidad` | Le pide a Sonnet elegir entre ejecutores existentes o marcar `requiere_ejecutor_nuevo` | **Reescribir**: Sonnet siempre compone un plan propio; ya no existe el caso "no hay ejecutor que alcance" |
| `capacidades_propuestas` | Columnas `ejecutor_propuesto`, `ejecutor_spec_propuesto`, `requiere_ejecutor_nuevo`, `justificacion_ejecutor_nuevo` | **Simplificar**: una sola columna `plan_ejecucion_propuesto JSONB` + `plan_calculo TEXT` (ya existía) |
| Las 5 capacidades de `tenant_001` | Migradas a `ejecutor`+`ejecutor_spec` referenciando el catálogo viejo | **Re-migrar** a `plan_ejecucion` propio, con la misma lógica de cálculo (los specs ya escritos son reutilizables como contenido, solo cambia dónde viven) |
| `docs/12-flujos-tecnicos-detallados.md` | Escenario 4 incluye un paso de confirmar el resultado con el cliente, y referencias al catálogo de ejecutores | **Corregido en esta sesión** — ver el archivo actualizado |
| n8n (nodos 1-4, 10-11) | Sin cambios | Sigue igual — nada de esto le afecta, `/procesar` mantiene la misma forma de request/response |
| Botones interactivos de WhatsApp (Sí/Reescribir reales, no texto libre) | No implementado — hoy Haiku interpreta texto libre | **Pendiente real**, identificado en esta sesión — requiere mensajes tipo `interactive` en la API de Twilio, cambio en nodo 10 |

---

## 5. Modelo técnico — tablas (versión final)

### `capacidades` (reemplaza `catalogo_formulas`)

```sql
CREATE TABLE capacidades (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL REFERENCES tenants(id),  -- nunca compartida entre tenants, ver sección 2
  vertical TEXT,                        -- informativo, no filtra clasificación
  nombre_tecnico TEXT NOT NULL,
  descripcion_para_clasificar TEXT NOT NULL,
  descripcion_canonica TEXT NOT NULL,
  parametros_schema JSONB,              -- qué puede variar el usuario (periodo, dimensión, entidad...)
  datos_requeridos JSONB,
  plan_ejecucion JSONB NOT NULL,        -- el plan propio de ESTA capacidad — nunca una referencia a otra tabla
  tipo_ejecucion TEXT NOT NULL DEFAULT 'lectura',
  rol_minimo TEXT NOT NULL DEFAULT 'empleado',
  status TEXT NOT NULL DEFAULT 'en_observacion',  -- 'en_observacion' | 'activa' | 'retirada'
  origen TEXT NOT NULL DEFAULT 'humano',           -- 'humano' | 'ia_asistida'
  version INT NOT NULL DEFAULT 1,
  ejemplos_solicitudes TEXT[],
  riesgos TEXT,                          -- limitaciones que Sonnet identificó al diseñarla (NULL si la construyó un humano) — ver docs/13 sección de auditoría
  activo BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX idx_capacidades_tenant_status ON capacidades(tenant_id, status);
```

### `capacidades_propuestas` (simplificada)

```sql
CREATE TABLE capacidades_propuestas (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  mensaje_original TEXT,                -- NULL si origen_propuesta='analisis_proactivo_admin'
  origen_propuesta TEXT NOT NULL DEFAULT 'solicitud_cliente',
  objetivo TEXT NOT NULL,
  intencion_normalizada TEXT NOT NULL,
  plan_calculo TEXT NOT NULL,           -- explicación legible para el admin
  parametros_schema JSONB,
  datos_requeridos JSONB,
  entidades_involucradas JSONB,
  plan_ejecucion_propuesto JSONB,       -- nullable a propósito: NULL si el plan que devolvió el modelo no validó estructuralmente (promover_capacidad lo bloquea en ese caso)
  resultado_esperado TEXT,
  riesgos TEXT,
  validaciones_necesarias TEXT,
  tipo_ejecucion TEXT NOT NULL DEFAULT 'lectura',
  status TEXT NOT NULL DEFAULT 'pendiente_revision',
  revisado_por UUID REFERENCES tenant_users(id),
  revisado_at TIMESTAMPTZ,
  capacidad_id UUID REFERENCES capacidades(id),
  created_at TIMESTAMPTZ DEFAULT now()
);
```

`tenant_data_dictionary`, `solicitudes_pendientes` (con `parametros`/`capacidad_id`), `conversations.trace`, `source_mappings` extendida — sin cambios respecto a lo ya diseñado.

**Ya no existe la tabla `ejecutores`.**

---

## 5.1 Modelo de conocimiento del tenant (referencia canónica)

Árbol de referencia acordado en sesión (2026-08-11) — cada rama mapeada a lo que existe hoy, con estado honesto (no todo lo que tiene un lugar en el árbol está construido):

```
CONOCIMIENTO DEL CLIENTE
│
├── Datos y fuentes                    → tabla `source_mappings` (+ `raw_ingestions` para el aterrizaje crudo)
│   ├── ERP                            ❌ sin conector real — solo se simula como export CSV
│   ├── Excel/CSV                      ✅ `laboratorio-tenants/ingesta.py`, dos caminos: mapeo manual (MAPEOS) o automático (`proponer_mapeo`, Sonnet)
│   ├── Drive                          ❌ no construido — MCP es el candidato natural cuando exista (sección 8)
│   ├── correos                        ❌ no construido
│   └── otras fuentes                  ❌ el modelo es genérico (cualquier fuente cabe en `source_mappings`), pero solo Excel/CSV tiene código real
│
├── Entidades                          → tabla `entities` (entity_type genérico, sin tabla nueva por tipo)
│   ├── productos                      ✅ construido (tenant real + tenant_002/005 de laboratorio)
│   ├── clientes                       ✅ construido (tenant_004)
│   ├── pedidos                        ⚠️ DECISIÓN PENDIENTE — hoy modelados como EVENTO en `ingesta.py` (tenant_003), pero la acción controlada de la Fase 6 (cambiar prioridad de un pedido) necesita que sea ENTIDAD (algo con estado mutable) — hay que corregir el mapeo antes de construir esa acción, no es solo un ejemplo del árbol
│   ├── vendedores                     ❌ no existe en ningún tenant todavía, ni real ni de laboratorio
│   └── ...                            el modelo soporta cualquier entity_type nuevo sin migrar nada
│
├── Procesos / capacidades             → tabla `capacidades` (sección 5) — la parte más sólida de todo el árbol
│   ├── reporte de ventas              ✅
│   ├── margen                         ✅
│   ├── inventario                     ✅
│   └── ...                            cualquier capacidad nueva nace de una solicitud (sección 6), no de un catálogo
│
├── Solicitudes conocidas              → columnas de `capacidades`
│   ├── ejemplos de cómo las piden     ⚠️ la columna `ejemplos_solicitudes TEXT[]` existe en el schema pero ningún código la llena todavía — hueco de wiring, no de diseño
│   └── intención normalizada          ✅ `capacidades.nombre_tecnico` / `intencion_normalizada` en la propuesta
│
├── Parámetros                         → `capacidades.parametros_schema` + `solicitudes_pendientes.parametros` (JSONB, genérico)
│   ├── fechas (periodo)               ✅ construido, con el bug de "mes pasado" ya corregido
│   ├── productos / clientes           ⚠️ hoy solo hay UN slot genérico de entidad por solicitud (`entity_name`) — no soporta dos dimensiones a la vez (ej. "ventas del producto X al cliente Y"); la estructura JSONB lo permitiría, falta extender la extracción en `clasificar_mensaje`
│   └── ...
│
└── Acciones                           → `capacidades.tipo_ejecucion` ('lectura' | 'accion')
    ├── consultar                      ✅
    ├── ejecutar                       ✅ (hoy es lo mismo que "consultar" — no están diferenciadas como conceptos distintos)
    ├── modificar                      ❌ no construido — ningún ejecutor de escritura existe todavía (Fase 6)
    └── crear                         ⚠️ "crear una capacidad" sí existe (sección 6); "crear un registro de negocio nuevo" (ej. un pedido) no
```

Leyenda: ✅ construido y con pruebas · ⚠️ tiene un lugar real en el modelo pero está incompleto o sin conectar · ❌ no construido. Ver `docs/13-plan-de-trabajo-mvp.md` para cuándo se resuelve cada ⚠️/❌ y quién lo hace (nosotros en local vs. Daniel en el servidor real).

---

## 6. Flujo — solicitud nueva (versión final, sin el paso de confirmar resultado)

1. Mensaje sin match → confirma intención (Sí/Reescribir) → cliente confirma.
2. Sonnet recibe el mensaje + `tenant_data_dictionary` del tenant → diseña, en una sola respuesta: objetivo, parámetros, y el **plan de ejecución propio** (amplio — pensando en la familia de solicitudes parecidas, no solo la pregunta puntual).
3. El plan se ejecuta de inmediato contra los datos reales (intérprete interno, código fijo).
4. Se responde al cliente con el resultado — sin un paso adicional de "¿es correcto?".
5. La capacidad queda guardada (`status='en_observacion'`) — disponible para la próxima solicitud parecida sin volver a diseñar nada.

**Solicitud repetida/parecida**: matchea contra la capacidad ya existente → se corre su plan propio directo (con los parámetros que correspondan) → no se crea ni se rediseña nada.

---

## 7. Responsabilidades por componente

- **Haiku**: clasificar contra las capacidades del tenant, extraer parámetros, interpretar confirmaciones.
- **Sonnet**: redactar respuestas, y diseñar el plan de ejecución completo de una capacidad nueva (objetivo + parámetros + plan, en una sola llamada).
- **Python**: el intérprete que ejecuta cualquier plan de forma segura (código fijo, `tenant_id` siempre inyectado por el sistema); validación de que el plan que devolvió Sonnet tiene una forma válida antes de guardarlo o ejecutarlo.
- **PostgreSQL**: todo el estado, aislado por `tenant_id`.
- **n8n**: sin cambios — nodos 1-3 y 10-11 conectores puros.

---

## 8. MCP y conectores externos

Sin cambios respecto a la versión anterior — MCP queda reservado para conectores externos futuros (Drive, Gmail, ERP), nunca para el core de datos ni como "la base de conocimiento".

---

## 9. Qué se mantiene intacto

n8n, Docker/Caddy/Postgres/Vaultwarden del servidor, el endpoint `/procesar` (misma forma de request/response), el tenant real de prueba, la lógica de cálculo de las 5 capacidades actuales (cambia dónde vive el plan, no qué calcula).

---

## 10. Plan de trabajo

Ver `docs/13-plan-de-trabajo-mvp.md` — documento separado, con tareas concretas por nivel (aplicación / integraciones / datos / flujo / arquitectura), qué se configura dónde, y qué probar en cada paso.