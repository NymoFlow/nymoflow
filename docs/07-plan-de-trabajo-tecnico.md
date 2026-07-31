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
- [ ] Anthropic Console (`platform.claude.com`) — API key de Claude. **Bloqueado**: el pago con tarjeta no pasa la autenticación — probablemente compras internacionales desactivadas en el banco, Sergio está resolviendo eso.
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

- [ ] Bronze: `raw_ingestions` — **diseñado, no aplicado todavía a la base real** (agregado por Sergio después del primer despliegue; pendiente de migración)
- [x] Silver: `tenants`, `entities`, `events`, `entity_relations`, `tenant_users`, `source_mappings`, `tenant_integrations` — aplicado en una base **separada `nymoflow`** (no en `flow`, que quedó exclusiva para n8n). `pgcrypto` habilitado, `TENANT_INTEGRATIONS_ENC_KEY` en el `.env` del servidor.
  - **Pendiente de migrar a la base real**: las FK compuestas `(tenant_id, id)` de `entity_relations` (aislamiento de tenant a nivel de constraint) y `tenant_users.is_admin` — están en el schema documentado pero no aplicadas todavía. Ver nota en `../BITACORA.md`.
- [x] `conversations` (log de auditoría y costo)

## Paso 6 — WhatsApp

- [ ] Configurar el webhook apuntando a `https://app.nymoflow.com/webhook/whatsapp-in` — **bloqueado por el Paso 1** (falta cuenta Meta/Twilio)

## Paso 7 — Credenciales dentro de n8n

- [ ] Credencial de Postgres (host `postgres`, base `nymoflow` para las queries de negocio)
- [ ] Credencial con la API key de Anthropic

## Paso 8 — Primer flujo (piloto)

Ver `06-arquitectura-tecnica.md` sección 9 (flujo de 11 nodos, módulo Asesor reactivo) y sección 10 (trazas de ejemplo).

- [ ] Armar el flujo completo en n8n
- [ ] Probar con datos de prueba usando el ejemplo del "artículo A" como guía

## Paso 9 — Validación real

- [ ] Elegir un caso propio o de un contacto cercano y correr el flujo completo de punta a punta, antes de ofrecerlo a un cliente pago

---

## Nota — cómo trabajar juntos con Claude

Para programar el flujo de n8n en paralelo, cada uno con Claude Code individual apuntando al mismo repositorio de GitHub (Paso 1) alcanza — no hace falta plan de equipo pago para eso. Un plan Claude Team ($30 USD/usuario/mes) solo se justifica si en algún momento necesitan compartir el mismo contexto de chat entre los dos, no solo el código.
