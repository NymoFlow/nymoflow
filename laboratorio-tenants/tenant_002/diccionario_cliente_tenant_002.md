# Diccionario del cliente — tenant_002 (Detalles Ana)

> Producido por entrevista real (T2 → E del plan `docs/25`), 2026-09-06.
> Cliente ficticio (laboratorio), datos reales del UCI Online Retail
> adaptados — ver `tenant_002/BIBLIA.md` para el detalle técnico completo.

## A. Identidad básica → `compartido.tenants`

| Campo | Valor |
|---|---|
| Nombre del negocio | Detalles Ana |
| Giro / vertical | Retail — accesorios, decoración y regalos (sin ropa ni comida) |
| Ciudad | Medellín, barrio Laureles |
| Antigüedad | 4 años (independiente) |
| Empleados | 3 (Ana María + Yesenia + Marcela) |

## B. Perfil — identidad y objetivos → `tenant_002.perfil_observaciones`

**Qué vende**: velas, portavelas, tazas, adornos, papelería, bolsos
pequeños, textiles — regalos y decoración. ~10% del volumen es venta
corporativa (souvenirs por encargo, no rotación de vitrina).

**Dolor de cabeza actual**: no sabe *en el momento* cómo van las
ventas sin sentarse a sacar cuentas — no tiene tiempo en el día a día
para eso, atiende clientes todo el tiempo.

**Objetivo #1 (priorizado explícitamente)**: saber fácil y rápido cómo
va vendiendo — hoy, en la semana, en el mes — solo preguntando, sin
hacer nada más.

**Objetivo #2**: detectar a tiempo qué producto dejó de moverse (hoy se
da cuenta tarde, "mirando el estante") y si las devoluciones de la
semana están subiendo (señal de que algo se está vendiendo mal).

**Qué ya intentó**: el Excel de toda la vida — funciona pero exige
sentarse a sumar, y "de afán eso no da tiempo".

## C. Datos que trae → `tenant_002.tenant_data_dictionary`

| Fuente | Frecuencia | Dónde vive | Qué registra |
|---|---|---|---|
| `ventas.xlsx` | Casi diario (cierre) | Google Drive (sincronizado) | Qué se vendió, cuánto, cuándo |
| `productos.xlsx` (Hoja2 — catálogo real) | Solo cuando entra mercancía nueva o cambia precio | Google Drive | ~118 productos: SKU, precio, costo, categoría |
| `productos.xlsx` (Hoja1 — notas sueltas) | Ad-hoc | Google Drive, misma hoja | Notas informales ("pedir más velas pa'l finde", deudas de clientes) — **no es catálogo, ya documentado como gap conocido en BITACORA (`pd.read_excel` sin `sheet_name`)** |

A diferencia de tenant_001, acá sí hay un pipeline real: los archivos
se leen de Drive y ya fueron ingeridos (ver `BIBLIA.md` y las 8000
ventas/118 productos ya cargados en Silver).

## D. Qué preguntaría por WhatsApp → `tenant_002.capacidades`

| Pregunta de Ana María (textual) | ¿Existe ya el indicador en Silver (`reglas_negocio/tenant_002.py`)? | ¿Existe la capacidad en Gold (WhatsApp)? |
|---|---|---|
| "¿cuánto llevo vendido hoy?" (la más frecuente, casi diaria) | ✅ `ventas_dia` | ❌ No — solo existe `ventas_mes` |
| "¿cuál producto se me está moviendo más?" | ✅ `top_productos_unidades_30d` / `top_productos_ingresos_30d` | ❌ No |
| "¿cuánto me está dejando cada categoría?" | ⚠️ Parcial — `ventas_por_categoria_30d` sí existe, pero es **ventas**, no **margen** (necesita costo por categoría, que sí está en el catálogo pero el indicador no lo resta todavía) | ❌ No |
| "¿qué producto ya no se mueve?" | ✅ `productos_sin_rotacion_30d` | ❌ No |
| "¿las devoluciones de la semana están subiendo?" | ✅ `tasa_cancelaciones_7d` | ❌ No |

## Hallazgo real para el cierre (Z) — este es el gordo

**Silver ya tiene 7 indicadores (`reglas_negocio/tenant_002.py`)
calculados y listos que cubren el 100% de lo que Ana María pidió — pero
Gold (`capacidades`, lo único que el agente de WhatsApp puede ejecutar)
solo tiene 1 capacidad sembrada (`ventas_mes`, migración 010).**

Esto expone algo que no se había visto haciendo diseño en el papel:
**`indicadores` (Silver) y `capacidades` (Gold/`motor_ejecucion.py`) son
dos mecanismos de cálculo completamente separados, sin ningún puente
entre ellos** — no hay código en `motor_ejecucion.py` que lea de
`indicadores`. Si Ana María preguntara hoy "¿cuánto llevo vendido hoy?"
por WhatsApp, el sistema **no tendría cómo responder** aunque el dato
ya esté calculado y guardado en Silver, porque nadie envolvió ese
cálculo como capacidad.

**No es un problema de datos ni de reglas de negocio (esas ya están
bien, correctas y alineadas con lo que ella pidió) — es un hueco de
wiring entre dos capas que se diseñaron por separado.**

**Pendiente de decidir con Sergio**: ¿se agregan 4-5 capacidades nuevas
a `migraciones/010_capacidades_tenants_dummy.sql` para tenant_002 (una
por cada indicador de la tabla de arriba), o se replantea si
`capacidades` debería poder envolver un `indicador` existente en vez de
recalcular todo de cero con su propio `plan_ejecucion`? Esto es
exactamente el tipo de hueco que el plan de onboarding buscaba
encontrar implementando de verdad.
