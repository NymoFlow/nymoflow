# NymoFlow — Guía de Referencia

> Este documento responde las preguntas frecuentes del negocio, del cliente y de operación. No es un plan — es una hoja de consulta rápida.

---

## ¿Por qué esta IA y no la otra?

Esta es la pregunta que más hacen los clientes. La respuesta correcta **nunca menciona la herramienta**:

> "Usamos la que mejor resuelve tu problema. Lo que importa es que esto que te llevaba 3 horas ahora tarda 4 minutos."

Si insisten técnicamente, la explicación honesta es:

| Herramienta | Cuándo la usamos |
|---|---|
| **Claude** | Documentos, análisis, redacción, razonamiento complejo |
| **ChatGPT** | Cuando el cliente ya lo usa o necesita integraciones GPT |
| **n8n** | Flujos de automatización — el hub central de la mayoría de proyectos |
| **Make** | Integraciones simples, más visual, curva baja |
| **Gemini** | Clientes que viven en Google Workspace |
| **Python** | Cuando n8n/Make no alcanzan: procesamiento masivo de archivos, lógica compleja |

**Regla:** no hay una IA mejor que otra en absoluto. Hay una herramienta más adecuada para cada caso.

---

## ¿Gratis o de pago? ¿Qué me asegura más?

### Para validar y aprender: empieza gratis

- n8n self-hosted: gratis, corre en tu computador o en un VPS barato
- Claude free: suficiente para demos y pruebas
- Make free tier: 1.000 operaciones/mes, suficiente para pruebas
- Google Colab: Python gratis en la nube

### Para proyectos con clientes: pago

Razones:
- Más estable (sin límites de uso que te corten en medio de una demo)
- Más profesional
- El costo es mínimo vs lo que cobras al cliente

Costos reales verificados (VPS, Claude API, n8n, WhatsApp) están en `06-arquitectura-tecnica.md` sección 7.2 — con 2-3 clientes activos el total operativo es de unos $24-27 USD/mes. Con un solo diagnóstico pago ya se cubre el mes.

---

## ¿IDE nativo o VS Code?

**VS Code** para todo el trabajo de construcción.

Extensiones útiles:
- Python (Microsoft)
- REST Client — para probar APIs sin salir del editor
- GitLens — si usas control de versiones
- Markdown Preview — para ver tus documentos

**Cuándo usas cada interfaz:**

| Contexto | Herramienta |
|---|---|
| Construyes el flujo o script | VS Code |
| Demo con el cliente | Interfaz de n8n / Claude / Make — nunca el IDE |
| Presentación comercial | Solo muestras el input y el output |

El cliente nunca ve código. Ve el resultado.

---

## ¿Qué diferencia un taller de una consultoría?

| Tipo | Tú haces | El cliente recibe | Precio | ¿Escala? |
|---|---|---|---|---|
| **Taller** | Enseñas el cómo | Aprende a implementarlo él | $60K–$80K/persona | Sí — grupos |
| **Diagnóstico** | Analizas su situación | Mapa de oportunidades + propuesta | $300K–$800K | Solo como filtro |
| **Proyecto** | Construyes e implementas | El flujo funcionando y documentado | $1M–$15M | No directo |
| **Retainer** | Mantienes y mejoras | Continuidad y soporte | $500K–$2M/mes | Poco |

### ¿Cuándo conviene cada uno?

- **Taller primero** cuando quieres escalar: una tarde de trabajo = múltiples ingresos
- **Proyecto** cuando el cliente tiene presupuesto y quiere el resultado sin aprender
- **Diagnóstico** siempre antes de proponer un proyecto grande — filtra y valida

---

## ¿Cómo cobro si es para varias personas, no solo una?

### Taller (formato educativo)
Precio por persona. Grupo mínimo: 6. Grupo máximo recomendado: 15.
- 8 personas × $70K = $560.000 COP por 2.5 horas de trabajo

### Proyecto para una empresa (varios usuarios)
**Precio fijo por alcance, no por número de usuarios.**

5 personas o 50 personas que usarán el sistema = mismo precio base.
Lo que sube el precio es:
- La complejidad del proceso a automatizar
- El número de integraciones
- El tiempo de entrega exigido
- El nivel de personalización

### Si construyes algo que muchos usan de forma recurrente
Considera retainer mensual: ellos pagan por acceso, mantenimiento y mejoras continuas.

---

## Preguntas frecuentes del cliente — respuestas listas

**"¿Esto no lo puede hacer mi equipo de sistemas?"**
> "Pueden aprenderlo, claro. Pero mientras aprenden, el proceso sigue siendo manual. Nosotros entregamos el resultado funcionando en 1–2 semanas."

**"¿Y si la IA se equivoca?"**
> "Por eso el flujo incluye revisión humana en los pasos críticos. La IA hace el trabajo repetitivo — el criterio sigue siendo tuyo."

**"¿Cuánto tiempo toma implementarlo?"**
> "Un proceso simple: 3–5 días hábiles. Uno más complejo con integraciones: 2–3 semanas. Siempre con cronograma claro antes de empezar."

**"¿Qué pasa si necesito cambiarlo después?"**
> "Está documentado y puedes ajustarlo. Si quieres soporte continuo, tenemos un plan de acompañamiento mensual."

**"¿Es seguro poner datos de mi empresa en una IA?"**
> "Buena pregunta. Usamos configuraciones que no almacenan datos sensibles. Para empresas con requisitos estrictos, hacemos la implementación en su propio entorno."

**"¿Se puede hacer para todo mi equipo?"**
> "Sí. El precio del proyecto es por alcance, no por número de usuarios. Lo que aumenta el costo es la complejidad, no el tamaño del equipo."

**"¿Por qué n8n y no Zapier?"**
> "Zapier cobra por cada acción automatizada — si tu negocio crece, el costo se dispara. n8n lo podemos montar en tu propio servidor por una fracción del precio, sin límites de uso."

**"¿Por qué Claude y no ChatGPT?"**
> "Ambos funcionan bien. Para análisis de documentos y respuestas en español, Claude es más preciso. Si ya tienes suscripción a ChatGPT, también lo podemos usar — el resultado final es similar."

**"¿No es mejor usar algo que ya conozco como Excel o Power Automate?"**
> "Power Automate es bueno para flujos dentro de Microsoft. Lo podemos integrar si ya lo usan. La diferencia es que nosotros le agregamos la capa de inteligencia — que el sistema no solo mueva archivos sino que entienda lo que hay adentro."

**"¿Qué pasa si la herramienta deja de funcionar o cierra?"**
> "Usamos herramientas open source (n8n) o con APIs estables (Claude, Google). Si algo cambia, lo migramos. Por eso el soporte mensual existe — para que tú no tengas que preocuparte por eso."

**"¿Puedo ver el código de lo que construyeron?"**
> "Sí. Todo es tuyo. Además dejamos documentación básica para que otro técnico pueda entenderlo si fuera necesario."

---

## Objeciones más comunes — cómo manejarlas

| Objeción | Respuesta |
|---|---|
| "Está muy caro" | "¿Cuánto vale el tiempo que recuperarías? Si son 5 horas a la semana, en un mes ya lo amortizaste." |
| "Déjame pensarlo" | "Perfecto. ¿Agendamos el diagnóstico para la próxima semana? Así tienes información concreta para decidir." |
| "No entiendo bien cómo funciona" | "Lo entenderás cuando lo veas funcionando. Por eso el diagnóstico incluye una demo en vivo con tus propios datos." |
| "Ya tenemos software para eso" | "Podemos trabajar con el software que ya tienen. La automatización se conecta a lo que ya usan, no lo reemplaza." |
| "¿Tienes casos de clientes similares?" | "Te muestro un caso concreto en el diagnóstico. También puedo mostrarte una demo en vivo ahora mismo." |

---

## Lo que nunca debes hacer

- Vender tecnología antes de entender el dolor del cliente
- Cobrar por hora en proyectos (cobra por entregable)
- Empezar un proyecto sin el 50% adelantado
- Regalar el diagnóstico (es tu filtro — si no pagan el diagnóstico, no pagarán el proyecto)
- Explicar el "cómo funciona la IA" en el contenido de redes — eso va en el taller
- Mezclar SystecNova (UNAL/equipos) con NymoFlow en redes sociales
- Abrir más de 2 redes al mismo tiempo al inicio
