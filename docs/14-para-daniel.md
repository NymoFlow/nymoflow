# Para Daniel — qué cambió, por qué, y qué sigue

> Versión actualizada (2026-08-11, tarde). Escrito para que puedas decidir sin tener que leer toda la sesión de diseño — si en algún punto falta contexto, preguntame directamente, es mejor eso que asumir.

## Actualización (2026-08-11, misma noche) — una auditoría encontró 2 gaps reales, ya corregidos en código

Se revisó todo lo de arriba contra la arquitectura que habíamos definido originalmente (documento completo: `docs/16-revision-arquitectura-mvp.md`). Encontró 2 problemas que valía la pena arreglar antes de que llegaran al servidor, y de paso resolvió 2 pendientes que ya estaban anotados. **Nada de esto cambia el reparto — sigue siendo tu parte cuando llegue a Fase 3, solo que ahora hay 2 cosas más específicas que hacer en esa fase, no genéricas:**

1. **El admin no se enteraba de las capacidades nuevas.** Una solicitud de cliente se ejecutaba y se activaba sola, sin que vos (o quien sea admin) pudiera revisarla nunca. Corregido: se sigue respondiendo al cliente al instante (eso no cambió), pero la capacidad queda marcada y aparece con `python admin_cli.py listar_nuevas` — para aprobarla o rechazarla después, sin bloquear nada.
2. **Riesgo real de que el bot quede repitiendo lo mismo.** Si un cliente responde algo ambiguo a una confirmación, el sistema se lo pregunta de nuevo — pero si el cliente en realidad ya había cambiado de tema, antes esto podía repetirse hasta 30 minutos seguidos (se sentía como que el bot "se quedó pegado"). Corregido: después de 2 respuestas ambiguas seguidas, el sistema abandona la pregunta vieja y entiende el mensaje actual de cero.
3. Se resolvió la decisión pendiente de `pedido` (evento → entidad) y se agregó al motor la única operación de escritura que faltaba para la acción controlada de la Fase 6 — ya no bloquea nada.
4. **Lo único que de verdad necesita que vos lo hagas, además de lo que ya sabías**: cuando llegue la Fase 3, además de aplicar la migración 002, aplicar también la nueva `migraciones/003_revision_y_permisos.sql`, y actualizar el nodo 11 de n8n para que el `INSERT` guarde también `trace`/`intent`/`entity_id`/`tipo_tarea` (el servicio ya los devuelve, el nodo todavía no los guarda). El detalle completo, con las 45 pruebas locales que corrieron sobre esto, está en `docs/13` (secciones de Fase 1 y Fase 3) y `docs/16`.

## En una frase

El piloto deja de depender de que nosotros programemos cada fórmula nueva a mano. El sistema va a poder construir sus propias capacidades a partir de lo que los clientes le pidan — con un motor de ejecución seguro por debajo, que nunca ejecuta código libre. Eso cambia bastante lo que hay *dentro* del servicio de razonamiento, pero **no cambia nada de lo que ya construiste en n8n**.

## Por qué este cambio (el motivo, no solo el qué)

Con las 5 fórmulas fijas, cada capacidad nueva significaba que alguien de nosotros dos programara una función y la desplegara. Eso no escala — si mañana tenemos 20 clientes en 4 rubros distintos, no podemos ser el cuello de botella de cada pregunta nueva que se les ocurra. La idea es que el sistema mismo diseñe cómo resolver una pregunta nueva (qué datos usar, cómo calcular), la ejecute, y la guarde para reutilizarla — sin que eso signifique dejarle al modelo escribir y correr código sin control. La forma de resolver esa tensión (creatividad total para diseñar, pero ejecución siempre sobre un motor fijo y revisado) es el corazón de todo el rediseño.

## Qué NO cambia (tu trabajo se queda intacto)

- Nodos 1-4 (webhook, extracción, búsqueda de tenant, llamada al servicio) — **sin cambios**.
- Nodos 10-11 (respuesta a WhatsApp, guardado en `conversations`) — **sin cambios**.
- El endpoint `POST /procesar` sigue recibiendo y devolviendo lo mismo — el nodo 4 no necesita reconfigurarse.

## Qué sí cambia (dentro del servicio de razonamiento, Python)

1. **Las 5 capacidades actuales** dejan de ser funciones Python fijas — pasan a ser filas en una tabla `capacidades`, cada una con su propio "plan de ejecución" en JSON. El cálculo es idéntico al de hoy — verificado contra los números documentados en `BITACORA.md` (2026-08-06).
2. **Solicitudes nuevas** ya no terminan en "el equipo lo revisa manualmente" — el sistema diseña la capacidad completa y la ejecuta en el momento, sin esperar aprobación de nadie. Queda guardada para la próxima vez que alguien pregunte algo parecido.
3. **Cada capacidad es del tenant que la originó** — no se comparte entre clientes del mismo rubro, aunque hagan la misma pregunta. Cada negocio construye su propio conocimiento (evita que una capacidad afinada para un cliente le quede mal calzada a otro que define las cosas distinto).
4. **Fecha del piloto**: se mueve de 2026-08-16 a ~2026-09-11.

## Qué ya está hecho — con honestidad sobre qué falta

**Construido y probado (localmente, sin tocar el servidor):**
- `motor_ejecucion.py`, `main.py`, `admin_cli.py`, migración de base de datos — 24 pruebas automatizadas pasando (16 del motor de ejecución + 8 de la ingesta de datos).
- Una auditoría con dos agentes de IA (uno simulando el sistema, otro revisando esa simulación línea por línea contra el código real) encontró **3 problemas reales** antes de dar esto por bueno — el más serio: un plan de ejecución incompleto podía hacer que el sistema se cayera sin responderle al cliente. Los tres ya están corregidos.
- Datos sintéticos + nombres para 4 tenants de laboratorio (`laboratorio-tenants/`), un script que simula días nuevos llegando, y un conector (`ingesta.py`) que lee esos archivos y los normaliza — con dos caminos: mapeo ya conocido, o **mapeo automático** (Sonnet mira un archivo nuevo y propone cómo interpretarlo, sin que nadie tenga que programarlo a mano — necesario para que un cliente nuevo no dependa de un desarrollador).

**Diseñado pero todavía sin construir** (para que no sea sorpresa más adelante):
- Asesoría proactiva del admin.
- Una acción de escritura real (hoy todo es solo lectura/consulta) — **tiene una decisión de diseño pendiente**: hoy modelé "pedido" como un evento (algo que ya pasó), pero para poder cambiarle la prioridad necesita ser una entidad (algo con estado). Hay que corregir esto antes de construir la acción.
- Botones interactivos de WhatsApp — hoy el sí/no se interpreta como texto libre, funciona pero no es la UI final.
- Pruebas automáticas de precisión (golden set) y de aislamiento entre tenants.
- El mapeo automático nunca llamó a la API real de Claude (consume crédito, no se corrió en esta sesión).
- Nada de esto se ha probado contra Postgres real — todas las pruebas hasta ahora corrieron con una base de datos falsa, local.

**Ya está subido al repo** (`git pull` para traerlo) — pero **nada se ha aplicado al servidor real todavía**, eso es literalmente lo que sigue y lo que te toca a vos (ver abajo).

## Decisiones que necesito de ti

1. **¿Estás de acuerdo con mover la fecha al 11 de septiembre?**
2. **Acceso al servidor**: cuando llegue el momento de aplicar esto a la base real, se necesita SSH — o lo aplicas tú, o me ayudas a resolver mi acceso propio primero.
3. Si querés el detalle técnico completo antes de decidir: `docs/11-mvp-capacidades-ejecutores.md` (arquitectura), `docs/12-flujos-tecnicos-detallados.md` (flujo con nodos y funciones reales), `docs/13-plan-de-trabajo-mvp.md` (plan de trabajo con fechas, alcance y pruebas por fase).
4. **Cuando llegue el momento de aplicar esto al servidor real** (Fase 3-4), la parte de ejecutarlo y probarlo ahí queda para vos — está escrita paso a paso, con los comandos exactos y qué verificar después de cada uno (para poder parar si algo no da lo esperado, en vez de seguir a ciegas), en `docs/15-runbook-servidor-daniel.md`.

## Calendario propuesto (de `docs/13`)

| Semana | Fechas | Qué cubre |
|---|---|---|
| 1 | 11-17 ago | Vos al tanto + código local + validar en base de prueba |
| 2 | 18-24 ago | Aplicar al servidor real + probar "solicitud nueva" real — **checkpoint acá**: si no funciona de punta a punta, se decide ahí qué recortar |
| 3 | 25-31 ago | Cargar los 5 tenants (real + 4 de laboratorio) |
| 4 | 1-7 sept | Simulación diaria, pruebas automáticas, 1 acción, aislamiento |
| — | 8-11 sept | Ajustes + demo |

## Qué sigue, en orden

1. Que confirmes lo de arriba (idealmente hablando en vivo, no solo leyendo esto — hay mucho detrás de cada decisión que un documento solo no transmite bien).
2. Validar el código nuevo contra una base de datos de prueba (no la real).
3. Aplicar a la base real, con respaldo.
4. Probar en producción real el ciclo completo de una solicitud nueva.
5. Cargar los tenants de laboratorio y armar las pruebas pendientes.
