# Etapa: Silver → Gold y el perfil del cliente

> Documento interno. No usar este lenguaje frente al cliente — ver `reglas-de-escritura.md`.
>
> **Siguiente etapa, no la actual** — depende de que `docs/19-etapa-bronze-silver.md` esté cerrada primero (un dato tiene que poder llegar a Silver antes de que tenga sentido construir lo de acá). Este documento queda bocetado con el mismo nivel de detalle para no perder el diseño, pero no se empieza a construir hasta cerrar Bronze→Silver.

## 1. Silver se ramifica en dos, no una

```
Silver → ┬→ Gold                                   (números — responde preguntas de negocio)
         └→ core.<cliente>.perfil_observaciones    (patrones — entiende al cliente)
```

Las dos ramas arrancan del mismo lugar (Silver, ya normalizado) pero tienen destino y propósito distintos: Gold responde "¿debería comprar más?" directo al cliente; el perfil responde "¿qué tipo de negocio es este, qué le serviría?" puertas adentro, y alimenta la propuesta proactiva de capacidades.

## 2. Herramienta, dónde, quién, cuándo

| Pieza | Herramienta | Dónde corre | Quién lo dispara | Cuándo |
|---|---|---|---|---|
| Disparador Silver→Gold | Endpoint nuevo `POST /recalcular` **dentro de** `servicio-razonamiento` (reutiliza `motor_ejecucion.py`, no se reescribe) | Contenedor `flow-razonamiento-1`, ya existe | El servicio de normalización (`docs/19`), apenas termina de escribir en Silver | Inmediato, por evento — nunca cron |
| Agente que escribe `perfil_observaciones` | Endpoint nuevo `POST /perfil/analizar` en `servicio-razonamiento` (reutiliza la conexión a Claude que ya está ahí) | Mismo contenedor | n8n, "Schedule Trigger" | Una vez al día, por cliente |
| Propuesta proactiva de capacidades | Mismo endpoint de arriba, encadenado — usa `generar_propuesta_capacidad` (ya existe) con el perfil confirmado como contexto | Mismo contenedor | El propio endpoint de perfil, si hay observaciones confirmadas nuevas | Justo después de actualizar el perfil, mismo disparo diario |

**Por qué dentro de `servicio-razonamiento` y no en `servicio-normalizacion`**: ya tiene `motor_ejecucion.py` y la conexión a Claude con contexto de negocio — no se duplica eso en el servicio nuevo de `docs/19`.

## 3. Silver → Gold — el mecanismo ya es "capacidad" (`docs/11`-`docs/13`)

No es un concepto nuevo — es exactamente lo que ya está construido y probado (45 pruebas, `BITACORA.md`):

- `capacidades.plan_ejecucion` — la fórmula/receta, interpretada por `motor_ejecucion.py`.
- `capacidades.parametros_schema` — dónde van los parámetros (rango de fechas, período) para que la misma capacidad sirva distintas preguntas sin quemar valores fijos. **Diseñado pero no validado de verdad en código todavía** (`docs/16` hallazgo B.6) — sigue pendiente, no bloqueante.
- Dos orígenes: **manual** (un desarrollador la carga directo) y **propuesta por agente** — reactiva (ya existe, `generar_propuesta_capacidad` cuando el cliente pregunta algo nuevo) o proactiva (nueva, tabla de la sección 2).

**Dónde vive**: `nymoflow_core.compartido`, junto a `catalogo_formulas` — se comparte entre todos los tenants del mismo rubro, mismo criterio que el catálogo de fórmulas (`docs/17` sección 4).

**Orquestación**: `POST /recalcular` recibe `{tenant_id, entity_id, event_type}`, busca qué capacidades activas de ese rubro dependen de ese tipo de dato, las recalcula con `motor_ejecucion.py`, y escribe el resultado en `nymoflow_gold.<cliente>`. Nunca recalcula todo el negocio del cliente por un dato suelto — solo lo que depende de lo que cambió.

## 4. El proceso hermano: entender al cliente (`perfil_observaciones`)

Información por cliente, nunca compartida entre tenants — a diferencia de `capacidades`/`catalogo_formulas`. Vive en `nymoflow_core.<cliente>`, vecino de `source_mappings`.

```sql
CREATE TABLE perfil_observaciones (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  observacion JSONB NOT NULL,        -- ej. {"tipo":"patron_ventas","detalle":"vende más los fines de semana"}
  origen TEXT NOT NULL,              -- 'agente' | 'manual'
  confianza NUMERIC,
  status TEXT NOT NULL DEFAULT 'propuesta',  -- 'propuesta' | 'confirmada' | 'descartada'
  created_at TIMESTAMPTZ DEFAULT now()
);
```

**Cómo se llena**: `POST /perfil/analizar`, disparado una vez al día por tenant vía n8n. Junta un resumen de entidades/eventos recientes de Silver + lo que ya está `confirmada` en `perfil_observaciones`, se lo manda a Claude, guarda la respuesta como fila nueva con `status='propuesta'`. No necesita ser instantáneo como Gold — una vez al día alcanza y es mucho más barato que por evento.

**Append-only, no un perfil que se sobreescribe**: si el agente actualizara un único registro cada día, un error de un día borra silenciosamente lo que estaba bien el día anterior. Mismo mecanismo ya probado en este sistema para `capacidades_propuestas`/`solicitudes_pendientes` (`docs/16`). "El perfil actual" es, en cualquier momento, la suma de lo que está `confirmada`.

## 5. Estructura completa de `nymoflow_core`

**`compartido`** (entre todos los clientes, no solo del mismo rubro):
- `tenants` — registro de todos los clientes
- `tenant_users` — directorio de quién puede escribir y de qué cliente es cada uno (movido acá 2026-09-03, `migraciones/008` — un solo número de WhatsApp compartido para todos los clientes, se identifica el tenant por el teléfono de quien escribe; no es dato de negocio sensible, es routing, mismo criterio que `tenants`)
- `capacidades` / `catalogo_formulas` — fórmulas por rubro
- `capacidades_propuestas` — propuestas pendientes de revisión

**`<cliente>`** (uno por cliente, nunca cruzado):
- `tenant_integrations`, `source_mappings`, `tenant_data_dictionary`, `conversations`, `solicitudes_pendientes` (ya existentes, `docs/17`) — estas sí son específicas de cada cliente (credenciales de sus integraciones, su propio historial de conversación), a diferencia de `tenant_users`
- `perfil_observaciones` — quién es el cliente, alimentado por agente, con revisión (sección 4)

## 6. Manejo de errores, monitoreo y seguridad

| Dónde puede fallar | Qué pasa |
|---|---|
| Silver→Gold (`/recalcular`, fire-and-forget) | `nymoflow_gold.<cliente>` guarda `actualizado_at` en cada fila; un chequeo diario (n8n) compara contra la última escritura en Silver — si Gold quedó más viejo de lo esperado, se detecta sin depender de que alguien pregunte primero |
| Perfil / propuesta proactiva | Si falla, se reintenta al día siguiente — menor riesgo, no es lo que responde al cliente en el momento |

Monitoreo y seguridad: mismo criterio que `docs/19` secciones 5-6 (historial de n8n + logs por `docker logs`, alerta diaria vía WhatsApp admin, credenciales en `.env`/Vaultwarden) — no se repite el diseño acá, se reutiliza el mismo.

## 7. Qué falta para cerrar esta etapa

- [ ] Migrar `capacidades`/`capacidades_propuestas`/`catalogo_formulas` a `nymoflow_core.compartido`
- [ ] Endpoint `POST /recalcular` en `servicio-razonamiento` — necesita coordinación con quien trabaje `docs/11`-`13`, toca `motor_ejecucion.py` directo
- [ ] Endpoint `POST /perfil/analizar` en `servicio-razonamiento`, + tabla `perfil_observaciones` por cliente
- [ ] Implementar de verdad `parametros_schema` (hoy decorativo, `docs/16` B.6)
- [ ] Workflow de n8n con "Schedule Trigger" diario que llame a `/perfil/analizar` por cada tenant activo
- [ ] Columna `actualizado_at` en las tablas de `nymoflow_gold.<cliente>` + chequeo diario de frescura
