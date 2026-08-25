# Runbook — Silver → Gold y perfil del cliente (para quien tenga acceso SSH)

> ⚠️ **EN REVISIÓN (2026-08-25)** — asume la arquitectura de 4 bases descartada en `docs/17`. Se reescribe cuando se retome esta etapa.
>
> Complementa `docs/21-etapa-silver-gold.md`. **Siguiente etapa, no la actual** — depende de que `docs/20-runbook-bronze-silver-daniel.md` esté aplicado primero.

---

## Paso 1 — Si `docs/18` paso 3 ya corrió antes de esta actualización

`migraciones/006_aprovisionar_tienda_prueba.sql` incluye `perfil_observaciones` (`docs/21` sección 4). Si ya se aplicó una versión anterior de ese archivo, correr solo la parte nueva contra `nymoflow_core`:

```sql
CREATE TABLE tienda_prueba.perfil_observaciones (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  observacion JSONB NOT NULL,
  origen TEXT NOT NULL,
  confianza NUMERIC,
  status TEXT NOT NULL DEFAULT 'propuesta',
  created_at TIMESTAMPTZ DEFAULT now()
);
```

**Verificar**: `\d tienda_prueba.perfil_observaciones` en `nymoflow_core`.

---

## Paso 2 — Mover `capacidades` y afines a `nymoflow_core.compartido`

Si la migración 002 (`docs/16`) ya corrió en este servidor (existen `capacidades`, `capacidades_propuestas`, `tenant_data_dictionary`) o si todavía es `catalogo_formulas` (diseño anterior), mover lo que exista de verdad:

```sql
-- Conectado a nymoflow_core:
ALTER TABLE capacidades SET SCHEMA compartido;              -- o catalogo_formulas si migración 002 no corrió
ALTER TABLE capacidades_propuestas SET SCHEMA compartido;   -- si existe
ALTER TABLE tenant_data_dictionary SET SCHEMA compartido;   -- si existe
```

**Verificar**: `\dt compartido.*` debe listar las tablas movidas junto a `tenants`.

---

## Paso 3 — Disparador incremental Silver → Gold

Cuando el servicio de `docs/20` termina de escribir eventos nuevos para una entidad, necesita avisarle a `motor_ejecucion.py` (o a quien lo reemplace) qué capacidades recalcular — filtrando por qué `entity_type`/`event_type` usa cada capacidad activa de ese rubro.

**No es un comando de servidor** — es la pieza de código nueva más importante de esta etapa, y depende de la decisión pendiente de `docs/21` sección 3 (cómo cambia `motor_ejecucion.py` al pasar de "calcular al vuelo" a "mantener actualizado"). Bloqueante: resolver esto con el equipo de `docs/11`-`docs/13` antes de escribir código acá.

---

## Paso 4 — Validar `parametros_schema` de verdad

Hoy existe la columna pero nada la valida (`docs/16` B.6) — el vocabulario real es una constante fija en Python (`PERIODOS_VALIDOS`). Tarea de código: que la clasificación de una pregunta extraiga los parámetros según lo que declare `parametros_schema` de la capacidad que matcheó, no contra una constante fija.

---

## Paso 5 — Columna de frescura en Gold

```sql
-- Por cada tabla que se cree en nymoflow_gold.tienda_prueba:
ALTER TABLE <tabla_de_capacidad> ADD COLUMN actualizado_at TIMESTAMPTZ DEFAULT now();
```

Un workflow de n8n, una vez al día, compara esta columna contra la última escritura en Silver para esa entidad — si Gold quedó más viejo de lo esperado, alerta al admin por WhatsApp (mismo mecanismo del control de gasto, `docs/06` sección 7.3).

---

## Si algo falla en cualquier paso

El paso 2 es el único con SQL real y reversible. Los pasos 1, 3-5 son desarrollo o dependen de una decisión de equipo — si algo no cuadra con lo que ya existe en `servicio-razonamiento/`, pausar y revisar contra `docs/12-flujos-tecnicos-detallados.md` antes de improvisar una solución distinta a la ya documentada ahí.
