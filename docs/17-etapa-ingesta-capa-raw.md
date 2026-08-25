# Etapa: Ingesta → Raw

> Documento interno. No usar este lenguaje frente al cliente — ver `reglas-de-escritura.md`.

## Objetivo

Llevar los datos del cliente a nuestra base de datos, tal cual llegan, sin interpretarlos. Lo que pasa con ese dato después de que queda en Raw no es parte de este documento.

## Arquitectura

```
Cliente → Fuentes → Ingesta → Raw (PostgreSQL, un esquema por cliente)
```

Esto es todo el flujo que cubre este documento — no hay una segunda línea que mencionar acá.

## Postgres

Una sola base (`nymoflow`), un esquema por cliente (`tienda_prueba`, y el que siga). Nada de bases separadas por capa — se intentó y se descartó por complejidad innecesaria.

## Cómo se integra cada tipo de fuente

No hay un conector genérico — cada TIPO de fuente se resuelve distinto (Drive, correo, un ERP en particular). Dentro de un mismo tipo, es **un solo script/workflow, parametrizado por cliente** — no un script nuevo por cada cliente que use esa misma fuente. Ej.: si 5 clientes distintos entregan sus datos por Drive, es 1 script/workflow de "conector Drive" que se reutiliza 5 veces, cada vez apuntado a la carpeta de ese cliente — no 5 scripts distintos.

Dos ramas, según si la fuente tiene API propia o no:

| Fuente | Mecanismo a buscar | Rama |
|---|---|---|
| ERP/CRM con API (Siigo, Alegra, etc.) | Su API, si la tiene expuesta — confirmar caso por caso | **Rama 1** — directo a Postgres |
| Google Drive | API de Google Drive (OAuth) | **Rama 2** — pasa por archivo |
| Correo (Gmail/Outlook) | API del proveedor (distinta según cuál sea) | **Rama 2** — pasa por archivo |

**Rama 1 — la fuente ya devuelve datos estructurados**: un script Python llama la API y escribe directo en `raw_ingestions`, en el esquema del cliente. No hay archivo de por medio. Hoy no hay ningún cliente real conectado así todavía — se construye el primer caso cuando aparezca (Siigo/Alegra/DIAN, ya identificados en `docs/06`), con este mismo patrón.

**Rama 2 — la fuente entrega archivos (Excel, PDF, foto)** — 2 procesos separados:
1. **Copia** — trae el archivo tal cual, sin abrirlo, a un bucket (Backblaze B2 — ya está contratado para los backups de Postgres, se reutiliza, no se suma otro proveedor).
2. **Carga** — otro proceso, aparte, que toma lo que ya está en el bucket y mete su contenido en `raw_ingestions`. Ya existe: `laboratorio-tenants/ingesta.py`. Le falta la parte de copiar el original al bucket (hoy solo lee y descarta el archivo).

**Nota honesta sobre el estado real de `ingesta.py`**: hoy esa función no se detiene en Raw — después de aterrizar el crudo, en el mismo paso, ya normaliza y escribe en `entities`/`events` (eso es Silver, la siguiente etapa). No se separa ese código ahora mismo — se usa tal cual existe — pero hay que saber que ese script hace más de lo que a esta etapa le toca. Se limpia cuando se aborde Silver de verdad.

## Quién orquesta, y cada cuánto

n8n. Cada fuente tiene un trigger (el nodo de Drive sondeando una carpeta, un cron para una API) que corre cada cierto tiempo — no en vivo, no hace falta. La cadencia es un dato que se define y se le comunica al cliente ("se actualiza una vez al día" / "dos veces al día"), no algo escondido.

## Tarea concreta para arrancar: datos de prueba

Antes de conectar un cliente real, probar el flujo completo (rama 2, archivos) con las 4 empresas dummy de `laboratorio-tenants/perfiles.json`: `tenant_002` (Minimercado La Colonial, retail), `tenant_003` (Transportes El Dorado, logística), `tenant_004` (Spa & Estética Bella Vida, servicios), `tenant_005` (Comercializadora San José, retail con export de ERP desordenado).

1. **Sergio**: script que genera datos ficticios diarios para cada empresa dummy (ya existe la base, `laboratorio-tenants/simular_dia.py`) y los sube a una carpeta de Google Drive por empresa — en vez de escribir directo a Postgres como hace hoy.
2. **Daniel**: implementa la integración de Drive apuntada a esas 4 carpetas — un solo workflow reutilizado (4 triggers, uno por carpeta, mismo procesamiento después), no 4 workflows distintos. Es la primera fuente real que se construye, sirve de plantilla para las que sigan.

Con esto se prueba el flujo entero (Drive → bucket → `ingesta.py` → Postgres) sin depender de un cliente pagado. La rama 1 (API directa) no tiene todavía un caso real que probar — se prueba cuando aparezca el primer cliente con un ERP conectado.

## Qué falta

- [ ] Bucket B2 + credenciales
- [ ] `ingesta.py`: agregar el paso de copia al bucket (hoy solo hace la carga)
- [ ] Columna `slug` en `tenants` (falta hoy — necesaria para que el sistema sepa a qué esquema de Postgres corresponde cada `tenant_id`)
- [ ] 5 esquemas (Tienda de Prueba + los 4 dummies) — el de Tienda de Prueba con sus datos movidos, los dummies vacíos (`docs/18`)
- [ ] Integración de Drive (Daniel) + generador de datos dummy (Sergio) — tarea de arriba
