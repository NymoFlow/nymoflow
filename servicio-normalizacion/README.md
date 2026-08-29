# Servicio de normalización

Servicio en Python (FastAPI) que envuelve `laboratorio-tenants/ingesta.py` detrás de un endpoint HTTP — n8n lo necesita porque su propio contenedor no tiene Python. Diseño completo: [`../docs/19-etapa-bronze-silver.md`](../docs/19-etapa-bronze-silver.md) (sección 2, "Qué falta"). Hoy solo cubre `/aterrizar` (Bronze) — la normalización a Silver (Etapa A/B de `docs/19`) sigue pendiente, ver el docstring de `main.py`.

No es de cara al público: vive en la misma red interna de Docker que `postgres`/`n8n`/`minio` en el servidor (`/opt/flow/docker-compose.yml`, no versionado en este repo), sin puerto expuesto hacia afuera. n8n lo llama por el nombre del servicio (`http://normalizacion:8000/...`).

**Importante — build context distinto al resto**: a diferencia de `servicio-razonamiento`, este servicio necesita alcanzar `laboratorio-tenants/ingesta.py`, así que el `context` de su build en `docker-compose.yml` es la **raíz del repo**, no esta carpeta — ver el comentario al inicio del `Dockerfile`.

## Desarrollo local

```bash
cd servicio-normalizacion
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```
(`main.py` encuentra `ingesta.py` solo -- busca primero `./laboratorio-tenants/` (dentro del contenedor) y si no existe, `../laboratorio-tenants/` (checkout local del repo). No hace falta copiar nada a mano.)

## Despliegue

No hay CI todavía. A diferencia de `servicio-razonamiento`, hay que copiar **2 carpetas** (esta y `laboratorio-tenants`, por la dependencia del Dockerfile) y construir con el contexto en la raíz del repo:

```bash
ssh -i ~/.ssh/nymoflow_server root@161.97.123.182 "mkdir -p /opt/flow/laboratorio-tenants"
scp -i ~/.ssh/nymoflow_server -r servicio-normalizacion root@161.97.123.182:/opt/flow/
scp -i ~/.ssh/nymoflow_server laboratorio-tenants/ingesta.py root@161.97.123.182:/opt/flow/laboratorio-tenants/
ssh -i ~/.ssh/nymoflow_server root@161.97.123.182 "cd /opt/flow && docker compose up -d --build normalizacion"
```
