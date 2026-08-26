"""Sube los archivos generados de cada tenant dummy a Google Drive —
paso 9 de docs/18-runbook-capa-bronze-daniel.md, con la cuenta madre
`nymo.admin@gmail.com` (autorizada una sola vez con `autorizar_drive.py`).

Crea, si no existe, una carpeta por tenant dentro de una carpeta raíz
"NymoFlow - Laboratorio", y sube o actualiza ahí los archivos de datos —
mismo archivo, contenido actualizado cada día, para que el Drive Trigger
de n8n (del lado de Daniel) vea "archivo modificado" en cada corrida de
`sincronizar_diario.py`, igual que pasaría con un negocio real que
actualiza su Excel todos los días.
"""

from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

CARPETA = Path(__file__).parent
TOKEN = CARPETA / ".credenciales" / "token.json"
SCOPES = ["https://www.googleapis.com/auth/drive.file"]

CARPETA_RAIZ_NOMBRE = "NymoFlow - Laboratorio"

ARCHIVOS_POR_TENANT = {
    "tenant_002": ["productos.xlsx", "ventas.xlsx"],
    "tenant_003": ["inventario.csv", "pedidos.csv"],
    "tenant_004": ["clientes.csv", "ventas.xlsx", "notas_agenda.txt"],
    # tenant_005 no tiene nombres de archivo fijos: ni los cortes de ERP
    # (cambian de nombre cada corte) ni las facturas de proveedor (una por
    # factura recibida):
    "tenant_005": ["inventario.xlsx", "ERP_export_*.csv", "facturas_compra/*.pdf"],
}


def _credenciales() -> Credentials:
    if not TOKEN.exists():
        raise SystemExit(f"No encuentro {TOKEN} — corré antes 'python autorizar_drive.py'")
    creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        TOKEN.write_text(creds.to_json())
    return creds


def _buscar_o_crear_carpeta(servicio, nombre: str, padre_id: str | None) -> str:
    consulta = f"name = '{nombre}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
    if padre_id:
        consulta += f" and '{padre_id}' in parents"
    resultado = servicio.files().list(q=consulta, fields="files(id)").execute()
    encontradas = resultado.get("files", [])
    if encontradas:
        return encontradas[0]["id"]

    metadata = {"name": nombre, "mimeType": "application/vnd.google-apps.folder"}
    if padre_id:
        metadata["parents"] = [padre_id]
    carpeta = servicio.files().create(body=metadata, fields="id").execute()
    return carpeta["id"]


def _buscar_archivo(servicio, nombre: str, padre_id: str) -> str | None:
    consulta = f"name = '{nombre}' and '{padre_id}' in parents and trashed = false"
    resultado = servicio.files().list(q=consulta, fields="files(id)").execute()
    encontrados = resultado.get("files", [])
    return encontrados[0]["id"] if encontrados else None


def _subir_o_actualizar(servicio, ruta_local: Path, padre_id: str) -> None:
    media = MediaFileUpload(str(ruta_local), resumable=True)
    existente = _buscar_archivo(servicio, ruta_local.name, padre_id)
    if existente:
        servicio.files().update(fileId=existente, media_body=media).execute()
    else:
        servicio.files().create(
            body={"name": ruta_local.name, "parents": [padre_id]}, media_body=media
        ).execute()


def subir_datos_tenants() -> list[str]:
    """Sube los archivos de cada tenant dummy a su carpeta de Drive.
    Devuelve la lista de "tenant/archivo" subidos, para loguear."""
    servicio = build("drive", "v3", credentials=_credenciales())
    raiz_id = _buscar_o_crear_carpeta(servicio, CARPETA_RAIZ_NOMBRE, None)

    subidos = []
    for tenant, patrones in ARCHIVOS_POR_TENANT.items():
        carpeta_tenant_id = _buscar_o_crear_carpeta(servicio, tenant, raiz_id)
        carpeta_tenant = CARPETA / tenant
        for patron in patrones:
            for ruta in sorted(carpeta_tenant.glob(patron)):
                _subir_o_actualizar(servicio, ruta, carpeta_tenant_id)
                subidos.append(f"{tenant}/{ruta.name}")
    return subidos


if __name__ == "__main__":
    for item in subir_datos_tenants():
        print(f"subido: {item}")
