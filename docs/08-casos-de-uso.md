# Casos de uso

> Librería de casos reales o hipotéticos, cada uno mapeado contra la arquitectura de `06-arquitectura-tecnica.md`. Sirve para validar que la arquitectura aguanta casos nuevos sin inventar nada — y como banco de ejemplos para vender.

Plantilla: contexto → lo que pide → cómo queda resuelto → módulos activados → insumos necesarios → herramientas posibles → flujo → preguntas de dimensionamiento pendientes.

---

## Caso 1 — Tienda de productos eléctricos

**Contexto**: negocio que vende productos eléctricos. Los clientes piden cotizaciones por WhatsApp con lenguaje impreciso (piden "una tapita para una toma" sin saber que se llama tapa ciega). El dueño cotiza, y cuando confirman el pago tiene que organizar los pedidos.

**Lo que pide**:
- Que el sistema entienda pedidos con lenguaje impreciso y los relacione con el producto correcto.
- Una pantalla (no solo WhatsApp) donde ver los pedidos activos.
- Poder marcar un pedido como urgente desde WhatsApp y que se mueva arriba en la pantalla.
- Ir actualizando el estado de los pedidos a medida que se alistan.
- Que todo esto se conecte con inventario y facturas de venta.

**Cómo queda resuelto**:
- El catálogo de productos guarda alias además del nombre oficial ("tapita para toma" → tapa ciega). El clasificador de intención busca el producto más probable y pregunta si hay ambigüedad, en vez de adivinar.
- Un pedido es una entidad que avanza por estados como eventos: cotizado → pagado → en alistamiento → listo → entregado. El estado actual es el último evento de esa entidad.
- "Este es urgente" desde WhatsApp actualiza esa entidad directamente — la pantalla lee del mismo lugar, se refleja casi al instante.
- Al confirmar un pedido, se descuenta inventario automáticamente porque el pedido ya sabe qué productos y cuántas unidades lleva. La factura, si aplica, queda relacionada al mismo pedido.

**Módulos activados**: Asesor reactivo (cotizar) + Captura en vivo (pantalla de pedidos).

**Insumos necesarios**: catálogo de productos con alias/sinónimos, inventario inicial, plantilla de factura si aplica.

**Herramientas posibles**: n8n, Claude (interpretación de lenguaje + cotización), Postgres, una página web simple para la pantalla de pedidos, WhatsApp Cloud API.

**Flujo**: cliente escribe con lenguaje impreciso → clasificación + matching de producto → cotización automática → pago confirmado (evento) → aparece en la pantalla → dueño reordena/actualiza por WhatsApp → al completarse, descuenta inventario y genera el evento de factura.

**Preguntas de dimensionamiento pendientes**:
1. ¿Catálogo de productos ya existe (Excel, sistema) o hay que construirlo desde cero, incluyendo alias?
2. ¿Cómo llevan el inventario hoy?
3. ¿Ya facturan electrónicamente (Siigo/Alegra) o es manual?
4. ¿Solo el dueño ve la pantalla, o también bodega/ventas al mismo tiempo?
5. ¿Cómo confirman que un cliente pagó — a mano o algo automático?
6. ¿Volumen aproximado de cotizaciones/pedidos al día?

---

## Caso 2 — Prestamista con web app propia

**Contexto**: presta dinero y ya tiene una web app hecha a la medida donde lleva quién le debe, quién pagó y las fechas. No quiere depender de estar siempre conectado a esa app para actualizarla o consultarla.

**Lo que pide**:
- Actualizar quién pagó sin tener que entrar al sistema — que se pueda hacer desde donde sea.
- Consultar el estado en cualquier lugar cuando no está en la oficina.
- Activar o desactivar alertas a las personas que deben y no han pagado.
- Recordatorios de fechas.
- Que sea fácil de administrar.

**Cómo queda resuelto**: mismo patrón de Asesor reactivo + Alertas proactivas ya definido para este vertical — la diferencia real de este caso no es de módulo, es de **integración**: aquí no se construye el registro de préstamos desde cero, ya existe en su web app. El WhatsApp tiene que leer y escribir sobre esos mismos datos, no llevar un registro paralelo que se puede desincronizar de lo que ve en su app. Eso solo funciona si su web app permite conectarse (API, o acceso a su base de datos) — es la primera pregunta a resolver, y define si esto es un conector directo (reutilizable, mismo patrón que Siigo/Alegra) o si hay que rediseñar cómo guarda los datos.

**Módulos activados**: Asesor reactivo (consultar estado, marcar pagos) + Alertas proactivas (recordatorios, activables/desactivables).

**Insumos necesarios**: acceso (API o base de datos) a su web app existente, reglas de negocio de cuándo se activa/desactiva cada alerta, fechas de vencimiento de cada préstamo.

**Herramientas posibles**: conector directo a su base de datos/API existente, n8n para el trigger programado de alertas, WhatsApp Cloud API, Claude para interpretar comandos en lenguaje natural ("Juan ya pagó", "actívame las alertas de María").

**Flujo**: trigger diario revisa préstamos vencidos o próximos a vencer → si tienen alertas activas, manda el recordatorio (al deudor o a él, según se defina) → él consulta estado o actualiza pagos por WhatsApp en cualquier momento → el cambio se refleja en su web app existente (si hay conector de escritura) o queda en NymoFlow para que lo revise ahí.

**Preguntas de dimensionamiento pendientes**:
1. ¿Su web app tiene API o se puede dar acceso a su base de datos, o es un sistema cerrado?
2. Cuando actualiza un pago por WhatsApp, ¿tiene que reflejarse también dentro de su web app, o basta con que quede en NymoFlow y él lo revisa ahí?
3. Las alertas de "no me has pagado" — ¿van al deudor (cobro), a él (aviso interno), o ambas?
4. Los recordatorios de fecha — ¿son para él (se acerca un vencimiento) o para el deudor (antes de que venza, no solo cuando ya está atrasado)?
5. "Activar o desactivar alertas" — ¿control general, o por cada persona que le debe?
6. ¿Cuántos deudores o préstamos activos maneja aproximadamente?

---

## Caso 3 — Facturación mensual y contratación (tipo "La Nacional")

**Contexto**: dos procesos dentro de la misma organización. (A) Facturación: facturación mensual, cruce de documentos —algunos escaneados— contra bases de datos, reportes para pagos y facturación. (B) Contratación: reciben muchos documentos de personas que van a contratar como contratistas (cédula, RUT, certificaciones, afiliaciones...) y necesitan revisar que las fechas de esos documentos cumplan un parámetro de vigencia definido.

**Lo que pide**:
- Cruzar documentos (algunos escaneados) contra bases de datos y generar reportes de pagos/facturación.
- Revisar que las fechas de los documentos de contratistas cumplan un parámetro de vigencia.
- Unir todos los documentos de un contratista en un solo PDF ordenado.
- Incluir y diligenciar un formato interno propio con los datos ya extraídos.
- Enviar correos por Gmail con valores predefinidos, usando la cuenta de envío correcta según el proyecto (pueden ser varios proyectos, cada uno con su propio correo).
- Que funcione como asistente conversacional: "créame este contrato", "mándale este correo a este proveedor con tal cuenta".

**Cómo queda resuelto**: es el módulo de Procesamiento por lotes, con dos variantes que ya encajan en el mismo motor:
- **Por lotes real**: cuando llegan muchos documentos de golpe (varios contratistas), se procesan en tanda.
- **A petición**: cuando se pide "créame este contrato" o "mándame este correo", es el mismo motor (plantilla + datos ya capturados → documento o envío), disparado uno a la vez en vez de programado.

La validación de fechas es una regla de negocio más (capa Gold), configurable por tipo de documento — no requiere lógica nueva, solo el parámetro correcto por documento. El manejo de varios proyectos con distinto correo de envío ya lo soporta el schema: `tenant_integrations` permite varias cuentas de Gmail por tenant (la clave única es `tenant_id + provider + account_email`), y cada proyecto es una entidad que se relaciona con sus documentos y correos vía `entity_relations`.

**Módulos activados**: Procesamiento por lotes (modo lote y modo a petición).

**Insumos necesarios**: parámetros exactos de vigencia por tipo de documento, plantilla del formato interno a diligenciar, plantilla de contrato, plantillas de correo por tipo de comunicación, cuentas de Gmail a conectar (una o varias, por proyecto).

**Herramientas posibles**: Claude para extraer datos de documentos escaneados/imágenes, un generador de PDF (plantilla + datos → PDF), integración de Gmail vía OAuth (`tenant_integrations`), n8n orquestando todo el flujo.

**Flujo**: llegan documentos (correo, WhatsApp, o carpeta compartida) → Bronze → Claude extrae los campos relevantes de cada uno → se valida cada fecha contra el parámetro de ese tipo de documento (si algo no cumple, se marca en vez de pasar) → se arma el PDF consolidado en el orden definido → se llena el formato interno con los datos ya extraídos → a petición, el asistente genera el contrato faltante o dispara el envío del correo con la cuenta correcta del proyecto.

**Preguntas de dimensionamiento pendientes**:
1. ¿Cuáles son los parámetros exactos de vigencia por tipo de documento? (se necesita la lista real de reglas)
2. ¿El formato interno es una plantilla fija que ya existe, o hay que diseñarlo?
3. ¿Cuántas cuentas de Gmail/proyectos distintos hay que conectar?
4. ¿Los documentos siempre llegan por el mismo canal, o varía?
5. ¿El envío final del correo sale automático, o siempre pasa por aprobación humana antes de salir?
6. Volumen aproximado de documentos/contratistas por mes.

---

## Caso 4 — Cruce automático con la DIAN

**Contexto**: hoy una persona descarga manualmente documentos, imágenes y conciliaciones del portal de la DIAN, para cruzarlos con facturas de venta y compra y calcular impuestos.

**Opinión honesta**: la tesis de fondo es correcta — casi todo lo que hoy hace una persona repitiendo pasos en un computador (descargar, comparar, calcular, cuadrar) lo puede hacer un flujo automatizado más rápido y sin errores de tipeo, si está bien calibrado. Pero "conectarse a la DIAN" son en realidad dos cosas con fiabilidad distinta, y hay que ser honesto con el cliente sobre cuál es cuál:

- **Emitir o validar facturas electrónicas**: sí existe una vía oficial (servicio web de la DIAN bajo el estándar UBL 2.1, más proveedores intermedios como Factus o MATIAS que simplifican la integración). Es una API real y estable — se integra como cualquier otro conector.
- **Descargar documentos del portal MUISCA** (facturas recibidas, RUT, exógena, conciliaciones): no hay una API pública limpia para esto. Lo que se usa en Colombia es RPA — automatización de navegador que entra con las credenciales del cliente y hace lo mismo que haría una persona. Es real y se usa, pero es más frágil que una API: si la DIAN cambia el portal, el flujo se rompe y hay que ajustarlo. No se le puede prometer al cliente la misma estabilidad que una integración por API.

**Cómo queda resuelto**: la parte de facturación va como conector API normal (mismo patrón que Siigo/Alegra). La parte de descarga del portal va como módulo de RPA aparte — se cotiza y se mantiene distinto, dejando claro que requiere ajustes si la DIAN cambia su portal.

**Módulos activados**: Procesamiento por lotes (descarga + cruce + cálculo), con un conector RPA en vez de API para la parte de portal.

**Insumos necesarios**: credenciales del cliente para el portal DIAN (o certificado digital si es para facturación), qué reportes/documentos hay que descargar y con qué frecuencia, y las reglas de cálculo de impuestos (IVA, retenciones) que hoy aplica la persona a mano.

**Herramientas posibles**: conector API oficial o de terceros para facturación electrónica; herramienta de automatización de navegador (ej. Playwright/Puppeteer, o una herramienta de RPA dedicada si el volumen lo justifica) para la parte de portal; Claude para leer documentos escaneados; n8n orquestando todo.

**Flujo**: trigger programado (según cierre mensual, o a petición) → RPA entra al portal con las credenciales del cliente y descarga lo definido → Bronze → Claude extrae los datos relevantes → se cruza contra las facturas de venta/compra ya en el sistema (Silver) → se calculan los impuestos con las reglas definidas (Gold) → se genera el reporte final para pago o declaración.

**Preguntas de dimensionamiento pendientes**:
1. ¿Qué reportes/documentos exactos hay que descargar del portal, y con qué frecuencia?
2. ¿El cliente ya emite facturación electrónica con algún proveedor, o eso también hay que resolverlo?
3. ¿Cuáles son las reglas de cálculo de impuestos que hoy aplica la persona a mano?
4. Volumen: ¿cuántos documentos/facturas se cruzan por ciclo?
5. ¿Quién tiene las credenciales del portal y está de acuerdo en que el sistema las use? — tema de seguridad, no solo técnico.

---

## Caso 5 — Negocio comercial genérico (compra, venta, inventario)

**Contexto**: cualquier negocio de compra y venta con inventario, de cualquier tipo de producto.

Este ya es el caso base de toda la arquitectura — ver `06-arquitectura-tecnica.md` sección 3 y el Ejemplo 1 de la sección 10 (el comerciante y "Artículo A"). No es un caso nuevo: es el que valida el módulo Asesor reactivo desde el principio. Se repite por cada rubro (ferretería, ropa, abarrotes, repuestos...) cambiando solo el catálogo de productos — mismo patrón entidad/evento, sin arquitectura nueva.
