# Taller 1 — "De PDF a tabla en minutos"

> Duración: 2.5 horas | Precio: $70.000 COP/persona | Mínimo: 6 personas | Máximo: 15

---

## Para quién es este taller

- Contadores y auxiliares contables
- Asistentes administrativos
- Coordinadores de compras o cartera
- Dueños de negocio que procesan facturas de proveedores
- Cualquiera que abra PDFs y copie datos a Excel como parte de su trabajo semanal

**El dolor exacto que resuelve:** dedicar 1–3 horas por semana a abrir facturas, copiar NIT, fecha, valor y proveedor a una hoja de Excel, limpiar errores, y hacer el mismo proceso otra vez la semana siguiente.

---

## Caso real que usarás en el taller

### La situación
Una empresa pequeña recibe 15–30 facturas PDF por semana de sus proveedores. Un empleado las descarga del correo, abre cada una, copia los datos a una hoja de Excel, renombra el archivo y archiva en carpeta. Tarda ~2.5 horas semanales. Son 10 horas al mes, 120 horas al año.

### El antes (lo que tú demuestras en vivo)
1. Descargar el PDF del correo
2. Abrirlo para leer NIT, fecha, número, valor
3. Copiar manualmente a la hoja Excel
4. Renombrar el archivo: `Factura_Proveedor_Fecha.pdf`
5. Mover a carpeta correcta
6. Repetir × 20 facturas

**Tiempo demostrado:** 3 minutos por factura × 20 = 60 minutos

### El después (lo que el taller enseña a construir)
1. Asistente lee todos los PDFs de la carpeta
2. Extrae NIT, fecha, número, total, proveedor
3. Genera tabla Excel consolidada
4. Renombra y archiva automáticamente

**Tiempo real:** 90 segundos para el mismo lote de 20 facturas

---

## Estructura del taller — minuto a minuto

### Bloque 1 — Contexto (20 min)
- Bienvenida y presentación
- Pregunta al grupo: ¿Cuánto tiempo dedican a procesar documentos a mano?
- Demo en vivo del antes: mostrar el proceso manual de 1 factura (3 minutos)
- Demo del después: correr el flujo con 5 facturas de ejemplo (30 segundos)
- Reacción del grupo — "¿Esto lo puedo usar yo?"

### Bloque 2 — Cómo funciona (30 min)
- Explicación sin código: "Le das instrucciones al asistente como se las darías a una persona"
- Mostrar la herramienta que se usará (Claude o ChatGPT según el grupo)
- Demostrar extracción de 1 factura en tiempo real con el grupo viendo
- Responder preguntas de concepto

### Bloque 3 — Práctica guiada (60 min)
- Cada participante trae 3–5 facturas propias (se les pide antes del taller)
- Paso a paso: subir PDF → dar instrucción → ver resultado
- Construir juntos la instrucción que extrae los campos que necesitan
- Ajustar según el tipo de facturas de cada uno

### Bloque 4 — Automatización del flujo (20 min)
- Mostrar cómo conectar esto a una carpeta de Google Drive o correo
- Opción sin código (Make): "cuando llega correo con adjunto → extrae → guarda en Sheets"
- No entrar en tecnicismos — mostrar el resultado visual

### Bloque 5 — Cierre y próximos pasos (20 min)
- Resumen de lo que aprendieron
- Qué pueden hacer solos desde hoy
- Cuándo necesitan ayuda (y cuándo contactarlos)
- Presentar los otros servicios de NymoFlow brevemente
- Preguntas finales

---

## Materiales que necesitas preparar

### Antes del taller
- [ ] 10–15 facturas PDF de ejemplo (puedes usar las tuyas anonimizadas o generar ficticias)
- [ ] Hoja de Google Sheets preparada para mostrar el output
- [ ] Flujo básico creado en Make o n8n (para la demo del bloque 4)
- [ ] Instrucción probada en Claude/ChatGPT que extrae los campos correctamente
- [ ] Formulario de inscripción con cobro anticipado

### Mensaje previo a los participantes
> "Para el taller necesitas: laptop con acceso a internet, cuenta gratuita de Claude.ai o ChatGPT, y 3–5 facturas PDF de tu trabajo (puedes tachar datos sensibles si quieres). Nos vemos el [fecha] a las [hora]."

---

## La instrucción clave para el taller

Esta es la instrucción base que enseñas al grupo a construir:

```
Analiza esta factura PDF y extrae la siguiente información en formato tabla:
- Número de factura
- Fecha de emisión
- NIT del proveedor
- Nombre del proveedor
- Valor subtotal
- IVA
- Valor total
- Concepto o descripción del servicio

Devuelve solo la tabla, sin texto adicional.
```

Los participantes aprenden a ajustar esta instrucción según sus propios campos necesarios.

---

## Cómo mostrar el ROI al grupo

Al final del taller, muestra este cálculo en pantalla:

| | Sin automatización | Con NymoFlow |
|---|---|---|
| Facturas por semana | 20 | 20 |
| Tiempo por factura | 3 min | — |
| Tiempo total | 60 min | 90 seg |
| Horas al mes | ~4 hrs | ~6 min |
| Horas al año | ~48 hrs | ~1 hr |

**Pregunta al grupo:** "¿Cuánto vale una hora de tu tiempo?"

---

## Objeciones comunes en el taller

**"¿Y si la factura es un imagen, no texto?"**
> "Para imágenes escaneadas usamos una herramienta adicional que reconoce el texto primero. Es un paso extra que puedo mostrarles."

**"¿Esto es seguro? ¿No estoy subiendo datos de mis clientes?"**
> "Buena pregunta. Para datos sensibles podemos usar la API de forma que los datos no se almacenen. Lo vemos en el nivel de consultoría."

**"¿Funciona con facturas electrónicas XML?"**
> "Sí, y de hecho es más fácil — el XML ya viene estructurado. Lo vemos en el bloque 3."

**"¿Y si cambia el formato de la factura?"**
> "La instrucción se ajusta en 2 minutos. Eso es lo que aprenden hoy."

---

## Cómo promover este taller

**Mensaje para WhatsApp / LinkedIn:**
> "¿Tu equipo abre facturas PDF y copia datos a Excel cada semana? Tengo un taller de 2.5 horas donde aprenden a procesar 20 facturas en 90 segundos con IA. $70.000 por persona. Grupos de 6 a 15 personas. ¿Te interesa agendar una fecha?"

**Gancho para video (30 seg):**
> "Esto que te toma 1 hora... lo hice en 90 segundos. Te muestro cómo en el taller."
> [Grabar pantalla: tirar 10 PDFs en carpeta → mostrar tabla generada]

---

## Qué ofrecer al final del taller

A quienes muestren interés en ir más allá:

1. **Diagnóstico NymoFlow** ($300K–$500K): revisamos su proceso completo y diseñamos el flujo
2. **NymoFlow Profesional** ($1M–$2.5M): implementamos el flujo conectado a su correo, Drive y Sheets
3. **Próximo taller** ("Pregúntale a tus datos") — descuento de $10K para quienes vengan del taller 1
