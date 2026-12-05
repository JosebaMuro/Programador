# Arquitectura

## Visión general

```
             ┌──────────── CLI (codeforge run/chat)  ·  WebUI (HTTP + SSE) ────────────┐
             │                                                                          │
             ▼                                                                          ▼
       ┌──────────┐   grafo de estados   ┌──────────────────────────────────────────────────┐
       │  Agent   │ ───────────────────► │ recall → plan → act → execute → verify → reflect │
       └────┬─────┘                      └──────────────────────────────────────────────────┘
            │ Context (lo que reciben las herramientas)
   ┌────────┼──────────┬──────────────┬───────────────┬──────────────┬─────────────┐
   ▼        ▼          ▼              ▼               ▼              ▼             ▼
  LLM    Memory    ToolRegistry    Sandbox         Policy        CodeGraph     backups
llama.cpp SQLite  integradas +     (PyBox)        seguridad     del código    y papelera
                  plugins
```

## Módulos

| Fichero | Responsabilidad |
|---|---|
| `codeforge/config.py` | Carga `config.yaml` sobre los valores por defecto; acceso `cfg.get_path("a.b")` |
| `codeforge/llm.py` | Backends `ServerLLM` (llama-server), `InprocLLM` (llama-cpp-python), `MockLLM`; JSON robusto, mensajes con imágenes, embeddings |
| `codeforge/graph.py` | Motor de grafo de estados genérico con aristas condicionales y checkpoints |
| `codeforge/agent.py` | `Context`, `Agent`, nodos del grafo, prompts, verificación y reflexión |
| `codeforge/verify.py` | Verificación con evidencia: qué cambió, ficheros pedidos, sintaxis, tests por ecosistema |
| `codeforge/stuck.py` | Detector de bucles del agente |
| `codeforge/memory.py` | Memoria persistente: episodios, lecciones, skills, estadísticas de herramientas, hechos |
| `codeforge/codegraph.py` | Grafo de conocimiento del código del workspace |
| `codeforge/safety.py` | Política de permisos para acciones en el anfitrión |
| `codeforge/sandbox.py` | Fachada del contenedor PyBox y sus backends |
| `codeforge/pybox/linux_init.py` | Arranque del contenedor en Linux (namespaces, pivot_root, seccomp) |
| `codeforge/pybox/windows_job.py` | Lanzador con Job Objects en Windows |
| `codeforge/tools/base.py` | `@tool`, `ToolSpec`, `ToolResult`, `ToolRegistry` con recarga en caliente |
| `codeforge/tools/validate.py` | Validador de herramientas candidatas (se ejecuta dentro de PyBox) |
| `codeforge/tools/builtin/*.py` | Las 145 herramientas integradas (42 básicas, 3 de modelos, 100 de IA) |
| `codeforge/webui/` | Servidor HTTP (biblioteca estándar), página única, temas (`themes/*.json`) |
| `codeforge/hardware.py` | Detección de CPU/RAM/GPU/driver/Vulkan y recomendaciones de ajuste |
| `codeforge/drivers.py` | Comprobación e instalación de drivers desde fuentes oficiales |
| `codeforge/provision.py` | Descarga/compilación de llama.cpp, descarga verificada del modelo, ajuste de `config.yaml`, prueba final |
| `installer/` | Instalador común (`install.py`), arranques por plataforma (`bootstrap.sh`, `bootstrap.ps1`), NSIS (`codeforge.nsi`), `build.py` y `build_llama.sh` (compila llama-server portable) |
| `prebuilt/` | `llama-server` compilado por plataforma, que viaja dentro de cada instalador |
| `codeforge/__main__.py` | Línea de comandos |
| `scripts/gen_tools_doc.py` | Genera la referencia de herramientas a partir del código |

## La capa LLM

`ServerLLM` habla con `llama-server` mediante su API compatible con OpenAI (`/v1/chat/completions`).
Si el servidor no responde, lo arranca con `-m`, `--mmproj`, `-c`, `-ngl` y `--jinja`.

- **Salida estructurada.** Cada llamada que necesita JSON envía `response_format` con un **esquema
  JSON**; llama.cpp lo convierte en una gramática GBNF y el modelo *no puede* generar otra cosa. En el
  paso `act`, el esquema tiene una alternativa por herramienta con sus argumentos obligatorios y tipos:
  el modelo no puede inventarse herramientas ni olvidar argumentos. Los textos libres llevan `maxLength`
  para que el JSON siempre cierre. Si aun así algo falla (respuesta truncada, error del servidor),
  `chat_json` reintenta y, si no lo consigue, el nodo lo registra como paso fallido y el agente sigue.
- **Visión.** Las imágenes se envían como `image_url` con data-URI base64 (formato OpenAI), que
  llama-server procesa con el `mmproj`.
- **Embeddings.** `/embedding` de llama-server si está activo; si no, un embedding por hashing de
  n-gramas (sin dependencias), suficiente para recuperar lecciones parecidas.

## El grafo del agente

```
recall ─► plan ─► act ─► execute ─┬─► act                (siguiente paso)
           ▲                      ├─► plan               (N fallos seguidos o bucle → replanificar)
           └──────────────────────┤
                                  ├─► verify ─┬─► reflect ─► FIN
                                  │           └─► act               (falta algo → seguir)
                                  └─► reflect                       (límite de pasos o detenido)
```

| Nodo | Qué hace |
|---|---|
| `recall` | Busca en memoria lecciones y procedimientos parecidos al objetivo, los hechos conocidos, el árbol del workspace y el **mapa del código** (ficheros más usados con sus funciones); guarda una foto del workspace para saber después qué cambió |
| `plan` | Pide al modelo un análisis, pasos concretos y **criterios de éxito verificables**. Si viene de fallos, recibe el historial y debe proponer un plan distinto |
| `act` | Construye el prompt (reglas + catálogo de herramientas con su fiabilidad + conocimiento recuperado + plan + historial) y obtiene `{thought, action, args}` |
| `execute` | Ejecuta la herramienta, registra estadística, guarda el resultado (y las imágenes que devuelva, que el modelo verá en el paso siguiente). Detecta bucles (ver abajo): si el agente se atasca, recibe un aviso y se replanifica en el acto |
| `verify` | Comprobaciones con evidencia (abajo) y, solo si pasan, un juicio del modelo sobre los criterios. Si falla, vuelve a `act` con el motivo (máximo 3 intentos) |
| `reflect` | Extrae lecciones y, si fue un éxito, un procedimiento reutilizable; refuerza o penaliza las lecciones usadas; guarda el episodio |

### Verificación con evidencia

Los modelos locales pequeños tienden a decir «terminado» sin haber hecho el trabajo (con
SmolLM2-135M, la 1.5.3 aceptaba un `finish` en el primer paso sin ningún fichero creado). Desde la 1.7.0,
`finish` solo se acepta si pasan estas comprobaciones deterministas (`codeforge/verify.py`), como en
SWE-agent y OpenHands, donde lo que cuenta es que los tests pasen:

1. **Trabajo real**: si la tarea pide crear o cambiar algo, tiene que haber ficheros nuevos o cambiados
   (se compara con la foto tomada en `recall`, así que cuenta también lo que se hizo con `run_shell`) o
   acciones con éxito.
2. **Ficheros pedidos**: cada nombre de fichero que aparece en el objetivo debe existir.
3. **Sintaxis** de todo lo cambiado: Python, JSON, YAML, TOML, shell (`bash -n`), JavaScript (`node --check`).
4. **Tests** del proyecto, según el ecosistema: pytest/unittest, `npm test`, `go test ./...`, `cargo test`.
   Si el objetivo pide tests y no existe ninguno, también es un fallo.

Lo comprobado se guarda como *evidencia*: el procedimiento reutilizable (skill) solo se aprende si hubo
evidencia real (tests superados o ficheros pedidos) y más de un paso, y las lecciones de menos de cinco
palabras se descartan, para que un modelo flojo no llene la memoria de basura.

### Detector de bucles (`codeforge/stuck.py`)

Inspirado en el *StuckDetector* de OpenHands. Tras cada paso se buscan cuatro patrones: la misma acción
con los mismos argumentos 3 veces; dos acciones alternándose 3 veces; el mismo error 3 veces seguidas; 8
pasos solo leyendo. Si aparece uno, el agente recibe un aviso explicando el problema y se **replanifica de
inmediato** con el historial.

### Edición de código (ideas de aider y SWE-agent)

- `edit_file` busca primero el fragmento exacto; si no está, tolera espacios finales y una **sangría
  distinta**, y re-sangra el texto nuevo con la diferencia (la técnica de aider para bloques
  SEARCH/REPLACE de modelos que no copian el texto al carácter).
- `edit_lines` edita por números de línea, tal como los muestra `read_file` (la interfaz de SWE-agent).
- **Guardia de sintaxis**: una edición que rompe un fichero que estaba bien **no se aplica** y el modelo
  recibe el error con la línea (el *linter guard* de SWE-agent). Cada edición devuelve su diff.
- `read_file` muestra ventanas de 400 líneas con aviso de cuántas quedan, para no ahogar el contexto.
- Si el workspace es un repositorio git, cada tarea verificada queda en su propio commit
  (`agent.auto_commit`, como hace aider), así que deshacer es un `git revert`.

### FreeLLMAPI con respaldo local

`build_llm` crea, con `llm.backend: freellmapi` (predeterminado), un `FallbackLLM`: primero `FreeLLMAPI`
(cliente OpenAI del router [FreeLLMAPI](FREELLMAPI.md) en `127.0.0.1:3001`/`:31415`, clave Bearer, `model:
auto`; con esquema pide `json_object` y describe el esquema en un mensaje de sistema). Si el router no
responde, rechaza la clave o falla a mitad de tarea, pasa a `local_llm` (llama-server o llama-cpp-python) y
reintenta el router a los 5 minutos. Un `ContextOverflowError` no provoca el cambio: quien llama acorta el
prompt. Los embeddings son siempre locales. Con `offline: true` se construye directamente `ServerLLM`.

### Inferencia local

`ServerLLM` y `FreeLLMAPI` rechazan una URL que no sea de esta máquina (salvo `llm.allow_remote: true` para
un servidor tuyo en otro equipo) e ignoran los proxys del sistema. Con `offline: true` las herramientas
que usan internet ni se ofrecen al modelo ni se pueden ejecutar.

**Historial compacto.** El modelo ve con detalle los últimos 8 pasos y una línea por cada paso
anterior (✓/✗ + acción), para que las tareas largas quepan en el contexto.

**Checkpoints.** Tras cada transición, el estado completo se guarda en JSON; `codeforge resume`
continúa desde el nodo en que se quedó.

## Memoria y aprendizaje

SQLite con cinco tablas:

| Tabla | Contenido |
|---|---|
| `episodes` | Cada tarea: objetivo, estado, resumen, pasos, ficheros |
| `lessons` | Lecciones generalizables con embedding, **puntuación** y nº de usos |
| `skills` | Procedimientos de tareas exitosas, con éxitos/fallos |
| `tool_stats` | Por herramienta: éxitos, fallos, tiempo total, último error |
| `facts` | Hechos clave/valor (sobre tu entorno o preferencias) |

Cómo aprende:

- **Recuperación**: relevancia = similitud coseno × (0,7 + 0,3·tanh(puntuación)). Las lecciones que
  han funcionado pesan más.
- **Refuerzo**: al acabar una tarea, las lecciones que se usaron suben +0,3 si fue un éxito y bajan
  −0,4 si fracasó. Por debajo de −2 se **olvidan** (se borran).
- **Deduplicación**: una lección casi idéntica a otra existente (coseno > 0,95) no se duplica; refuerza la existente (+0,5).
- **Procedimientos**: se ordenan por similitud × fiabilidad bayesiana ((éxitos+1)/(total+2)).
- **Herramientas**: la tasa de éxito de cada una aparece en el catálogo que ve el modelo, que tiende
  a evitar las poco fiables… o a mejorarlas con `update_tool`.

### Grafo de conocimiento (`kgraph.py`)

Tablas `kg_nodes` (etiqueta, tipo, contenido, embedding, peso, usos, origen) y `kg_edges` (origen, destino,
relación, peso) en la misma `memory.db`. Tipos: concepto, hecho, persona, proyecto, herramienta, lección,
preferencia, documento, fragmento, tarea, resumen. Añadir un nodo que ya existe (misma etiqueta y tipo) lo
**refuerza** (+0,2 de peso) y completa su contenido. La búsqueda es híbrida: 0,65·coseno + 0,35·palabras,
ponderada por el peso. `context_for` devuelve los nodos relevantes con sus relaciones para el prompt.

Quién lo llena: el chat (tripletas sujeto–relación–objeto extraídas de tus afirmaciones, `/aprende`,
documentos troceados), el agente (`recall` lo consulta al empezar; `reflect` guarda la tarea, sus lecciones
y el procedimiento como nodos unidos), las herramientas `remember`, `graph_link` y `llm_extract_triples`, y
tú desde el gestor de la WebUI.

### Gestor de memoria y límite de tokens (`memmanager.py`)

Tablas `conversations` (título, resumen acumulado, hasta qué mensaje está resumido) y `messages`.
`budget()` = (contexto − respuesta) × 0,92 − 64. Al armar el contexto de un mensaje:

1. Conocimiento del grafo, recortado a ≤25 % del presupuesto.
2. Si los mensajes no caben, la **mitad más antigua** se pasa a un resumen incremental (el resumen anterior +
   esos turnos → resumen nuevo) y se repite hasta que quepan. Los mensajes originales no se borran.
3. Si aun así el último mensaje es enorme, se recorta conservando principio y final.

Los tokens se estiman (3,2 caracteres/token) y, en textos largos, se cuentan exactos con `/tokenize` de
llama-server. Para textos de cualquier tamaño, `map_reduce` trocea por párrafos/líneas/frases con solape,
procesa cada trozo y combina los resultados (recursivo, hasta 4 niveles). Lo usan el chat (mensajes
enormes), los resúmenes y las herramientas `llm_*`.

### Chat (`chat.py`)

Cada mensaje: comandos → troceo si es enorme → contexto (grafo + lecciones + historial que cabe) → el
modelo responde o usa herramientas (JSON con gramática: `responder` o una de las herramientas
seleccionadas; máx. `chat.max_tool_calls`) → se guarda la respuesta → aprendizaje en el grafo.

## Grafo del código (`code_graph`)

Indexa el workspace: Python con `ast` (preciso: clases, funciones, métodos, llamadas, imports,
herencia) y JS/TS/Kotlin/Java/Go/Rust/C/C++ con expresiones regulares (definiciones e imports).
Consultas: `summary`, `find`, `callers`, `callees` e `impact` (todo lo que depende transitivamente de
un símbolo, hasta 3 niveles). `repo_map` (y el nodo `recall`) da un **mapa del repositorio** al estilo
de aider: los ficheros más referenciados desde otros primero, cada uno con sus clases, funciones y
métodos con argumentos y número de línea, recortado a un presupuesto de caracteres. Se reconstruye automáticamente cuando el agente modifica ficheros y se
guarda en `workspace/.codeforge/codegraph.json`.

## Registro de herramientas

Una herramienta es una función `fn(ctx, **args)` decorada con `@tool(...)`. El registro carga las
integradas (`codeforge/tools/builtin/`) y los plugins de `data/tools/*.py`. Antes de cada paso
comprueba la fecha de modificación de los plugins y recarga los que cambiaron (o elimina los
borrados, restaurando la integrada si la habían sustituido). Ver [Herramientas](HERRAMIENTAS.md).

`ToolRegistry.call` valida argumentos obligatorios, descarta argumentos desconocidos, aplica la
política si el ámbito es `host`, captura excepciones (el agente ve el error y la traza) y mide el tiempo.

## WebUI

Servidor `ThreadingHTTPServer` de la biblioteca estándar. El `Runner` ejecuta las tareas en un hilo
y publica cada evento del agente en una cola; el navegador los recibe por **Server-Sent Events**
(con reconexión y reanudación por id). Las confirmaciones de seguridad y las preguntas del agente
bloquean el hilo de la tarea hasta que respondes en la página. Ver [API de la WebUI](API_WEBUI.md).
