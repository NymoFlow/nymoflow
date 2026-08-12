# Arquitectura técnica — NymoFlow

> Documento interno. Referencia técnica de cómo se construye y aloja el producto. No usar este lenguaje frente al cliente — ver `reglas-de-escritura.md`.

---

## 1. Principio de diseño

Separar lo que es **genérico** (se reutiliza en todo cliente) de lo que es **específico** (cambia por cliente o vertical). Eso es lo que convierte esto en producto repetible en vez de proyecto artesanal por cliente.

Lo genérico: el orquestador (n8n), el modelo de datos, el motor de métricas, el motor de razonamiento (Claude), la infraestructura, el catálogo de módulos de capacidad (sección 4).

Lo específico por cliente: el conector a su fuente de datos, sus reglas de negocio (umbrales, tono), sus tipos de evento según el vertical, y qué módulos tiene activos.

No se construye "una app por tipo de negocio" (contabilidad, préstamos, retail...). Se construye una base única, y cada cliente es una combinación de conectores + reglas + módulos activados sobre esa misma base. Esto es más importante de lo que parece: es lo único que evita que cada cliente nuevo sea un proyecto de arquitectura distinto.

---

## 2. Las capas

```
Conectores  →  Bronze  →  Silver  →  Gold  →  Módulos de capacidad  →  Canal (WhatsApp)
```

1. **Conectores** — uno por tipo de fuente (Sheets, Siigo, Alegra, DIAN, correo, Drive), no por cliente. Cualquier cliente nuevo con esa misma fuente lo reutiliza.
2. **Bronze** — el dato aterriza tal cual llega, sin transformar. Permite reprocesar si la lógica de extracción cambia después.
3. **Silver** — el dato normalizado al modelo canónico (entidad + evento + relación). Es el contrato que hace que el resto del sistema no le importe si el cliente es un comerciante, una finca ganadera o una prestamista.
4. **Gold** — métricas de negocio calculadas de forma determinística (rotación, mora, margen, IVA). Nunca las calcula el LLM.
5. **Módulos de capacidad** — el tipo de automatización que ese cliente compró: responder preguntas, mandar alertas, procesar documentos por lotes, capturar pedidos en vivo (sección 4).
6. **Canal** — WhatsApp hoy; el mismo backend puede exponerse por web u otro canal después.

Este esquema **no es un data lake de big data** (no hace falta Spark, ni un stack de ELT, ni almacenamiento por objetos) — es el mismo patrón Bronze/Silver/Gold expresado dentro de un solo Postgres, que es lo que corresponde al volumen real de este negocio (cientos o pocos miles de eventos por cliente al mes). El día que eso deje de ser cierto, se migra la pieza que lo necesite — no antes.

---

## 3. Modelo de datos

### 3.1 Bronze — aterrizaje crudo

```sql
CREATE TABLE raw_ingestions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  source TEXT NOT NULL,              -- 'whatsapp_doc', 'gmail', 'excel_upload', 'dian_sync'
  raw_payload JSONB NOT NULL,        -- el dato tal cual llegó, sin tocar
  processed BOOLEAN DEFAULT false,
  processed_into_event_id UUID REFERENCES events(id),
  received_at TIMESTAMPTZ DEFAULT now()
);
```

Todo lo que entra (documento, fila de Excel, respuesta de una API) se guarda aquí primero. Si más adelante cambia la lógica de extracción, se reprocesa el crudo sin haber perdido el dato original.

### 3.2 Silver — modelo canónico

- **Entidad** — lo que se sigue en el tiempo: un producto, un lote de reses, un préstamo, un cliente contable.
- **Evento** — lo que le pasa a esa entidad en una fecha: venta, compra, pesaje, pago, cuota vencida, factura recibida.
- **Relación** — cómo se conectan entidades entre sí: una cuenta contable que pertenece a un cliente, un sub-lote dentro de un lote, un SKU dentro de una categoría.

| | Comerciante (retail) | Ganadería | Préstamos |
|---|---|---|---|
| Entidad | Producto A | Lote 5 | Préstamo #102 |
| Eventos | venta, compra, ajuste de stock | pesaje, alimento, gasto veterinario | desembolso, pago, cuota vencida |
| Relación | SKU → categoría | sub-lote → lote | préstamo → cliente |
| Métrica (Gold) | rotación, días de inventario | kg ganados/día, margen si vende hoy | días de mora, cartera vencida |

```sql
CREATE TABLE tenants (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name TEXT NOT NULL,
  whatsapp_phone_id TEXT UNIQUE NOT NULL,
  vertical TEXT NOT NULL,          -- 'retail', 'ganaderia', 'servicios', 'contabilidad', 'prestamos'
  business_rules JSONB,            -- umbrales y tono, por cliente
  limite_costo_mensual NUMERIC,    -- pendiente (2026-08-04): tope de gasto/mes; NULL = sin límite — ver sección 9.1
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE entities (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  entity_type TEXT NOT NULL,       -- 'producto', 'lote_ganado', 'prestamo', 'cliente_contable'
  name TEXT NOT NULL,
  attributes JSONB,
  created_at TIMESTAMPTZ DEFAULT now(),
  UNIQUE (tenant_id, id)
);

CREATE TABLE events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  entity_id UUID REFERENCES entities(id),
  event_type TEXT NOT NULL,        -- 'venta','compra','pesaje','pago','cuota_vencida'
  event_date DATE NOT NULL,
  event_time TIME,                 -- opcional: hora del evento (citas, agendamientos)
  quantity NUMERIC,
  amount NUMERIC,
  metadata JSONB,
  created_at TIMESTAMPTZ DEFAULT now()
);

-- Relaciones/jerarquías entre entidades del mismo tenant.
-- No es un árbol estricto (no hay un solo parent_id en entities) para
-- permitir que una entidad participe en más de una relación con distinto
-- tipo (ej. una cuenta contable que es "cuenta_de" un cliente y
-- "categoria_de" un tipo de gasto a la vez).
-- La FK es compuesta (tenant_id, id) contra entities para que Postgres
-- rechace de raíz cualquier relación que cruce de un tenant a otro.
CREATE TABLE entity_relations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  parent_entity_id UUID NOT NULL,
  child_entity_id UUID NOT NULL,
  relation_type TEXT NOT NULL,     -- 'cuenta_de', 'sub_lote_de', 'categoria_de', 'sucursal_de'
  created_at TIMESTAMPTZ DEFAULT now(),
  FOREIGN KEY (tenant_id, parent_entity_id) REFERENCES entities(tenant_id, id),
  FOREIGN KEY (tenant_id, child_entity_id) REFERENCES entities(tenant_id, id)
);

CREATE TABLE tenant_users (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  phone TEXT UNIQUE NOT NULL,
  name TEXT,
  role TEXT,                       -- 'dueño', 'empleado'
  is_admin BOOLEAN DEFAULT false   -- ver sección 11, NymoFlow como tenant cero
);

CREATE TABLE source_mappings (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  source_name TEXT,                -- 'excel_ventas_mensual'
  column_map JSONB                 -- {"producto":"Col_B","cantidad":"Col_D","fecha":"Col_A"}
);

-- Conexiones OAuth a servicios externos (Gmail, Google Calendar, Outlook).
-- El contenido de un correo o una cita agendada no tiene tabla propia:
-- entra como una fila más en "events" (event_type 'correo_recibido',
-- 'cita_agendada'), usando metadata para lo que no aplica a otros
-- verticales — mismo patrón genérico del resto del schema. Esta tabla
-- solo guarda la autorización para poder llamar la API.
-- access_token/refresh_token van cifrados con pgcrypto, nunca en texto
-- plano. La llave vive en TENANT_INTEGRATIONS_ENC_KEY (.env del servidor),
-- nunca en la base de datos.
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE tenant_integrations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  provider TEXT NOT NULL,          -- 'gmail', 'google_calendar', 'outlook'
  account_email TEXT,
  access_token BYTEA,              -- pgp_sym_encrypt(token, :enc_key)
  refresh_token BYTEA,             -- pgp_sym_encrypt(token, :enc_key)
  token_expires_at TIMESTAMPTZ,
  scopes TEXT,
  status TEXT NOT NULL DEFAULT 'active',  -- 'active', 'revoked', 'expired'
  connected_by UUID REFERENCES tenant_users(id),
  created_at TIMESTAMPTZ DEFAULT now(),
  updated_at TIMESTAMPTZ DEFAULT now()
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
  tipo_tarea TEXT,                 -- pendiente (2026-08-04): 'programada' | 'orden_usuario' | 'solicitud_nueva' — ver sección 9.1
  created_at TIMESTAMPTZ DEFAULT now()
);

-- Pendiente (2026-08-04): registro de "esto le propuse al cliente, esto
-- respondió" para el paso de confirmación de solicitudes nuevas — ver
-- sección 9.1. Versión chica de "planeación": un registro de una sola
-- propuesta, no una tabla de pasos.
CREATE TABLE solicitudes_pendientes (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID REFERENCES tenants(id),
  user_phone TEXT NOT NULL,
  mensaje_original TEXT NOT NULL,
  tipo TEXT NOT NULL,               -- 'conocida' o 'nueva' — con confirmar-siempre, también guarda conocidas en espera
  nombre_tecnico_catalogo TEXT,     -- si tipo='conocida', qué fila de catalogo_formulas ejecutar al confirmar
  propuesta TEXT NOT NULL,         -- resumen mostrado al cliente ("Entendí que quieres X, ¿es correcto?")
  costo_estimado NUMERIC,
  status TEXT NOT NULL DEFAULT 'pendiente',  -- 'pendiente', 'confirmada', 'rechazada', 'expirada'
  created_at TIMESTAMPTZ DEFAULT now(),
  resolved_at TIMESTAMPTZ
);

-- Pendiente (2026-08-05): catálogo de fórmulas Gold contra el que el
-- servicio de razonamiento clasifica cada mensaje (sección 9.1, paso 1) y de
-- donde saca el texto fijo para confirmar con el cliente (paso 2) — así
-- agregar una fórmula es una fila nueva, no un cambio de código.
CREATE TABLE catalogo_formulas (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  vertical TEXT NOT NULL,             -- mismo dominio que tenants.vertical
  nombre_tecnico TEXT NOT NULL,       -- id interno, ej. 'reporte_ventas'
  descripcion_para_clasificar TEXT NOT NULL,  -- lo que ve el modelo barato al clasificar
  descripcion_canonica TEXT NOT NULL, -- texto fijo para confirmar al cliente, no se genera con modelo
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
```

### 3.3 Gold — métricas de negocio

Se calculan con código (JS en n8n o vistas SQL), nunca las infiere el modelo. El LLM recibe el número ya correcto y solo lo explica en lenguaje natural — ver el detalle nodo por nodo en la sección 9.

No todos los eventos significan lo mismo: por eso el modelo no se queda en "todo es un evento genérico" — la tabla `events` es el almacenamiento común, pero el significado de negocio vive en la capa Gold (la fórmula específica por vertical) y en las reglas de `tenants.business_rules`. Guardar todo con la misma forma no implica que todo se interprete igual.

---

## 4. Módulos de capacidad

No hay una arquitectura por tipo de negocio. Hay un catálogo fijo de módulos, y cada cliente activa los que necesita — la combinación es lo que varía, no la base.

| Módulo | Qué hace | Ejemplo real |
|---|---|---|
| **Asesor reactivo** | Responde preguntas por WhatsApp cuando el cliente pregunta | "¿Compro más del artículo A?" — comerciante |
| **Alertas proactivas** | El sistema inicia contacto, disparado por evento o fecha | Prestamista: avisar mora sin que el cliente pregunte |
| **Procesamiento por lotes** | Ingesta y transforma muchos documentos en una tanda, programado o a petición | Óscar: 1.000 documentos → un PDF consolidado y ordenado |
| **Captura en vivo** | Recibe y procesa un flujo continuo, con tablero en vivo en vez de respuesta puntual | Negocio que recibe pedidos por WhatsApp todo el día |

Cada módulo es un tipo de workflow de n8n reutilizable, no código nuevo por cliente. Lo que cambia entre clientes con el mismo módulo activo son los conectores y las reglas de negocio (sección 1), no la lógica del módulo.

Ejemplos de cómo un vertical nuevo se resuelve con este catálogo, sin arquitectura nueva:

- **Contabilidad** (conexión a DIAN, extractos bancarios, cálculo de IVA/retenciones): conectores nuevos + Asesor reactivo + fórmulas de impuestos como reglas de negocio en Gold.
- **Préstamos** (alertas de mora sobre un sistema propio que ya tienen): conector a su sistema + módulo de Alertas proactivas.

No se construyen los cuatro módulos de una vez. Se construye el que el primer caso real necesite, y el catálogo crece con evidencia, no con anticipación.

---

## 5. Ingesta de datos desorganizados

No se "integra" en el sentido clásico (conectar dos sistemas existentes) — se crea el primer punto de captura digital del negocio. Encaja con el Diagnóstico NymoFlow (`02-oferta-y-monetizacion.md`):

- Fuente ya digital (Excel, correo, algún sistema) → conector automático hacia Bronze → Silver.
- Fuente que no existe digitalmente (cuaderno, memoria del dueño) → no se digitaliza el pasado, se crea la captura mínima hacia adelante: el mismo bot de WhatsApp recibe "hoy pesé el lote 5, dio 320kg" o una foto de una factura, y entra estructurado desde el día uno.

**Excel (estructura fija por cliente)** — el mapeo de columnas se resuelve una vez, en el onboarding, con ayuda de Claude (se le muestra una fila de ejemplo y dice qué columna es producto/cantidad/fecha/valor). Se guarda en `source_mappings`. Las cargas siguientes aplican ese mapeo — determinístico, sin IA, más rápido y más barato.

**PDF/foto (estructura variable por documento)** — cada documento es distinto, no hay mapeo fijo que guardar. Aquí sí se usa Claude en cada documento:

```
Extrae de esta factura: proveedor, fecha, items (nombre, cantidad, valor unitario).
Responde solo JSON.
```

Flujo de ingesta en n8n:

```
Trigger: llega archivo (correo con adjunto / carpeta de Drive / WhatsApp con documento)
  → INSERT en raw_ingestions (Bronze)
  → detecta tipo (pdf, xlsx, imagen)
  → PDF o imagen → Claude extrae campos → JSON de eventos
  → Excel      → aplica column_map guardado del tenant → JSON de eventos
  → INSERT en events (Silver)
  → UPDATE raw_ingestions.processed = true
```

---

## 6. Identificación de tenant

Un único número de WhatsApp para todos los clientes, no uno por cliente. El tenant se identifica por el número **remitente** (`from`), no por el de destino — coherente con que esto no es un bot público de cara a los clientes finales del negocio, es una herramienta de consulta interna: todos le escriben al mismo número de NymoFlow, como le escribirían a su asesor. El nodo 3 del flujo (sección 9) busca tenant por `from` contra `tenant_users`, lo que además funciona como control de acceso.

**Excepción**: un cliente que quiera exponer el bot hacia sus propios clientes finales (whitelabel, con su marca) sí justifica número dedicado — se cotiza aparte, no es el caso de arranque.

---

## 7. Infraestructura y costos

### 7.1 Dónde se monta

Como el cliente no tiene TI, la infraestructura la controla y aloja NymoFlow, no el cliente (`02-oferta-y-monetizacion.md`).

**Fase inicial** — un solo VPS compartido (Hetzner, DigitalOcean o Contabo, 10-20 USD/mes, 2 vCPU / 4GB RAM) con Docker Compose: n8n + PostgreSQL + Caddy. Aislamiento entre clientes lógico, por `tenant_id` — no un servidor por cliente.

**Al crecer** — Postgres a un servicio administrado (Supabase) para backups automáticos; n8n en modo "queue" si el volumen de mensajes lo exige; cliente con requisitos de privacidad fuertes → VPS dedicado, se cobra aparte.

**No negociable desde el principio** — backup diario automático de Postgres a almacenamiento externo (Backblaze B2 o S3). El sistema es el registro de negocio de varios clientes: perder el servidor sin backup es perder su información real.

### 7.2 Costos reales (verificado julio 2026, TRM $3.210 COP/USD)

| Componente | Costo |
|---|---|
| VPS compartido (todos los clientes) | $10-20 USD/mes |
| n8n self-hosted | $0 (código abierto, Sustainable Use License; solo se paga el servidor) |
| Claude API, cliente pequeño (~150 consultas/mes) | $1.5-2 USD/mes (~$5.000-6.500 COP) |
| Claude API, cliente mediano (~500 consultas/mes) | $4-6 USD/mes (~$13.000-19.000 COP) |
| WhatsApp | ~$0 (mensajes dentro de la ventana de 24h de servicio son gratis; solo cobra si NymoFlow inicia contacto proactivo con plantilla) |
| Alegra API | $0 confirmado, sin costo de implementación |
| Siigo API | sin precio público — confirmar con `soporteapi@siigo.com` antes de cotizar un proyecto que dependa de esto |

**Arrancando con 2-3 clientes**: ~$24-27 USD/mes total (~$77.000-87.000 COP). **A 10 clientes**: ~$35-80 USD/mes — la infraestructura casi no se mueve, solo sube el consumo de Claude proporcional. Pasando ~15-20 tenants, primer punto real de inversión (VPS más grande o Postgres administrado).

**Por qué el costo real no define el precio**: el costo (~$5.000-19.000 COP/mes por cliente) es tan bajo frente a lo que se cobra ($300.000-600.000 COP/mes de soporte) que el margen bruto en tecnología es >95%. La mensualidad no cubre "el gasto de IA" — cubre tiempo de soporte, mantenimiento y el valor entregado. La fórmula de cobrar 10-25% del ahorro medible del cliente (`02-oferta-y-monetizacion.md`) sigue siendo la base del precio, no el costo de la tecnología.

**n8n vs. alternativas**: Make y Zapier cobran por operación ejecutada, se disparan con volumen — n8n self-hosted no. Activepieces (gratis, self-hosted, la más parecida) y Windmill (gratis, self-hosted, orientado a código) son las alternativas si algún día se quiere comparar; n8n se mantiene por tener más integraciones listas y ser el estándar más documentado.

### 7.3 Licencia de Claude y cómo evitar sorpresas en la factura

Claude no es de licencia abierta — es pago por uso, sin versión gratuita para producción. Anthropic sí permite un **tope de gasto real** (no solo alerta): en `platform.claude.com` se configura un límite mensual por workspace; al alcanzarlo, la API deja de responder hasta el mes siguiente, no sigue cobrando de más.

Ese tope es un freno de emergencia — corta a todos los tenants de golpe. El control real vive en n8n: antes de llamar a Claude, revisar en `conversations` cuántas consultas lleva ese tenant en el mes; si superó el límite de su plan, responder "ya usaste tu plan de este mes, escríbeme si quieres ampliarlo" en vez de seguir gastando — convierte el límite en oportunidad de venta, no en costo absorbido en silencio. El mismo workflow, disparado diario, avisa al cliente al cruzar el 80% de su plan antes de llegar al tope.

**Medir consumo por cliente**: cada respuesta de Claude trae el conteo de tokens de esa llamada. Se captura en el nodo que llama a Claude y se guarda en `conversations.tokens_input/tokens_output/costo_estimado`:

```js
const preciosSonnet5 = { input: 3, output: 15 }; // USD por millón de tokens
const costoEstimado =
  (response.usage.input_tokens / 1_000_000) * preciosSonnet5.input +
  (response.usage.output_tokens / 1_000_000) * preciosSonnet5.output;
```

```sql
SELECT t.name AS cliente, DATE_TRUNC('month', c.created_at) AS mes,
       COUNT(*) AS consultas, ROUND(SUM(c.costo_estimado)::numeric, 2) AS costo_claude_usd
FROM conversations c JOIN tenants t ON t.id = c.tenant_id
GROUP BY t.name, mes ORDER BY mes DESC, costo_claude_usd DESC;
```

Con esto se ve el margen real por cliente, se detecta a tiempo quién empieza a costar más de lo normal, y se justifica con datos cuando alguien se pasa del plan.

---

## 8. Instalación paso a paso

> **Ya ejecutado (2026-07-29/30)**: este stack está corriendo de verdad. El detalle real — proveedor, specs exactas, bugs encontrados y cómo se resolvieron — está en `BITACORA.md`, no aquí. Esta sección queda como referencia reproducible, actualizada para que coincida con lo desplegado, no como instrucciones pendientes.

**Dominio real**: se usó `nymoflow.com` en vez de `nymoflow.co` — a pesar de que un `.com` compuesto suele salir caro en el mercado secundario, `nymoflow.com` estaba disponible a precio normal en Hostinger. Comparado además en Porkbun: `.com` sale más barato en renovación ($11/año) que `.co` ($31/año), así que la recomendación original de usar `.co` quedó descartada por dos razones, no solo una. n8n corre en el subdominio `app.nymoflow.com`, dejando la raíz libre para una futura landing page.

**Bases de datos**: la base `flow` de Postgres es exclusiva de n8n (sus ~115 tablas internas: workflows, executions, credentials). El schema de negocio (sección 3 de este documento) vive en una base separada, `nymoflow`, mismo servidor Postgres, mismo usuario. Razón: separar el ciclo de vida operativo de n8n del dato real de los clientes — un `pg_dump` de una no toca la otra.

**Prerrequisitos**: VPS con dominio apuntando a él (`app.nymoflow.com`), cuenta Meta for Developers + WhatsApp Business API (o sandbox de Twilio para arrancar rápido), API key de Anthropic.

```bash
# Paso 1 — Servidor
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER
```

```
Paso 2 — DNS: registro A `app.nymoflow.com` → IP del VPS
```

`/opt/flow/docker-compose.yml`:
```yaml
services:
  postgres:
    image: postgres:16
    restart: always
    environment:
      POSTGRES_USER: ${POSTGRES_USER}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
      POSTGRES_DB: flow           # base propia de n8n — el schema de negocio va en `nymoflow`, creada aparte
    volumes:
      - ./postgres-data:/var/lib/postgresql/data

  n8n:
    image: n8nio/n8n
    restart: always
    environment:
      N8N_HOST: app.nymoflow.com
      N8N_PROTOCOL: https
      N8N_WEBHOOK_URL: https://app.nymoflow.com/
      N8N_ENCRYPTION_KEY: ${N8N_ENCRYPTION_KEY}
      DB_TYPE: postgresdb
      DB_POSTGRESDB_HOST: postgres
      DB_POSTGRESDB_DATABASE: flow
      DB_POSTGRESDB_USER: ${POSTGRES_USER}
      DB_POSTGRESDB_PASSWORD: ${POSTGRES_PASSWORD}
    volumes:
      - ./n8n-data:/home/node/.n8n
    depends_on:
      - postgres

  caddy:
    image: caddy:2
    restart: always
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - ./caddy/Caddyfile:/etc/caddy/Caddyfile
      - ./caddy-data:/data
    depends_on:
      - n8n
```

`caddy/Caddyfile`:
```
app.nymoflow.com {
    reverse_proxy n8n:5678
}
```

```bash
docker compose up -d
docker exec -i <contenedor_postgres> psql -U $POSTGRES_USER -d flow -c "CREATE DATABASE nymoflow OWNER $POSTGRES_USER;"
```

**Paso 4** — crear el esquema completo (sección 3, o directamente `schema.sql`) en la base **`nymoflow`**, no en `flow`.
**Paso 5** — webhook de WhatsApp en Meta apuntando a `https://app.nymoflow.com/webhook/whatsapp-in`, suscribir `messages`.
**Paso 6** — credenciales en n8n: Postgres (host `postgres`, base `nymoflow` para las queries de negocio) y HTTP Header Auth con `ANTHROPIC_API_KEY`.

Para validar rápido antes de invertir en VPS propio: n8n Cloud + sandbox de Twilio prueba el flujo completo en minutos, y se migra a self-hosted una vez validado.

---

## 9. El flujo — módulo Asesor reactivo

> **Rediseño (2026-08-04)**: las 3 categorías fijas de intención (`recomendacion_compra | estado | otro`) no alcanzan — no cubren bien preguntas de tipo reporte/resumen, y cualquier pregunta nueva que no encaje se quedaba sin buena respuesta. Se decidió con Daniel sacar el razonamiento de n8n a un servicio aparte en Python — n8n queda solo para lo que es integración pura (recibir el mensaje, guardar el resultado), no para decidir qué hacer con él. Ver `docs/10-arquitectura-objetivo-multiagente.md` sección 5.8 — esta es la versión chica de esa misma decisión, hecha ya en vez de esperar.
>
> **Segundo rediseño (2026-08-11)**: la sección 9.1 de abajo describe el servicio de razonamiento con un `catalogo_formulas` fijo, poblado a mano por un desarrollador — eso también quedó superado. El diseño vigente (capacidades por tenant, cada una con su propio plan de ejecución, generadas por Sonnet sin catálogo ni código nuevo por caso) está en `docs/11-mvp-capacidades-ejecutores.md`, con el flujo técnico completo en `docs/12-flujos-tecnicos-detallados.md` y el plan de trabajo en `docs/13-plan-de-trabajo-mvp.md`. El resto de esta sección (nodos 1-3, 10-11, el esqueleto de integración) sigue vigente tal cual — lo que cambió es todo lo que pasa dentro de la sección 9.1.

n8n hace los pasos de integración; el razonamiento (qué está pidiendo el cliente, qué calcular, qué responder) vive en el servicio de la sección 9.1:

```
1. Webhook           → recibe POST de Twilio (Sandbox de WhatsApp) en /webhook/whatsapp-in
2. Code              → extrae { from, text } del payload de Twilio (WaId, Body)
3. Postgres (SELECT) → busca tenant por remitente (from) contra tenant_users
4. HTTP Request      → llama al servicio de razonamiento (Python) — ver sección 9.1
10. HTTP Request     → envía la respuesta del servicio por WhatsApp
11. Postgres (INSERT)→ guarda todo en conversations (auditoría, costo, tipo de tarea)
```

Se mantiene la numeración original de nodos 1-4 y 10-11 (así los referencian `BITACORA.md` y `07-plan-de-trabajo-tecnico.md`) y que los antiguos nodos 5-9 dejan de ser nodos de n8n: esa lógica se explica en la sección 9.1. **Aclaración explícita (2026-08-05)**: el nodo 4 que Daniel ya construyó y probó (`BITACORA.md` Etapa 08, 2026-08-03) es un HTTP Request que llama directo a la API de Claude con el prompt de las 3 categorías fijas — ese nodo **se reemplaza, no se reutiliza**: la URL, credencial y body cambian para apuntar al servicio de razonamiento en vez de a Anthropic directamente. No es trabajo nuevo sin más, es reconfigurar un nodo ya funcionando.

Los otros módulos de capacidad (sección 4) son variaciones de este mismo esqueleto: **Alertas proactivas** cambia el nodo 1 por un trigger programado en vez de un webhook entrante; **Procesamiento por lotes** cambia el paso de razonamiento por un pipeline de documentos sobre `raw_ingestions`; **Captura en vivo** cambia el nodo 10 por una actualización a un tablero en vez de una respuesta puntual.

### 9.1 El servicio de razonamiento (Python)

Recibe el mensaje ya identificado (a qué tenant pertenece, con sus `business_rules`) y sigue siempre estos pasos, en este orden, antes de hacer nada más caro:

1. **Clasificar contra el catálogo (modelo barato)** — una llamada a un modelo barato/rápido (el "dispatcher liviano" de `10-arquitectura-objetivo-multiagente.md` sección 5.2) recibe el mensaje del cliente **y las filas activas de `catalogo_formulas`** (`nombre_tecnico` + `descripcion_para_clasificar`, filtradas por el `vertical` del tenant), y responde cuál `nombre_tecnico` aplica, o "ninguna" si no hay match. Esto no es un `switch` de categorías fijas ni comparación de texto — el modelo entiende el objetivo aunque el cliente lo escriba distinto cada vez ("dame el reporte de ventas" y "damr el infore de ventas" deben mapear a la misma fila, `reporte_ventas`). Agregar una fórmula nueva es un `INSERT` en `catalogo_formulas`, no una condición nueva en código ni un despliegue.
2. **Confirmar siempre, con el término canónico del catálogo** — antes de ejecutar cualquier cosa (conocida o nueva), el servicio guarda la propuesta en `solicitudes_pendientes` (`tipo='conocida'` + `nombre_tecnico_catalogo`, o `tipo='nueva'` sin ese campo; `status='pendiente'`) y responde al cliente qué entendió, esperando confirmación. El texto de confirmación **no repite las palabras del cliente** — usa `catalogo_formulas.descripcion_canonica` de la fila que matcheó (ej. si `reporte_ventas.descripcion_canonica = "el resumen de ventas del período"`, la confirmación dice *"Entendí que quieres el resumen de ventas del período, ¿confirmo?"*, aunque el cliente haya escrito "informe" o "reporte"). Esta parte del mensaje es texto fijo de la tabla, no necesita otra llamada a modelo. Es también la red de seguridad contra una mala clasificación: si el paso 1 se equivocó, el cliente lo nota en esta confirmación y puede corregir antes de que se ejecute nada.

   Guardar en `solicitudes_pendientes` (y no solo responder) es necesario porque cada mensaje de WhatsApp dispara el flujo de n8n desde cero (nodo 1 otra vez) — no hay memoria de proceso entre el mensaje que pregunta y el que confirma. Por eso, **antes del paso 1**, el servicio siempre revisa primero si hay una `solicitudes_pendientes` con `status='pendiente'` reciente para ese `tenant_id` + `user_phone`: si la hay, este mensaje se trata como respuesta a esa confirmación (no se reclasifica); si no la hay, sigue el flujo normal desde el paso 1.

**Por qué tabla y no árbol de decisión con palabras clave antes del modelo**: se evaluó agregar un paso 0 de matching por sinónimos en Python puro (más barato, evita la llamada a modelo en casos obvios), pero se descartó para el piloto — con un catálogo de 3-5 fórmulas el ahorro es marginal y ese tipo de lógica es exactamente la que se volvió difícil de mantener con las 3 categorías fijas que se acaban de abandonar (ver nota de rediseño arriba). El único costo de mantenimiento real que sí vale la pena resolver ya es que el catálogo no viva embebido en el prompt del servicio — de ahí la tabla: agregar el segundo tenant de retail no debe tocar código Python, solo `catalogo_formulas`.
3. **Ejecutar (determinístico) si el cliente confirma**:
   - **Conocida** (match contra el catálogo) — consulta Silver, calcula en Gold con código fijo (la fórmula ya está definida, no cambia según cómo se pidió), y redacta la respuesta final con Claude. Hace el trabajo que antes hacían los nodos 5-9, en un solo lugar más fácil de corregir. Marca `solicitudes_pendientes.status='confirmada'`, `resolved_at=now()`.
   - **Nueva** (sin match) — solo se llega aquí si el cliente ya confirmó en el paso anterior; ejecuta lo propuesto o, si la solicitud requiere más trabajo del que el servicio resuelve solo, queda documentado como pendiente de construcción manual (fuera del alcance del piloto).
   - Si el cliente responde que no / pide modificar — marca `status='rechazada'`, no ejecuta nada, pregunta de nuevo si aplica.
4. **Tarea programada / por evento** — no pasa por esta conversación; se dispara aparte en n8n (cron, o un evento como "llegó un documento nuevo"), igual que ya hacen hoy los conectores.

**Control de gasto — dos mecanismos, por tenant** (nunca se mezcla el consumo entre clientes, siempre por `tenant_id`):
- **Bloqueo duro**: antes de ejecutar una solicitud nueva, el servicio compara `SUM(conversations.costo_estimado)` del mes contra `tenants.limite_costo_mensual` (si el tenant tiene uno configurado). Si se pasó, no ejecuta — avisa al cliente en vez de seguir gastando. Es el mismo mecanismo que ya describe la sección 7.3 para el tope de plan, aplicado ahora también al camino más caro (solicitudes nuevas), no solo a preguntas conocidas.
- **Aviso progresivo**: cada vez que el consumo del mes cruza un nuevo múltiplo de 20% de `limite_costo_mensual` (20%, 40%, 60%, 80%, 100%), se agrega una línea corta a la respuesta normal (ej. *"(llevas $X de $Y este mes)"*) — no en cada mensaje, solo al cruzar el umbral, para no meter ruido en preguntas triviales pero sí hacer visible el consumo antes de que sea sorpresa. Complementa al "consumo visible bajo demanda" de `10-arquitectura-objetivo-multiagente.md` sección 4 (esto es proactivo; lo bajo demanda sigue disponible siempre que el cliente pregunte directamente).

Lo que este servicio **no hace todavía**, a propósito: no reparte entre varios agentes según el rubro del cliente (eso es la sección 5.2 de `10-arquitectura-objetivo-multiagente.md`, y solo hace falta el día que haya más de un rubro real compitiendo por el mismo catálogo — hoy solo existe el tenant de prueba de retail).

---

## 10. Dos trazas completas de ejemplo (módulo Asesor reactivo)

Estos ejemplos se armaron antes del rediseño de la sección 9.1. Ya no se leen contra un `intent` de 3 categorías fijas — los pasos ahora ocurren dentro del servicio de razonamiento, identificando directamente qué fórmula Gold aplica. La lógica de cálculo no cambió, solo cómo se llega a ella.

### Ejemplo 1 — Comerciante: "¿Debería volver a comprar el artículo A?"

Servicio, paso "identificar tarea" → orden del usuario conocida, `entity_name: "Articulo A"`, aplica la fórmula de rotación de inventario (no una categoría fija — el servicio la reconoce contra el catálogo real de fórmulas Gold).

Servicio, paso "consultar Silver", eventos (90 días): 3 ventas de 1 unidad, inventario actual 40.

Servicio, paso "calcular Gold":
```js
const rotacionMensual = 3 / (90/30);              // 1
const diasInventario = 40 / (3/90);                // 1200 días
```

Servicio, paso "redactar respuesta": *"No, el artículo A solo vendió 3 unidades en los últimos 90 días y tienes 40 en bodega — a ese ritmo te dura más de tres años. No conviene comprar más por ahora."*

### Ejemplo 2 — Ganadería: "¿Ya debería vender el lote 5?"

Servicio, paso "consultar Silver": compra 250kg ($1.800.000), pesaje actual 320kg, alimento $450.000, veterinario $50.000, precio mercado $9.000/kg.

Servicio, paso "calcular Gold":
```js
const gananciaDiaria = (320 - 250) / 45;                    // 1.55 kg/día
const costoPorKgGanado = (450000 + 50000) / (320 - 250);    // 7.143/kg
const margenHoy = (320*9000) - 500000 - 1800000;             // 580.000
```

Servicio, paso "redactar respuesta": *"El lote 5 lleva 45 días, gana 1.55 kg/día y tu costo de engorde va en $7.143/kg. Si vendes hoy a $9.000/kg, tu margen es de $580.000. Todavía no es el punto óptimo para vender."*

Mismo flujo, mismo motor de cálculo genérico — solo cambian los tipos de evento y la fórmula del nodo 8 según el vertical del tenant.

---

## 11. Operación: NymoFlow como tenant cero, alertas y auditoría

**Panel de administración** — en vez de construir uno aparte, NymoFlow se registra como un tenant más en `tenants`, usando el mismo modelo: entidad = cada cliente de NymoFlow, evento = pago recibido / costo de Claude del mes, métrica = margen real por cliente. El admin queda como `tenant_users.is_admin = true`, y el enrutador le permite preguntas agregadas entre todos los tenants ("¿cuánto me costó el cliente Tienda XYZ este mes?") con la misma consulta SQL de la sección 7.2.

**Protección contra desborde de contexto** — Claude nunca ve el volumen crudo de datos: la agregación pasa por el nodo 8 (Gold) antes de llegar al modelo, así que una consulta con miles de eventos históricos no desborda el contexto. Lo único que sí puede crecer sin control es el historial de conversación si se guarda memoria de turnos — mitigar reenviando solo los últimos 2-3 turnos, no el historial completo.

**Auditoría** — workflow por lotes (ej. cada noche) que lee `conversations` del día y le pide a Claude revisar si el número citado en cada respuesta coincide con los datos calculados, señalando cualquier respuesta rara. No bloquea al cliente, es revisión asíncrona para el equipo.
