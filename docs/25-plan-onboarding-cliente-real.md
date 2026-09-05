# Plan de onboarding de cliente real — usando 5 tenants ficticios como banco de pruebas

> **Estado**: sesión 2026-09-04/05, aprobado por Sergio. Este documento
> reemplaza cualquier idea suelta anterior sobre "hacer subagentes cliente".
> La próxima sesión debe leer este doc primero.

## La idea

Cuando llegue un cliente real nuevo, NymoFlow debe correr un proceso estándar:

```
Entrevista guiada (docs/25 = este doc, secciones A y B)
       │
       ▼
Perfil del cliente (base de conocimientos → 4 tablas Postgres)
       │
       ▼
Implementación en capas (datos que se piden, reglas Silver, capacidades Gold)
       │
       ▼
Cliente empieza a hacer preguntas por WhatsApp y se responden solas
```

Los **5 tenants ficticios** existen para pulir este proceso antes de que
llegue un cliente real. Cada uno se recorre de punta a punta, se encuentran
huecos de la arquitectura, se corrigen.

## Qué tabla llena cada parte de la entrevista

Cuatro tablas de la arquitectura ya existente (no hay tablas nuevas):

| Sección de la entrevista | Tabla destino | Base |
|---|---|---|
| A. Identidad básica (nombre, giro, ciudad, WhatsApp) | `compartido.tenants` | `nymoflow_core` |
| B. Perfil (quién es, qué quiere, objetivos, patrones) | `<slug>.perfil_observaciones` | `nymoflow_core` |
| C. Datos que trae (archivos, columnas, formatos) | `<slug>.tenant_data_dictionary` | `nymoflow_core` |
| D. Qué va a preguntar por WhatsApp | `<slug>.capacidades` | `nymoflow_core` |

## Plan de trabajo (10 pasos, secuencial)

Se ejecuta un paso a la vez, se aprueba, se sigue. Un tenant no arranca hasta
que el anterior cierra.

### Transversal (una sola vez, en este orden)

- **T1. Plan de archivos por tenant** — ✅ ya escrito en
  `laboratorio-tenants/datos_fuente/PLAN_ARCHIVOS_POR_TENANT.md`. Aprobado
  por Sergio 2026-09-05. Lista qué archivos (PDF facturas, EML correos,
  TXT WhatsApp, JPG fotos, XLSX nóminas, PDF extractos) va a tener cada
  tenant para parecerse a una empresa real.
- **T2. Guía de entrevista** — escribir las secciones A/B/C/D de este mismo
  doc con las preguntas concretas. **Pendiente**.
- **T3. Subagente entrevistador** — `.claude/agents/entrevistador_onboarding.md`
  que usa T2 para entrevistar a un cliente-agente y produce el diccionario.
  **Pendiente**.
- **T4. Plantilla del diccionario del cliente** — el formato del resultado
  legible: `diccionario_cliente_<slug>.md`. **Pendiente**.

### Por cada tenant (5 iteraciones, en orden 1 → 5)

Cada iteración cubre 6 puntos A-F:

- **A. Generar/bajar los archivos que dice T1 para ese tenant** (facturas
  PDF, extractos, WhatsApps, correos, fotos, nómina)
- **B. Subir la carpeta del tenant a Drive** (crear si no existe — tenant_001
  todavía no la tiene)
- **C. Crear o actualizar el subagente cliente** (`.claude/agents/cliente_tenant_00X.md`)
- **D. Correr la entrevista simulada** — Flow (nosotros) entrevista al
  cliente-agente usando el entrevistador de T3
- **E. Producir el diccionario del cliente** (`diccionario_cliente_<slug>.md`)
- **F. Si la entrevista revela reglas/capacidades nuevas, actualizar**
  `servicio-normalizacion/reglas_negocio/<slug>.py` y
  `migraciones/010_capacidades_tenants_dummy.sql`

### Cierre

- **Z.** Doc con **lecciones aprendidas y limitaciones de la arquitectura**
  descubiertas al recorrer los 5 tenants.

## Estado al cierre de la sesión 2026-09-04/05

**Ya hecho antes de este plan** (arranque de sesión):
- 4 tenants con datos reales bajados (UCI, Northwind, Hotel Booking) —
  subidos a Drive (17 archivos verificados por API)
- Biblias por tenant (`laboratorio-tenants/tenant_00X/BIBLIA.md`) — 4
- Reglas de Silver + catálogo + runner (`servicio-normalizacion/reglas_negocio/`)
- Migración 010 (capacidades semilla dummies, renumerada de 009 el
  2026-09-05 al mergear con Daniel) escrita
- Doc/24 (para Daniel) escrito
- Merge conflict de README.md resuelto

**Hecho de este plan**:
- ✅ T1 — plan de archivos aprobado
- ✅ Subagente cliente_tenant_001 (Sonia Pardo)
- ✅ Subagente cliente_tenant_002 (Ana María Restrepo)

**Pendiente** (retomar en próxima sesión):
- ⏳ T2, T3, T4 (los 3 pendientes transversales)
- ⏳ Ciclo A-F para los 5 tenants (ninguno cerrado con datos ricos + entrevista + diccionario)
- ⏳ Subagentes cliente_tenant_003, 004, 005
- ⏳ Cierre Z

**El próximo paso concreto**: ejecutar **T2** (escribir secciones A/B/C/D de
la entrevista en este mismo doc), sin arrancar T3 hasta cerrar T2, sin
arrancar el ciclo de tenant_001 hasta cerrar T2-T4.

## Reglas de método para la próxima sesión

- **Paso a paso**: cada pieza chica se aprueba antes de la siguiente
  (memoria `feedback_trabajar_paso_a_paso.md`)
- **Del final al principio**: primero preguntas del cliente, después
  indicadores, después reglas Silver, después Bronze (memoria
  `feedback_metodo_final_al_principio.md`)
- **UN solo WhatsApp para todos los tenants**: identificación por
  `tenant_users.phone` (memoria
  `project_whatsapp_unico_identifica_por_telefono.md`)
- **BITACORA es la verdad de lo desplegado**; los docs son diseño
  (memoria `feedback_verify_bitacora_before_build_claims.md`)
