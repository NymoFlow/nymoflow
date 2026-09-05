"""Reglas de negocio de la Etapa B (Bronze→Silver).

Estructura calcada de `laboratorio-tenants/datos_comunes.py` + los scripts
que la usan (`docs/19` sección 4):

- `catalogo.py` — funciones reutilizables, genéricas, sin nada de un
  cliente en particular (promedio_periodo, suma_periodo, conteo_periodo,
  top_n, tasa_periodo, etc.). Cada una recibe una conexión con `search_path`
  ya fijado al esquema del cliente por `conectar_tenant()`, y consulta a
  tabla sin calificar (`events`, no `<esquema>.events`) — la misma función
  sirve para cualquier tenant.

- `<slug>.py` — un archivo por tenant, con una lista `REGLAS` que dice
  qué función del catálogo usar, con qué parámetros, y qué `indicador_key`
  ponerle al resultado. Un archivo nuevo no es un contenedor ni un proceso
  nuevo — es un módulo que el servicio importa por `slug`
  (`importlib.import_module`).

- `runner.py` — corre las reglas del tenant que corresponda, en secuencia,
  con `INSERT ... ON CONFLICT DO UPDATE` sobre la tabla `indicadores`.
  Errores de una regla no tumban las siguientes (`docs/19` sección 6).

Las reglas de negocio salen de la "Biblia del cliente" de cada tenant
(`laboratorio-tenants/tenant_00X/BIBLIA.md`), sección 8. Los indicadores
declarados en la biblia deben ser exactamente los que aparecen acá.
"""
