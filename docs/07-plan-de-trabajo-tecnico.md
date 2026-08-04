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

## Paso 8 — Primer flujo (piloto) (nodos 1-4 y 10-11: Daniel; nodos 5-9: Sergio)

Ver `06-arquitectura-tecnica.md` sección 9 (flujo de 11 nodos, módulo Asesor reactivo) y sección 10 (trazas de ejemplo).

- [ ] Armar el flujo completo en n8n (los 11 nodos)
- [ ] Probar con datos de prueba usando el ejemplo del "artículo A" como guía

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
- [ ] Nodos 5-9 del flujo (Switch de intención, queries a Silver, cálculo de métricas en Gold, prompt final a Claude) — **Sergio** (diseñó el modelo de datos, conoce mejor las fórmulas por vertical). **Punto abierto para resolver al armar el nodo 5**: las 3 categorías de intent (`recomendacion_compra`, `estado`, `otro`) no cubren bien preguntas de tipo "reporte/resumen" (ej. "¿cómo estuvieron las ventas del mes?") — decidir si se agrega una categoría nueva (ej. `reporte_periodo`) o si por ahora cae en `otro` con una respuesta genérica, hasta tener evidencia real de cuánto lo piden los clientes.

**Sem. 3–9 ago — terminar el flujo**
- [ ] Nodos 5-9 (Switch de intención, queries a Silver, cálculo de métricas en Gold, prompt final a Claude) — **Sergio**
- [ ] Nodos 10-11 (envío de respuesta a WhatsApp, guardado en `conversations`) — **Daniel**
- [ ] Unir todos los nodos y probar de punta a punta con datos de prueba (ejemplo "artículo A") — **Daniel + Sergio**

**Sem. 10–16 ago — piloto real**
- [ ] Elegir el caso real (propio o contacto cercano) y validar de punta a punta con datos reales — **Sergio**, con **Daniel** confirmando viabilidad técnica si hace falta (fuente de datos, conector necesario)

**Meta: piloto validado para el 16 de agosto de 2026** — ajustable según cuánto tiempo real le dediquen cada semana; esto es una propuesta de ritmo, no una fecha fija. **Reparto vigente (actualizado 2026-08-03 por Daniel)**: Daniel armó los nodos 1-4 (adelantándose a la asignación original) y se queda con los nodos 10-11; los nodos 5-9 quedan a cargo de Sergio. Reemplaza el reparto propuesto el 2026-07-30 que asignaba nodos 1-3/10-11 a Daniel y 4-9 a Sergio.

## Nota — cómo trabajar juntos con Claude

Para programar el flujo de n8n en paralelo, cada uno con Claude Code individual apuntando al mismo repositorio de GitHub (Paso 1) alcanza — no hace falta plan de equipo pago para eso. Un plan Claude Team ($30 USD/usuario/mes) solo se justifica si en algún momento necesitan compartir el mismo contexto de chat entre los dos, no solo el código.
