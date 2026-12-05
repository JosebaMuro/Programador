# Créditos e inspiración

CodeForge es código propio. Estas son las piezas de terceros que **incluye** y los proyectos cuyas **ideas**
ha adoptado (reimplementadas desde cero, sin copiar código).

## Incluido en los instaladores

| Proyecto | Licencia | Uso |
|---|---|---|
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | MIT | Motor de inferencia local (`llama-server`), compilado y empaquetado por plataforma |
| [CPython](https://www.python.org) | PSF | Python portable de los instaladores y de la app de Android |
| [python-build-standalone](https://github.com/astral-sh/python-build-standalone) | MPL-2.0 / BSD | Python portable que descargan los instaladores de PC (verificado con SHA-256) |
| [OpenSSL](https://www.openssl.org) | Apache-2.0 | Dentro del Python de la app de Android |
| [PyYAML](https://pyyaml.org), [requests](https://requests.readthedocs.io) | MIT, Apache-2.0 | Dependencias de Python |

Las licencias completas viajan en `prebuilt/<plataforma>/licenses/` y en `assets/licenses/` de la APK.

## Ideas adoptadas (versión 1.7)

| Proyecto | Licencia | Qué idea se tomó | Dónde está en CodeForge |
|---|---|---|---|
| [aider](https://github.com/Aider-AI/aider) | Apache-2.0 | Búsqueda/sustitución tolerante a la sangría para modelos que no copian el texto exacto; **mapa del repositorio** con los símbolos de los ficheros más referenciados; un **commit git por cambio** para poder deshacer | `edit_file` (`tools/builtin/fs.py`), `CodeGraph.repo_map` y `repo_map`, `agent.auto_commit` |
| [SWE-agent](https://github.com/SWE-agent/SWE-agent) | MIT | Interfaz agente-ordenador: **visor de ficheros por ventanas** con números de línea, **edición por rangos de líneas**, y **guardia de sintaxis** que rechaza ediciones que rompen el fichero | `read_file`, `edit_lines`, `_guarded_write` |
| [OpenHands](https://github.com/All-Hands-AI/OpenHands) | MIT | **Detector de bucles** (acciones repetidas, alternancias, mismo error) y recuperación; terminar solo con evidencia de que funciona | `codeforge/stuck.py`, `codeforge/verify.py` |
| [Open Interpreter](https://github.com/OpenInterpreter/open-interpreter) | AGPL-3.0 | Solo la idea general de un agente que ejecuta código en tu equipo con confirmación previa (ya presente en CodeForge desde la 1.0). No se ha usado nada de su código | `safety.mode: ask` |
| [Continue](https://github.com/continuedev/continue) | Apache-2.0 | Modelos locales como ciudadanos de primera, sin nube | `llm.allow_remote`, `offline` |

Gracias a todos sus autores.
