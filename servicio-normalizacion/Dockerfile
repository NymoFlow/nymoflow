# Build context = raíz del repo (no esta carpeta) -- necesita alcanzar
# laboratorio-tenants/ingesta.py. Ver docker-compose.yml del servidor:
# build.context: . / build.dockerfile: servicio-normalizacion/Dockerfile

FROM python:3.12-slim

WORKDIR /app

COPY servicio-normalizacion/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY laboratorio-tenants/ingesta.py laboratorio-tenants/ingesta.py
COPY servicio-normalizacion/main.py .

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
