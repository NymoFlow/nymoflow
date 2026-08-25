# Etapa: Integración y capa raw (Bronze)

> Documento interno. No usar este lenguaje frente al cliente — ver `reglas-de-escritura.md`.
>
> Alcance de esta etapa: integración con la fuente, copiado del dato a la capa raw, organización del almacenamiento (bases de datos, esquemas, archivos), y la orquestación para que el copiado se repita solo después de la implementación inicial (manual, cobrada, por cliente). No toca el servicio de razonamiento/IA — eso ya está resuelto aparte en `docs/10` a `docs/13`, salvo el punto de Gold precalculado (sección 6), que sí lo toca directamente y hay que coordinar con esos documentos antes de construirlo.
> Complemento técnico: `docs/18-runbook-capa-raw-daniel.md` trae los comandos paso a paso. Este documento es el qué y el por qué.

## Qué existe hoy vs. qué es nuevo

- **Ya existe, probado en local, no desplegado**: `laboratorio-tenants/ingesta.py` inserta cada fila de un Excel/CSV en `raw_ingestions` (Bronze) y normaliza a `entities`/`events` (Silver) — hoy todo en una sola base (`nymoflow`), sin separar por capa ni por cliente a nivel de base de datos.
- **Nuevo, cero código todavía**: separar en 4 bases de datos por capa, con un esquema por cliente dentro de cada una; guardar el archivo original en Backblaze B2; materializar Gold en vez de calcularlo al vuelo.

## 1. Separación — 2 ejes, cada uno con el mecanismo que le corresponde

No es "separar por capa **o** separar por cliente" — son dos preguntas distintas, y cada una tiene una respuesta distinta en Postgres:

- **¿Qué necesita cruzarse en una sola consulta SQL?** Solo `entities` con `events`, dentro de Silver — eso es lo único que de verdad tiene que vivir en la misma base de datos, accesible en un solo JOIN. Bronze→Silver y Silver→Gold nunca se cruzan por SQL, pasan por un **proceso** que lee de un lado y escribe del otro (ver sección 3) — así que no pasa nada si viven en bases separadas.
- **¿Qué necesita aislamiento fuerte, del tipo que ni un bug de código puede cruzar?** Los clientes entre sí. Dos clientes nunca necesitan un JOIN entre ellos (la única excepción, consultas de admin agregadas entre todos, se resuelve aparte, sección 5).

Por eso: **base de datos por capa, esquema por cliente dentro de cada una.** Es el equivalente real, en Postgres, de lo que en BigQuery sería un proyecto (la base de datos, límite duro, sin JOIN entre bases) conteniendo datasets (el esquema, límite organizativo, todo cruzable dentro de la misma base).

## 2. Estructura

4 bases de datos nuevas en el mismo servidor Postgres (además de `flow`, que sigue siendo exclusiva de n8n):

| Base de datos | Qué guarda | Esquemas adentro |
|---|---|---|
| `nymoflow_bronze` | Aterrizaje crudo | Uno por cliente (`tienda_prueba`, `finca_colonial`, ...) — cada uno con su `raw_ingestions` |
| `nymoflow_silver` | Modelo canónico (`entities`/`events`/`entity_relations`) | Uno por cliente — `entities` y `events` del mismo esquema, para que el JOIN siga siendo una sola consulta |
| `nymoflow_gold` | Métricas precalculadas (nuevo, sección 6) | Uno por cliente |
| `nymoflow_core` | Plataforma: usuarios, integraciones, conversación, solicitudes | Uno por cliente para lo propio de cada uno (`tenant_users`, `source_mappings`, `tenant_integrations`, `conversations`, `solicitudes_pendientes`); un esquema `compartido` para lo que es genuinamente cruzado (ver sección 4) |

**Nombre del esquema de cada cliente**: no usar el UUID de `tenant_id` tal cual (ilegible para depurar) — se agrega una columna `tenants.slug` (texto corto, ej. `tienda_prueba`), y ese slug es el nombre del esquema en las 4 bases. Se define una vez, en el onboarding, y no cambia.

## 3. Los "procesos" entre capas

- **Bronze → Silver**: ya existe como código (`_aterrizar_crudo` + normalización de `ingesta.py`), ahora conectándose a dos bases distintas en vez de una. Se dispara apenas llega un archivo nuevo (ver orquestación, sección 7).
- **Silver → Gold**: nuevo (sección 6) — se dispara apenas Silver se actualiza para ese cliente, no en un batch nocturno, para que la respuesta por WhatsApp siga siendo tan fresca como hoy.

Ninguno de los dos procesos hace un JOIN cruzando bases — cada uno abre su propia conexión a la base de origen, lee, y escribe a la base de destino. Esto ya es, en esencia, lo mismo que hace hoy `ingesta.py` (lee el archivo, escribe a Postgres) — solo que ahora "leer" y "escribir" apuntan a bases distintas.

## 4. Lo que es genuinamente compartido (no le pertenece a un cliente)

Dos cosas no pueden vivir dentro del esquema de un cliente porque no son de un cliente:

- **El registro de clientes** (`tenants`) — es la lista de todos, no puede estar adentro del esquema de ninguno de ellos. Vive en `nymoflow_core.compartido.tenants`.
- **El catálogo de fórmulas por rubro** (`capacidades`/`catalogo_formulas`) — se comparte entre todos los clientes del mismo rubro a propósito (`docs/06` sección 9.1). Vive en `nymoflow_core.compartido.catalogo_formulas`.

## 5. La pregunta de admin entre todos los clientes

"NymoFlow como tenant cero" (`docs/06` sección 11) necesita ver el gasto de todos los clientes a la vez — con esta estructura, esa consulta ya no es un `WHERE` dentro de una tabla compartida, es un **proceso que recorre el esquema de cada cliente en `nymoflow_core`** y suma. Es el costo real y esperado de este diseño — se resuelve con un script que itera los esquemas (mismo patrón que las migraciones, sección siguiente), no con una consulta SQL simple. Vale la pena pagarlo por la garantía que da a cambio.

## 6. Gold pasa de "calculado al vuelo" a "precalculado" — cambio real, no solo de almacenamiento

Hoy (`docs/06` sección 9.1, `servicio-razonamiento/motor_ejecucion.py`) Gold no es una tabla — es un cálculo en Python que corre cada vez que llega una pregunta. Con Gold como base de datos aparte, pasa a ser una **tabla precalculada**, llenada por el proceso Silver→Gold apenas hay datos nuevos (no una vez al día — inmediatamente después, para no perder frescura). El servicio de razonamiento pasa de "calcular la métrica" a "leer la métrica ya calculada". Esto es un cambio de fondo en `motor_ejecucion.py`, no solo de dónde vive el dato — coordinarlo con quien esté trabajando `docs/11`-`docs/13` antes de construirlo, para no chocar con lo que ya está hecho ahí.

## 7. El resto de la etapa (sin cambios de fondo respecto a la versión anterior de este documento)

- **Archivo original**: se copia tal cual a Backblaze B2 (no se transforma el formato), con ruta `{cliente}/{fuente}/{año-mes}/archivo`. El contenido interpretado, aparte, como fila en Bronze.
- **Fotos**: se reduce tamaño antes de mandarlas a Claude (nodo "Edit Image" de n8n); el original se sube sin tocar.
- **PDF**: sin transformar, Claude lo lee directo.
- **Excel/CSV**: ya resuelto (mapeo de columnas guardado, `source_mappings`).
- **Orquestación (ejemplo Drive)**: onboarding manual una vez (OAuth, vía `tenant_integrations`), después automático con el nodo "Google Drive Trigger" de n8n sondeando cada ~15 min. Mismo patrón para cualquier fuente tipo archivo; para APIs, el trigger es un cron.

## Nota sobre Row-Level Security (versión anterior de este documento)

Con esta estructura, RLS deja de hacer falta como mecanismo principal — el aislamiento ya lo da la base de datos separada, una garantía más fuerte que una política de fila. Las tablas compartidas (`compartido.tenants`, `compartido.catalogo_formulas`) tampoco necesitan RLS — no filtran por tenant, son leídas por todos a propósito; lo que necesitan es control de permisos normal (`GRANT`/`REVOKE`: solo el rol de administración puede escribir en `tenants`, por ejemplo), no políticas de fila.

## Herramientas — veredicto

Sigue alcanzando con lo mismo: Postgres + n8n self-hosted + Backblaze B2 + API de Claude. Lo único nuevo operativamente es que las migraciones y la creación de un cliente nuevo ya no son "una vez" — se repiten 4 veces (una por base) por cada cliente, así que **tienen que estar scripteadas desde el día uno**, no hechas a mano — ver `docs/18`.

## Qué falta para cerrar esta etapa

- [ ] Crear las 4 bases de datos + script de aprovisionamiento de un cliente nuevo (runbook, pasos 1-3)
- [ ] Migrar el cliente de prueba actual a la nueva estructura (runbook, paso 4)
- [ ] Bucket en Backblaze B2 + `ingesta.py` subiendo el archivo original (runbook, pasos 5-6)
- [ ] Definir con quien trabaje `docs/11`-`docs/13` cómo cambia `motor_ejecucion.py` al pasar Gold de calculado a precalculado (sección 6) — **bloqueante antes de construir el proceso Silver→Gold**
- [ ] Flujo real de Drive Trigger en n8n para el primer cliente con esa fuente
- [ ] Agente diario que alimenta Drive con datos simulados de los tenants de laboratorio (runbook, paso 7) — prueba continua del flujo completo + cierra el pendiente de `docs/13` Fase 6

## Siguiente etapa (aparte, todavía no documentada en detalle)

Conectores específicos por cada fuente nueva (correo, ERP/CRM reales) y la rama de fotos/PDF desde WhatsApp en vivo.
