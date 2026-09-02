# Etapa 1: Ingesta → Bronze

> Documento interno. No usar este lenguaje frente al cliente — ver `reglas-de-escritura.md`.
>
> Alcance de esta etapa: integración con la fuente, copiado del dato a Bronze, organización del almacenamiento (bases de datos, esquemas, archivos), y la orquestación para que el copiado se repita solo después de la implementación inicial (manual, cobrada, por cliente). No toca Silver, Gold, capacidades ni el agente/WhatsApp — eso es `docs/19` en adelante.
> Complemento técnico: `docs/18-runbook-capa-bronze-daniel.md` trae los comandos paso a paso. Este documento es el qué y el por qué.

## Objetivo

Llevar los datos del cliente a Bronze, tal cual llegan, sin interpretarlos. Lo que pasa con ese dato después de que queda en Bronze no es parte de este documento.

## Arquitectura

```
Cliente → Fuentes → Ingesta → Bronze (PostgreSQL, base nymoflow_bronze, un esquema por cliente)
```

Esto es todo el flujo que cubre este documento — no hay una segunda línea que mencionar acá.

## Postgres — una base de datos por capa, un esquema por cliente dentro de cada una

Son dos ejes de separación distintos, y cada uno tiene un mecanismo distinto:

- **¿Qué necesita cruzarse en una sola consulta SQL?** Solo `entities` con `events`, dentro de Silver — eso es lo único que de verdad necesita vivir en la misma base de datos. Bronze→Silver y Silver→Gold nunca se cruzan por SQL, pasan por un proceso que lee de un lado y escribe del otro — no pasa nada si viven en bases separadas.
- **¿Qué necesita aislamiento fuerte, del tipo que ni un bug de código puede cruzar?** Los clientes entre sí. Eso lo resuelve el esquema.

Por eso: **base de datos por capa, esquema por cliente dentro de cada una.** Cuatro bases nuevas en el mismo servidor Postgres (además de `flow`, exclusiva de n8n): `nymoflow_bronze` (esta etapa), `nymoflow_silver`/`nymoflow_gold` (`docs/19` en adelante — el dato ya normalizado y el ya calculado para el cliente), y `nymoflow_core` (lo que no es de una sola capa: el registro de todos los clientes y catálogos compartidos entre ellos — `compartido.tenants` vive ahí, ver `docs/18` paso 2). Esta etapa solo construye y usa `nymoflow_bronze` — las otras tres se mencionan acá solo para que quede claro que Bronze no las comparte base.

Dentro de `nymoflow_bronze`, un esquema por cliente (`tienda_prueba`, `tenant_002`, ...), cada uno con su tabla `raw_ingestions`. El nombre del esquema es el `slug` del cliente (columna en `compartido.tenants`, `nymoflow_core`) — se define una vez en el onboarding y no cambia.

Nada de bases separadas por capa **y** además todo mezclado en una sola — eso también se descartó: cada capa es su propia base, y una base no contiene tablas de otra capa.

## Cómo se integra cada tipo de fuente

No hay un conector genérico — cada TIPO de fuente se resuelve distinto (Drive, correo, un ERP en particular). Dentro de un mismo tipo, es **un solo script/workflow, parametrizado por cliente** — no un script nuevo por cada cliente que use esa misma fuente. Ej.: si 5 clientes distintos entregan sus datos por Drive, es 1 script/workflow de "conector Drive" que se reutiliza 5 veces, cada vez apuntado a la carpeta de ese cliente — no 5 scripts distintos.

Dos ramas, según si la fuente tiene API propia o no:

| Fuente | Mecanismo a buscar | Rama |
|---|---|---|
| ERP/CRM con API (Siigo, Alegra, etc.) | Su API, si la tiene expuesta — confirmar caso por caso | **Rama 1** — directo a Postgres |
| Google Drive | API de Google Drive (OAuth) | **Rama 2** — pasa por archivo |
| Correo (Gmail/Outlook) | API del proveedor (distinta según cuál sea) | **Rama 2** — pasa por archivo |

**Rama 1 — la fuente ya devuelve datos estructurados**: un script Python llama la API y escribe directo en `raw_ingestions`, en el esquema del cliente dentro de `nymoflow_bronze`. No hay archivo de por medio. Hoy no hay ningún cliente real conectado así todavía — se construye el primer caso cuando aparezca (Siigo/Alegra/DIAN, ya identificados en `docs/06`), con este mismo patrón.

**Rama 2 — la fuente entrega archivos (Excel, PDF, foto)** — 2 procesos separados:
1. **Copia** — trae el archivo tal cual, sin abrirlo, a un bucket **MinIO, local, en el mismo servidor** (Docker, habla protocolo S3 — decisión 2026-08-26, detalle y por qué en `docs/18` paso 5; en corto: se había asumido que ya existía una cuenta de Backblaze en uso para los backups de Postgres y no era cierto, así que se decidió de cero, y con solo tenants dummy hoy no hay razón para pagar un proveedor externo todavía. Migrar a almacenamiento externo queda anotado como obligatorio antes del primer cliente real pagado).
2. **Carga** — otro proceso, aparte, que toma lo que ya está en el bucket y mete su contenido en `raw_ingestions`. Ya existe: `laboratorio-tenants/ingesta.py`. Le falta la parte de copiar el original al bucket (hoy solo lee y descarta el archivo).

**Nota, ya resuelta en `docs/19`**: hasta cerrar Bronze, `ingesta.py` no se detenía ahí — después de aterrizar el crudo, en el mismo paso y la misma conexión, ya normalizaba y escribía en `entities`/`events` (eso es Silver, la siguiente etapa). Con la separación por base de datos esa mezcla ya no es válida — ninguna conexión puede escribir en dos bases a la vez. `docs/19` (sección 1.1) lo separa: `ingesta.py` queda acotado solo a esta etapa (aterrizar en Bronze), y la normalización a Silver se mueve a un servicio nuevo, con su propia conexión — ver `docs/19`/`20`.

## Quién orquesta, y cada cuánto

n8n. Cada fuente tiene un trigger (el nodo de Drive sondeando una carpeta, un cron para una API) que corre cada cierto tiempo — no en vivo, no hace falta. La cadencia es un dato que se define y se le comunica al cliente ("se actualiza una vez al día" / "dos veces al día"), no algo escondido.

**Un workflow por capa hoy, un workflow por cliente antes del primer cliente real — decisión de sesión 2026-08-29, no bloqueante todavía.** Para el laboratorio (4 tenants dummy) el workflow de ingesta vive como **un solo workflow de n8n con una rama por tenant** (varios pares de nodos "Drive Trigger" → "Download" → "HTTP Request", uno por carpeta, todos en el mismo canvas) — más simple de monitorear con pocos tenants, y es lo que ya construyó `docs/18` paso 9.

Esto **no es el diseño para clientes reales pagando**. El riesgo de que un tenant le rompa el dato a otro es prácticamente nulo sea 1 workflow o varios (cada rama corre aislada — un trigger solo ejecuta los nodos conectados a él, nunca los de otra rama, y cada rama ya lleva su propio `tenant_slug`/`tenant_id` fijo). El riesgo real es **operativo**, y ese sí crece con la cantidad de clientes:
- Guardar/activar un workflow es una operación de todo el workflow, no de una rama sola — editar la rama de un cliente puede reactivar momentáneamente el workflow completo, con las demás ramas incluidas.
- Un canvas con muchas ramas apretadas es más fácil de cablear mal por error humano (conectar el nodo equivocado, mandar el archivo de un cliente al `tenant_id` de otro).
- Dos personas no pueden editar el mismo workflow de n8n a la vez.

**Antes de onboardear el primer cliente real pagado**: pasar a **un workflow por cliente** (aislado — activarlo, pausarlo o editarlo no afecta a los demás), con el paso repetido ("Download" → "HTTP Request" a `servicio-normalizacion`) factorizado en un **sub-workflow compartido** que cada workflow-por-cliente llama vía el nodo "Execute Workflow" de n8n — así no se duplica lógica, pero cada cliente queda aislado de verdad a nivel operativo, no solo a nivel de datos. Mismo criterio que ya se usa para el bucket (`docs/18` paso 5): sirve para el laboratorio tal como está, pero no es la arquitectura final.

## Tarea concreta para arrancar: datos de prueba

Antes de conectar un cliente real, probar el flujo completo (rama 2, archivos) con las 4 empresas dummy de `laboratorio-tenants/perfiles.json`: `tenant_002` (Minimercado La Colonial, retail), `tenant_003` (Transportes El Dorado, logística), `tenant_004` (Spa & Estética Bella Vida, servicios), `tenant_005` (Comercializadora San José, retail con export de ERP desordenado).

1. **Sergio**: script que genera datos ficticios diarios para cada empresa dummy (ya existe la base, `laboratorio-tenants/simular_dia.py`) y los sube a una carpeta de Google Drive por empresa — en vez de escribir directo a Postgres como hace hoy.
2. **Daniel**: implementa la integración de Drive apuntada a esas 4 carpetas — un solo workflow reutilizado (4 triggers, uno por carpeta, mismo procesamiento después), no 4 workflows distintos. Es la primera fuente real que se construye, sirve de plantilla para las que sigan.

Con esto se prueba el flujo entero (Drive → bucket → `ingesta.py` → `nymoflow_bronze`) sin depender de un cliente pagado. La rama 1 (API directa) no tiene todavía un caso real que probar — se prueba cuando aparezca el primer cliente con un ERP conectado.

## Qué falta

**Este checklist quedó desactualizado el 2026-08-28/29 — el estado real, tarea por tarea, vive en `docs/23-plan-de-trabajo-bronze-silver-gold.md` (que consolida este, el de `docs/19` y el de `docs/21`). Se conserva acá por historia, no como tracker vigente.**

- [x] Crear las 4 bases de datos (`migraciones/005_bases_por_capa.sql`) — hecho 2026-08-28
- [x] Bucket local MinIO (Docker) + credenciales — hecho 2026-08-28, `docs/18` paso 5
- [x] `ingesta.py`: agregar el paso de copia al bucket — hecho 2026-08-28
- [ ] Antes del primer cliente real pagado: migrar el bucket (y el backup de Postgres, mismo problema, `docs/06` línea 299) de MinIO local a almacenamiento externo — MinIO local no protege contra perder el servidor completo, solo se decidió así porque hoy solo hay tenants dummy
- [x] Columna `slug` en `compartido.tenants` (`nymoflow_core`) — hecho 2026-08-28
- [x] Migrar los datos reales de Tienda de Prueba desde la base vieja (`nymoflow`) a la estructura nueva, y aprovisionar los 4 esquemas dummy (vacíos) — hecho 2026-08-28, `docs/18`
- [ ] Integración de Drive (Daniel) + generador de datos dummy (Sergio) — 1 de 4 ramas lista (`tenant_002`), faltan 3 — ver `docs/23`
- [ ] Antes del primer cliente real pagado: pasar de "un workflow con una rama por tenant" a "un workflow por cliente" + sub-workflow compartido — ver nota de sesión 2026-08-29 arriba, sección "Quién orquesta"
