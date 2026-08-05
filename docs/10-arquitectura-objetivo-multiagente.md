# Arquitectura objetivo — sistema multiagente NymoFlow

> Documento interno. Visión de arquitectura a 5 años, para cientos o miles de clientes — no es la arquitectura del piloto en curso. Ver `06-arquitectura-tecnica.md` para lo que se está construyendo hoy y `07-plan-de-trabajo-tecnico.md` para el estado real de avance. Este documento registra decisiones de diseño alcanzadas en sesiones de debate técnico (agosto 2026), incluyendo reversiones explícitas de conclusiones anteriores una vez analizadas a la escala real del negocio. No usar este lenguaje frente al cliente — ver `reglas-de-escritura.md`.

---

## 0. Por qué existe este documento

La visión original del fundador no es un chatbot que responde sobre una base de datos pre-modelada — es un agente que, una vez configuradas las fuentes autorizadas, comprende el negocio, construye estructuras cuando faltan (ej. un inventario a partir de facturas), responde con honestidad cuándo puede o no resolver algo, y se mantiene actualizado sin que nadie tenga que reorganizarle los datos.

Ese objetivo se puso a prueba contra dos restricciones reales: (1) lo que ya existe construido (`06-arquitectura-tecnica.md`, y los nodos 1-4 del flujo de n8n que Daniel ya armó y probó), y (2) el objetivo de negocio explícito — **NymoFlow es una plataforma, no una consultoría**: debe resolver ~90% de los casos de uso de cientos o miles de clientes sin modificar el núcleo, con costos predecibles, en un horizonte de 5 años.

Este documento es el resultado de analizar la visión bajo esa segunda restricción, con instrucción explícita de romper y cuestionar cualquier decisión anterior que no la sostuviera — varias no la sostuvieron y se revirtieron aquí a propósito. Una segunda capa de esta visión —definición de producto, principios explícitos, y huecos de documentación— se incorporó después de una revisión crítica externa (secciones 1, 3, 11 y 12).

---

## 1. Qué es NymoFlow

**Definición**: NymoFlow es una plataforma de empleados digitales para empresas. En vez de obligar al negocio a adaptarse al software, el sistema entiende cómo funciona ese negocio, aprende de su información (con autorización) y ejecuta trabajo de forma autónoma, siempre bajo reglas definidas por la empresa. El objetivo no es responder preguntas como un chatbot, sino comportarse como un colaborador digital capaz de analizar información, ejecutar procesos, automatizar tareas y ayudar en la toma de decisiones.

**Cómo funciona, en una frase**: la empresa conecta las fuentes que ya usa (correo, carpetas, ERP, CRM, Excel, bases de datos, APIs, WhatsApp, documentos), y el sistema comprende esa información, construye conocimiento del negocio, lo mantiene actualizado, responde preguntas, ejecuta tareas, propone acciones, automatiza procesos, y aprende estructuras nuevas cuando la empresa lo autoriza.

**Qué problema resuelve**: hoy la información de una empresa existe, pero está repartida (correo, Excel, ERP, Drive, WhatsApp, PDF, CRM) y nadie la entiende completa. NymoFlow convierte esa información dispersa en conocimiento utilizable.

**Diferenciadores** — útiles para no perder el foco al diseñar, porque delimitan qué NO se está construyendo:

| Comparado con | La diferencia |
|---|---|
| Un chatbot | Un chatbot responde. NymoFlow trabaja — crea estructuras, analiza documentos, genera indicadores, envía reportes, actualiza información, ejecuta automatizaciones. |
| Un ERP | El ERP almacena información. NymoFlow la entiende. |
| Un software de automatización | Una automatización ejecuta reglas ya definidas. NymoFlow entiende el contexto antes de ejecutar. |

Nada de esto es una idea nueva frente al resto del documento — es la forma de explicarlo en menos de dos minutos. Sí reafirma como principio explícito de producto algo que hasta ahora solo vivía como detalle técnico en `06-arquitectura-tecnica.md` sección 2 ("Canal — WhatsApp hoy; el mismo backend puede exponerse por web u otro canal después"): el producto no está definido por el canal ni por el proveedor de IA — está definido por lo que entiende y hace con la información del negocio.

---

## 2. Principio rector

El sistema no es un catálogo cerrado de preguntas predefinidas, pero tampoco es un agente sin restricciones. Puede decidir **cómo** responder y **qué** construir, pero nunca:
- hace un cálculo de negocio "de memoria" (eso siempre sale de una herramienta determinística — Gold, sección 5.1),
- decide de quién son los datos que toca (`tenant_id` siempre viene de la sesión, nunca es un parámetro que el modelo elige),
- aplica una estructura nueva sin que el cliente la confirme.

La autonomía vive en la composición de herramientas y en la comprensión de datos nuevos; el control de calidad vive en estas tres reglas duras.

---

## 3. Principios del producto

Estos principios ya estaban implícitos, repartidos entre el principio rector y los componentes (sección 5) — aquí quedan explícitos como lista única de verificación. Se marca cuáles ya estaban cubiertos, cuáles son genuinamente nuevos, y cuáles se adoptan con un matiz distinto al que se propuso originalmente, para que quede claro que no se pegaron sin revisar.

1. Nunca inventa información. *(ya cubierto — principio rector, sección 2)*
2. **Siempre explica de dónde obtuvo un dato.** *(nuevo — no estaba explícito; se agrega como requisito de las respuestas del agente de dominio, no solo del chequeo de fidelidad interno)*
3. Nunca aprende sin autorización. *(ya cubierto — sección 5.4, memoria)*
4. Toda automatización es auditable. *(ya cubierto — sección 5.4, capa de auditoría; aquí se explicita como regla general, no solo para respuestas con cifras)*
5. **Todo cambio es reversible.** *(nuevo, con matiz: aplica a estructura interna versionada — mapeos, reglas, entidades — donde revertir significa volver a una versión anterior confirmada. No aplica a acciones externas ya ejecutadas: un mensaje de WhatsApp enviado o un correo despachado no se puede "deshacer". Ahí lo que se garantiza es trazabilidad — principio 12 — no reversión.)*
6. El núcleo nunca cambia por cliente. *(ya cubierto — secciones 5.1 y 5.6)*
7. La personalización siempre es configuración. *(ya cubierto — sección 5.6)*
8. La IA nunca tiene acceso directo a datos de otro tenant. *(ya cubierto — principio rector, sección 2)*
9. El usuario puede preguntar cualquier cosa. *(ya cubierto — sección 4)*
10. El sistema puede negarse honestamente. *(ya cubierto — sección 4)*
11. Las acciones costosas requieren confirmación. *(adoptado con matiz ya existente en sección 5.5: aplica a órdenes del usuario y solicitudes nuevas, no a automatizaciones ya configuradas — esas se confirman una sola vez, al configurarlas)*
12. Toda decisión importante deja trazabilidad. *(ya cubierto — sección 5.4, capa de auditoría)*
13. El sistema siempre informa el consumo estimado cuando corresponde. *(ya cubierto — sección 5.7)*
14. El costo debe ser predecible. *(ya cubierto — sección 5.7, techo de costo duro por tenant)*
15. La plataforma debe servir aproximadamente al 90% de los clientes sin tocar el núcleo. *(ya cubierto — objetivo central de todo el documento, sección 0)*

De 15 principios, solo 2 eran genuinamente nuevos (2 y 5) — el resto confirma que el diseño de este documento ya era consistente con ellos antes de esta revisión.

---

## 4. Visión de producto — qué debe sentir el cliente

- **Onboarding conversacional**: el cliente conecta fuentes (documentos, correo, ERP); el sistema propone qué entiende de ellas, no exige un esquema previo.
- **Construcción bajo demanda**: si falta una estructura (ej. inventario), el sistema pregunta si debe crearla y con qué datos.
- **Honestidad ante lo desconocido**: si algo no se puede resolver, el sistema dice exactamente qué le falta — nunca un genérico ni una cifra inventada.
- **Confirmación antes de trabajo costoso**: para operaciones estructurales, un mensaje tipo *"Entendí que quieres X. ¿Es correcto?"* antes de ejecutar, con estimado de costo cuando aplica.
- **Consumo visible bajo demanda**: el cliente puede preguntar cuánto ha consumido; no requiere un dashboard persistente en el canal (WhatsApp no lo permite hoy).
- **Conexión progresiva de fuentes**: el cliente puede autorizar fuentes nuevas cuando quiera, sin rehacer el onboarding completo.

---

## 5. Componentes de la arquitectura objetivo

### 5.1 Núcleo compartido (nunca cambia por cliente ni por tipo de ejecución)

- Modelo canónico Bronze → Silver → Gold (`06-arquitectura-tecnica.md` sección 2-3), sin cambios de forma.
- Aislamiento por tenant inyectado desde la sesión — nunca un parámetro que el modelo elige al componer una llamada a herramienta.
- Chequeo de fidelidad antes de enviar cualquier cifra (sección 5.4).
- Regla de memoria: todo lo que debe generalizar más allá de una conversación se escribe estructurado y versionado — nunca queda implícito en un historial de chat (sección 5.4).
- El sistema no depende de un proveedor de modelo de IA específico: los servicios (memoria, automatización, conocimiento, auditoría) son la parte estable de la arquitectura; qué modelo LLM orquesta sobre ellos es intercambiable por diseño — Claude hoy, otro proveedor mañana no debería requerir rediseñar el núcleo.

### 5.2 Capa conversacional — dispatcher + agentes de dominio

Reemplaza la conclusión anterior de "un solo agente orquestador con todas las herramientas". Motivo del cambio: la precisión de selección de herramientas de un LLM se degrada conforme crece el catálogo disponible en una sola llamada; con cientos de clientes en varios verticales (retail, ganadería, préstamos, contabilidad, servicios...) ese catálogo deja de ser pequeño.

- **Dispatcher liviano**: clasifica vertical + tipo de solicitud. Modelo barato (no necesita razonamiento profundo) — es clasificación, no análisis de negocio.
- **Agente de dominio especializado** (uno por vertical): catálogo de herramientas acotado a ese vertical (fórmulas Gold, conectores). Agregar un vertical nuevo = agregar un agente de dominio, sin tocar los demás.
- Costo real: cada mensaje pasa por mínimo 2 llamadas a modelo en vez de 1 — mitigado parcialmente usando un modelo barato en el dispatcher, no eliminado. El modelo de costos de `06-arquitectura-tecnica.md` sección 7.2 (~2 llamadas Sonnet por conversación) queda obsoleto y debe recalcularse con datos reales antes de prometer el mismo margen.

Nota de reframing (sección 5.1): el dispatcher y los agentes de dominio son la capa de orquestación **intercambiable** sobre los servicios estables — no son, en sí mismos, el centro de la arquitectura.

### 5.3 Planeación

- **Implícita** (dentro del loop normal de tool-calling del agente de dominio) para tareas cortas y conocidas — no requiere componente separado.
- **Explícita y persistida** para tareas largas o solicitudes nuevas ("arma mi inventario con mis facturas"): produce un objeto de plan (pasos, herramientas, costo estimado) guardado en base de datos, no solo en memoria de proceso.
  - Es lo que permite dar una estimación de costo honesta antes de confirmar — no se puede estimar sin un plan concreto.
  - Es lo que permite reanudar una tarea si se interrumpe a mitad de camino (n8n se reinicia, falla un paso), en vez de perderla en silencio.
  - Requiere una tabla nueva (`planes` o equivalente) — ver sección 6.

### 5.4 Memoria del negocio — cuatro capas, con reglas de escritura distintas

| Capa | Qué guarda | Dónde vive hoy | Regla de escritura |
|---|---|---|---|
| Conversacional / de trabajo | Últimos 2-3 turnos de la conversación activa | Efímera, no persistida | Se descarta al cerrar el turno |
| Estructural del negocio | Entidades, eventos, relaciones (Silver) | `entities`, `events`, `entity_relations` | Fuente de verdad de qué pasó |
| Reglas aprendidas / configuración | Umbrales, tono, mapeos de columnas | `tenants.business_rules`, `source_mappings` | **Falta versión y estado de confirmación — ver sección 6** |
| Historial / auditoría | Preguntas, respuestas, costo por interacción | `conversations` | Solo para trazabilidad, nunca para razonar hacia adelante |

Regla dura: cualquier decisión que deba generalizarse (ej. "flete cuenta como costo del producto") se promueve a la capa 3 en el momento en que se confirma — el agente no debe releer transcripciones viejas para reconstruir conocimiento.

Riesgo de gobierno (no de arquitectura): si las reglas/mapeos de la capa 3 crecen sin revisión, cada tenant termina con un conjunto de reglas tan idiosincrático como código a medida — mismo problema de "consultoría disfrazada de producto", solo que en filas de base de datos. Mitigación propuesta: cuando una regla se confirma de forma parecida en varios tenants del mismo vertical, se promueve a default del módulo de dominio — esto es proceso, no algo que el sistema haga solo.

### 5.5 Superficies de ejecución

La clasificación original de 3 tipos (automatizaciones preconfiguradas, órdenes del usuario, solicitudes nuevas) describe el eje de "qué tan conocido es el patrón" pero le faltaba el eje de "qué dispara la ejecución". Taxonomía completa:

| Tipo | Disparador | Ejemplo | Requiere LLM |
|---|---|---|---|
| Automatización programada | Cron / horario | Enviar reporte mensual, sincronizar ERP | Solo en la parte de análisis, no en el disparo |
| Orden del usuario | Mensaje entrante, patrón conocido | "Muéstrame el inventario" | Sí — dispatcher + agente de dominio |
| Solicitud nueva | Mensaje entrante, patrón no configurado | "Arma un inventario con mis facturas" | Sí — incluye planeación explícita |
| Evento reactivo | Condición de datos cumplida | "Avísame si el inventario baja de X" | No para evaluar la condición (comparación contra Gold); sí para redactar la alerta |
| Reprocesamiento masivo | Cambio de lógica de extracción o fórmula | Reprocesar Bronze histórico tras corregir un cálculo | Variable, corre en lote |
| Administrativo / interno | Backend | Aprovisionar tenant, facturación, cambio de plan | No — nunca debe pasar por el agente conversacional |
| Excepción / escalamiento | Confianza baja o fallo repetido | Dato ambiguo que el sistema no puede resolver solo | No decide solo — deriva a humano |

No todos recorren la misma arquitectura: comparten el núcleo (sección 5.1) pero corren sobre superficies distintas — conversación (síncrona), workers programados (n8n, async), evaluador de condiciones (servicio liviano, mayormente sin LLM), cola de trabajo en lote (agentes efímeros bajo demanda, con límites de concurrencia y costo por tenant), capa administrativa (código plano). Esto es lo que sostiene el 90% sin tocar el núcleo: solo cambia qué superficie se ejecuta, no el núcleo.

Regla que corrige un acuerdo anterior: la confirmación previa a operaciones costosas aplica a **órdenes del usuario y solicitudes nuevas**, nunca a automatizaciones ya configuradas — una automatización programada se confirma una sola vez, al configurarla, no en cada corrida (por definición no hay nadie esperando para confirmar en el momento).

### 5.6 Configurabilidad

| Categoría | Ejemplos | Regla |
|---|---|---|
| Núcleo — nunca personalizable | Aislamiento por tenant, chequeo de fidelidad, forma de Bronze/Silver, regla de promoción de memoria | Igual para todos los clientes, siempre |
| Configuración por cliente (datos, no código) | Conectores activos, `business_rules`, módulos de dominio habilitados, reportes programados | Vive en base de datos, no requiere despliegue |
| Extensible por plugin (código nuevo, para el tipo de necesidad — no para el cliente) | Fórmulas Gold nuevas, conectores nuevos, plantillas de reporte | Construido por NymoFlow, versionado, registrado en el catálogo del módulo de dominio correspondiente |

**Refinamiento — catálogo por capacidad, no solo por vertical**: el catálogo de plugins/herramientas no debería organizarse únicamente por vertical (retail-agent, ganadería-agent...), sino primero por **capacidad** (OCR, generación de reportes, lectura de correo, inventario, ventas, compras, finanzas, CRM). Una capacidad como "generar reporte" o "leer un correo" no es específica de un vertical y debe construirse una sola vez y reusarse en todos. Los agentes de dominio (5.2) componen capacidades ya existentes; rara vez deberían necesitar una capacidad genuinamente nueva y exclusiva de su vertical. Esto refuerza directamente el objetivo del 90%.

Señal de alerta para gobernar ese objetivo: si un plugin nuevo lleva más de 2-3 meses usado por un solo tenant, es indicio de que se está construyendo a medida otra vez — verificable con los datos de qué tenant usa qué herramienta.

### 5.7 Modelo de consumo y costos

No hay una sola unidad de consumo — cada superficie de ejecución (5.5) tiene un perfil de costo distinto:

- **Conversación**: por turno (ya se registra en `conversations.tokens_input/output/costo_estimado`).
- **Automatización programada**: por corrida.
- **Reprocesamiento / OCR**: por documento o página.
- **Sincronización de correo / polling**: por evento — **debe correr en un poller centralizado y compartido**, no un trigger por tenant, o cientos de tenants con revisión frecuente degradan el servicio de los demás (vecino ruidoso).
- **Evento reactivo**: evaluación de condición, casi gratis si no requiere LLM.

Control de costo en dos niveles, no uno solo:
1. Estimación mostrada antes de confirmar (UX) — ya decidido en la visión de producto.
2. **Techo de costo duro por tenant** (circuit breaker) — protege contra abuso o bugs que disparen cientos de solicitudes; la estimación por sí sola no protege la infraestructura compartida.

### 5.8 Rol de n8n (acotado, no eliminado)

n8n se mantiene para lo que ya hace bien: conectores, triggers, workflows por **tipo de proceso** (ingestión, automatización programada, notificación saliente) — reutilizables sin importar el vertical del cliente. El razonamiento del agente (dispatcher, agentes de dominio, planeación) **sale de n8n** hacia un servicio de código versionable, invocado por n8n como un solo nodo.

Motivo: modelar un loop de tool-calling con ramificaciones no deterministas como nodos visuales conectados es exactamente el tipo de cosa que en dos años nadie puede depurar — un diff de un workflow de n8n es un diff de JSON, no de lógica legible. Los nodos 1-3 actuales (webhook, extracción, lookup) sí son workflow puro y se quedan igual; el nodo 4 en adelante (razonamiento) colapsa en una llamada de n8n al servicio de agente.

n8n nunca debería crecer con el número de clientes o verticales — solo con el número de tipos de conector/proceso, que es un número mucho más pequeño y estable.

---

## 6. Qué cambia respecto a `06-arquitectura-tecnica.md`

| Área | Hoy | Objetivo |
|---|---|---|
| Clasificación de intención (nodo 4/5) | Switch fijo de 3 categorías (`recomendacion_compra \| estado \| otro`) | Router abierto contra el catálogo real de fórmulas Gold, con salida `resuelve: sí/no + motivo` |
| Agente conversacional | Un flujo lineal de 11 nodos en n8n | Dispatcher liviano + agentes de dominio especializados, fuera de n8n |
| `source_mappings` | `{source_name, column_map}`, se llena una vez | Necesita `version`, `confirmed_by`, `confirmed_at`, `status` (`propuesto`/`confirmado`/`revocado`) — extensión continua, no solo onboarding inicial |
| Planeación | No existe como componente | Tabla nueva de planes persistidos para tareas largas/nuevas |
| Auditoría de respuestas | No definida en detalle | Chequeo de fidelidad síncrono (no-LLM) + auditoría asíncrona nocturna de invariantes (ya insinuada en sección 11 del doc actual) |
| Confirmación antes de operar | No existía | Para órdenes del usuario y solicitudes nuevas; nunca para automatizaciones ya configuradas |
| Consumo/costo | ~2 llamadas Sonnet por conversación, un solo modelo de costo | Categorías diferenciadas por superficie de ejecución + techo de costo duro por tenant |
| n8n | Contiene también el razonamiento del agente (nodo 4 en adelante) | Solo conectores/triggers/workflows por tipo de proceso; el razonamiento vive en un servicio aparte |

---

## 7. Qué se descartó y por qué

- **Auditor-LLM síncrono que "recalcula todo" antes de cada respuesta**: si repite la misma función con el mismo plan, un bug determinista se repite igual — no detecta nada real, solo agrega costo y latencia.
- **Inferencia estadística automática de mapeos de columnas (umbral de confianza sobre volumen de eventos)**: con el volumen real del negocio (cientos/pocos miles de eventos por tenant al mes) no hay datos suficientes para que sea confiable. *(Distinto de la comprensión de un documento nuevo por LLM, que sí se mantiene — esa no depende de volumen, depende de lectura puntual con confirmación humana.)*
- **Base de datos separada por tenant**: cambia un riesgo operacional (radio de explosión de un error en Postgres compartido) por una complejidad operacional mayor (miles de bases que mantener) — mismo tipo de sobre-ingeniería que ya se rechazó al descartar Spark/un stack de big data.
- **Un solo agente con catálogo plano de herramientas para todos los verticales**: no escala en precisión de selección de herramientas más allá de un puñado de clientes de un solo vertical — este es el cambio más importante respecto a la ronda de diseño anterior, revertido a propósito.

---

## 8. Riesgos identificados

- **Dispatcher como punto único de falla**: si cae, cae la conversación para todos los tenants a la vez. Mitigación: debe ser stateless y horizontalmente escalable, no un solo proceso.
- **Postgres único — radio de explosión, no throughput**: el volumen agregado (miles de tenants de bajo volumen) sigue siendo manejable para Postgres; el riesgo real es que un error de migración, backup/restore o una query sin filtro de `tenant_id` afecta a todos los clientes a la vez. Se mitiga con disciplina de ingeniería (revisión obligatoria, tests de aislamiento), no con arquitectura distinta.
- **Erosión silenciosa del 90%**: sin revisión activa, "extensible por plugin" degenera en "un plugin por cliente" — no se ve en el código el día que se comete, se ve dos años después en las métricas de reuso. Probablemente el riesgo más importante de todos.
- **Costo estructural del dispatcher + agente de dominio**: mínimo 2 llamadas a modelo por mensaje en vez de 1 — multiplicador de costo sobre la línea más grande del producto a escala de miles de tenants.
- **Seguridad entre verticales**: si los agentes de dominio comparten runtime/credenciales, un plugin mal escrito de un vertical podría, en teoría, tocar datos fuera de su alcance aunque el aislamiento por `tenant_id` esté bien hecho. Requiere que cada agente de dominio corra con credenciales acotadas a lo que su catálogo necesita (menor privilegio), no con acceso general.
- **Capacidad operativa del equipo**: se pasa de "todo vive en n8n" a n8n + servicio de agente + evaluador de condiciones + cola de trabajo en lote + poller centralizado — cada pieza es correcta técnicamente y es una pieza más que un equipo de 2 personas debe operar y depurar.
- **Riesgo de alcance en la propia discusión de diseño**: cada ronda de esta conversación agregó una idea más ambiciosa que la anterior — de una clasificación de 3 categorías, a multiagente, a una plataforma de conocimiento empresarial a 5 años. Ese patrón es exactamente cómo mueren muchos productos: se sigue hablando de arquitectura y nunca se llega al primer cliente real. Ver sección 12 y 13.

---

## 9. Preguntas abiertas

- Cuánta fricción de confirmación tolera un cliente real en la práctica — solo se resuelve con uso real, no en diseño.
- Cómo evitar en la práctica (no solo en principio) que "extensible por plugin" se convierta en "un plugin por cliente" — riesgo de gobierno de producto, no resuelto por arquitectura.
- El margen real (>95% bruto citado en `06-arquitectura-tecnica.md` sección 7.2) necesita recalcularse contra dispatcher + agentes de dominio + trabajo en lote — no se puede recalcular sin datos reales de uso.
- Si el equipo actual puede operar de forma sostenible las piezas nuevas sin que la complejidad operativa (no la arquitectura) se vuelva el verdadero cuello de botella.

---

## 10. Validaciones y prototipos recomendados antes de implementar

1. Prototipo de dispatcher + un solo agente de dominio (retail, el vertical del piloto) contra datos reales — medir precisión de enrutamiento y costo real por conversación antes de construir los demás verticales.
2. Prueba de carga del poller centralizado de correo con varias cuentas simuladas — validar que un cliente con alta frecuencia de sincronización no degrada a otros, antes de ofrecerlo como feature.
3. Prototipo de memoria estructurada (extender `source_mappings` con versión/confirmación) con 2-3 casos reales de "concepto nuevo no mapeado" del piloto actual — validar que el flujo de confirmación se siente natural en WhatsApp.
4. Ejercicio deliberado de fuga entre tenants (intentar que una query de un agente de dominio toque datos de otro tenant) — validar el aislamiento antes de tener un cliente real de más de un vertical.

**No prototipar todavía**: trabajo en lote/OCR masivo ni el evaluador de eventos reactivos — son las piezas de mayor riesgo/costo y menor urgencia; se valida su necesidad real con el uso del agente conversacional primero.

---

## 11. Familia de documentos del proyecto — estado y huecos

Una revisión externa propuso organizar la documentación del proyecto en 10 documentos temáticos (Visión, Principios, Modelo conceptual, Casos de uso, Arquitectura lógica, Arquitectura física, Roadmap, Modelo comercial, Gobierno de IA, Catálogo de capacidades). La mayoría ya existe en este repositorio, con otros nombres:

| Documento propuesto | Ya existe como | Estado |
|---|---|---|
| 1. Visión | `01-vision-y-posicionamiento.md` | Existe, con enfoque más comercial que de definición de producto — sección 1 de este documento lo complementa |
| 2. Principios del producto | — | Hueco cubierto ahora en la sección 3 de este documento; podría separarse a un archivo propio si crece |
| 3. Modelo conceptual | — | **Hueco real** — no existe un glosario/ontología de términos (Entidad, Evento, Proceso, Conocimiento, Memoria, Conector, Regla, Política, Herramienta, Planner, Workflow) |
| 4. Casos de uso | `08-casos-de-uso.md`, `09-casos-de-uso-en-produccion.md` | Existe |
| 5. Arquitectura lógica | Este documento (`10-...md`) | Existe |
| 6. Arquitectura física | `06-arquitectura-tecnica.md` | Existe, pero describe la infraestructura actual (Docker Compose en un VPS único), no una física de escala (Redis, S3, Kubernetes) — ver sección 12 |
| 7. Roadmap | `05-roadmap-90-dias.md`, `07-plan-de-trabajo-tecnico.md` | Existe |
| 8. Modelo comercial | `02-oferta-y-monetizacion.md` | Existe |
| 9. Gobierno de IA | — | **Hueco real** — quién autoriza qué aprende el sistema, cómo se audita, qué se registra. Las secciones 3 y 5.4 de este documento cubren parte, pero no como gobierno formal |
| 10. Catálogo de capacidades (por capacidad, no por industria) | — | **Hueco real**, ya incorporado como refinamiento en la sección 5.6 |

Huecos genuinos a llenar, en orden de utilidad inmediata: catálogo de capacidades (ya arrancado en 5.6), modelo conceptual (glosario), gobierno de IA. Ninguno de los tres bloquea el piloto.

---

## 12. Puntos de tensión — dónde no se adopta la propuesta tal cual

**WhatsApp fuera del MVP.** Se propuso no diseñar el producto alrededor de WhatsApp y dejarlo fuera de un MVP mínimo (correo, carpeta, Excel, PDF, chat, reportes, automatización sencilla). El principio de fondo — que el núcleo no debería depender de un canal específico — ya es parte de la arquitectura actual, no es nuevo: `06-arquitectura-tecnica.md` sección 2 ya dice "Canal — WhatsApp hoy; el mismo backend puede exponerse por web u otro canal después". Pero la implicación táctica de sacar WhatsApp del MVP **contradice el estado real del proyecto**: el webhook de WhatsApp vía Twilio Sandbox ya está construido y probado end-to-end (`BITACORA.md`, 2026-08-03), y el piloto del 16 de agosto está diseñado alrededor de ese canal porque es el que el cliente real va a usar. Se adopta el principio (el canal es un adaptador, no el núcleo); se rechaza la recomendación de retirarlo ahora — llega tarde para esa decisión.

**Pausar una semana y escribir una especificación de 80-150 páginas antes de implementar.** Es buena práctica de gobierno de producto para un equipo con presupuesto y tiempo — no para dos personas con un piloto en 12 días y todavía sin datos reales de uso. Documentar todo de forma especulativa antes del piloto arriesga fijar por escrito suposiciones que el piloto va a invalidar de todas formas — el mismo argumento que ya se usó en este documento para no construir el diccionario dinámico ni el auditor síncrono sin evidencia real primero (secciones 5.4 y 7). Alternativa proporcional adoptada: seguir llenando los huecos reales de la sección 11 de forma incremental, y escribir la versión seria de la especificación completa *después* del piloto, con datos reales en vez de solo diseño especulativo.

**Riesgo de alcance en la propia discusión de arquitectura.** Este punto sí se acepta sin matices — ver sección 8, último riesgo listado, y sección 13 a continuación, que existía antes de esta adición y sigue siendo la más importante del documento.

---

## 13. Relación con el piloto del 16 de agosto de 2026

Este documento **no bloquea el piloto**. El piloto sigue el plan de `07-plan-de-trabajo-tecnico.md` sobre la arquitectura de `06-arquitectura-tecnica.md`, con el ajuste ya decidido del nodo 4/5 (router abierto contra el catálogo Gold existente, en vez del Switch de 3 categorías fijas).

Lo único de este documento que vale la pena adelantar ya, por ser barato y compatible hacia adelante: extender `source_mappings` con `version`, `confirmed_by`, `confirmed_at`, `status` (sección 6). El resto — dispatcher + agentes de dominio, planeación persistida, superficies de ejecución separadas, n8n acotado, y los huecos de documentación de la sección 11 — es la dirección a mediano plazo, pendiente de conversación con Daniel sobre alcance y reparto antes de tocar código.
