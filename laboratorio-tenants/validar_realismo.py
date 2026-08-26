"""Chequeo de realismo de los datos sintéticos — le pone números concretos
a la pregunta "¿esto parece un negocio real o un ejemplo de colegio?".

No es una opinión: mide cosas puntuales que SÍ diferencian datos reales de
ruido uniforme, y compara contra un umbral. Si algún tenant sale con
advertencias, es una señal concreta de qué ajustar en `generar_datos.py`/
`datos_comunes.py` — no hace falta adivinar.

Qué mide, por tenant:
  - Concentración de popularidad: cuánto del volumen se lo llevan los
    productos/servicios más pedidos (top 20%). Ruido uniforme da ~20%;
    un negocio real concentra bastante más.
  - Patrón semanal: proporción del volumen en los días "pico" declarados
    contra los demás — ruido uniforme da ~29% (2/7 días); tiene que ser
    mayor si el patrón semanal es real.
  - % de campos vacíos, devoluciones/cancelaciones/no-shows — deben
    existir (no ser 0%) pero tampoco dominar (no ser >15%).

Uso: python validar_realismo.py
"""

import sys
from pathlib import Path

import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")  # la consola de Windows (cp1252) no sabe imprimir ✅/⚠️

RAIZ = Path(__file__).parent

UMBRAL_CONCENTRACION = 0.35  # top 20% de items debería explicar >35% del volumen
UMBRAL_PICO_SEMANAL = 0.35   # días pico deberían explicar >35% del volumen (2/7 ~ 29% sería parejo)


def _concentracion_top20(serie_conteo: pd.Series) -> float:
    conteo = serie_conteo.value_counts()
    top_n = max(1, round(len(conteo) * 0.2))
    return conteo.iloc[:top_n].sum() / conteo.sum()


def _proporcion_dias_pico(fechas: pd.Series, dias_pico: set[int]) -> float:
    dow = pd.to_datetime(fechas, errors="coerce", dayfirst=False).dt.weekday
    return dow.isin(dias_pico).mean()


def _linea(etiqueta: str, valor: float, umbral: float, formato: str = "{:.0%}") -> str:
    ok = valor >= umbral
    marca = "✅" if ok else "⚠️ "
    return f"    {marca} {etiqueta}: {formato.format(valor)} (esperado >= {formato.format(umbral)})"


def validar_tenant_002() -> None:
    print("\ntenant_002 (Minimercado La Colonial — retail):")
    v = pd.read_excel(RAIZ / "tenant_002" / "ventas.xlsx")
    print(_linea("concentración de popularidad (top 20% productos)", _concentracion_top20(v["Producto"]), UMBRAL_CONCENTRACION))
    print(_linea("volumen en fin de semana (sáb+dom)", _proporcion_dias_pico(v["Fecha"], {5, 6}), UMBRAL_PICO_SEMANAL))
    print(f"    ℹ️  devoluciones (cantidad<0): {(v['Cantidad'] < 0).mean():.1%}  |  SKU vacío: {v['SKU'].isna().mean():.1%}")


def validar_tenant_003() -> None:
    print("\ntenant_003 (Transportes El Dorado — logística):")
    p = pd.read_csv(RAIZ / "tenant_003" / "pedidos.csv")
    print(_linea("concentración de popularidad (top 20% productos)", _concentracion_top20(p["producto"]), UMBRAL_CONCENTRACION))
    print(_linea("volumen entre semana (lun-vie)", _proporcion_dias_pico(p["fecha"], {0, 1, 2, 3, 4}), 5 / 7 * 0.9))
    print(f"    ℹ️  cancelados: {(p['estado'] == 'cancelado').mean():.1%}  |  cliente vacío: {p['cliente'].isna().mean():.1%}")


def validar_tenant_004() -> None:
    print("\ntenant_004 (Spa & Estética Bella Vida — servicios):")
    v = pd.read_excel(RAIZ / "tenant_004" / "ventas.xlsx")
    c = pd.read_csv(RAIZ / "tenant_004" / "clientes.csv")
    print(_linea("concentración de popularidad (top 20% servicios)", _concentracion_top20(v["Servicio"]), UMBRAL_CONCENTRACION))
    print(_linea("volumen viernes+sábado", _proporcion_dias_pico(v["Fecha"], {4, 5}), UMBRAL_PICO_SEMANAL))
    nombres_normalizados = c["nombre"].str.strip().str.lower()
    variantes_por_persona = c.groupby(nombres_normalizados)["nombre"].nunique()
    casi_duplicados = int((variantes_por_persona > 1).sum())
    print(f"    ℹ️  cancelados/no-show: {v['Estado'].isin(['cancelado', 'no_show']).mean():.1%}  |  mismo cliente con nombre tipeado distinto: {casi_duplicados}")


def validar_tenant_005() -> None:
    print("\ntenant_005 (Comercializadora San José — ERP desordenado):")
    archivos = sorted((RAIZ / "tenant_005").glob("ERP_export_*.csv"))
    m = pd.concat([pd.read_csv(a) for a in archivos], ignore_index=True)
    print(f"    ℹ️  archivos de corte encontrados: {len(archivos)} ({', '.join(a.name for a in archivos)})")
    print(_linea("concentración de popularidad (top 20% artículos)", _concentracion_top20(m["COD_ART"]), UMBRAL_CONCENTRACION))
    variantes_tipo_mov = m["TIPO_MOV"].str.upper().nunique(), m["TIPO_MOV"].nunique()
    print(f"    ℹ️  variantes de mayúsculas en TIPO_MOV: {variantes_tipo_mov[1]} formas distintas para {variantes_tipo_mov[0]} tipos reales")
    print(f"    ℹ️  importe negativo o cero: {(m['IMPORTE'] <= 0).mean():.1%}  |  FEC_MOV vacío: {m['FEC_MOV'].isna().mean():.1%}  |  DESC_ART vacío: {m['DESC_ART'].isna().mean():.1%}")


if __name__ == "__main__":
    print("Validación de realismo — laboratorio de tenants dummy")
    print("=" * 60)
    validar_tenant_002()
    validar_tenant_003()
    validar_tenant_004()
    validar_tenant_005()
    print("\n" + "=" * 60)
    print("✅ = por encima del umbral esperado para datos reales | ⚠️  = revisar, se parece a ruido uniforme")
