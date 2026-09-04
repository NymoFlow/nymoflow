"""Servicio de normalización — envuelve `aterrizar_en_bronze()` como HTTP.

Arranca acotado a Bronze (decisión de sesión 2026-08-28, adelantada desde
docs/19 sección 2 "Qué falta"): n8n necesitaba a alguien a quien llamar
para A8 (Drive Trigger, docs/18 paso 9) y su contenedor (`n8nio/n8n`) no
tiene Python — no puede correr `ingesta.py` directo por más que lo
intente. Este servicio reutiliza las funciones de
`laboratorio-tenants/ingesta.py` (copiado a la imagen, ver Dockerfile)
detrás de un endpoint HTTP, mismo patrón FastAPI que `servicio-razonamiento`.

**Agregado 2026-09-04 (`docs/19`/`20`, tarea B2 de `docs/23`)**: segundo
endpoint, `/normalizar` — Etapa A completa (normaliza un archivo tabular
ya aterrizado en Bronze a `entities`/`events` en Silver). Recibe
`archivo_url` (la clave que ya devolvió `/aterrizar`), lo descarga del
bucket (`ingesta.py::_descargar_de_bucket()`, lo inverso de
`_copiar_a_bucket()`) y llama a `resolver_mapeo()` + `normalizar_a_silver()`
— el agente (Claude) siempre arma el mapeo de cero, mismo criterio que ya
usa el laboratorio (decisión de sesión 2026-08-11, ver `ingesta.py`).
Etapa B (reglas de negocio/`indicadores`) sigue sin construir — es la
siguiente pieza de este mismo servicio, no de uno nuevo.

n8n descarga el archivo del Drive Trigger como dato binario en memoria —
no hay volumen compartido entre contenedores, así que lo manda acá como
`multipart/form-data` en vez de pasar una ruta de archivo (que no
existiría dentro de este contenedor).

Seguridad — **pendiente real, anotado para no ocultarlo** (docs/19
sección 8, tarea B7/B8 de docs/23): hoy usa el mismo rol de Postgres que
el resto (`POSTGRES_USER`), no uno propio acotado a Bronze; y no valida
el `tenant_slug` recibido contra `compartido.tenants` en `nymoflow_core`
antes de escribir — solo el formato (vía `conectar_tenant`). Ambos quedan
para cuando se construya el resto de este servicio (Etapa A de docs/19).

**Agregado 2026-08-29 (facturas de compra en PDF, decisión completa en
`ingesta.py` y `docs/19` sección 10)**: `/aterrizar` bifurca por tipo de
archivo. Tabular (`.xlsx`/`.csv`): igual que antes, solo Bronze. No
tabular (hoy: `.pdf`): además abre una conexión a `nymoflow_silver` y
corre `procesar_factura_compra()` — Bronze (metadata) + extracción con
Claude + Silver (`entities`/`events`), de punta a punta, en la misma
llamada. Esto es una excepción deliberada a "cada paso su propio
endpoint" (Etapa A de tabulares sigue sin ese segundo endpoint) — para
un documento único (no N filas), separar aterrizaje y normalización en
2 llamadas HTTP no da la misma ventaja de reprocesamiento que para un
archivo tabular grande.
"""

import sys
import tempfile
from pathlib import Path

import pandas as pd

# Dos ubicaciones posibles según dónde corra: dentro del contenedor,
# ingesta.py queda copiado a /app/laboratorio-tenants/ (ver Dockerfile,
# WORKDIR /app -- mismo directorio que este archivo); en desarrollo local
# (checkout del repo, sin Docker), laboratorio-tenants/ es carpeta hermana
# de esta, no hija.
for _candidata in (Path(__file__).parent / "laboratorio-tenants", Path(__file__).parent.parent / "laboratorio-tenants"):
    if _candidata.exists():
        sys.path.insert(0, str(_candidata))
        break
import ingesta  # noqa: E402 (después de sys.path.insert a propósito)

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

app = FastAPI(title="NymoFlow — Servicio de normalización")


class ArchivoParaNormalizar(BaseModel):
    tenant_slug: str
    tenant_id: str
    archivo_url: str  # la clave del bucket que ya devolvió /aterrizar


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/aterrizar")
async def aterrizar(
    tenant_slug: str = Form(...),
    tenant_id: str = Form(...),
    archivo: UploadFile = File(...),
):
    """Aterriza UN archivo — equivalente HTTP de lo que hacía `ingesta.py
    --archivo` por CLI (docs/18 paso 9, ahora vía n8n "HTTP Request" en
    vez de invocar el script directo). Tabular: solo Bronze (`raw_ingestions`
    parseado fila por fila). No tabular (PDF): Bronze (metadata) + Silver
    (extracción con Claude) en la misma llamada — ver docstring del módulo."""
    with tempfile.TemporaryDirectory() as tmp:
        ruta = Path(tmp) / archivo.filename
        ruta.write_bytes(await archivo.read())

        try:
            conn_bronze = ingesta.conectar_tenant("nymoflow_bronze", tenant_slug)
        except ValueError as error:
            # slug con formato inválido -- conectar_tenant lo rechaza antes
            # de intentar conectar (ver ingesta.py, _SLUG_VALIDO)
            raise HTTPException(status_code=400, detail=str(error))

        es_tabular = ruta.suffix.lower() in ingesta.TIPOS_TABULARES
        conn_silver = None
        try:
            if es_tabular:
                df = ingesta.aterrizar_en_bronze(conn_bronze, tenant_id, tenant_slug, ruta)
                return {"status": "ok", "tenant_slug": tenant_slug, "archivo": archivo.filename, "filas": len(df)}

            conn_silver = ingesta.conectar_tenant("nymoflow_silver", tenant_slug)
            resultado = ingesta.procesar_factura_compra(conn_bronze, conn_silver, tenant_id, tenant_slug, ruta)
            return {"status": "ok", "tenant_slug": tenant_slug, "archivo": archivo.filename, **resultado}
        except ingesta.ExtraccionFacturaIncompleta as error:
            # el documento aterrizó bien en Bronze -- lo que falló es la
            # extracción a Silver, con un motivo claro (falta fecha/total),
            # no un error genérico del servidor
            raise HTTPException(status_code=422, detail=f"factura aterrizada en Bronze, pero no se pudo normalizar a Silver: {error}")
        except Exception as error:
            # nunca fallar en silencio -- que quede claro en la respuesta
            # y en los logs de n8n qué archivo/tenant falló y por qué
            raise HTTPException(status_code=500, detail=f"error aterrizando en Bronze: {error}")
        finally:
            conn_bronze.close()
            if conn_silver is not None:
                conn_silver.close()


@app.post("/normalizar")
def normalizar(payload: ArchivoParaNormalizar):
    """Etapa A (`docs/19` sección 3): normaliza un archivo tabular ya
    aterrizado en Bronze a `entities`/`events` en Silver. Nunca toca
    `raw_ingestions` (Bronze) -- eso ya lo hizo `/aterrizar`, con su
    propia conexión (docs/19 sección 1.1). Solo archivos tabulares --
    los no tabulares (PDF) ya se normalizan en la misma llamada de
    `/aterrizar` (`procesar_factura_compra()`), nunca llegan acá."""
    nombre_archivo = Path(payload.archivo_url).name

    try:
        conn_silver = ingesta.conectar_tenant("nymoflow_silver", payload.tenant_slug)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))

    conn_core = None
    with tempfile.TemporaryDirectory() as tmp:
        ruta = Path(tmp) / nombre_archivo
        try:
            ingesta._descargar_de_bucket(payload.archivo_url, ruta)

            if ruta.suffix.lower() not in ingesta.TIPOS_TABULARES:
                raise HTTPException(status_code=400, detail=f"'{nombre_archivo}' no es tabular -- /normalizar solo maneja .xlsx/.csv, ver docstring del módulo")

            conn_core = ingesta.conectar_tenant("nymoflow_core", payload.tenant_slug)
            df = pd.read_excel(ruta) if ruta.suffix == ".xlsx" else pd.read_csv(ruta)
            mapeo, origen, _comparacion = ingesta.resolver_mapeo(payload.tenant_slug, nombre_archivo, ruta)
            resultado = ingesta.normalizar_a_silver(
                conn_silver, conn_core, payload.tenant_id, df, mapeo, desde_fecha=None, origen_mapeo=origen,
            )
        except HTTPException:
            raise
        except Exception as error:
            # nunca fallar en silencio -- el archivo ya está a salvo en
            # Bronze (aterrizado antes, en la llamada a /aterrizar), esto
            # solo reporta que la normalización a Silver no se pudo
            raise HTTPException(status_code=500, detail=f"error normalizando a Silver: {error}")
        finally:
            conn_silver.close()
            if conn_core is not None:
                conn_core.close()

    return {"status": "ok", "tenant_slug": payload.tenant_slug, "archivo": nombre_archivo, "origen_mapeo": origen, **resultado}
