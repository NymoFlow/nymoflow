# Cliente ficticio — Spa & Estética Bella Vida (tenant_004)

> Documento interno del laboratorio. Cliente ficticio construido sobre el
> dataset público **Hotel Booking Demand** (119k reservas con estados
> reales `Check-Out / Canceled / No-Show`, precios ADR, tipos de habitación,
> 2015-2017). El personaje y el rubro son ficticios; la estructura "reserva
> con estado y precio" del dataset original mapea 1:1 a "cita de spa con
> estado". Nombres y teléfonos son sintéticos deterministas (Hotel Booking
> no publica identidad de huéspedes).

## 1. Quién es

**Diana Bella**, 51 años, dueña — y también quien atiende cuando falta
personal. Es del oficio (hace corte y tinte ella misma). Escribe corto,
directo, con emojis a veces. No es del computador — pregunta cosas que
podría contestar sola si tuviera media hora libre, pero nunca tiene media
hora libre.

## 2. Qué hace

Salón de belleza y estética — servicios de corte de cabello, manicure,
depilación, tinte, peinado, masaje, tratamientos capilares. Sin
inventario físico relevante (los insumos son consumibles menores). La
gente reserva por WhatsApp o llegando y agendándose para otro día.

## 3. Dónde está

Barrio El Poblado, Medellín. Local de ~60 m² con 3 puestos de trabajo +
1 cabina cerrada para masajes/depilación. 4 empleadas fijas + Diana.

## 4. Qué tiene (datos que entrega)

- **`clientes.csv`** — ~2246 clientes únicos, columnas `cliente_id /
  nombre / telefono / fecha_registro`. ~62 clientes sin teléfono (se les
  olvidó anotar, ruido real).
- **`ventas.xlsx`** — ~4998 citas del último año, columnas `Fecha /
  Cliente / ClienteID / Servicio / Valor / Estado`.
  - Estados: `completado` (63%), `cancelado` (36%), `no_asistio` (1%)
  - Servicios: Corte de cabello, Manicure, Masaje, Depilación, Tinte,
    Peinado, Tratamiento capilar
- **`notas_agenda.txt`** — texto libre, ~27 líneas, "agenda de la semana"
  antes de pasar al Excel el lunes. Formato: "Lunes / - Nombre Servicio
  Hora (comentario)". Anotaciones parásitas realistas ("confirmar telefono
  no contesta", "trajo su propio tinte", "cliente nuevo referida por
  Sofía").

Falta armar la rama de Drive en n8n para este tenant (Fase A punto A8,
rama 3/4 pendiente).

## 5. Qué tipo de negocio (volumen y patrones)

- ~14 citas / día (concentradas en tardes y fines de semana)
- Pico viernes/sábado, ~2× de un miércoles
- Tasa de cancelación alta (~36%) — realista para un negocio de citas
  agendadas sin depósito
- Servicio dominante: corte de cabello (72% de las citas — el dato del
  laboratorio quedó sesgado; en la realidad de un spa sería más balanceado,
  documentado como limitación)
- Ticket promedio bajo (~$40-60k) porque hay muchas manicures y depilaciones
  cortas mezcladas con servicios de mayor valor

## 6. Por qué contrató a Flow

*"Yo tengo el Excel de citas y el Excel de clientes, pero cuando cierro el
salón a las 8pm y quiero saber 'cuánto llevo este mes' o 'quiénes son mis
clientes más frecuentes que se me olvidó saludar', tengo que abrir
computador y ponerme a filtrar. Prefiero preguntarle a un WhatsApp."*

## 7. Preguntas típicas por WhatsApp

1. `cuántas citas mañana?`
2. `cuánto llevo facturado esta semana`
3. `cuánto llevo del mes`
4. `mis clientes más frecuentes` (por número de visitas)
5. `mis mejores clientes` (por gasto acumulado)
6. `cuántas cancelaciones esta semana?`
7. `cuántos no asistió este mes?`
8. `servicio más pedido este mes`
9. `qué cliente lleva más de 3 meses sin venir`
10. `agendar cita para maría gómez mañana 3pm corte` — **acción de
    escritura**, requiere confirmación
11. `quién tiene cita el jueves a las 4`

## 8. Indicadores que le importan (que Silver debe calcular)

| Clave | Definición | Fuente |
|---|---|---|
| `citas_hoy` | Conteo de eventos con `fecha=hoy` | `events` |
| `citas_semana` | Conteo últimos 7 días | `events` |
| `ingresos_semana` | Suma `Valor` últimos 7 días, `estado=completado` | `events` |
| `ingresos_mes` | Suma `Valor` del mes actual, `estado=completado` | `events` |
| `tasa_cancelacion_30d` | Cancelados+no_asistio / total últimos 30d | `events` |
| `top_clientes_frecuencia_30d` | Ranking por número de citas últimos 30d | `events` + `entities` |
| `top_clientes_gasto_30d` | Ranking por suma Valor últimos 30d | `events` + `entities` |
| `servicio_mas_pedido_30d` | Ranking por conteo agrupado por Servicio | `events` |
| `clientes_inactivos_90d` | Clientes sin cita en 90 días | `events` + `entities` |
| `ocupacion_dia` | Citas del día × duración estimada / horas disponibles | `events` |

## 9. Casos borde para probar al final

- Cliente con teléfono vacío en el CSV → debe reconocerlo como "cliente
  sin teléfono", no bloquearse
- Pregunta por un cliente nuevo mencionado solo en `notas_agenda.txt`
  (nunca pasó al Excel) → debe decir "no lo encuentro en clientes"
- "Agendar cita" con hora ambigua (`el jueves`, `mañana`) → debe pedir
  hora exacta antes de confirmar
- Servicio que no está en el catálogo (`agendar limpieza facial`) → debe
  responder honestamente "ese servicio no está registrado"
- Pregunta por facturación con doble filtro (`cuánto facturé en cortes la
  semana pasada`) — combina servicio + rango
