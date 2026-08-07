# Plan de trabajo técnico — arranque del producto NymoFlow

> Checklist de ejecución para Daniel y Sergio. El detalle técnico completo (código, esquemas, comandos) está en `06-arquitectura-tecnica.md` — este documento solo ordena los pasos y marca quién hace qué. Para el detalle real de lo ejecutado (bugs, decisiones tomadas en el camino, valores exactos) ver `../BITACORA.md` — este checklist solo marca qué está hecho, no cómo se hizo.

---

## Antes de todo: la cuenta madre del proyecto

Crear una cuenta de Gmail nueva, a nombre del proyecto — no de ninguno de los dos personalmente. Todo lo que se registre con esa cuenta (GitHub, Anthropic, dominio) queda ahí, no en la cuenta personal de nadie — si alguno de los dos no puede seguir en algún momento, el otro no pierde acceso a nada.

Cuenta del proyecto: `nymo.admin@gmail.com`

- [x] Crear la cuenta de Gmail del proyecto
- [ ] Activar verificación en dos pasos desde el día uno — **pendiente confirmar**
- [x] Cambiar la contraseña inicial y guardar la nueva en un gestor compartido — se instaló **Vaultwarden** propio (self-hosted, `vault.nymoflow.com`) en vez de Bitwarden Cloud, sin límite de usuarios en la org. Ver `../BITACORA.md`.

---

## Paso 1 — Cuentas de servicio (con la cuenta de Gmail nueva)

- [x] GitHub — Organización `NymoFlow` creada (mejor que cuenta compartida: cada uno con su propio login, ambos Owner), repo privado `github.com/NymoFlow/nymoflow`. **Pendiente**: Sergio crear su cuenta e invitarlo como Owner.
- [x] Anthropic Console (`platform.claude.com`) — pago resuelto con la tarjeta de Daniel (2026-07-31), API key generada y guardada en Vaultwarden, tope de gasto mensual configurado.
- [x] Twilio — cuenta creada (org `NymoFlow`), WhatsApp Sandbox activado y probado con mensaje de prueba. **Pendiente: Daniel guarda el Account SID y el Auth Token en Vaultwarden** (Sergio los generó, Daniel los guarda).
- [ ] Meta for Developers — WhatsApp Business API de producción, para cuando el piloto con Twilio esté validado — **bloquea el Paso 6** en su forma final, pero el Sandbox de Twilio ya destrabó el piloto

## Paso 2 — Servidor (Daniel)

- [x] Servidor nuevo: Contabo Cloud VPS 10 NVMe (4 vCPU / 8GB RAM / 75GB), Ubuntu **24.04 LTS** (no 22.04 — más ventana de soporte), acceso SSH por llave dedicada, login por contraseña deshabilitado

## Paso 3 — Dominio

- [x] Dominio: **`nymoflow.com`** (no `.co`) — comparado en Porkbun, `.co` sale ~3x más caro en renovación ($31/año vs $11/año de `.com`); además `nymoflow.com` sí estaba disponible a precio normal en Hostinger, sin la prima que se esperaba. n8n en el subdominio `app.nymoflow.com`.
- [x] Registro A apuntando al servidor, propagación verificada

## Paso 4 — Instalar el stack (Daniel)

Seguir `06-arquitectura-tecnica.md` sección 8 (ya actualizada con el dominio y bases de datos reales).

- [x] Instalar Docker
- [x] Levantar el stack (n8n + Postgres + Caddy + Vaultwarden)
- [x] Verificado end-to-end: cuenta owner de n8n creada, dashboard funcionando en `app.nymoflow.com`

## Paso 5 — Base de datos

Esquema ejecutado — ver `06-arquitectura-tecnica.md` sección 3 y `../schema.sql`.

- [x] Bronze: `raw_ingestions` — migrado a la base real el 2026-07-30
- [x] Silver: `tenants`, `entities`, `events`, `entity_relations`, `tenant_users`, `source_mappings`, `tenant_integrations` — aplicado en una base **separada `nymoflow`** (no en `flow`, que quedó exclusiva para n8n). `pgcrypto` habilitado, `TENANT_INTEGRATIONS_ENC_KEY` en el `.env` del servidor. FK compuestas `(tenant_id, id)` en `entity_relations` y `tenant_users.is_admin` migradas el 2026-07-30 — schema real y `schema.sql` coinciden exactamente.
- [x] `conversations` (log de auditoría y costo)

## Paso 6 — WhatsApp

- [x] Configurar el webhook apuntando a `https://app.nymoflow.com/webhook/whatsapp-in`, usando el número del Sandbox de Twilio (`+14155238886`) para el piloto — **2026-08-03**: workflow "Piloto - Asesor WhatsApp" creado en n8n con nodo Webhook (POST, path `whatsapp-in`), publicado, y campo "WHEN A MESSAGE COMES IN" del Sandbox de Twilio apuntando a esa URL. Probado end-to-end: mensaje real por WhatsApp llegó a la ejecución de n8n con el payload completo de Twilio (`From`, `Body`, `WaId`, etc.).

## Paso 7 — Credenciales dentro de n8n

- [x] Credencial de Postgres (host `postgres`, base `nymoflow` para las queries de negocio) — 2026-08-03
- [x] Credencial con la API key de Anthropic — 2026-08-03, tipo HTTP Header Auth (`x-api-key`), nombrada "Anthropic API Key"

## Paso 8 — Primer flujo (piloto) (nodos 1-4, 10-11 y servicio de razonamiento: Daniel)

**Rediseño acordado con Daniel (2026-08-04, por WhatsApp)**: las 3 categorías fijas de intención no cubren bien lo que preguntan los clientes reales. Se saca el razonamiento de n8n a un servicio aparte en Python — n8n queda solo para integraciones (recibir, enviar, guardar). Ver `06-arquitectura-tecnica.md` sección 9 y 9.1 (diseño actualizado) y sección 10 (trazas de ejemplo, siguen valiendo).

**Qué cambió exactamente, antes → después:**

| Antes (diseño original) | Después (2026-08-04) |
|---|---|
| Nodo 4 clasifica en 3 cajas fijas: `recomendacion_compra`, `estado`, `otro` | El servicio en Python identifica la tarea contra el catálogo real de fórmulas Gold — no hay cajas fijas, y si algo no encaja lo dice en vez de forzarlo en "otro" |
| Nodo 5 (Switch) decide el camino según esa caja | Ya no existe como nodo — el mismo servicio decide, junto con el paso anterior |
| Nodos 6-9 en n8n: buscar entidad, traer eventos, calcular, redactar | Los mismos 4 pasos, pero adentro del servicio en Python, no como nodos de n8n sueltos |
| Cualquier pregunta que no fuera "recomendación de compra" o "estado" quedaba mal resuelta en "otro" | Si el sistema nunca ha resuelto algo así, se lo dice al cliente y le propone qué haría, antes de ejecutar (tabla `solicitudes_pendientes`) |
| No había límite de gasto por cliente más allá del tope general de la cuenta de Anthropic | `tenants.limite_costo_mensual`, por tenant — bloqueo duro antes de ejecutar algo nuevo, más aviso progresivo cada 20% de consumo del mes |
| No había paso de confirmación para preguntas conocidas, solo se ejecutaba directo | **Ajuste 2026-08-05**: se confirma siempre, conocida o nueva, antes de ejecutar — con el término canónico del catálogo, no las palabras del cliente (ver `06` 9.1 paso 2) |
| Nodos 1-3 (webhook, extracción, buscar tenant) y 10-11 (responder, guardar) | **Sin cambios** — Daniel no tiene que rehacer nada de lo que ya construyó ahí |

**Aclaración sobre el nodo 4 (2026-08-05)**: a diferencia de los nodos 1-3, el nodo 4 **sí** es trabajo ya construido y probado (`BITACORA.md` Etapa 08, 2026-08-03) que hay que reconfigurar, no solo un nodo pendiente que cambió de diseño antes de existir. Hoy es un HTTP Request que llama directo a la API de Claude con el prompt de las 3 categorías fijas — Daniel tiene que reemplazar esa configuración (URL, credencial, body) por una llamada al servicio de razonamiento. La credencial de Anthropic que usaba ese nodo deja de usarse ahí (el servicio Python usa su propia).

**Reasignación (2026-08-06)**: Daniel toma el servicio de razonamiento completo (pasos 1-3 de abajo, incluido poblar el catálogo de fórmulas) — ya no es trabajo de Sergio. Pendiente avisarle a Sergio del cambio.

Orden de construcción, cada paso probado con datos reales antes de seguir al siguiente (tenant de prueba "Tienda de Prueba"):

- [x] 1. Agregar a la base: tablas `solicitudes_pendientes` y `catalogo_formulas`, `tenants.limite_costo_mensual`, `conversations.tipo_tarea` — **Daniel** (2026-08-06)
- [x] 2. Poblar `catalogo_formulas` con las fórmulas Gold del vertical del piloto (retail) — **Daniel** (2026-08-06): 5 fórmulas insertadas (`rotacion_inventario`, `reporte_ventas`, `producto_mas_vendido`, `estado_inventario`, `margen_producto`)
- [x] 3. Armar el servicio de razonamiento en Python, primero solo (sin conectar a n8n) — **Daniel (2026-08-06), completo**. Código en `servicio-razonamiento/` (FastAPI), contenedor `razonamiento` corriendo en el servidor sin puerto público, en la red interna con `postgres`/`n8n`; health check probado.
  - [x] Clasifica el mensaje contra las filas activas de `catalogo_formulas` del vertical del tenant, con un modelo barato (`claude-haiku-4-5`, match a un `nombre_tecnico`, o "nueva" si no hay match) — **Daniel (2026-08-06)**, endpoint `POST /procesar`, probado con datos reales (ver `BITACORA.md`)
  - [x] Revisa primero si hay una `solicitudes_pendientes` abierta para ese tenant + teléfono (paso 0, necesario porque cada mensaje dispara el flujo desde cero) — **Daniel (2026-08-06)**
  - [x] Confirma siempre con el cliente, usando la descripción canónica del catálogo si es conocida, o citando el mensaje original si es nueva — espera confirmación antes de ejecutar, sea conocida o nueva — **Daniel (2026-08-06)**, probado de punta a punta (confirma, ambigua, rechaza)
  - [x] Conocida y confirmada: consulta Silver, calcula en Gold (código fijo), redacta con Claude — reemplaza lo que iban a ser los nodos 5-9 — **Daniel (2026-08-06)**, las 5 fórmulas del catálogo de retail implementadas y probadas de punta a punta con datos reales (`rotacion_inventario`, `reporte_ventas`, `producto_mas_vendido`, `estado_inventario`, `margen_producto`)
  - [x] Nueva y confirmada: propone qué entendió, guarda en `solicitudes_pendientes`, espera confirmación — **Daniel (2026-08-06)**. Por diseño no se ejecuta sola (no hay fórmula determinística para algo genuinamente nuevo) — queda documentada para revisión manual del equipo, con un mensaje que lo aclara al cliente
  - [x] Revisa `tenants.limite_costo_mensual` antes de ejecutar (bloqueo duro) y agrega aviso de consumo a la respuesta cada vez que se cruza un múltiplo de 20% del límite (aviso progresivo) — **Daniel (2026-08-06)**, probado con datos temporales (bloqueo y aviso, ambos correctos). Requirió trackear el costo real de cada interacción (`AcumuladorCosto`, suma tokens de las 1-3 llamadas a Claude por interacción); el endpoint ahora devuelve `costo_estimado` en cada respuesta para que el nodo 11 lo persista
- [x] 4. Conectar el nodo 4 de n8n para que llame a este servicio (en vez de clasificar directo como hoy) — **Daniel (2026-08-06)**. Nodo reconfigurado: `POST http://razonamiento:8000/procesar` (red interna de Docker, sin auth ni headers extra — ya no usa la credencial de Anthropic), body con `tenant_id`/`vertical`/`business_rules` del nodo 3 y `user_phone`/`text` del nodo 2. Probado con un WhatsApp real al Sandbox: `paso: propuesta_enviada`, clasificó bien y devolvió la propuesta de confirmación. Falta: nodos 10-11 para que la respuesta llegue de vuelta al cliente por WhatsApp
- [x] 5. Nodos 10-11 (envío de respuesta a WhatsApp, guardado en `conversations`) — **Daniel (2026-08-06)**, completo. Nodo 10 (Twilio, Form-Urlencoded, credencial Basic Auth nueva) confirmado con WhatsApp real; nodo 11 (Postgres INSERT) tuvo un bug real (parámetros separados por comas se rompían con texto que tenía comas adentro — corregido armándolos como array de JS), ya inserta bien, verificado con datos reales
- [x] 6. Probar de punta a punta con el ejemplo del "artículo A" (sección 10 de `06`), incluyendo el turno extra de confirmación — **probado informalmente varias veces por WhatsApp real (2026-08-06)**, incluido el caso exacto del "artículo A" y el de "productos más vendidos", con confirmación y respuesta final correctas de punta a punta

## Paso 9 — Validación real (Sergio)

- [ ] Elegir un caso propio o de un contacto cercano y correr el flujo completo de punta a punta, antes de ofrecerlo a un cliente pago

---

## Cronograma objetivo — lo que falta, con fechas (propuesto 2026-07-30)

Lo que ya está listo (servidor, dominio, stack, base de datos completa, Twilio Sandbox) cubre casi toda la parte pesada. Lo que queda es rápido si no hay más bloqueos de pago.

**Jue 30 – vie 31 jul — destrabar cuentas**
- [x] Resolver el pago de Anthropic — **Daniel** resolvió con su propia tarjeta (2026-07-31), API key guardada en Vaultwarden y tope mensual configurado
- [x] Guardar Account SID/Auth Token de Twilio en Vaultwarden — **Daniel** (2026-07-31)
- [ ] Confirmar 2FA activo en el Gmail del proyecto — **Daniel** (tiene la cuenta madre a mano)
- [x] Paso 7: credencial de Postgres en n8n — **Daniel** (2026-08-03), nombrada "Postgres - nymoflow (negocio)" para no confundirla con la base `flow` de n8n, conexión probada exitosamente
- [ ] Generar llave pública SSH propia — **Sergio** genera, **Daniel** la agrega a `authorized_keys` del servidor

**Sáb 1 – dom 2 ago — conectar todo**
- [x] Paso 6: webhook de WhatsApp (Sandbox de Twilio → n8n) — **Daniel** (2026-08-03)
- [x] Paso 7: credencial de Anthropic en n8n — **Daniel** (2026-08-03)
- [x] Nodos 1-3 del flujo (webhook, extracción del payload, búsqueda de tenant) — **Daniel** (2026-08-03)
- [ ] Nodos 10-11 del flujo (envío de respuesta a WhatsApp, guardado en `conversations`) — **Daniel**
- [x] Nodo 4 (clasificación de intención con Claude) — **Daniel** (2026-08-03), adelantado fuera de la asignación original
- [ ] ~~Nodos 5-9 del flujo (Switch de intención, queries a Silver, cálculo de métricas en Gold, prompt final a Claude)~~ — **Sergio** (diseñó el modelo de datos, conoce mejor las fórmulas por vertical). **Resuelto el 2026-08-04**: el punto abierto sobre las 3 categorías fijas de intent se resolvió reemplazando el Switch por el servicio de razonamiento contra el catálogo real (ver Paso 8 arriba y `06-arquitectura-tecnica.md` sección 9.1) — ya no aplica agregar categorías nuevas una por una.

**Sem. 3–9 ago — terminar el flujo**
- [ ] Servicio de razonamiento en Python — reemplaza los antiguos nodos 5-9 (ver Paso 8 arriba) — **Daniel** (reasignado 2026-08-06, ver nota abajo)
- [ ] Nodos 10-11 (envío de respuesta a WhatsApp, guardado en `conversations`) — **Daniel**
- [ ] Unir todo y probar de punta a punta con datos de prueba (ejemplo "artículo A") — **Daniel**

**Sem. 10–16 ago — piloto real**
- [ ] Elegir el caso real (propio o contacto cercano) y validar de punta a punta con datos reales — **Sergio**, con **Daniel** confirmando viabilidad técnica si hace falta (fuente de datos, conector necesario)

**Meta: piloto validado para el 16 de agosto de 2026** — ajustable según cuánto tiempo real le dediquen cada semana; esto es una propuesta de ritmo, no una fecha fija. **Reparto vigente (actualizado 2026-08-03 por Daniel)**: Daniel armó los nodos 1-4 (adelantándose a la asignación original) y se queda con los nodos 10-11; los nodos 5-9 quedan a cargo de Sergio. Reemplaza el reparto propuesto el 2026-07-30 que asignaba nodos 1-3/10-11 a Daniel y 4-9 a Sergio.

**Rediseño del Paso 8 (2026-08-04)**: acordado con Daniel que las 3 categorías fijas de intención no alcanzan — se reemplaza esa parte por un servicio de razonamiento en Python (ver Paso 8 arriba y `06-arquitectura-tecnica.md` sección 9.1), sin cambiar el reparto de personas: sigue siendo Sergio quien construye esa pieza, Daniel sigue con nodos 1-4 y 10-11. No es una arquitectura nueva a gran escala — es la versión chica de las ideas ya anotadas en `docs/10-arquitectura-objetivo-multiagente.md`, hecha ya en vez de esperar a tener más clientes.

**Reasignación del servicio de razonamiento (2026-08-06, decisión de Daniel)**: Daniel toma el servicio de razonamiento completo (pasos 1-3 del Paso 8, incluido poblar `catalogo_formulas`) — ya no es tarea de Sergio. Reemplaza lo indicado en la nota de rediseño de arriba (2026-08-04) sobre quién construye esa pieza. Sergio queda sin frente asignado en el flujo del piloto por ahora — **pendiente avisarle del cambio y coordinar en qué se enfoca** (por ejemplo, Paso 9: elegir y validar el caso real).

## Nota — cómo trabajar juntos con Claude

Para programar el flujo de n8n en paralelo, cada uno con Claude Code individual apuntando al mismo repositorio de GitHub (Paso 1) alcanza — no hace falta plan de equipo pago para eso. Un plan Claude Team ($30 USD/usuario/mes) solo se justifica si en algún momento necesitan compartir el mismo contexto de chat entre los dos, no solo el código.
