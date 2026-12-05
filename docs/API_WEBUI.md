# API de la WebUI

La WebUI es una página que habla con un servidor HTTP local (biblioteca estándar). Puedes usar la misma API
desde scripts. Con `--token`, añade la cabecera `X-Token: CLAVE` (o `?token=CLAVE`).

## Lectura (GET)

| Ruta | Devuelve |
|---|---|
| `/` | La página |
| `/api/status` | Modelo, llama-server, PyBox, política, tarea en curso, conocimiento (lecciones/skills/tareas), avatar |
| `/api/events?since=N` | **Server-Sent Events** con todo lo que hace el agente, desde el evento N |
| `/api/config` | `config.yaml` (texto) y la configuración efectiva |
| `/api/placement` | Dónde se carga cada componente (`components`: clave, etiqueta, valor), el acelerador de Android (`accel`) y el hardware detectado por la app (`hardware`) |
| `/api/themes` | Temas disponibles, el predeterminado, el modo y errores de temas propios |
| `/api/tools` | Herramientas, plugins con su historial, errores de carga |
| `/api/tool_source?name=X` | Código fuente de una herramienta |
| `/api/memory` | Lecciones, skills, historial y estadísticas de herramientas |
| `/api/files?path=P` · `/api/file?path=P[&raw=1]` | Explorador y contenido de ficheros del workspace |
| `/api/image?path=P` | Captura o imagen del workspace |
| `/api/avatar` | Imagen de avatar propia (si está configurada) |
| `/api/chat[?conv=ID]` | Conversaciones; con `conv`, sus mensajes y uso de tokens (`info`) |
| `/api/graph[?q=texto&limit=N]` | Grafo de memoria: nodos, relaciones, estadísticas y tipos (`q` = alrededor de una búsqueda) |
| `/api/graph?node=ID[&depth=N]` | Un nodo con sus relaciones y vecinos |
| `/api/graph?search=texto&k=N` | Búsqueda híbrida en el grafo |
| `/api/models` | Modelos instalados (`models`), resumen con papeles activos (`summary`) y descargas (`jobs`) |
| `/api/models?search=texto[&kind=T]` | Busca repositorios en Hugging Face |
| `/api/models?hf=usuario/repo` | Ficheros de modelo de un repositorio con tamaño y SHA-256 |
| `/api/tool_catalog` | Biblioteca de IA por categorías |

## Acciones (POST, JSON)

| Ruta | Cuerpo | Efecto |
|---|---|---|
| `/api/run` | `{"goal": "...", "images": [rutas]}` | Lanza una tarea |
| `/api/stop` | `{}` | Detiene la tarea tras el paso actual |
| `/api/answer` | `{"id": "...", "value": true/false/"texto"}` | Responde a un permiso o pregunta |
| `/api/upload` | binario + cabecera `X-Filename` | Sube una imagen para adjuntarla |
| `/api/config` | `{"yaml": "..."}` o `{"set": {"llm.temperature": 0.3}}` | Guarda la configuración (conserva comentarios; copia `.bak`) |
| `/api/theme` | `{"theme": "holograma", "mode": "auto"}` | Tema predeterminado |
| `/api/start_server` | `{}` | Arranca llama-server |
| `/api/file` | `{"path": "...", "content": "..."}` | Guarda un fichero del workspace |
| `/api/plugin` | `{"action": "rollback_tool", "args": {"name": "x"}}` | Gestiona plugins |
| `/api/chat` | `{"action": "send", "conv": ID o null, "text": "..."}` | Envía un mensaje (sin `conv` crea la conversación). Devuelve `reply`, `tools`, `learned`, `report` (tokens) |
| `/api/chat` | `{"action": "new"\|"rename"\|"delete"\|"export"\|"learn", "conv": ID, "title"?}` | Gestiona conversaciones |
| `/api/models` | `{"action": "activate", "path", "role"?, "weight"?}` · `deactivate` (`role`, `path`?) · `weight` (`path`, `weight`) · `meta` (`path`, `kind`?, `alias`?, `notes`?) · `delete` (`path`, `confirm: "BORRAR"`) · `add_folder` / `remove_folder` (`folder`) · `import` (`src`, `kind`?, `move`?) · `download` (`repo` + `filename`, o `url`; `kind`?) · `apply` · `generate` (`prompt`, `negative`?, `steps`?, `seed`?) | Gestor de modelos |
| `/api/graph` | `{"action": "add_node", "label", "type", "content"}` · `update_node` · `delete_node` · `add_edge` (`src`, `dst` = id o etiqueta, `relation`) · `delete_edge` · `merge` (`keep`, `remove`) · `learn` (`text`) · `export` · `import` (`data`) · `import_memory` · `prune` · `reembed` · `clear` (`confirm: "BORRAR"`) | Gestor del grafo |

## Eventos

Cada evento: `{"id", "ts", "kind", "data"}`.

| `kind` | `data` |
|---|---|
| `task_start` | `goal`, `images` |
| `status` | `text` |
| `recall` | `lessons`, `skills` (cuántos se recuperaron) |
| `plan` | `analysis`, `steps`, `success_criteria` |
| `act` | `thought`, `action`, `args` |
| `observe` | `step`, `action`, `args`, `ok`, `result`, `images` |
| `verify` | `ok`, `feedback` |
| `reflect` | `summary`, `lessons`, `skill` |
| `confirm` / `ask` | `id`, `text` (responder con `/api/answer`) |
| `answered` | `id`, `answer` |
| `task_end` | `status`, `steps`, `answer`, `files`, `checkpoint` |
| `chat_start` / `chat_done` | `conv` |
| `chat_step` | `tool`, `args`, `thought`, `ok`, `result` (herramienta del chat en curso) |
| `chat_learn` | `nodes`, `edges`, `triples` |
| `chat_error` | `conv`, `error` |
| `model_download` | `id`, `name`, `dest`, `status` (`descargando`, `terminado`, `error`), `done`, `total`, `error` |

## Ejemplo

```bash
curl -s -X POST localhost:7860/api/run -d '{"goal":"crea fib.py con tests"}'
curl -N localhost:7860/api/events          # seguir el progreso
```
