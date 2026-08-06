# Servicio de razonamiento

Servicio en Python (FastAPI) que reemplaza los antiguos nodos 5-9 del flujo de n8n. Diseño completo en [`../docs/06-arquitectura-tecnica.md`](../docs/06-arquitectura-tecnica.md) sección 9.1 — este README solo cubre cómo correr y desplegar el código.

No es de cara al público: vive en la misma red interna de Docker que `postgres`/`n8n` en el servidor (`/opt/flow/docker-compose.yml`, no versionado en este repo), sin puerto expuesto hacia afuera. n8n lo llama por el nombre del servicio (`http://razonamiento:8000/...`).

## Desarrollo local

```bash
cd servicio-razonamiento
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

## Despliegue

No hay CI todavía — se copia esta carpeta al servidor por `scp` y se reconstruye el contenedor:

```bash
scp -i ~/.ssh/nymoflow_server -r servicio-razonamiento root@161.97.123.182:/opt/flow/
ssh -i ~/.ssh/nymoflow_server root@161.97.123.182 "cd /opt/flow && docker compose up -d --build razonamiento"
```
