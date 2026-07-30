---
name: sync-repo
description: Sincroniza este repositorio (NymoFlow) con GitHub — trae los commits del otro (Daniel/Sergio) al empezar a trabajar, y sube los cambios propios de forma segura al terminar. Invocar al inicio de cualquier sesión de Claude Code en este proyecto, y de nuevo antes de cerrarla si hubo cambios en archivos del repo (docs/, schema.sql, BITACORA.md, README.md, etc.).
---

# Sincronizar repositorio NymoFlow

Este repo lo trabajan dos personas (Daniel y Sergio), cada una con su propia sesión de Claude Code sobre su propio clon. La única forma en que la sesión de uno sabe lo que hizo el otro es a través de lo que quede commiteado y pusheado — por eso este skill corre en dos momentos: al empezar (traer lo nuevo) y al terminar (subir lo propio).

## 1. Al empezar la sesión — traer cambios

1. `git fetch origin` y `git status` para ver si hay commits nuevos en `origin/main` que no están localmente.
2. `git pull`. Si el hook de `SessionStart` ya lo hizo automáticamente al abrir la sesión, esto solo confirma que no hay nada pendiente — no hace falta repetirlo si ya se ve `Already up to date.` en el output del hook.
3. Si llegaron commits nuevos, resume brevemente qué cambió (`git log --oneline HEAD@{1}..HEAD` o `git diff --stat HEAD@{1}..HEAD`) — en particular si tocaron `BITACORA.md`, `schema.sql` o `docs/06-arquitectura-tecnica.md`, porque esos son los documentos vivos que definen el estado real del proyecto. Avisa al usuario qué trajo el otro antes de asumir cualquier contexto viejo.
4. Si hay un conflicto de merge, **no lo resuelvas solo** — muéstraselo al usuario tal cual y pregunta cómo proceder. Nunca uses `git checkout --theirs/--ours` ni `git reset --hard` para "resolverlo" sin que el usuario decida.

## 2. Al terminar la sesión (o en un punto de cierre natural) — subir cambios

1. `git status` — si no hay nada modificado ni sin trackear, no hay nada que hacer.
2. Si hay cambios:
   - Revisa qué archivos cambiaron (`git status`, `git diff`) y arma un mensaje de commit que refleje el motivo real, no solo "update files".
   - **Chequeo de seguridad obligatorio antes de commitear**: busca en el diff/archivos a stagear patrones de secretos — llaves privadas (`BEGIN OPENSSH PRIVATE KEY` / `BEGIN PRIVATE KEY`), tokens largos en hex/base64, contraseñas, cualquier valor que ya se haya visto en el `.env` del servidor o en Vaultwarden. Si aparece algo así, **no commitees** — avisa al usuario y espera instrucciones. Este repo ya tuvo un caso real de un token filtrado en `.claude/settings.local.json` (que por eso quedó en `.gitignore`), así que este paso no es opcional.
   - Si el trabajo de la sesión fue de infraestructura (servidor, base de datos, credenciales, etc.), confirma que `BITACORA.md` quede actualizado con lo que se hizo — si no lo está, actualízalo antes de commitear, no después.
   - Stagea archivos específicos (`git add <archivos>`), no `git add -A` a ciegas — revisa el resultado de `git status` después de agregar.
   - Commit con mensaje claro y el trailer `Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>`.
   - `git push`.
3. Nunca hagas `--force`, nunca reescribas historia, nunca uses `--no-verify`. Si algo de eso pareciera necesario, para y pregunta.
4. Aunque el usuario ya autorizó este flujo de sync como rutina (no hace falta preguntar "¿puedo pushear?" cada vez para cambios normales de documentación/infra de este repo), sigue siendo importante **contarle qué se subió** — un resumen de 1-2 líneas de qué se commiteó y pusheó, nunca hacerlo en silencio total.

## Notas

- El hook automático de `git pull` al iniciar sesión vive en `.claude/settings.local.json` (no se comparte por git, tiene una ruta absoluta específica de cada máquina). Si Sergio no lo tiene configurado en su clon, se le puede armar con el skill `update-config`, apuntando a la ruta de su propio clon.
- Este skill no reemplaza el trabajo de fondo de la sesión — es el housekeeping de git al principio y al final, para que las dos personas trabajando con Claude Code sobre este repo se mantengan sincronizadas sin tener que coordinarse manualmente por fuera del código.
