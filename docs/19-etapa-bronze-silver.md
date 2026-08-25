# Etapa: procesamiento Bronze → Silver

> ⚠️ **EN REVISIÓN (2026-08-25)** — este documento asume la arquitectura de 4 bases de datos por capa, descartada en el reset de `docs/17`. Se reescribe cuando se retome esta etapa, después de cerrar `docs/17`/`18` (ingesta → Raw). No usar como referencia hasta esa actualización.
>
> Documento interno. No usar este lenguaje frente al cliente — ver `reglas-de-escritura.md`.
>
> Alcance: **solo** cómo se procesa un dato que ya aterrizó en Bronze (`docs/17`) hasta que queda escrito en Silver — herramienta, dónde corre, quién lo dispara, cuándo, manejo de errores y seguridad de esta transición específica. Lo que pasa después (Silver → Gold, el perfil del cliente, capacidades) es la siguiente etapa, aparte — `docs/21`.

## 1. Principio — un servicio, no un proceso por cliente

Mismo patrón que ya usa `servicio-razonamiento/` (`docs/06` sección 9): n8n dispara, un servicio Python hace el trabajo real. El cliente se identifica **por parámetro en cada petición** (`tenant_id`/`slug`), nunca por tener una instancia/proceso dedicado corriendo para él. Varios clientes procesando datos "al mismo tiempo" es concurrencia normal de un servicio, no varios agentes ni varios procesos separados.

## 2. Herramienta, dónde, quién, cuándo

| Pieza | Herramienta | Dónde corre | Quién lo dispara | Cuándo |
|---|---|---|---|---|
| Normalización Bronze→Silver | Servicio Python nuevo, `servicio-normalizacion/` (evolución de `ingesta.py`, mismo patrón FastAPI que `servicio-razonamiento`) | Contenedor Docker propio, mismo servidor y red interna, sin puerto público — igual que `flow-razonamiento-1` | n8n, nodo "HTTP Request", justo después de subir el archivo a B2 (`docs/17`/`18`) | Por evento, cada vez que llega un dato nuevo |

**Por qué un servicio aparte y no meterlo en `servicio-razonamiento`**: perfiles de carga distintos. Razonamiento necesita responder rápido — el cliente está esperando por WhatsApp. Normalización puede tardar más procesando un archivo grande; si se traba, no debe afectar la velocidad de respuesta al cliente.

## 3. El detalle de cada paso, dentro de `servicio-normalizacion`

Por cada archivo/dato nuevo que le llega de n8n:

1. Aterriza en Bronze (ya cubierto en `docs/17`).
2. Limpieza/filtrado — código fijo; agente (Claude) solo la primera vez que ve una fuente nueva, para proponer qué campos importan (mismo patrón que `proponer_mapeo`, ya construido).
3. Reglas de negocio — código fijo, lee `tenants.business_rules` (`nymoflow_core.compartido.tenants`).
4. ¿Entidad nueva o ya existe con otro nombre? — agente, solo cuando hay una entidad candidata sin match exacto.
5. Escribe en Silver, en el esquema del cliente correspondiente.

Termina ahí — lo que pasa con ese dato nuevo en Silver (recalcular Gold, actualizar el perfil del cliente) es responsabilidad de la siguiente etapa (`docs/21`), no de este servicio.

## 4. Manejo de errores

| Dónde puede fallar | Qué pasa | Por qué es seguro |
|---|---|---|
| Subir a B2 (`docs/18` paso 6) | **Siempre primero B2, después Postgres** — no al revés. Ruta determinística por archivo, así un reintento no duplica. | Si Postgres falla después, el archivo ya está a salvo en B2 — se reintenta solo el `INSERT`, nunca se pierde el original. Si B2 falla, no se escribió nada en ningún lado — n8n marca la ejecución como fallida y el archivo se reintenta en el siguiente sondeo. |
| Normalización (parseo, o falla la llamada a Claude) | La fila de Bronze queda `processed=false` (ya existe) + columna nueva `error_mensaje TEXT` con el motivo | Nunca se descarta en silencio — queda visible para reprocesar, a mano o en el siguiente intento automático |

## 5. Monitoreo — sin agregar herramienta nueva

- n8n ya trae historial de ejecuciones fallidas, nativo — primera fuente de verdad, no hace falta Grafana/Datadog a este tamaño.
- `servicio-normalizacion` loguea a stdout, revisable con `docker logs` — mismo hábito que ya usan hoy.
- Alerta simple: un workflow de n8n, una vez al día, revisa ejecuciones fallidas y le manda un WhatsApp al número admin — mismo mecanismo que ya usa el control de gasto por tenant (`docs/06` sección 7.3), no un canal nuevo.

## 6. Seguridad

- **`servicio-normalizacion` necesita su propio rol de Postgres**, con permisos acotados solo a los esquemas que le tocan (bronze y silver de cada cliente) — no reutilizar `n8n_flow` (dueño de todo).
- **Validar el `slug` recibido contra `compartido.tenants` antes de escribir** — defensa en profundidad para que un bug de n8n nunca pueda escribirle al esquema de un cliente equivocado.
- Credenciales (B2, OAuth de Drive) siguen el patrón ya establecido: `.env` del servidor + Vaultwarden, nunca en el repo.

## 7. Qué falta para cerrar esta etapa

- [ ] Crear `servicio-normalizacion/` (esqueleto FastAPI + Dockerfile, mismo patrón que `servicio-razonamiento/`) y envolver ahí la lógica que ya existe en `ingesta.py`
- [ ] Agregar `error_mensaje TEXT` a `raw_ingestions`
- [ ] Rol de Postgres propio para `servicio-normalizacion`
- [ ] Validación de `slug` contra `compartido.tenants` antes de cada escritura

## Siguiente etapa (aparte, ya bocetada pero no al mismo nivel de esta)

Silver → Gold (capacidades, ya construido en `docs/11`-`13`) y el perfil del cliente (`perfil_observaciones`, nuevo) — `docs/21-etapa-silver-gold.md` / `docs/22-runbook-silver-gold-daniel.md`.
