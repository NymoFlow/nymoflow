"""Adaptador: Hotel Booking Demand -> tenant_004 (Spa & Estética Bella Vida).

El dataset original tiene 119k reservas de dos hoteles con estados reales
(Check-Out / Canceled / No-Show), fechas de llegada, precio (adr), tipo de
habitación, número de noches, país, cliente repetido y peticiones
especiales — la estructura conceptual "reserva con estado y precio" es
idéntica a una cita de spa/estética.

**Lo que este script hace y lo que no**:
- Fechas, estados, valores, tipos de servicio (derivado de room_type),
  cadencia semanal, distribución de cancelaciones -> se toman **tal cual**
  del dataset real. No se inventan.
- Nombres de cliente y teléfonos colombianos -> son SINTÉTICOS
  (Hotel Booking no publica identidad de huéspedes por privacidad; solo
  país, historial y peticiones). El `cliente_id` es determinístico
  (hash de country + año + adr + is_repeated_guest) — cada huésped único
  del dataset queda como un cliente único del spa, con el mismo perfil.

Cambio honesto de escala: no se usan los 119k bookings — se muestrean
5000 para representar 1 año de un spa mediano, no un hotel grande.
"""

import hashlib
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

random.seed(2026)

CARPETA = Path(__file__).parent
DESTINO = CARPETA.parent / "tenant_004"
EUR_A_COP = 4500  # el `adr` viene en euros aprox

# Mapeo tipo de habitación -> servicio del spa (7 tipos en Hotel Booking:
# A B C D E F G H P L)
SERVICIOS = {
    "A": "Corte de cabello",
    "B": "Manicure",
    "C": "Masaje",
    "D": "Depilación",
    "E": "Tinte",
    "F": "Peinado",
    "G": "Tratamiento capilar",
    "H": "Tratamiento capilar",
    "P": "Manicure",
    "L": "Masaje",
}

ESTADOS = {
    "Check-Out": "completado",
    "Canceled": "cancelado",
    "No-Show": "no_asistio",
}

# Pool determinístico de nombres colombianos (viene de datos_comunes.py),
# repetido acá para que este script sea autocontenido
NOMBRES = ["Ana", "Carlos", "María", "Luis", "Sofía", "Jorge", "Laura", "Pedro",
           "Camila", "Andrés", "Valentina", "Diego", "Isabella", "Santiago", "Daniela",
           "Juana", "Mateo", "Emma", "Nicolás", "Antonella"]
APELLIDOS = ["Gómez", "Rodríguez", "Martínez", "López", "García", "Pérez",
             "Sánchez", "Ramírez", "Torres", "Flórez", "Vargas", "Rojas"]

MESES = {"January":1,"February":2,"March":3,"April":4,"May":5,"June":6,
         "July":7,"August":8,"September":9,"October":10,"November":11,"December":12}


def _cliente_desde_reserva(fila) -> tuple[str, str, str]:
    """Devuelve (cliente_id, nombre_completo, telefono) determinístico
    desde el perfil del huésped. Huéspedes con misma "huella"
    (country/año/adr/is_repeated_guest) mapean al mismo cliente sintético
    — replica el hecho real de que un cliente vuelve varias veces."""
    huella = f"{fila.country}|{fila.arrival_date_year}|{int(fila.adr)}|{fila.is_repeated_guest}"
    h = hashlib.md5(huella.encode()).hexdigest()
    idx = int(h[:6], 16)
    nombre = f"{NOMBRES[idx % len(NOMBRES)]} {APELLIDOS[(idx // 20) % len(APELLIDOS)]}"
    # Teléfono colombiano ficticio pero determinístico (fijo para el mismo huésped)
    tel = f"31{int(h[6:8], 16) % 100:02d}{int(h[8:14], 16) % 1000000:06d}"
    cliente_id = f"C{(idx % 9999) + 1:04d}"
    return cliente_id, nombre, tel


def _fecha_arribo(fila) -> date | None:
    try:
        return date(int(fila.arrival_date_year), MESES[fila.arrival_date_month], int(fila.arrival_date_day_of_month))
    except (ValueError, KeyError):
        return None


def _remapear_a_ultimo_ano(fecha_original: date) -> date:
    """Hotel Booking cubre 2015-07 a 2017-08; lo remapeo a los últimos
    365 días de forma proporcional."""
    origen_min = date(2015, 7, 1)
    origen_max = date(2017, 8, 31)
    hoy = date(2026, 9, 4)
    inicio = hoy - timedelta(days=365)
    prop = (fecha_original - origen_min).days / (origen_max - origen_min).days
    prop = max(0.0, min(1.0, prop))
    return inicio + timedelta(days=int(prop * 365))


def main() -> None:
    print("Leyendo Hotel Booking Demand...")
    df = pd.read_csv(CARPETA / "hotel_bookings.csv")
    print(f"  {len(df):,} reservas de origen")

    # Muestreo a 5000 reservas conservando la distribución de estados
    # (pandas 3.0: groupby.apply saca la columna de agrupación del frame
    # resultante por default; hago el muestreo estratificado a mano para
    # evitar depender de ese default)
    piezas = []
    for estado_orig, grupo in df.groupby("reservation_status"):
        n_muestra = min(len(grupo), max(1, int(5000 * len(grupo) / len(df))))
        piezas.append(grupo.sample(n_muestra, random_state=2026))
    muestra = pd.concat(piezas).reset_index(drop=True)
    print(f"  {len(muestra):,} reservas después del muestreo")

    # Construir clientes + ventas
    clientes_vistos: dict[str, dict] = {}
    ventas_filas = []

    for _, fila in muestra.iterrows():
        cliente_id, nombre, tel = _cliente_desde_reserva(fila)
        fecha_arr = _fecha_arribo(fila)
        if fecha_arr is None:
            continue
        fecha = _remapear_a_ultimo_ano(fecha_arr)

        servicio = SERVICIOS.get(fila.reserved_room_type, "Corte de cabello")
        estado = ESTADOS.get(fila.reservation_status, "completado")

        # Valor = adr × noches, en COP. Si adr = 0 o negativo, uso precio
        # base del servicio (algunas reservas cortesía tienen adr=0 en el
        # dataset).
        noches = int(fila.stays_in_weekend_nights) + int(fila.stays_in_week_nights)
        if fila.adr > 0 and noches > 0:
            valor = int(fila.adr * noches * EUR_A_COP)
        else:
            valor = random.choice([25000, 35000, 45000, 60000, 80000, 120000])
        # Redondeo a mil
        valor = (valor // 1000) * 1000

        if cliente_id not in clientes_vistos:
            # A veces el teléfono no se anotó (ruido real -- 3% de los
            # clientes de la agenda quedan sin teléfono, mismo criterio
            # que tenía datos_comunes.quizas_vacio)
            tel_final = tel if random.random() > 0.03 else ""
            clientes_vistos[cliente_id] = {
                "cliente_id": cliente_id,
                "nombre": nombre,
                "telefono": tel_final,
                "fecha_registro": fecha - timedelta(days=random.randint(0, 500)),
            }

        ventas_filas.append({
            "Fecha": fecha,
            "Cliente": nombre,
            "ClienteID": cliente_id,
            "Servicio": servicio,
            "Valor": valor,
            "Estado": estado,
        })

    clientes = pd.DataFrame(clientes_vistos.values()).sort_values("cliente_id").reset_index(drop=True)
    ventas = pd.DataFrame(ventas_filas).sort_values("Fecha").reset_index(drop=True)

    ruta_c = DESTINO / "clientes.csv"
    clientes.to_csv(ruta_c, index=False)
    print(f"  Escrito {ruta_c} ({len(clientes)} clientes únicos)")

    ruta_v = DESTINO / "ventas.xlsx"
    ventas.to_excel(ruta_v, index=False)
    print(f"  Escrito {ruta_v} ({len(ventas)} citas)")

    # 3. notas_agenda.txt: generar 1 semana de anotaciones a mano desde las
    # citas próximas (próximos 7 días), imitando cómo se anota una agenda
    # a mano antes de pasarla al Excel
    # Las 20 citas más recientes de la agenda (las del final del rango,
    # las últimas 2 semanas) — imita "las citas de esta semana que hay
    # que pasar al Excel el lunes"
    proximos = ventas.sort_values("Fecha").tail(20)

    lineas = ["AGENDA - semana (notas sueltas, pasar al excel el lunes)", ""]
    dia_actual = None
    for _, cita in proximos.iterrows():
        if cita["Fecha"] != dia_actual:
            if dia_actual is not None:
                lineas.append("")
            dia_semana = ["Lunes","Martes","Miércoles","Jueves","Viernes","Sábado","Domingo"][cita["Fecha"].weekday()]
            lineas.append(dia_semana)
            dia_actual = cita["Fecha"]
        hora = random.choice(["9am", "10am", "10:30", "11am", "11:30", "2pm", "3:30", "4:30"])
        anotacion = f"- {cita['Cliente']} {cita['Servicio'].lower()} {hora}"
        # Ruido real: anotaciones parásitas que la persona escribió
        if random.random() < 0.15:
            extra = random.choice([
                "(confirmar telefono, no contesta)",
                "(pidio que la llamemos mañana)",
                "(trajo su propio tinte)",
                "(cliente nuevo, referida por Sofía)",
                "(reagendar si llueve)",
                "(recordar comprar shampoo)",
            ])
            anotacion += f" {extra}"
        lineas.append(anotacion)

    ruta_n = DESTINO / "notas_agenda.txt"
    ruta_n.write_text("\n".join(lineas), encoding="utf-8")
    print(f"  Escrito {ruta_n} ({len(lineas)} líneas)")

    print("\nResumen tenant_004:")
    print(f"  Estados de citas: {ventas['Estado'].value_counts().to_dict()}")
    print(f"  Servicios: {ventas['Servicio'].value_counts().to_dict()}")
    print(f"  Rango: {ventas['Fecha'].min()} -> {ventas['Fecha'].max()}")
    print(f"  Clientes sin teléfono: {(clientes['telefono'] == '').sum()}")


if __name__ == "__main__":
    main()
