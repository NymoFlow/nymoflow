"""Servicio de normalización — envuelve `aterrizar_en_bronze()` como HTTP.

Arranca acotado a Bronze (decisión de sesión 2026-08-28, adelantada desde
docs/19 sección 2 "Qué falta"): n8n necesitaba a alguien a quien llamar
para A8 (Drive Trigger, docs/18 paso 9) y su contenedor (`n8nio/n8n`) no
tiene Python — no puede correr `ingesta.py` directo por más que lo
intente. Este servicio reutiliza las funciones de
`laboratorio-tenants/ingesta.py` (copiado a la imagen, ver Dockerfile)
detrás de un endpoint HTTP, mismo patrón FastAPI que `servicio-razonamiento`.

**Alcance de HOY, explícito**: solo `/aterrizar` (aterriza en Bronze, lo
que ya hacía `ingesta.py --archivo` por CLI). La Etapa A (`normalizar_a_silver`,
mapeo de columnas) y Etapa B (reglas de negocio) de `docs/19` siguen sin
construir acá — es la siguiente pieza de este mismo servicio, no de uno
nuevo. Cuando se construyan, este archivo crece; no se crea otro contenedor.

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
"""

import sys
import tempfile
from pathlib import Path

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

app = FastAPI(title="NymoFlow — Servicio de normalización")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/aterrizar")
async def aterrizar(
    tenant_slug: str = Form(...),
    tenant_id: str = Form(...),
    archivo: UploadFile = File(...),
):
    """Aterriza UN archivo en Bronze — equivalente HTTP de lo que hacía
    `ingesta.py --archivo` por CLI (docs/18 paso 9, ahora vía n8n "HTTP
    Request" en vez de invocar el script directo). Sube el archivo
    original al bucket (`_copiar_a_bucket`, ya construido) y su contenido
    parseado a `raw_ingestions` — NO normaliza a Silver (ver docstring del
    módulo)."""
    with tempfile.TemporaryDirectory() as tmp:
        ruta = Path(tmp) / archivo.filename
        ruta.write_bytes(await archivo.read())

        try:
            conn_bronze = ingesta.conectar_tenant("nymoflow_bronze", tenant_slug)
        except ValueError as error:
            # slug con formato inválido -- conectar_tenant lo rechaza antes
            # de intentar conectar (ver ingesta.py, _SLUG_VALIDO)
            raise HTTPException(status_code=400, detail=str(error))

        try:
            df = ingesta.aterrizar_en_bronze(conn_bronze, tenant_id, tenant_slug, ruta)
        except Exception as error:
            # nunca fallar en silencio -- que quede claro en la respuesta
            # y en los logs de n8n qué archivo/tenant falló y por qué
            raise HTTPException(status_code=500, detail=f"error aterrizando en Bronze: {error}")
        finally:
            conn_bronze.close()

    return {"status": "ok", "tenant_slug": tenant_slug, "archivo": archivo.filename, "filas": len(df)}
