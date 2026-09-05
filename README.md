# NymoFlow

NymoFlow es una linea de negocio de SystecNova enfocada en productividad, automatizacion e inteligencia aplicada al trabajo real.

No nace para vender "clases de IA".

Nace para resolver una promesa mucho mas clara:

**ayudar a personas y empresas a hacer en 4 horas lo que hoy les toma 8, reduciendo tareas manuales, errores y retrabajo.**

## Idea central

El producto no debe depender de una tecnologia puntual como ChatGPT, Claude, n8n o MCP.

La tecnologia cambia.

El dolor del cliente no:

- perder tiempo en tareas repetitivas
- copiar y pegar informacion entre sistemas
- organizar facturas, contratos, correos y Excel
- depender de una persona para procesos operativos
- tardar horas en analisis, reportes o documentacion

Por eso la marca correcta es una marca de resultado, no de herramienta.

`NymoFlow` funciona porque habla de flujo, continuidad, automatizacion y orden operacional.

## Que vende realmente

NymoFlow no vende "IA".

Vende cuatro resultados:

1. Recuperacion de tiempo.
2. Estandarizacion de procesos.
3. Disminucion de errores manuales.
4. Capacidad de escalar sin contratar mas personas de inmediato.

## Tesis de negocio

El mejor dinero no esta en perseguir vistas ni en producir contenido todos los dias.

El dinero principal esta en:

- diagnosticos pagados
- implementaciones cerradas
- talleres grupales
- consultoria especializada

Las redes sociales solo son un canal de adquisicion y confianza.

## Documentos del proyecto

Este README es el único índice de documentación estratégica — no hay otro archivo con esa lista, para no duplicar. El progreso real de infraestructura (día a día, verificado) vive aparte, en [`BITACORA.md`](./BITACORA.md).

**Estrategia y ejecución**
- [docs/01-vision-y-posicionamiento.md](./docs/01-vision-y-posicionamiento.md)
- [docs/02-oferta-y-monetizacion.md](./docs/02-oferta-y-monetizacion.md)
- [docs/03-cliente-ideal-y-casos.md](./docs/03-cliente-ideal-y-casos.md)
- [docs/04-canales-y-contenido.md](./docs/04-canales-y-contenido.md)
- [docs/05-roadmap-90-dias.md](./docs/05-roadmap-90-dias.md)

**Técnico** (interno, no usar este lenguaje frente al cliente — ver `docs/reglas-de-escritura.md`)
- [docs/06-arquitectura-tecnica.md](./docs/06-arquitectura-tecnica.md) — la arquitectura completa: capas, modelo de datos, módulos, infraestructura, costos, instalación
- [docs/07-plan-de-trabajo-tecnico.md](./docs/07-plan-de-trabajo-tecnico.md) — checklist de arranque para Daniel y Sergio
- [docs/08-casos-de-uso.md](./docs/08-casos-de-uso.md) — librería de casos reales mapeados contra la arquitectura
- [docs/09-casos-de-uso-en-produccion.md](./docs/09-casos-de-uso-en-produccion.md) — casos de uso ya corriendo o en piloto, con puntos de IA identificados
- [docs/10-arquitectura-objetivo-multiagente.md](./docs/10-arquitectura-objetivo-multiagente.md) — visión a 5 años: qué es NymoFlow, principios del producto, arquitectura objetivo (dispatcher + agentes de dominio, memoria, planeación, consumo), huecos de documentación — no bloquea el piloto, ver relación con `07` al final del documento
- [docs/11-mvp-capacidades-ejecutores.md](./docs/11-mvp-capacidades-ejecutores.md) — arquitectura final del MVP: capacidades con plan de ejecución propio (sin catálogo de ejecutores), GAP analysis, modelo de conocimiento del tenant
- [docs/12-flujos-tecnicos-detallados.md](./docs/12-flujos-tecnicos-detallados.md) — los 7 escenarios del piloto nodo por nodo, función por función, con estado honesto de qué está probado y qué no
- [docs/13-plan-de-trabajo-mvp.md](./docs/13-plan-de-trabajo-mvp.md) — plan de trabajo por fases hacia el piloto (~2026-09-11)
- [docs/14-para-daniel.md](./docs/14-para-daniel.md) — resumen del rediseño de capacidades para decisión de Daniel
- [docs/15-runbook-servidor-daniel.md](./docs/15-runbook-servidor-daniel.md) — pasos literales para aplicar el rediseño al servidor real
- [docs/16-revision-arquitectura-mvp.md](./docs/16-revision-arquitectura-mvp.md) — auditoría: arquitectura definida vs. lo construido y probado — matriz de cumplimiento, GAP analysis, plan de 4 semanas
- [docs/17-etapa-ingesta-capa-bronze.md](./docs/17-etapa-ingesta-capa-bronze.md) — arquitectura de la Etapa 1 (Ingesta→Bronze): 4 bases de datos por capa (bronze/silver/gold/core), esquema por cliente dentro de cada una, archivos vs. APIs, sin IA en esta etapa
- [docs/18-runbook-capa-bronze-daniel.md](./docs/18-runbook-capa-bronze-daniel.md) — pasos técnicos literales para construir lo de `docs/17`: las 4 bases, esquema del cliente de prueba, mover sus datos, bucket local con MinIO (decisión 2026-08-26, con plan de migrar a externo antes del primer cliente real)
- [docs/19-etapa-bronze-silver.md](./docs/19-etapa-bronze-silver.md) / [docs/20-runbook-bronze-silver-daniel.md](./docs/20-runbook-bronze-silver-daniel.md) — procesamiento Bronze→Silver sobre las 4 bases por capa (`docs/17`): normalización, reglas de negocio e indicadores
- [docs/21-etapa-silver-gold.md](./docs/21-etapa-silver-gold.md) / [docs/22-runbook-silver-gold-daniel.md](./docs/22-runbook-silver-gold-daniel.md) — Silver→Gold vía capacidades (`docs/11`), el perfil del cliente (identidad, objetivos, patrones) y cómo se llena Gold con procedencia
- [docs/23-plan-de-trabajo-bronze-silver-gold.md](./docs/23-plan-de-trabajo-bronze-silver-gold.md) — consolida los checklists de `docs/17`/`19`/`21` en un solo orden de ejecución: qué depende de qué, quién (Sergio/Daniel), y el próximo paso concreto
- [docs/24-laboratorio-datos-reales-y-reglas.md](./docs/24-laboratorio-datos-reales-y-reglas.md) — los 5 tenants dummy pasaron a datos públicos reales (UCI, Northwind, Hotel Booking), biblias por tenant, reglas de Silver por tenant, y capacidades semilla (migración 009)
- [schema.sql](./schema.sql) — schema Postgres ejecutable, debe mantenerse igual a la sección 3 de `06-arquitectura-tecnica.md`
- [BITACORA.md](./BITACORA.md) — log real de lo ejecutado en el servidor, sesión por sesión, con lo que sí quedó corriendo y lo que sigue pendiente

**Referencia y material comercial**
- [docs/guia-referencia.md](./docs/guia-referencia.md) — FAQ, objeciones, respuestas listas para el cliente
- [docs/reglas-de-escritura.md](./docs/reglas-de-escritura.md) — cómo escribir para redes y materiales de cliente
- [docs/taller-pdf-a-tabla.md](./docs/taller-pdf-a-tabla.md) — guion completo del primer taller
- [material-comercial/NymoFlow.html](./material-comercial/NymoFlow.html) y `material-comercial/presentacion-contactos.html` — brochure y presentación, ya con el logo y texto en NymoFlow. Para tener el PDF: abrir el `.html` en Chrome → Ctrl+P
- [inicio Proyecto/NymoFlow — Plan de arranque técnico.pdf](./inicio%20Proyecto/NymoFlow%20%E2%80%94%20Plan%20de%20arranque%20t%C3%A9cnico.pdf) — snapshot histórico del plan (2026-07-27), superado por `docs/07-plan-de-trabajo-tecnico.md`. Se conserva como referencia de cómo arrancó el proyecto, no como fuente de verdad.

## Principio rector

Cada oferta, pieza de contenido o servicio debe pasar este filtro:

**Esto reduce trabajo manual y aumenta valor economico para el cliente de forma medible?**

Si la respuesta es no, no entra en NymoFlow.
