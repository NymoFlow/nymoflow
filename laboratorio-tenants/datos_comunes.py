"""Utilidades compartidas entre generar_datos.py y simular_dia.py.

Antes cada script tenía su propia copia de las listas de nombres/productos
y generaba todo con ruido uniforme (cualquier producto igual de probable,
cualquier día igual de probable, ningún dato faltante ni mal cargado).
Eso es más fácil de programar pero no se parece a datos reales de un
negocio chico: unos pocos productos/servicios concentran la mayoría de
las ventas, hay días más fuertes que otros, y algo del texto siempre
sale mal tipeado o incompleto. Estas funciones le dan esa forma a los
datos generados en ambos scripts, para que el que se corre una vez
(`generar_datos.py`) y el que agrega días (`simular_dia.py`) mantengan
el mismo tipo de "ruido real", no uno limpio y el otro sucio.
"""

import random
from datetime import date, timedelta

NOMBRES_PRODUCTO = ["Gaseosa", "Jabón", "Papas", "Leche", "Arroz", "Aceite", "Galletas", "Detergente", "Café", "Azúcar", "Pasta", "Atún", "Cereal", "Yogurt", "Agua"]
MARCAS = ["A", "B", "C", "Premium", "Clásico"]
NOMBRES = ["Ana", "Carlos", "María", "Luis", "Sofía", "Jorge", "Laura", "Pedro", "Camila", "Andrés", "Valentina", "Diego", "Isabella", "Santiago", "Daniela"]
APELLIDOS = ["Gómez", "Rodríguez", "Martínez", "López", "García", "Pérez", "Sánchez", "Ramírez", "Torres", "Flórez"]
SERVICIOS = ["Corte de cabello", "Manicure", "Masaje", "Depilación", "Tinte", "Peinado", "Tratamiento capilar"]


def nombre_persona() -> str:
    return f"{random.choice(NOMBRES)} {random.choice(APELLIDOS)}"


def con_probabilidad(p: float) -> bool:
    return random.random() < p


def pesos_pareto(n: int, exponente: float = 0.9) -> list[float]:
    """Pesos para `random.choices(..., weights=...)` tales que los
    primeros items concentran la mayoría de las elecciones — la curva de
    popularidad real de cualquier catálogo (pocos productos/servicios
    explican casi todo el volumen), en vez de repartirse parejo."""
    return [1 / (i ** exponente) for i in range(1, n + 1)]


def fecha_con_pico(inicio: date, fin: date, dias_pico: set[int], sesgo: float = 0.65) -> date:
    """Fecha aleatoria en el rango, con más probabilidad de caer en
    `dias_pico` (0=lunes...6=domingo). Simula el patrón semanal real de
    cada rubro (fin de semana fuerte en retail/spa, entre semana en
    logística/mayoristas) en vez de un volumen parejo todos los días."""
    rango = (fin - inicio).days
    while True:
        candidata = inicio + timedelta(days=random.randint(0, rango))
        if candidata.weekday() in dias_pico or random.random() > sesgo:
            return candidata


def quizas_vacio(valor, p: float = 0.02):
    """Un campo que a veces no se captura al digitar — con probabilidad
    `p` devuelve vacío en vez del valor real. Sin esto, la ingesta nunca
    se enfrenta al caso (muy real) de una celda en blanco."""
    return "" if con_probabilidad(p) else valor


def variar_texto(texto: str, p: float = 0.04) -> str:
    """Variación menor del mismo texto (mayúsculas distintas o espacios
    de más) — simula que el mismo producto/cliente quedó cargado con
    digitación levemente distinta más de una vez, algo común en
    catálogos que no se validan al ingresar datos."""
    if not con_probabilidad(p):
        return texto
    return random.choice([texto.upper(), texto.lower(), f"{texto} ", f" {texto}"])
