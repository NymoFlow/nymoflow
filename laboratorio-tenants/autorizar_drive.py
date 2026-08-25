"""Autorización de Google Drive — se corre UNA sola vez a mano.

Abre el navegador para que quien lo corra inicie sesión con la cuenta de
Google que va a ser dueña de las carpetas de Drive (`nymo.admin@gmail.com`,
ver docs/18-runbook-capa-bronze-daniel.md paso 9) y confirme el acceso.
Guarda el resultado en `.credenciales/token.json` — un token que se
refresca solo, así que después de esta corrida `sincronizar_diario.py`
puede subir archivos a Drive sin volver a pedir login nunca más (hasta que
se revoque el acceso desde la cuenta de Google).

Scope usado: `drive.file` (no `drive` completo) — la app solo puede ver o
tocar los archivos/carpetas que ella misma crea, nunca el resto del Drive
de la cuenta. Es el mínimo necesario para este trabajo.

Uso: python autorizar_drive.py
"""

from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

CARPETA = Path(__file__).parent
CLIENT_SECRET = CARPETA / ".credenciales" / "client_secret.json"
TOKEN = CARPETA / ".credenciales" / "token.json"

SCOPES = ["https://www.googleapis.com/auth/drive.file"]


def main() -> None:
    if not CLIENT_SECRET.exists():
        raise SystemExit(f"No encuentro {CLIENT_SECRET} — falta el client_secret.json de Google Cloud")

    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), SCOPES)
    credenciales = flow.run_local_server(port=0)

    TOKEN.write_text(credenciales.to_json())
    print(f"Listo — token guardado en {TOKEN}")
    print("A partir de ahora sincronizar_diario.py puede subir a Drive sin pedir login de nuevo.")


if __name__ == "__main__":
    main()
