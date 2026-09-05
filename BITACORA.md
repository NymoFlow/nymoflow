# NymoFlow — Bitácora de arranque técnico

Log de lo ejecutado siguiendo el plan técnico (`docs/07-plan-de-trabajo-tecnico.md`).
Se actualiza en cada sesión para que la siguiente tenga contexto completo.
El índice general del proyecto (visión, oferta, arquitectura completa) está en `README.md`.

## Sincronización automática entre sesiones (2026-07-30)
Con Daniel y Sergio trabajando cada uno desde su propia sesión de Claude Code sobre su propio clon del repo, se armó un flujo de sincronización de dos piezas:
- **Hook `SessionStart`** (en `.claude/settings.local.json`, no se comparte por git — tiene una ruta absoluta por máquina): corre `git pull` automáticamente al abrir cada sesión. Configurado y validado en la máquina de Daniel; **pendiente que Sergio configure el suyo** apuntando a la ruta de su propio clon (se le puede armar con el skill `update-config`).
- **Skill `sync-repo`** (en `.claude/skills/sync-repo/SKILL.md`, sí se comparte por git): guía el ciclo completo — traer cambios y resumir qué llegó, y al cerrar la sesión, commitear y pushear con un chequeo de seguridad obligatorio contra secretos antes de cada commit.
- Se ajustó `.gitignore`: antes bloqueaba toda la carpeta `.claude/`, ahora solo bloquea `.claude/settings.local.json` — así los skills compartidos sí viajan en el repo, pero la configuración específica de cada máquina (que ya tuvo un secreto filtrado una vez) se queda local.

## Consolidación del repositorio (2026-07-30)
Sergio trajo su propia carpeta de trabajo (`Flow/`) con documentación mucho más completa de lo que existía en este repo: visión y posicionamiento, oferta y monetización, cliente ideal, canales de contenido, roadmap de 90 días, y una versión de la arquitectura técnica (`06-arquitectura-tecnica.md`) más madura que nuestro `schema.sql` — llegó de forma independiente al mismo modelo de datos (tenants/entities/events + entity_relations + tenant_integrations con pgcrypto), pero con 3 mejoras reales que nosotros no teníamos: tabla `raw_ingestions` (capa Bronze, aterrizaje crudo de datos antes de normalizar), FK compuestas `(tenant_id, id)` que impiden que una relación cruce de un tenant a otro, y `tenant_users.is_admin` para el patrón "NymoFlow como tenant cero".

**Se reestructuró el repo a una sola jerarquía**:
- `README.md` (raíz) — índice general del proyecto, adaptado del `Flow/README.md` de Sergio
- `BITACORA.md` (este archivo) — nuestro log de infraestructura, renombrado desde el README.md anterior
- `docs/` — toda la documentación de estrategia (01-05) y técnica (06-07, guía de referencia, reglas de escritura, taller), movida desde `Flow/`
- `material-comercial/` — los `.html` de brochure/presentación, movidos desde `Flow/`
- `schema.sql` — actualizado para incorporar las 3 mejoras de Sergio (ver nota abajo)
- `inicio Proyecto/` — se conserva el PDF original como snapshot histórico, ya superado por `docs/07-plan-de-trabajo-tecnico.md`

**Se eliminó al traer la carpeta**: el `.git` anidado de Sergio (para no dejar un submódulo accidental), `.DS_Store`, y `Flow/logs/` (logs de sesión de su MCP server, ya estaban en su propio `.gitignore` y no aportan nada al repo).

**Correcciones de contenido para que todo hable de la misma realidad**: `docs/06-arquitectura-tecnica.md` y `docs/07-plan-de-trabajo-tecnico.md` todavía decían `app.nymoflow.co` y una sola base `flow` compartida con n8n — se actualizaron a `app.nymoflow.com` y la separación real `flow`/`nymoflow` que ya está desplegada. El checklist de `07-plan-de-trabajo-tecnico.md` se sincronizó con el estado real (lo que está hecho, marcado; lo que falta, marcado).

**Decisión tomada sobre las 3 mejoras del schema de Sergio**: se actualizaron `schema.sql` y la documentación para reflejarlas como el diseño objetivo, y **se migró la base real del servidor el 2026-07-30** (ver sección de Etapa 05 más abajo) — se esperó a una sesión aparte para revisarlo con cuidado, como estaba planeado.

## Etapa 00 · Cuenta madre — documentada, no verificada
- Gmail del proyecto: `nymo.admin@gmail.com` (según el PDF, ya creada)
- Pendiente confirmar en sesión: 2FA activo y contraseña guardada en Bitwarden compartido

## Etapa 01 · Cuentas de servicio — parcial
- **GitHub**: ✅ hecho (2026-07-30). Organización `NymoFlow` creada bajo la cuenta personal de Daniel (`DannyRojas18`) — se prefirió Organization sobre una cuenta compartida con contraseña única, porque permite que cada persona (Daniel, Sergio) tenga su propio login y ambos sean "Owner" sin depender de una sola contraseña. Repo privado creado: `github.com/NymoFlow/nymoflow`, primer commit subido (`README.md`, `schema.sql`, PDF del plan). `gh` CLI instalado localmente vía Homebrew y autenticado como `DannyRojas18`.
  - ✅ Sergio ya tiene su cuenta de GitHub y fue invitado como **Owner** de la organización `NymoFlow` (2026-07-30)
  - `.gitignore` creado: excluye `.claude/`, `.env`, `.DS_Store` — importante, `.claude/settings.local.json` tenía el token admin de Vaultwarden en texto plano (quedó ahí por un comando `curl` autorizado en sesión), nunca se subió al repo
- **Anthropic Console**: ✅ hecho (2026-07-31). El pago con tarjeta de Sergio no pasaba la autenticación; Daniel lo resolvió con su propia tarjeta. API key generada y guardada en Vaultwarden, tope de gasto mensual configurado en `platform.claude.com`.
- **Twilio**: ✅ hecho — cuenta creada, WhatsApp Sandbox activado, Account SID/Auth Token guardados en Vaultwarden (ver `docs/07-plan-de-trabajo-tecnico.md`)
- Meta/WhatsApp Business API de producción: pendiente, no bloquea el piloto (Sandbox de Twilio ya lo destrabó)

## Etapa 02 · Servidor — ✅ COMPLETA (2026-07-29)
- Proveedor: **Contabo**
- Plan: Cloud VPS 10 NVMe — 4 vCPU, 8GB RAM, 75GB NVMe (specs mínimas del plan: 2 vCPU/4GB — superadas)
- SO: **Ubuntu 24.04 LTS** (recomendado sobre 22.04 del plan original por mayor ventana de soporte; el plan quedó desactualizado en ese punto)
- IP: `161.97.123.182`
- Acceso SSH:
  - Llave dedicada generada en esta máquina: `~/.ssh/nymoflow_server` (ed25519, sin passphrase)
  - Llave pública instalada en el servidor vía `ssh-copy-id` (usando la contraseña root inicial de Contabo, ya invalidada)
  - **Login por contraseña deshabilitado** en el servidor (`/etc/ssh/sshd_config.d/00-nymoflow-hardening.conf`: `PasswordAuthentication no`, `PermitRootLogin prohibit-password`). Verificado que la contraseña root ya no autentica.
  - Backup de la llave privada: pendiente de confirmar que se guardó en Bitwarden compartido (se mostró el contenido en el chat de la sesión del 2026-07-29 para que el usuario la copiara)
  - Respaldo adicional si se pierde el acceso SSH: consola web de Contabo (VNC/serial), entra con el login de la cuenta madre, no depende de la llave

### Pendientes de Etapa 02
- [x] Confirmar que la llave privada quedó guardada — guardada en Vaultwarden (2026-07-29)
- [x] Rotar la contraseña root desde el panel de Contabo — rotada (2026-07-30), reemplaza la que quedó expuesta en el chat
- [ ] Generar y agregar la llave pública de Sergio a `authorized_keys` cuando la tenga, para que tenga acceso SSH propio

## Etapa 03 · Dominio — ✅ COMPLETA (2026-07-29)
- Dominio comprado: **nymoflow.com** (registrador: Hostinger)
- Decisión: `.com` en vez de `.co` — comparado en Porkbun, `.co` resultó ~3x más caro en renovación ($31.20/año vs $11.08/año de `.com`); el plan original recomendaba `.co` pero esa suposición estaba desactualizada
- Estructura: subdominio `app.nymoflow.com` para n8n (siguiendo el patrón del plan original), dejando la raíz `nymoflow.com` libre para una futura landing page
- Registro DNS creado: `A app.nymoflow.com → 161.97.123.182`, TTL 14400
- Propagación verificada (resuelve correcto en DNS local, Google DNS 8.8.8.8, Cloudflare 1.1.1.1)
- Nota: el registro `A @ → 2.57.91.91` (raíz) era la página de parking por defecto de Hostinger — **reemplazado, ver incidente de seguridad abajo**.

### Incidente: `nymoflow.com` marcado como phishing por Google Safe Browsing (2026-07-31)
Chrome mostró "Sitio peligroso" al entrar a `vault.nymoflow.com`. Se investigó con el [Estado del sitio de Navegación segura de Google](https://transparencyreport.google.com/safe-browsing/search): `vault.nymoflow.com` en sí no tenía nada reportado, pero la raíz `nymoflow.com` sí estaba marcada por contenido engañoso. Causa: la IP `2.57.91.91` es la del servicio de parking compartido de Hostinger — reputación contaminada por otros dominios parqueados ahí, no por contenido propio (se verificó el HTML servido, era la plantilla estándar de "Parked Domain" de Hostinger, nada inyectado). Al estar todo bajo el mismo dominio registrable, Chrome extendió la advertencia a los subdominios.

**Corregido**:
- Página propia "Estamos construyendo" (`/opt/flow/landing/index.html`) servida por Caddy en el mismo servidor — saca la raíz de la infraestructura compartida de Hostinger
- `Caddyfile` con bloque nuevo para `nymoflow.com, www.nymoflow.com` (`root * /srv/landing`, `file_server`); `docker-compose.yml` con volumen `./landing:/srv/landing` agregado al servicio `caddy`
- Registro `A @ nymoflow.com` cambiado de `2.57.91.91` → `161.97.123.182`, TTL bajado a 300 (propagación rápida por la urgencia; subir de nuevo a algo como 14400 una vez estable). `www.nymoflow.com` es CNAME a la raíz, no requirió cambio propio.
- Verificado: DNS propagado, certificado Let's Encrypt emitido para ambos, `https://nymoflow.com` responde `200` con la página propia
- **Google Search Console**: propiedad de dominio `nymoflow.com` verificada vía registro TXT (2026-07-31). En "Seguridad y acciones manuales → Problemas de seguridad" aparecían 2 problemas: "Páginas engañosas" (genérico, atado a la página de parking ya reemplazada) y "Posible suplantación de identidad (phishing) en inicios de sesión de usuarios" (sin URLs de muestra — probablemente el login de Vaultwarden en `vault.nymoflow.com`, que replica la UI real de Bitwarden por ser el mismo cliente open-source; no es un intento de suplantación, es software legítimo). Se envió **solicitud de revisión manual** a Google el 2026-07-31 explicando ambos puntos. **✅ Reseña exitosa (2026-08-03)**: Google confirmó que `nymoflow.com` ya no contiene vínculos a sitios o descargas dañinas; las advertencias visibles para los usuarios se quitan en las horas siguientes. Incidente cerrado.

### Pendientes futuros (no bloquean el arranque técnico)
- [ ] Diseñar la página principal de NymoFlow (marketing/landing) — hoy solo hay un placeholder de "construyendo"

## Etapa 04 · Instalar el stack (Docker + n8n + Postgres + Caddy) — ✅ COMPLETA (2026-07-29)
- Docker instalado en el servidor vía script oficial (`get.docker.com`)
- Estructura creada en `/opt/flow/`: `docker-compose.yml`, `.env`, `caddy/Caddyfile`, `postgres-data/`, `n8n-data/`, `caddy-data/`
- Secretos generados y guardados en `/opt/flow/.env` en el servidor (permisos 600, no está en ningún repo/git):
  - `POSTGRES_USER=n8n_flow`
  - `POSTGRES_PASSWORD` — generado con `openssl rand -base64 24`
  - `N8N_ENCRYPTION_KEY` — generado con `openssl rand -hex 32`
  - Respaldado en Vaultwarden (2026-07-29), junto con `ADMIN_TOKEN` y `TENANT_INTEGRATIONS_ENC_KEY` agregados después
- `docker-compose.yml` y `Caddyfile` ajustados al dominio real: `app.nymoflow.com` (no `app.nymoflow.co` del ejemplo original del plan)
- Stack levantado con `docker compose up -d` — los 3 contenedores (`flow-postgres-1`, `flow-n8n-1`, `flow-caddy-1`) corriendo
- **Bug encontrado y resuelto**: n8n arrancaba con `EACCES: permission denied` en `/home/node/.n8n/config` porque el volumen `./n8n-data` quedó con dueño `root` (creado por `mkdir` como root) pero el proceso de n8n corre como usuario `node` (UID 1000) dentro del contenedor. Se corrigió con `chown -R 1000:1000 /opt/flow/n8n-data` y reinicio del contenedor.
- Verificado: `https://app.nymoflow.com` responde `HTTP/2 200` con certificado válido emitido automáticamente por Caddy (Let's Encrypt)
- **Corregido**: `WEBHOOK_URL` migrado a `N8N_WEBHOOK_URL` en `docker-compose.yml`, contenedor recreado, verificado `HTTP/2 200` de nuevo y deprecation desaparecida del log.
- **Decisión tomada sobre el warning de Python 3**: la imagen oficial `n8nio/n8n` es un "Docker Hardened Image" (Alpine) sin gestor de paquetes (`apk` no existe en el contenedor) — no se puede instalar Python 3 en runtime. Instalarlo requeriría un Dockerfile custom multi-stage o cambiar a una imagen no-hardened (baja la seguridad). Se decidió dejar el warning tal cual: es solo informativo, el flujo no usa Python (nodo 8 calcula todo en JS).
- **Verificado end-to-end (2026-07-29)**: cuenta owner creada en `https://app.nymoflow.com/setup` (usuario `nymo.admin@gmail.com`, contraseña generada y guardada en Vaultwarden como "NymoFlow - n8n Owner Account"), encuesta de bienvenida completada, dashboard cargando en `app.nymoflow.com/home/workflows`. No solo responde HTTP 200 — la app funciona de verdad con login real.

## Infraestructura adicional · Vaultwarden (gestor de contraseñas) — ✅ INSTALADO (2026-07-29)
No es una etapa del plan original, pero se agregó como alternativa gratuita/self-hosted a Bitwarden Cloud (que limita orgs compartidas a 2 usuarios en el plan gratis; Vaultwarden no tiene ese límite y no cuesta extra porque corre en el mismo servidor).
- Subdominio: `vault.nymoflow.com` → registro A creado en Hostinger, propagado y verificado
- Contenedor `vaultwarden/server:latest` agregado a `/opt/flow/docker-compose.yml`, mismo stack/red que n8n
- `ADMIN_TOKEN` generado como hash Argon2id (`docker run vaultwarden/server /vaultwarden hash`), guardado en `/opt/flow/.env` con los `$` escapados como `$$` (requerido por la interpolación de variables de Docker Compose)
- Caddy configurado con un segundo site block para `vault.nymoflow.com`, HTTPS verificado (`HTTP/2 200`)
- Datos persistidos en `/opt/flow/vw-data` (dueño `1000:1000`, mismo ajuste de permisos que n8n-data)
- Panel admin en `https://vault.nymoflow.com/admin` (usa el `ADMIN_TOKEN` en texto plano, no el hash, para entrar — Vaultwarden lo valida contra el hash guardado)
- **Cuentas creadas y verificadas (2026-07-29)**: `daniel-rojas@outlook.com` y `sergio.cubillos@outlook.com`, confirmado vía `/admin/users`
- **`SIGNUPS_ALLOWED` desactivado (2026-07-29)**: `docker-compose.yml` actualizado a `"false"`, contenedor recreado, verificado con `docker exec ... printenv SIGNUPS_ALLOWED` → `false`. Registro cerrado.
- **✅ Credenciales respaldadas (2026-07-29)**: Organization creada, Sergio invitado, y los 4 ítems guardados: llave SSH privada, `.env` completo del servidor, ADMIN_TOKEN en texto plano, y el login root de Contabo. Verificado que README/schema.sql nunca tuvieron secretos en texto plano — nada que limpiar del repo.
- **✅ Contraseña root de Contabo rotada (2026-07-30)** — reemplaza la que quedó expuesta en el chat de la sesión del 2026-07-29. Pendiente: confirmar que el ítem en Vaultwarden ya tiene la contraseña nueva.

## Etapa 05 · Base de datos (schema) — ✅ COMPLETA (2026-07-29)
- Schema fuente versionado en `schema.sql` en la raíz del repo (copia del original del PDF + 1 tabla aditiva)
- **Tabla aditiva `entity_relations`**: no estaba en el plan original. Se agregó tras discutir que el modelo debe soportar verticales muy distintas (contabilidad de terceros, ganadería, mayoreo, menudeo) sin tocar el schema por cada una. Guarda relaciones/jerarquías tipadas entre entidades del mismo tenant (`parent_entity_id`, `child_entity_id`, `relation_type`) — cubre casos como "cliente contable → sus cuentas contables", "lote de ganado → animales individuales", "categoría → SKU", sin necesitar una tabla nueva por cada tipo de jerarquía.
- Índices agregados (no estaban en el plan original) sobre `entities.tenant_id`, `events(entity_id, event_date)`, `events.tenant_id`, y ambos lados de `entity_relations` — necesarios para que las agregaciones del nodo 8 del flujo (sumas/promedios por entidad y rango de fechas) sean rápidas.
- **Decisión de arquitectura importante**: la base de datos del negocio se separó de la base operativa de n8n. El plan original ponía todo en una sola base `flow` compartida con las ~115 tablas internas de n8n (workflows, executions, credentials, etc.). Se decidió crear una base nueva, **`nymoflow`**, exclusiva para las 7 tablas del negocio (`tenants`, `entities`, `events`, `conversations`, `tenant_users`, `source_mappings`, `entity_relations`). n8n sigue usando `flow` para sí mismo. Razón: separar el ciclo de vida operativo de n8n (que puede migrar/limpiarse en upgrades) de los datos reales del negocio de los clientes.
- Mismo usuario Postgres (`n8n_flow`, credenciales en `/opt/flow/.env`) es dueño de ambas bases — no se creó un usuario separado por ahora.
- **Importante para la Etapa 07**: el nodo Postgres de n8n para las queries de negocio debe apuntar a la base `nymoflow`, no a `flow`.

### Extensión: integraciones de correo/agenda por cliente (2026-07-29)
Se planteó si el diseño soporta que un cliente (tenant) conecte su propio correo o calendario (Gmail, Google Calendar, Outlook). Es posible sin rediseñar nada — se agregó 1 tabla nueva:
- **`tenant_integrations`**: guarda la conexión OAuth de cada tenant a un servicio externo (`provider`, `account_email`, `access_token`, `refresh_token`, `token_expires_at`, `scopes`, `status`, `connected_by`). **Los tokens deben cifrarse a nivel de aplicación antes de insertarse — hoy la columna es TEXT plano, falta implementar el cifrado cuando se construya esta funcionalidad.**
- El contenido de los correos/citas en sí **no** tiene tabla propia — se reutiliza `events` (`event_type = 'correo_recibido'` / `'cita_agendada'`, con hora/asistentes/remitente en `metadata` JSONB), siguiendo el mismo patrón genérico del resto del schema.
- Pendiente de implementar (no bloquea el piloto actual): el flujo real en n8n que autoriza vía OAuth por tenant, y la rama nueva en el Switch (nodo 5) para intents de correo/agenda.

### Revisión del modelo de datos y correcciones (2026-07-29)
Se generó un artifact con el diagrama ER completo (ver enlace en el chat de esa sesión) y de ahí salieron 4 observaciones. 3 se corrigieron de inmediato, la 4ta ya estaba resuelta:
1. **`source_mappings` sin PK** → corregido: se agregó columna `id UUID PRIMARY KEY DEFAULT gen_random_uuid()`
2. **`events.event_date` sin hora** → corregido de forma aditiva: se agregó columna opcional `event_time TIME`, sin tocar el significado de `event_date` (sigue siendo "el día", usado para las agregaciones por rango de fechas del nodo 8)
3. **Tokens OAuth en texto plano** → corregido: se habilitó la extensión `pgcrypto` en la base `nymoflow`, y `tenant_integrations.access_token`/`refresh_token` pasaron de `TEXT` a `BYTEA` cifrados con `pgp_sym_encrypt`. Llave nueva `TENANT_INTEGRATIONS_ENC_KEY` generada con `openssl rand -hex 32`, guardada en `/opt/flow/.env` (nunca en la base de datos). Roundtrip de cifrado/descifrado probado y verificado.
4. **Separación `nymoflow`/`flow`** → ya estaba resuelto desde que se creó la base (ver arriba), era solo una nota informativa.
- `schema.sql` actualizado para reflejar las 3 correcciones — sigue siendo la fuente de verdad completa del schema.

### Migración de las 3 mejoras de Sergio en la base real (2026-07-30)
Aplicadas en `nymoflow` (servidor), en una sola transacción, verificado antes que las 5 tablas de negocio estuvieran vacías (0 filas) — no había datos reales que pudieran violar las constraints nuevas:
- `CREATE TABLE raw_ingestions` (capa Bronze)
- `ALTER TABLE entities ADD CONSTRAINT entities_tenant_id_id_key UNIQUE (tenant_id, id)`
- `entity_relations`: se reemplazaron las FK simples (`parent_entity_id`/`child_entity_id` → `entities(id)`) por FK compuestas contra `entities(tenant_id, id)` — ahora Postgres rechaza de raíz cualquier relación que cruce de un tenant a otro
- `ALTER TABLE tenant_users ADD COLUMN is_admin BOOLEAN DEFAULT false`
- Backup del schema (`pg_dump --schema-only`) tomado antes de migrar, guardado en `/opt/flow/backups/` en el servidor
- `schema.sql` actualizado: ya no queda ninguna nota de "pendiente de migrar", la base real y el archivo versionado coinciden
- **Nota suelta encontrada y corregida el mismo día (2026-07-30)**: `entity_relations.parent_entity_id` y `child_entity_id` eran nullable en la base real pero `NOT NULL` en `schema.sql`. Se aplicó `ALTER COLUMN ... SET NOT NULL` en ambas (tabla seguía vacía, sin riesgo) — la base real y `schema.sql` ahora coinciden exactamente.

## Etapa 06 · WhatsApp — en progreso (webhook conectado, 2026-08-03)
- Workflow `Piloto - Asesor WhatsApp` creado en n8n con un nodo **Webhook** (POST, path `whatsapp-in`), publicado (Active)
- Sandbox de Twilio configurado: campo "WHEN A MESSAGE COMES IN" apunta a `https://app.nymoflow.com/webhook/whatsapp-in`
- Probado end-to-end: mensaje real enviado por WhatsApp al número del Sandbox (`+14155238886`) llegó correctamente a la ejecución de n8n
- **Nota para el nodo 2 del flujo (Code, extracción de `{from, text}`)**: el payload de Twilio es distinto al de la Graph API de Meta que asume el diseño original en `06-arquitectura-tecnica.md`. Twilio manda form-urlencoded (no JSON anidado), con los campos relevantes en la raíz: `From` (`whatsapp:+573208405708`), `Body` (el texto del mensaje), `WaId` (el número sin el prefijo `whatsapp:`). El nodo Code de extracción hay que armarlo contra este formato, no contra el de Meta — ajustar cuando se llegue a esa parte del flujo.

## Etapa 07 · Credenciales en n8n — ✅ COMPLETA (2026-08-03)
- **Postgres - nymoflow (negocio)**: host `postgres`, base `nymoflow`, usuario `n8n_flow` — conexión probada exitosamente
- **Anthropic API Key**: tipo HTTP Header Auth, header `x-api-key` con la API key de Anthropic. Nota para cuando se arme el nodo HTTP Request que llama a Claude: faltan agregar ahí (no en la credencial) los headers `anthropic-version: 2023-06-01` y `content-type: application/json`

## Etapa 08 · Primer flujo (piloto) — ✅ COMPLETA (2026-08-06)
Armando el workflow `Piloto - Asesor WhatsApp` en n8n, nodo por nodo (ver los 11 nodos del diseño en `06-arquitectura-tecnica.md` sección 9):
- **Nodo 1 (Webhook)**: ver Etapa 06 — ya conectado y publicado
- **Nodo 2 (Code, "Extraer mensaje")**: extrae `from`/`text` del payload de Twilio. Probado con mensaje real: `{ from: "573208405708", text: "Hola, esto es segunda prueba de conexion con n8n" }`. Código:
  ```javascript
  const body = $input.first().json.body;

  return [
    {
      json: {
        from: body.WaId,
        text: (body.Body || '').trim(),
      }
    }
  ];
  ```
  Usa `WaId` (no `From`) porque Twilio ya lo manda sin el prefijo `whatsapp:+` — coincide con el formato en que se va a guardar `tenant_users.phone`.
- **Nodo 3 (Postgres, "Buscar tenant")**: operation `Execute Query`, credencial `Postgres - nymoflow (negocio)`. Trae tenant + reglas de negocio en una sola query, con JOIN a `tenants`, usando `$1` parametrizado (`{{ $json.from }}`) contra SQL injection:
  ```sql
  SELECT tu.id AS user_id, tu.tenant_id, tu.name AS user_name, tu.role, tu.is_admin,
         t.name AS tenant_name, t.vertical, t.business_rules
  FROM tenant_users tu
  JOIN tenants t ON t.id = tu.tenant_id
  WHERE tu.phone = $1
  ```
  Probado con datos reales: devuelve `tenant_name: "Tienda de Prueba"`, `vertical: "retail"`, `business_rules: {"tono": "cercano y directo"}`.
- **Dato de prueba sembrado en la base real (2026-08-03)** para poder probar el flujo de punta a punta — `tenant_users` estaba vacía hasta ahora: tenant **"Tienda de Prueba"** (`vertical: retail`, `whatsapp_phone_id: sandbox-twilio-piloto`), con Daniel (`573208405708`) y Sergio (`573108033416`) como `tenant_users`, rol `dueño`. Es dato de prueba, se puede borrar cuando termine el piloto.
- **Nodo 4 (HTTP Request, "Clasificar intención")**: llama a `POST https://api.anthropic.com/v1/messages` con la credencial `Anthropic API Key` (Header Auth) + header manual `anthropic-version: 2023-06-01`. Modelo `claude-sonnet-5` — decisión deliberada, no el default de Opus, porque toda la sección de costos de `06-arquitectura-tecnica.md` está calculada con precios de Sonnet ($3/$15 por millón). El `system` prompt clasifica el mensaje en `recomendacion_compra | estado | otro` y extrae `entity_name` si el mensaje menciona una entidad, pidiendo respuesta solo JSON. El texto del usuario se referencia desde el nodo 2 con `{{ $('Extraer mensaje').item.json.text }}` (ya que en la cadena `$json` en este punto apunta a la salida del nodo 3). Probado con datos reales: `{"intent": "estado", "entity_name": null}`, 326 tokens de entrada + 19 de salida.
- **Punto abierto detectado probando con un mensaje real** ("¿cómo estuvieron las ventas del mes?"): las 3 categorías de intent (`recomendacion_compra`, `estado`, `otro`) no cubren bien preguntas de tipo reporte/resumen — **resuelto el 2026-08-04/05**, ver nota siguiente.
- **Rediseño (2026-08-04/05, ver `docs/06-arquitectura-tecnica.md` sección 9.1 y `docs/07-plan-de-trabajo-tecnico.md` Paso 8)**: el punto abierto de arriba se resolvió reemplazando la clasificación de 3 categorías fijas por un servicio de razonamiento en Python (Sergio) que clasifica contra un catálogo real (tabla `catalogo_formulas`) y confirma siempre con el cliente antes de ejecutar. **Esto significa que el nodo 4 descrito arriba (llamada directa a Claude con el prompt de 3 categorías) queda obsoleto y se reemplaza, no se reutiliza** — Daniel tiene que reconfigurar ese HTTP Request para que apunte al servicio de razonamiento en vez de a la API de Anthropic directamente. Los nodos 1-3 (arriba) sí quedan intactos.
- **Reasignación (2026-08-06)**: el servicio de razonamiento en Python pasa a ser tarea de **Daniel** (decisión suya) — ya no de Sergio. Reemplaza lo anotado arriba. Pendiente avisarle a Sergio del cambio y coordinar en qué se enfoca ahora (candidato: Paso 9, elegir y validar el caso real del piloto).
- **Paso 1 del rediseño aplicado en la base real (2026-08-06)**: agregadas las tablas `solicitudes_pendientes` y `catalogo_formulas`, y las columnas `tenants.limite_costo_mensual` / `conversations.tipo_tarea` — en una transacción, con backup de schema previo, verificado con `\d` sobre las 4 estructuras. `schema.sql` actualizado, ya no queda ninguna nota de "pendiente de aplicar" en esta parte.
- **Paso 2 del rediseño aplicado (2026-08-06)**: `catalogo_formulas` poblada con 5 fórmulas para `vertical = 'retail'` (la asociación es por vertical, no por `tenant_id` — el catálogo se comparte entre todos los tenants del mismo rubro, es el diseño explícito): `rotacion_inventario` (mapea al ejemplo del "artículo A" de la sección 10 de `06`), `reporte_ventas` (resuelve el hueco detectado con el mensaje real "¿cómo estuvieron las ventas del mes?"), `producto_mas_vendido`, `estado_inventario`, `margen_producto`.
- **Arranque del servicio de razonamiento (2026-08-06)**: código en `servicio-razonamiento/` de este repo (FastAPI, `main.py` con endpoint `/health` — todavía sin la lógica real de clasificación/confirmación/ejecución). Decisiones tomadas:
  - **Mismo repo**, no uno aparte — está fuertemente acoplado al schema y a `06-arquitectura-tecnica.md` sección 9.1, y el equipo ya tiene el flujo de sync funcionando en este repo.
  - **Mismo `docker-compose.yml` del servidor** (no versionado en este repo, solo en `/opt/flow/`) — nuevo servicio `razonamiento`, sin puerto publicado hacia afuera, en la misma red interna de Docker que `postgres`/`n8n`. n8n lo va a llamar por `http://razonamiento:8000/...`.
  - Desplegado por `scp` de la carpeta al servidor + `docker compose up -d --build razonamiento` (mismo patrón manual que la landing page — no hay CI todavía).
  - `ANTHROPIC_API_KEY` agregada al `.env` del servidor (Daniel, valor desde Vaultwarden) — variable nueva, antes solo vivía como credencial dentro de n8n.
  - Verificado: contenedor construido y corriendo (`flow-razonamiento-1`), health check responde `{"status":"ok"}` desde dentro de la red de Docker, `ANTHROPIC_API_KEY` llega bien al contenedor (108 caracteres, prefijo `sk-ant` correcto, sin exponer el valor).
- **Paso 0 + paso 1 implementados (2026-08-06)**: endpoint `POST /procesar` en `main.py`. Recibe `{tenant_id, vertical, user_phone, text}` (lo que le va a mandar el nodo 4 de n8n una vez conectado):
  - **Paso 0**: consulta `solicitudes_pendientes` por `tenant_id` + `user_phone` con `status='pendiente'` — si hay una, responde `{"paso": "esperando_confirmacion", ...}` sin reclasificar (el paso 2, confirmar/ejecutar la respuesta del cliente, todavía no está implementado).
  - **Paso 1**: si no hay pendiente, trae las filas activas de `catalogo_formulas` del vertical y clasifica el mensaje con `claude-haiku-4-5` (el "modelo barato" del diseño) usando **structured outputs** (`output_config.format`, JSON Schema) — así el JSON de vuelta está garantizado por la API, no depende de que el modelo obedezca la instrucción del prompt. Requirió subir la librería `anthropic` de Python de 0.69 (no soporta `output_config`) a `>=0.75` (resolvió a 0.120.2) — bug encontrado y corregido en la sesión.
  - **Probado con datos reales** contra el tenant "Tienda de Prueba": mensaje de ventas → `reporte_ventas` (resuelve el hueco de la sesión anterior); "¿debería comprar el artículo A?" → `rotacion_inventario` con `entity_name: "artículo A"` (coincide con el ejemplo de la sección 10 de `06`); mensaje fuera de catálogo ("diseñar un logo") → `tipo: "nueva"` sin forzar match; solicitud pendiente de prueba → detectada correctamente, no reclasificó. Fila de prueba borrada después.
- **Paso 2 implementado (2026-08-06)**: ciclo completo pregunta → propuesta → confirmación:
  - **Paso 2a** (`proponer_y_confirmar`): guarda la propuesta en `solicitudes_pendientes` (`status='pendiente'`) y responde al cliente. Si es conocida, el texto usa `descripcion_canonica` del catálogo ("Entendí que quieres X, ¿confirmo?"); si es nueva, cita el mensaje original del cliente en vez de parafrasear con otro modelo (evita una llamada extra y es más fiel a lo que pidió). `costo_estimado` para las nuevas queda sin calcular por ahora — marcado como `TODO` en el código, no es parte de este incremento.
  - **Paso 2b** (`resolver_confirmacion`): cuando el paso 0 detecta una solicitud pendiente, un modelo barato (mismo `claude-haiku-4-5`, no comparación de texto) interpreta la respuesta del cliente como `confirma` / `rechaza` / `ambiguo`. Confirma o rechaza → marca `status` y `resolved_at` en `solicitudes_pendientes`. Ambiguo → no cambia el status, le repite la pregunta original.
  - **Probado de punta a punta** contra el tenant de prueba, 3 ciclos completos: conocida con "sí, dale" → confirmada; conocida con "mmm no sé" (ambigua, no perdió el pendiente) → luego "mejor no, gracias" → rechazada; nueva ("diseñar un logo") con "si porfa" → confirmada. Las filas quedaron en `solicitudes_pendientes` como evidencia de la prueba (ya resueltas, no bloquean nada).
- **Paso 3 implementado, parcial (2026-08-06)**: al confirmar una solicitud conocida, ahora ejecuta de verdad — busca la entidad en Silver si la fórmula la necesita, trae eventos, calcula en Gold (código fijo, no IA) y redacta la respuesta final con `claude-sonnet-5` (no el modelo barato — acá sí importa la calidad de redacción). Implementadas: `rotacion_inventario` y `reporte_ventas`. Las otras 3 fórmulas del catálogo (`producto_mas_vendido`, `estado_inventario`, `margen_producto`) devuelven honestamente "todavía no implementada" en vez de inventar números — a propósito, no es un bug.
  - **Migración adicional necesaria**: `solicitudes_pendientes` no guardaba el `entity_name` que ya extraía la clasificación — se agregó la columna (`ALTER TABLE`, aplicada en el servidor) para que el paso 3 pueda buscar la entidad correcta al ejecutar.
  - **Bug encontrado y corregido**: la búsqueda de entidad por nombre fallaba con tildes ("artículo A" del cliente vs "Articulo A" guardado sin tilde) — se activó la extensión `unaccent` de Postgres en la base real y se ajustó la query (`unaccent(name) ILIKE unaccent(%s)`).
  - **Datos de prueba sembrados en Silver**: entidades "Articulo A" (inventario 40) y "Articulo B" (inventario 15) para el tenant de prueba, con eventos de venta — los mismos números que el ejemplo del "artículo A" de la sección 10 de `06` (3 ventas de 1 unidad, inventario 40).
  - **Probado de punta a punta con datos reales**: "¿debería comprar el artículo A?" → confirmó → *"No, por ahora no te conviene comprar más. Tenés 40 unidades en stock y solo se vendieron 3 en los últimos tres meses..."* (coincide con el ejemplo documentado). "¿cómo estuvieron las ventas del mes?" → confirmó → números exactos correctos (4 ventas, 7 unidades, $160.000 — verificado a mano contra los datos sembrados). "¿cuál es mi producto más vendido?" → confirmó → mensaje honesto de fórmula no implementada, sin inventar cifras.
- **Paso 3 completo (2026-08-06)**: las 3 calculadoras Gold que faltaban ya están implementadas — `producto_mas_vendido` (ranking por unidades vendidas, agrupado por entidad, últimos 30 días), `estado_inventario` (lee `attributes.inventario_actual` de la entidad, sin necesitar eventos), `margen_producto` (ingresos de ventas − `attributes.costo_unitario` × unidades vendidas; si el producto no tiene costo unitario registrado, responde honestamente que no puede calcularlo en vez de inventar un número). Se agregó `costo_unitario` a los atributos de los 2 productos de prueba para poder testear.
  - **Probado de punta a punta, los 3 con números verificados a mano contra los datos sembrados**: "¿cuál es mi producto más vendido?" → ranking correcto (Articulo B con 5 unidades primero, Articulo A con más ingresos pero menos unidades como dato extra); "¿cuánto inventario tengo del articulo B?" → 15 unidades; "¿cuál es el margen del articulo A?" → 3 unidades, $150.000 ingresos, $90.000 costos, $60.000 margen — todo exacto.
  - Con esto, las 5 fórmulas del catálogo de retail (`rotacion_inventario`, `reporte_ventas`, `producto_mas_vendido`, `estado_inventario`, `margen_producto`) están completamente implementadas y probadas con datos reales.
- **Servicio de razonamiento completo (2026-08-06)** — cierra el archivo Python del todo:
  - **Solicitudes "nuevas" confirmadas**: por diseño (sección 9.1) no se ejecutan solas — no hay fórmula determinística que aplicar a algo genuinamente nuevo. Quedan documentadas en `solicitudes_pendientes` (ya tenían el mensaje original) para que el equipo las revise manualmente; el mensaje al cliente ahora aclara eso ("lo anoté para que el equipo lo revise directamente contigo") en vez del texto genérico anterior.
  - **Control de gasto por tenant implementado**: antes de ejecutar (conocida o nueva confirmada), revisa `tenants.limite_costo_mensual` contra `SUM(conversations.costo_estimado)` del mes. Si ya se pasó → bloqueo duro, no ejecuta, responde avisando. Si no → ejecuta y agrega un aviso corto a la respuesta cada vez que el consumo cruza un nuevo múltiplo de 20% del límite.
  - **Costo real trackeado por primera vez**: se agregó `AcumuladorCosto`, que suma el uso real (tokens de cada respuesta de Claude) de las 1-3 llamadas que puede hacer una sola interacción (clasificar, interpretar confirmación, redactar), con precios públicos de `claude-haiku-4-5` y `claude-sonnet-5`. El endpoint `/procesar` ahora devuelve `costo_estimado` en cada respuesta — el nodo 11 de n8n (todavía no construido) lo va a persistir en `conversations.costo_estimado`, que es de donde el control de gasto lee el historial. Hasta que ese nodo exista, el control funciona pero siempre ve gasto histórico en $0 (no hay nada raro, simplemente no hay historial todavía).
  - **Probado de punta a punta con datos temporales** (`tenants.limite_costo_mensual` y una fila de `conversations` insertadas a mano, revertidas después): bloqueo duro correcto ("Ya usaste tu plan de este mes ($0.02 de $0.01)"), aviso progresivo correcto (detectó el cruce de banda de 20% y lo agregó a la respuesta). Regresión de un caso normal sin límite también confirmada.
- **Paso 4 completo (2026-08-06)**: nodo 4 de n8n reconfigurado para llamar al servicio en vez de a la API de Claude directamente. Cambios: URL `http://razonamiento:8000/procesar` (red interna de Docker, sin puerto público), `Authentication: None` (la credencial de Anthropic ya no se usa en este nodo), sin headers extra, body JSON armado con `tenant_id`/`vertical`/`business_rules` del nodo 3 ("Buscar tenant") y `user_phone`/`text` del nodo 2 ("Extraer mensaje", referenciado por nombre). **Probado con un mensaje real de WhatsApp al Sandbox**: `paso: propuesta_enviada`, clasificación correcta, `costo_estimado` devuelto. n8n y el servicio de razonamiento ya están conectados de punta a punta.
- **Nodos 10-11 armados (2026-08-06)**: nodo 10 (`Enviar respuesta WhatsApp`) — HTTP Request a `POST https://api.twilio.com/2010-04-01/Accounts/<SID>/Messages.json`, credencial Basic Auth nueva (`Twilio Basic Auth`: user=Account SID, password=Auth Token), body Form-Urlencoded (`From`/`To`/`Body`). Nodo 11 (`Guardar conversación`) — Postgres `Execute Query`, `INSERT INTO conversations` con `tenant_id`/`user_phone`/`question`/`answer`/`costo_estimado` (por ahora `intent`, `entity_id`, `computed_metrics`, `tipo_tarea` quedan `NULL` — el servicio no los devuelve todavía, pendiente menor).
  - **Bug encontrado y corregido**: el nodo 10 daba un error 403 de CloudFront que parecía bloqueo de IP (se investigó comparando `curl` desde el servidor vs. desde una máquina local) — pero la causa real era mucho más simple, el método HTTP del nodo estaba en `GET` en vez de `POST`.
  - **Confirmado con WhatsApp real**: el mensaje de vuelta llegó al chat. Con eso, n8n → servicio de razonamiento → WhatsApp está conectado de punta a punta.
- **Bug de diseño encontrado y corregido probando con WhatsApp real (2026-08-06)**: una `solicitud_pendiente` podía quedar abierta para siempre — si el cliente mandaba un mensaje nuevo sin relación mucho después, el servicio lo interpretaba como respuesta a la pregunta vieja en vez de clasificarlo de cero (pasó en una prueba real: repitió una pregunta de hace 34 minutos). La columna `status` ya tenía `'expirada'` como valor válido en el diseño original pero nunca se implementó la lógica. Se agregó `MINUTOS_EXPIRACION_SOLICITUD = 30` (elegido por el usuario) y `expirar_solicitudes_viejas()`, que corre antes de cada búsqueda de pendiente y marca `'expirada'` cualquier fila de más de 30 minutos. Probado con datos reales (una solicitud sembrada a mano con 40 minutos de antigüedad): quedó marcada `expirada` y el mensaje siguiente se clasificó de cero, como se esperaba.
- **Bug real encontrado y corregido en el nodo 11 (2026-08-06)**: el nodo 10 corre antes que el 11, así que cuando el 11 fallaba el mensaje igual llegaba por WhatsApp (por eso no se notó hasta revisar la tabla) — `conversations` seguía vacía en las pruebas de "artículo A" y "productos más vendidos" aunque el cliente sí recibió la respuesta. Error real: `invalid input syntax for type numeric`, porque el campo "Query Parameters" del nodo Postgres separa por comas de forma literal, y el texto de `respuesta` a veces tiene comas adentro (ej. "¡Listo, confirmado!...") — eso cortaba el texto y corría todos los parámetros de lugar, haciendo que `costo_estimado` recibiera un pedazo de texto en vez de un número. **Corregido**: los parámetros ahora se arman como un solo array de JavaScript (`{{ [a, b, c, d, e] }}`) en vez de 5 expresiones sueltas separadas por comas — así n8n los mapea por posición sin importar qué texto haya adentro de cada valor. **Verificado con WhatsApp real**: las filas quedaron insertadas correctamente, `costo_estimado` como número limpio.
- Con esto, el piloto completo (Paso 8) queda funcionando de punta a punta: WhatsApp → n8n → servicio de razonamiento → cálculo real en Gold → respuesta por WhatsApp → guardado en `conversations`. Falta el paso 6 del Paso 8 (probar formalmente contra el ejemplo documentado del "artículo A", aunque ya se probó informalmente varias veces) y la Etapa 09 (validación con un caso real, no el tenant de prueba).

## Etapa 08 (continuación) · Rediseño de capacidades sin catálogo de ejecutores (2026-08-11)

**Esta sección estaba sin documentar en la BITACORA** — el trabajo ya estaba commiteado (`20737bd`, `b5c8dae`) y documentado en `docs/11` a `docs/15`, pero nunca se resumió acá. Corregido ahora.

- **Qué cambió**: el servicio de razonamiento de Etapa 08 (catálogo fijo `catalogo_formulas`, 5 fórmulas de retail cargadas a mano) se rediseñó para que cada capacidad tenga su propio `plan_ejecucion` (JSON) compuesto por Sonnet la primera vez que se necesita — sin tabla de "ejecutores" ni catálogo cerrado (se probó y descartó esa idea dos veces). Detalle completo: `docs/11-mvp-capacidades-ejecutores.md` (arquitectura), `docs/12-flujos-tecnicos-detallados.md` (flujo nodo por nodo), `docs/13-plan-de-trabajo-mvp.md` (plan), `docs/14-para-daniel.md` (resumen de decisión).
- **Fecha del piloto**: se movió de 2026-08-16 a ~2026-09-11 para dar tiempo a construir esto en vez de solo ampliar las 5 fórmulas fijas.
- **Reasignación**: el servicio de razonamiento en Python vuelve a ser tarea de Sergio para esta parte (código nuevo, local); aplicarlo al servidor real sigue siendo de Daniel (o de quien resuelva acceso SSH primero).
- **Código nuevo**: `servicio-razonamiento/motor_ejecucion.py` (nuevo, reemplaza `ejecutores.py` — eliminado), `main.py` reescrito (`generar_propuesta_capacidad`, `promover_capacidad`), `migraciones/002_capacidades.sql` (rename `catalogo_formulas`→`capacidades`, tablas nuevas `capacidades_propuestas`/`tenant_data_dictionary`).
- **Auditoría con 2 agentes (2026-08-11)** encontró y corrigió 3 problemas reales antes de dar por buena esta fase — el más serio: un plan de ejecución mal formado podía tirar un `KeyError` sin capturar (un 500 real, sin respuesta al cliente). Detalle en `docs/13`.
- **Estado real al cierre de esta sesión**: 24 pruebas automatizadas (16 del motor + 8 de ingesta), todas contra Postgres y Claude **simulados** — nada de esto corrió contra el servidor real, ni por WhatsApp. Es decir: el diseño nuevo (el que de verdad resuelve "capacidad parametrizable" y "reutilización semántica") existe en código, probado en frío, pero **la versión que corrió de verdad contra WhatsApp real sigue siendo la de catálogo fijo cerrada arriba**.

## Etapa 08 (continuación) · Auditoría de arquitectura + 4 correcciones (2026-08-11, misma noche)

Pedido explícito: comparar la arquitectura definida contra lo construido, y "revisar que hace el agente porque se puede devolver loco o quedar en bucle". Resultado completo en `docs/16-revision-arquitectura-mvp.md` (matriz de cumplimiento de 21 puntos, GAP analysis, plan de 4 semanas). Encontró 2 gaps críticos y 2 pendientes ya conocidos, los 4 corregidos en la misma sesión:

1. **Crítico — la aprobación del admin había desaparecido del camino de cliente.** Una capacidad nueva que nacía de un mensaje real se ejecutaba y se promovía a `en_observacion` sin que ningún humano se enterara nunca — `admin_cli.py` solo cubría propuestas de análisis proactivo del admin, no las de cliente. **Corregido**: `migraciones/003_revision_y_permisos.sql` agrega `capacidades.pendiente_notificacion_admin`/`revisado_por`/`revisado_at`; `admin_cli.py listar_nuevas`/`revisar <id> aprobar|rechazar` es el camino nuevo — se sigue respondiendo al cliente al instante (no se sacrificó la latencia), pero ahora queda algo que revisar después.
2. **Riesgo de bucle — el punto que se pidió revisar explícitamente.** Cualquier mensaje nuevo se interpreta primero como respuesta a una confirmación pendiente; si el cliente en realidad ya había cambiado de tema, el sistema lo marcaba "ambiguo" una y otra vez y repetía la misma pregunta hasta que la solicitud expirara sola (30 minutos) — se sentía como que el bot se quedaba pegado. **Corregido**: `main.py` corta el bucle después de `MAX_INTENTOS_AMBIGUOS=2` respuestas ambiguas seguidas — abandona la solicitud vieja y reclasifica el mensaje actual de cero. 3 pruebas dedicadas en `servicio-razonamiento/tests/test_bucle_confirmacion.py`.
3. **Bloqueaba la acción controlada de la Fase 6 — el motor no tenía ninguna operación de escritura.** `motor_ejecucion.py` no sabía escribir nada, solo leer. **Corregido**: nueva operación `"actualizar"` (única de escritura, lista blanca fija de campos — hoy `{"prioridad", "estado"}` — nunca toca otra tabla que no sea `entities.attributes`), con verificación de `capacidades.rol_minimo` contra el rol del usuario antes de ejecutar cualquier `tipo_ejecucion='accion'`.
4. **Bloqueaba lo mismo — decisión de modelado de `pedido` sin resolver.** Estaba mapeado como evento (`tenant_003`) pero la acción de ejemplo (cambiar prioridad) necesita algo con estado mutable. **Corregido**: `laboratorio-tenants/ingesta.py`, `pedido` pasa a `entity_type='pedido'`.
5. **Corrección parcial, no bloqueante**: `/procesar` ahora devuelve `intent`/`entity_id`/`tipo_tarea` a nivel superior de la respuesta (antes solo vivían dentro de `trace`) — para que el nodo 11 de n8n los pueda guardar sin parsear JSON anidado. **Falta la mitad que solo se puede hacer en el servidor**: que Daniel actualice el `INSERT` del nodo 11 para que de verdad guarde esas columnas — sin eso, el golden set de la Fase 6 no tiene con qué medir. Queda como tarea explícita en `docs/13` Fase 3.

**Estado real al cierre**: 45 pruebas automatizadas pasando (33 en `servicio-razonamiento/tests/`, 12 en `laboratorio-tenants/tests/`) — igual que la sección anterior, **ninguna corrió contra Postgres ni Claude reales todavía**. Los 4 puntos de arriba están en código, local, esperando la Fase 2 (validar con infraestructura real) antes de la Fase 3 (servidor real).

## Etapa 09 · Validación real — no iniciada

## Etapa 10 · Bronze/Silver/Gold — 4 bases por capa, aplicado al servidor real (2026-08-28/29)

Diseño (`docs/17`-`22`) y código local (`ingesta.py` separado por capa, migraciones 005-007) ya existían de sesiones anteriores de Sergio, pero nunca habían corrido contra el servidor real — esta sesión (con Daniel, guiado por Claude vía SSH) fue la primera vez. Se armó `docs/23-plan-de-trabajo-bronze-silver-gold.md` para consolidar los 3 checklists sueltos de `docs/17`/`19`/`21` en un solo orden de ejecución antes de arrancar.

**Aplicado y verificado contra el servidor real, en orden**:
- **A1-A2**: las 4 bases (`nymoflow_bronze/silver/gold/core`) creadas; `compartido.tenants` con los 5 tenants — `tienda_prueba` con su `tenant_id` real preservado (`4ef67a3b-431b-4037-bd90-f610e2cb1117`), los 4 dummies con UUID nuevos.
- **A3**: Tienda de Prueba aprovisionada en las 4 bases + sus datos reales migrados desde `nymoflow` (`entities` 2, `events` 5, `tenant_users` 2, `conversations` 6, `solicitudes_pendientes` 23 — conteos exactos verificados contra el origen). `nymoflow` no se borró, sigue de respaldo.
- **A4**: los 4 esquemas dummy (`tenant_002`-`005`) aprovisionados vacíos en las 4 bases.
- **A5**: bucket local con MinIO (`flow-minio-1`, bucket `nymoflow-raw`) — decisión tomada en sesión: se había asumido que ya existía cuenta de Backblaze B2 en uso para backups de Postgres (falso, verificado contra esta misma bitácora — el único backup real es `pg_dump` local); con eso descartado, se optó por MinIO local por ahora, con migración a externo anotada como obligatoria antes del primer cliente real pagado. Consola web accesible en `https://minio.nymoflow.com` (Caddy, registro DNS agregado por Daniel).
- **A6**: `ingesta.py` — `_copiar_a_bucket()` nueva, `aterrizar_en_bronze()` ahora sube el original al bucket antes de insertar en Postgres. 17→18 pruebas automatizadas.
- **A8 (parcial)**: se resolvió un hueco de arquitectura real que `docs/18` no tenía resuelto — el contenedor de n8n no tiene Python, no puede correr `ingesta.py` por CLI como decía el runbook. Se construyó y desplegó `servicio-normalizacion/` (FastAPI, `POST /aterrizar`, mismo patrón que `servicio-razonamiento`). Daniel armó en n8n (guiado paso a paso): credencial OAuth de Google Drive nueva (Google Cloud Console, cliente tipo *Web*, distinto del tipo *Desktop* que ya usaba `autorizar_drive.py`) + primer workflow real: `Google Drive Trigger` (carpeta `tenant_002`, evento "File Updated") → `Google Drive` (Download) → `HTTP Request` a `servicio-normalizacion`. **Corrida real con `ventas.xlsx` (184 kB, 7021 filas)** — quedaron cargadas en `nymoflow_bronze.tenant_002.raw_ingestions`, verificado contra la base. Faltan las ramas de `tenant_003`/`004`/`005` (mismo patrón, `005` con evento "File Created" en vez de "Updated").

**3 bugs reales encontrados y corregidos en el camino** (ninguno era solo de documentación — los tres habrían roto una ejecución real):
1. `docs/18` paso 1/3 usaba `psql -f /opt/flow/archivo.sql` contra `docker exec` — falla siempre, esa ruta no está montada dentro del contenedor. Corregido a redirección por `stdin` (`< archivo`).
2. La migración 006 no tiene `\connect` entre sus 4 secciones (bronze/silver/gold/core) — correrla completa contra una sola base no falla, **crea las 4 capas mezcladas en esa base**, sin ningún error visible. Corregido extrayendo cada sección a un archivo aparte antes de aplicarla.
3. `_aterrizar_crudo()` en `ingesta.py` no pasaba los valores por `_limpiar()` — un `NaN` de pandas (celda vacía en un Excel real) llegaba a `json.dumps()` como el literal Python `NaN`, inválido en JSON; Postgres rechazaba el `INSERT` en la columna `jsonb`. Encontrado recién al probar `ventas.xlsx` real desde n8n (los DataFrames sintéticos de las pruebas nunca tienen huecos). Corregido, redesplegado, revalidado con el mismo archivo real: 7021 filas, 0 con `NaN` literal.

**Estado real al cierre (primera sesión, 2026-08-28)**: Fase A (Ingesta→Bronze) del plan en `docs/23` — A1 a A6 y A9 completos (7/9), A8 parcial (1 de 4 ramas de Drive en n8n), A7 (credenciales Postgres de n8n por base + búsqueda de `tenant_users` en 2 pasos) todavía sin tocar. Fases B (Bronze→Silver) y C (Silver→Gold) siguen sin arrancar en el servidor — el código base de B existe (`servicio-normalizacion/main.py` solo tiene `/aterrizar`, falta el segundo endpoint de normalización a Silver).

## Etapa 10 (continuación) · 3 ramas más de Drive en n8n + facturas PDF (2026-08-29)

**Ramas de Drive completadas**: cada rama de `docs/18` paso 9 quedó con **2 triggers** por tenant (File Updated + File Created, convergiendo en el mismo Download→HTTP Request) — decisión de sesión, con el porqué (riesgo de datos vs. riesgo operativo de "1 workflow por tenant" vs. "1 workflow por cliente") documentado en `docs/17` sección "Quién orquesta" (tarea A11, futura, antes del primer cliente real). Los 4 tenants (`tenant_002` a `tenant_005`) verificados de punta a punta contra el servidor real — `tenant_004` confirmado el 2026-09-03, cierra A8 del todo.

**Bug real encontrado armando `tenant_005`**: `aterrizar_en_bronze()` asumía que todo archivo era `.xlsx`/`.csv` — revienta con un `UnicodeDecodeError` al recibir una factura de compra en PDF (que `tenant_005` sí manda, `facturas_compra/*.pdf`, mismo nivel que sus archivos tabulares en Drive, sin subcarpeta). Esto llevó a una decisión de arquitectura real, no solo un fix:

- Se evaluó (propuesta del usuario) un pipeline tipo RAG completo — chunks, embeddings, `pgvector` — y se descartó **para este caso** después de revisar `docs/taller-pdf-a-tabla.md`: la oferta comercial ya existente pide 8 campos fijos de la factura (número, fecha, NIT, proveedor, subtotal, IVA, total, concepto), no búsqueda semántica. Embeddings queda documentado como camino futuro legítimo (`docs/19` sección 10) para cuando exista un caso real de texto documental abierto (candidato: `notas_agenda.txt` de `tenant_004`, sin parser todavía) — no se construye sin caso real esperando del otro lado.
- Construido en su lugar: Bronze para no-tabulares (`_aterrizar_no_tabular()`, 1 registro de metadata + `sha256` por documento) + extracción de facturas con Claude (`extraer_factura_pdf()`, mismo patrón que `proponer_mapeo()`) + normalización a Silver **reusando el modelo existente** (`entities.entity_type='proveedor'`, `events.event_type='compra'`) — sin tablas nuevas, sin servicio nuevo. Todo en `servicio-normalizacion` `/aterrizar`, que ahora bifurca por extensión.
- Probado con una factura real de `tenant_005`: proveedor y evento de compra correctos, `iva: null` cuando la factura no lo detalla (no inventado). 24/24 pruebas automatizadas (6 nuevas).
- **Gap real encontrado en la misma prueba, anotado no bloqueante** (`docs/23` tarea A13): ni las facturas ni los eventos tabulares deduplican — reprocesar el mismo archivo genera un evento repetido. No es nuevo de esta sesión, se hizo visible acá.

**Infra**: se expuso el puerto de Postgres (`127.0.0.1:5432:5432`, solo loopback del servidor) para que Daniel pueda conectar un cliente gráfico (VS Code, TablePlus) vía túnel SSH — antes Postgres solo era alcanzable entre contenedores. `docker-compose.yml` respaldado antes de tocarlo, los otros 6 servicios no se reiniciaron.

**Estado real al cierre (segunda sesión, 2026-08-29; A8 cerrado del todo el 2026-09-03)**: Fase A — solo falta **A7** (credenciales Postgres de n8n por base + búsqueda de `tenant_users` en 2 pasos). Todo lo demás (A1-A6, A8, A9, A12) completo y verificado; A10, A11, A13 son futuras no bloqueantes, con fecha propia (antes del primer cliente real).

## Etapa 10 (cierre) · A7 — WhatsApp real al 100% en la estructura nueva (2026-09-03/04)

**Corrección de arquitectura, no solo el trabajo previsto para A7**: al armar `Buscar tenant` con `tenant_users` por esquema de cliente (como decía el diseño de `docs/17`/`18` hasta acá), el usuario notó que eso contradice una decisión de negocio ya tomada — un solo número de WhatsApp compartido para todos los clientes, identificando al tenant por el teléfono de **quien escribe**, no por a qué número le escribieron (evita el costo/operación de un número por cliente). Revisando `docs/06` línea 283 se confirmó que **esto ya era el diseño original**, documentado desde antes de todo el rediseño de Bronze/Silver/Gold — se había perdido, no era una decisión nueva. `migraciones/008_tenant_users_compartido.sql` movió `tenant_users` de vuelta a `nymoflow_core.compartido` (aplicada contra el servidor real, con respaldo previo) — `tenant_users` no es dato de negocio sensible, es un directorio de routing, mismo criterio que ya aplicaba a `compartido.tenants`.

**Un paso más allá, a pedido explícito del usuario**: en vez de resolver el mismo problema para `conversations` con SQL armado a mano en un segundo nodo de n8n (sí tiene que seguir por esquema de cliente, a diferencia de `tenant_users` — es dato de negocio real), se movió el guardado de la conversación a `servicio-razonamiento` (`guardar_conversacion()`/`conectar_core()`, mismo patrón de `SET search_path` validado que ya usa `ingesta.py::conectar_tenant()`). El nodo "Guardar conversación" se eliminó del workflow de n8n — queda con un solo nodo Postgres (`Buscar tenant`). Guardado best-effort: si falla, se loguea pero no bloquea la respuesta al cliente. 4 pruebas nuevas (37/37 en el servicio).

**Hallazgo grande, no relacionado con A7 pero destapado al redesplegar `servicio-razonamiento`**: fue la primera vez que el código del rediseño de capacidades del 2026-08-11 (`plan_ejecucion`, `motor_ejecucion.py`, todo lo migrado a `migraciones/002`/`003`) corría contra el servidor real — **esas dos migraciones nunca se habían aplicado**, a pesar de estar en "Próximos pasos sugeridos" de esta misma bitácora desde el 11 de agosto. `capacidades`/`capacidades_propuestas`/`tenant_data_dictionary` no existían en `nymoflow`, y `solicitudes_pendientes.capacidad_id` tampoco — el servidor seguía corriendo, sin que nadie lo supiera, la versión de código **previa** al rediseño (por eso el piloto "funcionaba" hasta ahora: nunca había tocado el código nuevo). El primer mensaje real después del redeploy reventó con `UndefinedColumn: capacidad_id`. Aplicadas ambas migraciones ahora (respaldo completo de `nymoflow` antes, ambas en su propia transacción con verificación interna, sin tocar ninguna fila existente) — verificado con 2 preguntas reales por WhatsApp ("¿debería comprar más del artículo A?", "resumen de ventas del último período") dando las mismas respuestas ya documentadas en `docs/15`.

**Estado real al cierre (2026-09-04)**: Fase A completa — A1-A9 y A12, todo hecho y verificado contra el servidor real. A10/A11/A13 quedan como tareas futuras, no bloqueantes, con fecha propia (antes del primer cliente real pagado). Arranca Fase B (Bronze→Silver).

## Etapa 11 · Fase B arranca — B1/B2 cerrados, con `/normalizar` probado contra la API real de Claude por primera vez (2026-09-04)

**B1**: `migraciones/007` (`tenant_data_dictionary`/`indicadores`) aplicada contra el servidor real, mismo bug de "sin `\connect` entre secciones" que ya se había encontrado en la 006 — corregido con el mismo método (extraer cada sección).

**B2**: segundo endpoint de `servicio-normalizacion`, `/normalizar` — descarga el archivo del bucket (`_descargar_de_bucket()`, nueva, lo inverso de `_copiar_a_bucket()`), resuelve el mapeo con Claude y normaliza a Silver. Esto fue la **primera vez que `proponer_mapeo()` corrió contra la API real** (`docs/13` Fase 5 ya lo marcaba pendiente desde hace semanas — solo tenía prueba de la parte pura). Encontró 3 bugs reales, uno detrás de otro, cada uno solo visible con la API real:

1. El schema JSON de `columnas` era un objeto de claves libres (`{"type": "object"}`) — Anthropic rechaza el schema completo, no soporta esa forma en salida estructurada. Se probó `additionalProperties` tipado (`{"type": "string"}`, válido en JSON Schema estándar) — también rechazado, Anthropic hoy solo acepta `additionalProperties: false`. Solución real: `columnas` se pide como lista de `{campo_canonico, columna_origen}` (schema totalmente cerrado) y se convierte a dict en Python después de recibir la respuesta — el resto del código (`validar_mapeo_estructura`, `normalizar_entidades/eventos`, `MAPEOS_REFERENCIA`) no se entera del cambio.
2. `max_tokens=1024` se quedaba corto con el formato nuevo (más verboso) — la respuesta se cortaba a mitad de un string JSON. Subido a 4096.
3. `normalizar_a_silver()` necesita `tenant_data_dictionary` sin condición para cualquier archivo tipo entidad — la migración 007 asumía que los 4 tenants dummy "no la necesitan todavía" (eso era cierto para `indicadores`, no para esta). Creada para los 4.

Probado de punta a punta con `tenant_003/inventario.csv` real (60 filas): mapeo propuesto por Claude razonable (`entity_type='producto'`, atributos `ubicacion`/`cantidad_disponible`), 60 entidades correctas en Silver, diccionario actualizado en Core con `status='sugerido'`. 26/26 pruebas automatizadas (2 nuevas: descarga del bucket, conversión de columnas con el cliente de Anthropic mockeado).

**Hallazgo real sin resolver, anotado (`docs/23` tarea B14)**: en el camino se probó también `tenant_002/productos.xlsx` — tiene 2 hojas a propósito (dato de laboratorio realista: Hoja1 son notas sueltas, el catálogo real está en Hoja2, ver `laboratorio-tenants/README.md`). `pd.read_excel()` sin `sheet_name` siempre lee la primera — Claude propuso un mapeo razonable para datos que no eran el catálogo, y `entities.name` NULL rompió el `INSERT` (nada quedó a medias, la transacción no comitió). Necesita diseño real (¿cómo decide el sistema qué hoja usar? ¿se le muestran todas a Claude?) — no se resuelve hoy.

## Reparto de trabajo (actualizado 2026-08-06)
El 2026-07-31 Daniel había confirmado que cubría hasta el Paso 6-7 y dejaba todo el Paso 8 en adelante a cargo de Sergio. Para el 2026-08-03 Daniel ya había avanzado nodos 1-4 y se reservó los nodos 10-11. El 2026-08-04 se rediseñó el Paso 8 (las 3 categorías fijas de intención se reemplazan por el servicio de razonamiento en Python — ver `docs/06-arquitectura-tecnica.md` sección 9.1) sin cambiar quién hacía qué: Sergio seguía a cargo de construir ese servicio.

**El 2026-08-06 eso cambió**: Daniel tomó el servicio de razonamiento completo él mismo (catálogo de fórmulas, clasificación, confirmación, control de gasto, las 5 fórmulas de retail) y lo terminó, además de nodos 1-4 y 10-11 — todo el Paso 8. Sergio no construyó nada de esa pieza. Esto quedó registrado en `docs/07-plan-de-trabajo-tecnico.md` con la nota "pendiente avisarle a Sergio del cambio" — **verificado en sesión que Sergio ya lo sabe** (revisado con él el código completo de `servicio-razonamiento/main.py`), pero la conversación directa con Daniel sobre por qué se dio el cambio y qué hace Sergio de aquí en adelante sigue sin darse. Frente abierto: Etapa 09 (validación real) no tiene quién la esté trabajando activamente.

**El 2026-08-11 el frente de Sergio quedó definido de hecho, aunque la conversación directa con Daniel arriba mencionada sigue sin darse**: el rediseño de capacidades (sección de Etapa 08 más arriba) y la auditoría de arquitectura con sus 4 correcciones son trabajo de Sergio, todo local, sin tocar el servidor. Lo que queda explícitamente para Daniel (o para quien resuelva acceso SSH propio primero) es Fase 3 en adelante de `docs/13-plan-de-trabajo-mvp.md`: aplicar migraciones 002 y 003, desplegar el código nuevo, actualizar el nodo 11 de n8n, y validar contra WhatsApp real — incluida la verificación explícita de que el corte de bucle de confirmaciones ambiguas se comporta bien con Claude real, no solo simulado.

---

## Notas de seguridad
- Nunca commitear contraseñas, llaves privadas ni tokens a este repo. Este README solo referencia dónde están guardados (Bitwarden), nunca su contenido.
- Si en algún momento se pega una credencial real en el chat con Claude, tratarla como comprometida y rotarla, aunque ya no se use activamente.

## Próximos pasos sugeridos
1. **Sergio y Daniel**: hablar directamente sobre la reasignación del 2026-08-06 y confirmar la nueva fecha del piloto (~2026-09-11, ver `docs/13`) — la nota de `docs/14-para-daniel.md` sigue pendiente de conversación en vivo, no solo lectura.
2. **Fase 2** (`docs/13`): validar el código de capacidades del 2026-08-11 (incluidas las 4 correcciones de la auditoría) contra Postgres y Claude reales, en local — es lo que sigue antes de tocar el servidor.
3. ~~**Fase 3 en adelante, Daniel**: aplicar migraciones 002 y 003, desplegar, actualizar nodo 11 de n8n (`trace`/`intent`/`entity_id`/`tipo_tarea`), y validar con WhatsApp real~~ — **hecho el 2026-09-03/04** (ver Etapa 10 cierre). Pendiente real que queda de este punto: la verificación explícita del corte de bucle de confirmaciones ambiguas contra Claude real (la lógica tiene pruebas offline desde el 2026-08-11, pero nunca se provocó a propósito con WhatsApp real).
4. **Etapa 09 — Validación real**: elegir un caso propio o de un contacto cercano y correr el flujo completo con datos reales, antes de ofrecerlo a un cliente pago.
5. Pendientes sueltos de antes, todavía sin cerrar: llave SSH propia de Sergio, confirmar 2FA en el Gmail del proyecto.
