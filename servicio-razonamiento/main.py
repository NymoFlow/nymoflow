"""Servicio de razonamiento — reemplaza los antiguos nodos 5-9 del flujo de n8n.

Diseño completo: ../docs/06-arquitectura-tecnica.md sección 9.1.
Por ahora solo el esqueleto (health check) — la lógica de clasificación,
confirmación y ejecución se agrega en los siguientes pasos.
"""

from fastapi import FastAPI

app = FastAPI(title="NymoFlow — Servicio de razonamiento")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
