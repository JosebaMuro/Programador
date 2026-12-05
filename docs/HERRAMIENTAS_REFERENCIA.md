# Referencia de herramientas integradas

> Generado automáticamente con `python scripts/gen_tools_doc.py` a partir del código. No editar a mano.

Total: **145 herramientas** integradas (+ las que cree el agente). Parámetros marcados con `?` son opcionales.

De ellas, **100** forman la biblioteca de IA (etiqueta `ia`): en cada paso solo se envían al modelo las más relevantes y el resto se encuentra con `find_tools`.

## Ficheros

### `delete_path`

Borra un fichero o directorio (se guarda copia en la papelera del workspace).

- **Ámbito:** workspace
- **Firma:** `delete_path(path: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | sí |  |

### `edit_file`

Reemplaza un fragmento de un fichero (old) por otro (new). old debe ser único; tolera diferencias de sangría y espacios finales.

- **Ámbito:** workspace
- **Firma:** `edit_file(path: string, old: string, new: string, replace_all?: boolean)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | sí |  |
| `old` | string | sí | texto a sustituir (copiado del fichero) |
| `new` | string | sí |  |
| `replace_all` | boolean | no |  |

### `edit_lines`

Sustituye las líneas start..end (incluidas, numeradas como en read_file) por content. Para insertar sin borrar usa end = start - 1; para añadir al final, start = nº de líneas + 1.

- **Ámbito:** workspace
- **Firma:** `edit_lines(path: string, start: integer, end: integer, content: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | sí |  |
| `start` | integer | sí |  |
| `end` | integer | sí |  |
| `content` | string | sí |  |

### `list_dir`

Lista el árbol de un directorio.

- **Ámbito:** workspace
- **Firma:** `list_dir(path?: string, depth?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no |  |
| `depth` | integer | no |  |

### `read_file`

Lee un fichero de texto con números de línea (por ventanas de 400 líneas; usa start/end para ver otra parte).

- **Ámbito:** workspace
- **Firma:** `read_file(path: string, start?: integer, end?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | sí |  |
| `start` | integer | no | línea inicial (1) |
| `end` | integer | no | línea final incluida |

### `search_code`

Busca una expresión regular en los ficheros (como grep -n).

- **Ámbito:** workspace
- **Firma:** `search_code(pattern: string, path?: string, glob?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `pattern` | string | sí |  |
| `path` | string | no |  |
| `glob` | string | no | p.ej. *.py |

### `undo_file`

Restaura la última copia de seguridad de un fichero modificado por el agente.

- **Ámbito:** workspace
- **Firma:** `undo_file(path: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | sí |  |

### `write_file`

Crea o sobrescribe un fichero con el contenido completo.

- **Ámbito:** workspace
- **Firma:** `write_file(path: string, content: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | sí |  |
| `content` | string | sí |  |

## Ejecución, tests y paquetes

### `git`

Ejecuta git dentro del workspace (status, diff, add, commit, log, clone, branch…).

- **Ámbito:** workspace
- **Firma:** `git(args: string, cwd?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `args` | string | sí | argumentos, p.ej. 'status -s' |
| `cwd` | string | no |  |

### `install_package`

Instala un paquete. manager: pip | npm (en el contenedor PyBox, con red solo para la instalación) | apt | winget | choco | brew (en el anfitrión, pide permiso).

- **Ámbito:** workspace
- **Firma:** `install_package(package: string, manager?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `package` | string | sí |  |
| `manager` | string | no |  |

### `lint_code`

Comprueba el código con ruff (o py_compile). strict=false: solo errores reales (sintaxis, nombres no definidos); strict=true: también estilo.

- **Ámbito:** contenedor PyBox
- **Firma:** `lint_code(path: string, strict?: boolean)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | sí |  |
| `strict` | boolean | no |  |

### `run_python`

Ejecuta un fragmento de código Python en el sandbox y devuelve su salida.

- **Ámbito:** contenedor PyBox
- **Firma:** `run_python(code: string, cwd?: string, timeout?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `code` | string | sí |  |
| `cwd` | string | no |  |
| `timeout` | integer | no |  |

### `run_shell`

Ejecuta un comando de shell. target=sandbox (aislado, por defecto) o host (sistema anfitrión).

- **Ámbito:** contenedor PyBox
- **Firma:** `run_shell(command: string, cwd?: string, target?: string, timeout?: integer, network?: boolean)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `command` | string | sí |  |
| `cwd` | string | no | relativo al workspace |
| `target` | string | no | Valores: `sandbox`, `host` |
| `timeout` | integer | no |  |
| `network` | boolean | no |  |

### `run_tests`

Ejecuta los tests del proyecto (pytest si está en el entorno del contenedor, si no unittest).

- **Ámbito:** contenedor PyBox
- **Firma:** `run_tests(path?: string, args?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no | directorio o fichero de tests |
| `args` | string | no |  |

## Web y navegador

### `browser`

Controla un navegador Chromium: action=open|click|type|press|scroll|text|screenshot|eval|back|links. Para click/type usa 'selector' CSS o 'text' visible. Devuelve captura para visión cuando procede.

- **Ámbito:** workspace
- **Firma:** `browser(action: string, url?: string, selector?: string, text?: string, value?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `action` | string | sí |  |
| `url` | string | no |  |
| `selector` | string | no |  |
| `text` | string | no |  |
| `value` | string | no | texto a escribir / tecla / js |

### `download_file`

Descarga un fichero de una URL al workspace.

- **Ámbito:** workspace
- **Firma:** `download_file(url: string, dest: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `url` | string | sí |  |
| `dest` | string | sí | ruta en el workspace |

### `fetch_url`

Descarga una página web y devuelve su texto legible (o JSON/crudo).

- **Ámbito:** workspace
- **Firma:** `fetch_url(url: string, raw?: boolean, max_chars?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `url` | string | sí |  |
| `raw` | boolean | no |  |
| `max_chars` | integer | no |  |

### `web_search`

Busca en internet y devuelve título, URL y resumen de los resultados.

- **Ámbito:** workspace
- **Firma:** `web_search(query: string, n?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `query` | string | sí |  |
| `n` | integer | no |  |

## Control del sistema anfitrión

### `clipboard`

Lee (sin 'text') o escribe el portapapeles del anfitrión.

- **Ámbito:** **anfitrión** (pasa por la política)
- **Firma:** `clipboard(text?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no |  |

### `keyboard`

Teclado: escribe 'text' o pulsa 'keys' (combinación, p.ej. ['ctrl','s']).

- **Ámbito:** **anfitrión** (pasa por la política)
- **Firma:** `keyboard(text?: string, keys?: array)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no |  |
| `keys` | array | no |  |

### `mouse`

Ratón: action=click|double|right|move|drag|scroll en coordenadas reales de pantalla.

- **Ámbito:** **anfitrión** (pasa por la política)
- **Firma:** `mouse(action: string, x?: integer, y?: integer, x2?: integer, y2?: integer, amount?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `action` | string | sí |  |
| `x` | integer | no |  |
| `y` | integer | no |  |
| `x2` | integer | no |  |
| `y2` | integer | no |  |
| `amount` | integer | no |  |

### `open_app`

Abre una aplicación, fichero o URL con el programa predeterminado del sistema.

- **Ámbito:** **anfitrión** (pasa por la política)
- **Firma:** `open_app(target: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `target` | string | sí |  |

### `processes`

Lista procesos (filtro opcional) o termina uno con action=kill y pid.

- **Ámbito:** **anfitrión** (pasa por la política)
- **Firma:** `processes(action?: string, filter?: string, pid?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `action` | string | no | Valores: `list`, `kill` |
| `filter` | string | no |  |
| `pid` | integer | no |  |

### `screenshot`

Captura la pantalla del anfitrión (con rejilla de coordenadas) para analizarla con visión.

- **Ámbito:** **anfitrión** (pasa por la política)
- **Firma:** `screenshot(grid?: boolean, region?: array)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `grid` | boolean | no |  |
| `region` | array | no | [x,y,ancho,alto] |

### `system_info`

Información del sistema anfitrión: SO, CPU, RAM, disco, GPU, Python.

- **Ámbito:** workspace
- **Firma:** `system_info()`

## Visión

### `analyze_image`

Describe o responde preguntas sobre una imagen (captura, diagrama, UI, error en pantalla…).

- **Ámbito:** workspace
- **Firma:** `analyze_image(path: string, question?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | sí |  |
| `question` | string | no |  |

### `click_element`

Localiza visualmente un elemento ('botón Guardar', 'icono de Chrome') y hace clic en él.

- **Ámbito:** **anfitrión** (pasa por la política)
- **Firma:** `click_element(description: string, double?: boolean)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `description` | string | sí |  |
| `double` | boolean | no |  |

### `locate_on_screen`

Encuentra un elemento de la pantalla por descripción y devuelve sus coordenadas reales.

- **Ámbito:** **anfitrión** (pasa por la política)
- **Firma:** `locate_on_screen(description: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `description` | string | sí |  |

## Conocimiento, memoria e interacción

### `ask_user`

Pregunta algo al usuario cuando falta información imprescindible (úsalo con moderación).

- **Ámbito:** workspace
- **Firma:** `ask_user(question: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `question` | string | sí |  |

### `code_graph`

Consulta el grafo del código: query=summary|find|callers|callees|impact.

- **Ámbito:** workspace
- **Firma:** `code_graph(query: string, name?: string, path?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `query` | string | sí |  |
| `name` | string | no | símbolo o fichero |
| `path` | string | no | subdirectorio a analizar |

### `find_tools`

Busca entre TODAS las herramientas (incluidas las 100 de IA) las útiles para algo; después podrás usarlas.

- **Ámbito:** workspace
- **Firma:** `find_tools(need: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `need` | string | sí | qué quieres hacer |

### `graph_link`

Guarda conocimiento en el grafo de memoria: una relación sujeto —relación→ objeto (o un nodo suelto).

- **Ámbito:** workspace
- **Firma:** `graph_link(subject: string, relation?: string, object?: string, subject_type?: string, object_type?: string, detail?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `subject` | string | sí |  |
| `relation` | string | no |  |
| `object` | string | no |  |
| `subject_type` | string | no | concepto|hecho|persona|proyecto|herramienta|preferencia… |
| `object_type` | string | no |  |
| `detail` | string | no |  |

### `graph_search`

Busca en el grafo de memoria (conceptos, hechos, documentos…) y muestra sus relaciones.

- **Ámbito:** workspace
- **Firma:** `graph_search(query: string, k?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `query` | string | sí |  |
| `k` | integer | no |  |

### `recall`

Busca en la memoria a largo plazo lecciones y procedimientos relevantes.

- **Ámbito:** workspace
- **Firma:** `recall(query: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `query` | string | sí |  |

### `remember`

Guarda en memoria a largo plazo una lección o un hecho (kind=lesson|fact).

- **Ámbito:** workspace
- **Firma:** `remember(text: string, kind?: string, key?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | sí |  |
| `kind` | string | no |  |
| `key` | string | no |  |

### `repo_map`

Mapa del proyecto: ficheros más importantes con sus clases y funciones (firma y línea).

- **Ámbito:** workspace
- **Firma:** `repo_map(path?: string, max_chars?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no | subdirectorio (opcional) |
| `max_chars` | integer | no |  |

## Toolsmith (herramientas auto-actualizables)

### `create_tool`

Crea una NUEVA herramienta (plugin Python con @tool) validada con tests propios. El código debe importar `from codeforge.tools.base import tool, ToolResult`; la función recibe ctx (workspace, sandbox, policy, llm, memory) y los argumentos. Los tests usan tools['nombre'](**args) y assert.

- **Ámbito:** workspace
- **Firma:** `create_tool(name: string, code: string, tests: string, reason?: string, override?: boolean)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `name` | string | sí | nombre del plugin (identificador) |
| `code` | string | sí |  |
| `tests` | string | sí |  |
| `reason` | string | no | para qué sirve |
| `override` | boolean | no | permitir sustituir una integrada |

### `delete_tool`

Desactiva un plugin propio (se conserva el historial; si sustituía a una integrada, la restaura).

- **Ámbito:** workspace
- **Firma:** `delete_tool(name: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `name` | string | sí |  |

### `list_plugins`

Lista los plugins creados por el agente, sus versiones y errores de carga.

- **Ámbito:** workspace
- **Firma:** `list_plugins()`

### `rollback_tool`

Revierte un plugin a una versión anterior (por defecto, la previa).

- **Ámbito:** workspace
- **Firma:** `rollback_tool(name: string, version?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `name` | string | sí |  |
| `version` | integer | no |  |

### `update_tool`

Mejora/corrige un plugin existente con nueva versión (se valida y se archiva la anterior).

- **Ámbito:** workspace
- **Firma:** `update_tool(name: string, code: string, tests?: string, reason: string, override?: boolean)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `name` | string | sí |  |
| `code` | string | sí |  |
| `tests` | string | no |  |
| `reason` | string | sí |  |
| `override` | boolean | no |  |

### `view_tool`

Muestra el código fuente de cualquier herramienta (integrada o plugin) y su historial.

- **Ámbito:** workspace
- **Firma:** `view_tool(name: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `name` | string | sí | nombre de herramienta o de plugin |

## Gestor de modelos e imágenes

### `activate_model`

Activa un modelo en su papel (lenguaje, visión, embeddings, imagen, LoRA con peso, ControlNet, VAE…). Los de lenguaje se aplican al reiniciar llama-server.

- **Ámbito:** **anfitrión** (pasa por la política)
- **Firma:** `activate_model(path: string, role?: string, weight?: number)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | sí | ruta o nombre del fichero |
| `role` | string | no | papel (vacío = el de su tipo) |
| `weight` | number | no | peso de la LoRA |

### `generate_image`

Genera una imagen con el modelo de imagen activo (más LoRA, VAE y ControlNet activos) usando stable-diffusion.cpp. Devuelve la ruta del PNG en el workspace.

- **Ámbito:** workspace
- **Firma:** `generate_image(prompt: string, negative?: string, width?: integer, height?: integer, steps?: integer, seed?: integer, init_image?: string, control_image?: string, out?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `prompt` | string | sí |  |
| `negative` | string | no |  |
| `width` | integer | no |  |
| `height` | integer | no |  |
| `steps` | integer | no |  |
| `seed` | integer | no |  |
| `init_image` | string | no | imagen base (img2img) |
| `control_image` | string | no | imagen guía para ControlNet |
| `out` | string | no | ruta de salida en el workspace |

### `installed_models`

Lista los modelos de IA instalados (lenguaje, visión, embeddings, imagen, LoRA, ControlNet, VAE…) y cuáles están activos.

- **Ámbito:** workspace
- **Firma:** `installed_models(kind?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `kind` | string | no | filtra por tipo: llm, vision, embedding, image, lora, controlnet, vae, text_encoder, textual_inversion, upscaler, audio, other |

## Biblioteca IA · texto y PLN

### `chunk_text`

Trocea un texto largo en fragmentos de N tokens (para RAG o para procesarlo por partes).

- **Ámbito:** workspace
- **Firma:** `chunk_text(text?: string, path?: string, max_tokens?: integer, overlap?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace con el texto |
| `max_tokens` | integer | no |  |
| `overlap` | integer | no |  |

### `count_tokens`

Cuenta los tokens de un texto (exacto con el tokenizador del modelo si está disponible).

- **Ámbito:** workspace
- **Firma:** `count_tokens(text?: string, path?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace con el texto |

### `detect_language`

Detecta el idioma de un texto (es, en, fr, de, it, pt).

- **Ámbito:** workspace
- **Firma:** `detect_language(text?: string, path?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace con el texto |

### `edit_distance`

Distancia de edición (Levenshtein) y ratio de parecido entre dos cadenas.

- **Ámbito:** workspace
- **Firma:** `edit_distance(a: string, b: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `a` | string | sí |  |
| `b` | string | sí |  |

### `extract_entities`

Extrae entidades con patrones: emails, urls, teléfonos, fechas, números, importes, hashtags, menciones y nombres propios.

- **Ámbito:** workspace
- **Firma:** `extract_entities(text?: string, path?: string, kinds?: array)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace con el texto |
| `kinds` | array | no |  |

### `extract_keywords`

Palabras clave de un texto por TF-IDF (frente a sus propias frases).

- **Ámbito:** workspace
- **Firma:** `extract_keywords(text?: string, path?: string, top?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace con el texto |
| `top` | integer | no |  |

### `fuzzy_match`

Busca las opciones más parecidas a una consulta (tolerante a erratas).

- **Ámbito:** workspace
- **Firma:** `fuzzy_match(query: string, choices: array, top?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `query` | string | sí |  |
| `choices` | array | sí | lista de cadenas |
| `top` | integer | no |  |

### `jaccard_similarity`

Similitud de Jaccard entre los conjuntos de palabras de dos textos.

- **Ámbito:** workspace
- **Firma:** `jaccard_similarity(a: string, b: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `a` | string | sí |  |
| `b` | string | sí |  |

### `ngrams`

N-gramas más frecuentes (bigramas, trigramas…) de un texto.

- **Ámbito:** workspace
- **Firma:** `ngrams(text?: string, path?: string, n?: integer, top?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace con el texto |
| `n` | integer | no |  |
| `top` | integer | no |  |

### `normalize_text`

Normaliza texto: minúsculas, sin acentos, sin signos, espacios simples.

- **Ámbito:** workspace
- **Firma:** `normalize_text(text?: string, path?: string, lower?: boolean, accents?: boolean, punctuation?: boolean)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace con el texto |
| `lower` | boolean | no |  |
| `accents` | boolean | no |  |
| `punctuation` | boolean | no |  |

### `readability`

Legibilidad del texto (Fernández-Huerta para español, Flesch para inglés).

- **Ámbito:** workspace
- **Firma:** `readability(text?: string, path?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace con el texto |

### `remove_stopwords`

Quita las palabras vacías (artículos, preposiciones…) de un texto.

- **Ámbito:** workspace
- **Firma:** `remove_stopwords(text?: string, path?: string, lang?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace con el texto |
| `lang` | string | no |  |

### `sentiment`

Polaridad de un texto (-1 negativo … +1 positivo) con léxico es/en y negaciones.

- **Ámbito:** workspace
- **Firma:** `sentiment(text?: string, path?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace con el texto |

### `slugify`

Convierte un texto en un identificador para URLs o ficheros.

- **Ámbito:** workspace
- **Firma:** `slugify(text: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | sí |  |

### `split_sentences`

Divide un texto en frases.

- **Ámbito:** workspace
- **Firma:** `split_sentences(text?: string, path?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace con el texto |

### `summarize_extractive`

Resumen extractivo (TextRank): las frases más representativas, sin usar el LLM.

- **Ámbito:** workspace
- **Firma:** `summarize_extractive(text?: string, path?: string, count?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace con el texto |
| `count` | integer | no | número de frases |

### `text_similarity`

Similitud entre dos textos (coseno TF-IDF, 0-1).

- **Ámbito:** workspace
- **Firma:** `text_similarity(a: string, b: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `a` | string | sí |  |
| `b` | string | sí |  |

### `text_stats`

Estadísticas de un texto: caracteres, palabras, frases, vocabulario, idioma y tokens.

- **Ámbito:** workspace
- **Firma:** `text_stats(text?: string, path?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace con el texto |

### `tokenize_words`

Divide un texto en palabras (tokens) y devuelve la lista y el total.

- **Ámbito:** workspace
- **Firma:** `tokenize_words(text?: string, path?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace con el texto |

### `word_frequencies`

Palabras más frecuentes de un texto (sin palabras vacías).

- **Ámbito:** workspace
- **Firma:** `word_frequencies(text?: string, path?: string, top?: integer, keep_stopwords?: boolean)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace con el texto |
| `top` | integer | no |  |
| `keep_stopwords` | boolean | no |  |

## Biblioteca IA · embeddings, búsqueda y RAG

### `bm25_search`

Búsqueda por palabras clave (BM25) en una lista de textos.

- **Ámbito:** workspace
- **Firma:** `bm25_search(query: string, texts: array, top?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `query` | string | sí |  |
| `texts` | array | sí |  |
| `top` | integer | no |  |

### `build_index`

Indexa documentos del workspace (troceados + embeddings + BM25) para búsquedas y RAG.

- **Ámbito:** workspace
- **Firma:** `build_index(name: string, path: string, chunk_tokens?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `name` | string | sí |  |
| `path` | string | sí | fichero o carpeta |
| `chunk_tokens` | integer | no |  |

### `cluster_texts`

Agrupa textos por tema (k-means sobre embeddings).

- **Ámbito:** workspace
- **Firma:** `cluster_texts(texts: array, k?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `texts` | array | sí |  |
| `k` | integer | no |  |

### `deduplicate_texts`

Elimina textos casi duplicados (similitud semántica por encima de un umbral).

- **Ámbito:** workspace
- **Firma:** `deduplicate_texts(texts: array, threshold?: number)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `texts` | array | sí |  |
| `threshold` | number | no |  |

### `embed_text`

Vector de embedding de un texto (con el modelo local).

- **Ámbito:** workspace
- **Firma:** `embed_text(text: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | sí |  |

### `query_index`

Búsqueda híbrida (semántica + BM25) en un índice creado con build_index.

- **Ámbito:** workspace
- **Firma:** `query_index(name: string, query: string, top?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `name` | string | sí |  |
| `query` | string | sí |  |
| `top` | integer | no |  |

### `rag_answer`

Responde una pregunta con los fragmentos más relevantes de un índice (RAG local, con citas).

- **Ámbito:** workspace
- **Firma:** `rag_answer(name: string, question: string, top?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `name` | string | sí |  |
| `question` | string | sí |  |
| `top` | integer | no |  |

### `rerank`

Reordena resultados de búsqueda pidiendo al LLM que puntúe su relevancia (0-10).

- **Ámbito:** workspace
- **Firma:** `rerank(query: string, texts: array, top?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `query` | string | sí |  |
| `texts` | array | sí |  |
| `top` | integer | no |  |

### `semantic_search`

Ordena una lista de textos por parecido semántico con la consulta.

- **Ámbito:** workspace
- **Firma:** `semantic_search(query: string, texts: array, top?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `query` | string | sí |  |
| `texts` | array | sí |  |
| `top` | integer | no |  |

### `similarity_matrix`

Matriz de similitud semántica entre varios textos.

- **Ámbito:** workspace
- **Firma:** `similarity_matrix(texts: array)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `texts` | array | sí |  |

## Biblioteca IA · tareas con el modelo local

### `llm_answer_from_text`

Responde una pregunta usando solo un texto dado (aunque sea muy largo).

- **Ámbito:** workspace
- **Firma:** `llm_answer_from_text(text?: string, path?: string, question: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace |
| `question` | string | sí |  |

### `llm_brainstorm`

Genera una lista de ideas sobre un tema.

- **Ámbito:** workspace
- **Firma:** `llm_brainstorm(topic: string, count?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `topic` | string | sí |  |
| `count` | integer | no |  |

### `llm_classify`

Clasifica un texto en una de las etiquetas dadas (con confianza y motivo).

- **Ámbito:** workspace
- **Firma:** `llm_classify(text: string, labels: array)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | sí |  |
| `labels` | array | sí |  |

### `llm_compare`

Compara dos opciones y recomienda una (ventajas, inconvenientes y veredicto).

- **Ámbito:** workspace
- **Firma:** `llm_compare(a: string, b: string, criteria?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `a` | string | sí |  |
| `b` | string | sí |  |
| `criteria` | string | no |  |

### `llm_complete`

Pide al modelo local una respuesta libre a una instrucción.

- **Ámbito:** workspace
- **Firma:** `llm_complete(prompt: string, system?: string, max_tokens?: integer, temperature?: number)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `prompt` | string | sí |  |
| `system` | string | no |  |
| `max_tokens` | integer | no |  |
| `temperature` | number | no |  |

### `llm_critique`

Revisión crítica de un texto, idea o código: problemas, riesgos y mejoras.

- **Ámbito:** workspace
- **Firma:** `llm_critique(text?: string, path?: string, focus?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace |
| `focus` | string | no |  |

### `llm_extract`

Extrae datos estructurados de un texto según los campos pedidos (JSON).

- **Ámbito:** workspace
- **Firma:** `llm_extract(text?: string, path?: string, fields: object)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace |
| `fields` | object | sí | {campo: descripción} |

### `llm_extract_triples`

Extrae conocimiento (sujeto, relación, objeto) de un texto y, si se pide, lo guarda en el grafo de memoria.

- **Ámbito:** workspace
- **Firma:** `llm_extract_triples(text?: string, path?: string, save?: boolean)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace |
| `save` | boolean | no |  |

### `llm_rewrite`

Reescribe un texto con otro estilo o tono (formal, sencillo, técnico, persuasivo…).

- **Ámbito:** workspace
- **Firma:** `llm_rewrite(text?: string, path?: string, style: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace |
| `style` | string | sí |  |

### `llm_summarize`

Resume un texto de CUALQUIER tamaño (lo trocea y combina los resúmenes).

- **Ámbito:** workspace
- **Firma:** `llm_summarize(text?: string, path?: string, style?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace |
| `style` | string | no | breve|puntos|detallado |

### `llm_translate`

Traduce un texto (de cualquier tamaño) al idioma indicado.

- **Ámbito:** workspace
- **Firma:** `llm_translate(text?: string, path?: string, to: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no | texto (o usa path) |
| `path` | string | no | fichero del workspace |
| `to` | string | sí |  |

### `prompt_template`

Rellena una plantilla de prompt con variables {nombre} y la ejecuta (opcional).

- **Ámbito:** workspace
- **Firma:** `prompt_template(template: string, variables?: object, run?: boolean)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `template` | string | sí |  |
| `variables` | object | no |  |
| `run` | boolean | no |  |

## Biblioteca IA · datos y tablas

### `correlation_matrix`

Correlación de Pearson entre las columnas numéricas.

- **Ámbito:** workspace
- **Firma:** `correlation_matrix(path?: string, rows?: array)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no | CSV/JSON del workspace |
| `rows` | array | no | filas en línea (lista de objetos) |

### `data_convert`

Convierte entre CSV, JSON y JSONL (según la extensión de salida).

- **Ámbito:** workspace
- **Firma:** `data_convert(path: string, out: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | sí |  |
| `out` | string | sí |  |

### `data_describe`

Estadística descriptiva por columna (media, desviación, mín, cuartiles, máx, nulos, únicos).

- **Ámbito:** workspace
- **Firma:** `data_describe(path?: string, rows?: array)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no | CSV/JSON del workspace |
| `rows` | array | no | filas en línea (lista de objetos) |

### `data_filter`

Filtra filas por condiciones [[columna, op, valor], …] con op ==,!=,>,>=,<,<=,contains,regex.

- **Ámbito:** workspace
- **Firma:** `data_filter(path?: string, rows?: array, out?: string, where: array|string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no | CSV/JSON del workspace |
| `rows` | array | no | filas en línea (lista de objetos) |
| `out` | string | no | fichero de salida (opcional) |
| `where` | array o string | sí | [[col, op, valor]] o 'x > 2 and cat == a' |

### `data_groupby`

Agrupa por columnas y agrega (sum, mean, min, max, count, median, std).

- **Ámbito:** workspace
- **Firma:** `data_groupby(path?: string, rows?: array, out?: string, by: array, agg: object)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no | CSV/JSON del workspace |
| `rows` | array | no | filas en línea (lista de objetos) |
| `out` | string | no | fichero de salida (opcional) |
| `by` | array | sí |  |
| `agg` | object | sí | {columna: función} |

### `data_join`

Une dos tablas por una columna clave (inner o left).

- **Ámbito:** workspace
- **Firma:** `data_join(left: string, right: string, on: string, how?: string, out?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `left` | string | sí |  |
| `right` | string | sí |  |
| `on` | string | sí |  |
| `how` | string | no |  |
| `out` | string | no | fichero de salida (opcional) |

### `data_pivot`

Tabla dinámica: filas × columnas con un valor agregado.

- **Ámbito:** workspace
- **Firma:** `data_pivot(path?: string, rows?: array, out?: string, index: string, columns: string, values: string, agg?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no | CSV/JSON del workspace |
| `rows` | array | no | filas en línea (lista de objetos) |
| `out` | string | no | fichero de salida (opcional) |
| `index` | string | sí |  |
| `columns` | string | sí |  |
| `values` | string | sí |  |
| `agg` | string | no |  |

### `data_preview`

Vista previa de un CSV/JSON: columnas, tipos, nº de filas y primeras filas.

- **Ámbito:** workspace
- **Firma:** `data_preview(path?: string, rows?: array, n?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no | CSV/JSON del workspace |
| `rows` | array | no | filas en línea (lista de objetos) |
| `n` | integer | no |  |

### `data_sample`

Muestra aleatoria de filas (o estratificada por una columna).

- **Ámbito:** workspace
- **Firma:** `data_sample(path?: string, rows?: array, out?: string, n?: integer, stratify?: string, seed?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no | CSV/JSON del workspace |
| `rows` | array | no | filas en línea (lista de objetos) |
| `out` | string | no | fichero de salida (opcional) |
| `n` | integer | no |  |
| `stratify` | string | no |  |
| `seed` | integer | no |  |

### `data_sort`

Ordena filas por una o varias columnas.

- **Ámbito:** workspace
- **Firma:** `data_sort(path?: string, rows?: array, out?: string, by: array, descending?: boolean)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no | CSV/JSON del workspace |
| `rows` | array | no | filas en línea (lista de objetos) |
| `out` | string | no | fichero de salida (opcional) |
| `by` | array | sí |  |
| `descending` | boolean | no |  |

### `detect_outliers`

Valores atípicos de una columna (método IQR o z-score).

- **Ámbito:** workspace
- **Firma:** `detect_outliers(path?: string, rows?: array, column: string, method?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no | CSV/JSON del workspace |
| `rows` | array | no | filas en línea (lista de objetos) |
| `column` | string | sí |  |
| `method` | string | no |  |

### `json_flatten`

Aplana un JSON anidado a claves con puntos (útil para pasarlo a CSV).

- **Ámbito:** workspace
- **Firma:** `json_flatten(data: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `data` | string | sí | JSON |

### `json_query`

Extrae valores de un JSON con una ruta (a.b[0].c, * para todos los elementos).

- **Ámbito:** workspace
- **Firma:** `json_query(path?: string, json_text?: string, query: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no |  |
| `json_text` | string | no |  |
| `query` | string | sí |  |

### `json_validate`

Valida un JSON contra un esquema sencillo (type, required, properties, items, enum).

- **Ámbito:** workspace
- **Firma:** `json_validate(data: string, schema: object)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `data` | string | sí | JSON |
| `schema` | object | sí |  |

### `normalize_columns`

Escala columnas numéricas (minmax 0-1 o zscore).

- **Ámbito:** workspace
- **Firma:** `normalize_columns(path?: string, rows?: array, out?: string, columns?: array, method?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no | CSV/JSON del workspace |
| `rows` | array | no | filas en línea (lista de objetos) |
| `out` | string | no | fichero de salida (opcional) |
| `columns` | array | no |  |
| `method` | string | no |  |

### `train_test_split`

Divide un conjunto de datos en entrenamiento y prueba (aleatorio, reproducible).

- **Ámbito:** workspace
- **Firma:** `train_test_split(path: string, test_size?: number, seed?: integer, train_out: string, test_out: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | sí |  |
| `test_size` | number | no |  |
| `seed` | integer | no |  |
| `train_out` | string | sí |  |
| `test_out` | string | sí |  |

## Biblioteca IA · matemáticas y estadística

### `calculate`

Calculadora segura: expresiones con + - * / ** %, sqrt, log, sin, pi, factorial….

- **Ámbito:** workspace
- **Firma:** `calculate(expression: string, variables?: object)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `expression` | string | sí |  |
| `variables` | object | no |  |

### `chi_square`

Prueba chi-cuadrado de independencia sobre una tabla de contingencia.

- **Ámbito:** workspace
- **Firma:** `chi_square(table: array)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `table` | array | sí | matriz de frecuencias |

### `linear_regression`

Regresión lineal (una o varias variables) con coeficientes y R².

- **Ámbito:** workspace
- **Firma:** `linear_regression(path?: string, rows?: array, x: array, y: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no |  |
| `rows` | array | no |  |
| `x` | array | sí | columnas X |
| `y` | string | sí |  |

### `matrix_ops`

Operaciones con matrices: multiply, transpose, determinant, inverse, add.

- **Ámbito:** workspace
- **Firma:** `matrix_ops(op: string, a: array, b?: array)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `op` | string | sí |  |
| `a` | array | sí |  |
| `b` | array | no |  |

### `moving_average`

Media móvil (simple o exponencial) de una serie.

- **Ámbito:** workspace
- **Firma:** `moving_average(values: array, window?: integer, kind?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `values` | array | sí |  |
| `window` | integer | no |  |
| `kind` | string | no |  |

### `numeric_calculus`

Derivada o integral numérica de f(x) (Simpson) y búsqueda de raíces (bisección).

- **Ámbito:** workspace
- **Firma:** `numeric_calculus(op: string, f: string, x?: number, a?: number, b?: number)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `op` | string | sí | derivative|integral|root |
| `f` | string | sí |  |
| `x` | number | no |  |
| `a` | number | no |  |
| `b` | number | no |  |

### `percentiles`

Percentiles de una columna o lista de números.

- **Ámbito:** workspace
- **Firma:** `percentiles(values?: array, path?: string, column?: string, q?: array)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `values` | array | no |  |
| `path` | string | no |  |
| `column` | string | no |  |
| `q` | array | no | p. ej. [5, 50, 95] |

### `polynomial_fit`

Ajusta un polinomio de grado n a puntos (x, y).

- **Ámbito:** workspace
- **Firma:** `polynomial_fit(x: array, y: array, degree?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `x` | array | sí |  |
| `y` | array | sí |  |
| `degree` | integer | no |  |

### `solve_linear_system`

Resuelve un sistema de ecuaciones lineales A·x = b.

- **Ámbito:** workspace
- **Firma:** `solve_linear_system(a: array, b: array)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `a` | array | sí |  |
| `b` | array | sí |  |

### `stats_summary`

Estadística de una lista de números (media, mediana, moda, desviación, cuartiles, asimetría).

- **Ámbito:** workspace
- **Firma:** `stats_summary(values: array)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `values` | array | sí |  |

### `t_test`

Prueba t de Welch: ¿difieren las medias de dos muestras? (t, gl, p-valor).

- **Ámbito:** workspace
- **Firma:** `t_test(a: array, b: array)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `a` | array | sí |  |
| `b` | array | sí |  |

### `unit_convert`

Convierte unidades (longitud, masa, tiempo, datos, velocidad, área, volumen, temperatura).

- **Ámbito:** workspace
- **Firma:** `unit_convert(value: number, from_unit: string, to_unit: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `value` | number | sí |  |
| `from_unit` | string | sí |  |
| `to_unit` | string | sí |  |

## Biblioteca IA · aprendizaje automático

### `classification_metrics`

Exactitud, precisión, exhaustividad y F1 (por clase y macro).

- **Ámbito:** workspace
- **Firma:** `classification_metrics(y_true: array, y_pred: array)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `y_true` | array | sí |  |
| `y_pred` | array | sí |  |

### `confusion_matrix`

Matriz de confusión entre etiquetas reales y predichas.

- **Ámbito:** workspace
- **Firma:** `confusion_matrix(y_true: array, y_pred: array)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `y_true` | array | sí |  |
| `y_pred` | array | sí |  |

### `cross_validate`

Validación cruzada k-fold de un clasificador (tree, knn o naive_bayes).

- **Ámbito:** workspace
- **Firma:** `cross_validate(path: string, target: string, model?: string, folds?: integer, text_column?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | sí |  |
| `target` | string | sí |  |
| `model` | string | no |  |
| `folds` | integer | no |  |
| `text_column` | string | no |  |

### `decision_tree_train`

Entrena un árbol de decisión (CART, Gini) interpretable.

- **Ámbito:** workspace
- **Firma:** `decision_tree_train(path?: string, rows?: array, target: string, name: string, features?: array, max_depth?: integer, min_leaf?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no | CSV/JSON del workspace |
| `rows` | array | no |  |
| `target` | string | sí |  |
| `name` | string | sí |  |
| `features` | array | no |  |
| `max_depth` | integer | no |  |
| `min_leaf` | integer | no |  |

### `kmeans_cluster`

Agrupa filas en k clústeres (k-means++) y añade la columna 'cluster'.

- **Ámbito:** workspace
- **Firma:** `kmeans_cluster(path?: string, rows?: array, k?: integer, features?: array, out?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no | CSV/JSON del workspace |
| `rows` | array | no |  |
| `k` | integer | no |  |
| `features` | array | no |  |
| `out` | string | no |  |

### `knn_classify`

Clasifica filas nuevas por los k vecinos más cercanos de un conjunto de entrenamiento.

- **Ámbito:** workspace
- **Firma:** `knn_classify(train: string, target: string, query_rows: array, k?: integer, features?: array)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `train` | string | sí |  |
| `target` | string | sí |  |
| `query_rows` | array | sí |  |
| `k` | integer | no |  |
| `features` | array | no |  |

### `list_models`

Lista los modelos entrenados guardados (tipo, variable objetivo, tamaño) o borra uno.

- **Ámbito:** workspace
- **Firma:** `list_models(delete?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `delete` | string | no | nombre de un modelo a borrar |

### `logistic_regression_train`

Entrena una regresión logística (binaria o multiclase uno-contra-todos).

- **Ámbito:** workspace
- **Firma:** `logistic_regression_train(path?: string, rows?: array, target: string, name: string, features?: array, epochs?: integer, lr?: number)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no | CSV/JSON del workspace |
| `rows` | array | no |  |
| `target` | string | sí |  |
| `name` | string | sí |  |
| `features` | array | no |  |
| `epochs` | integer | no |  |
| `lr` | number | no |  |

### `mlp_train`

Entrena una red neuronal pequeña (MLP, una capa oculta, retropropagación) para clasificar.

- **Ámbito:** workspace
- **Firma:** `mlp_train(path?: string, rows?: array, target: string, name: string, features?: array, hidden?: integer, epochs?: integer, lr?: number)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no | CSV/JSON del workspace |
| `rows` | array | no |  |
| `target` | string | sí |  |
| `name` | string | sí |  |
| `features` | array | no |  |
| `hidden` | integer | no |  |
| `epochs` | integer | no |  |
| `lr` | number | no |  |

### `model_predict`

Predice con un modelo guardado (naive_bayes, logístico, árbol o red) sobre filas nuevas.

- **Ámbito:** workspace
- **Firma:** `model_predict(name: string, rows?: array, path?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `name` | string | sí |  |
| `rows` | array | no |  |
| `path` | string | no |  |

### `naive_bayes_train`

Entrena un clasificador de textos Naive Bayes (p. ej. spam, temas, intención).

- **Ámbito:** workspace
- **Firma:** `naive_bayes_train(path?: string, rows?: array, text_column: string, target: string, name: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no | CSV/JSON del workspace |
| `rows` | array | no |  |
| `text_column` | string | sí |  |
| `target` | string | sí |  |
| `name` | string | sí |  |

### `one_hot_encode`

Codifica columnas de texto en columnas binarias (one-hot).

- **Ámbito:** workspace
- **Firma:** `one_hot_encode(path?: string, rows?: array, columns: array, out?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no | CSV/JSON del workspace |
| `rows` | array | no |  |
| `columns` | array | sí |  |
| `out` | string | no |  |

### `pca`

Análisis de componentes principales: varianza explicada y proyección en n componentes.

- **Ámbito:** workspace
- **Firma:** `pca(path?: string, rows?: array, n_components?: integer, features?: array)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no | CSV/JSON del workspace |
| `rows` | array | no |  |
| `n_components` | integer | no |  |
| `features` | array | no |  |

### `regression_metrics`

Métricas de regresión: MAE, MSE, RMSE, R² y MAPE.

- **Ámbito:** workspace
- **Firma:** `regression_metrics(y_true: array, y_pred: array)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `y_true` | array | sí |  |
| `y_pred` | array | sí |  |

## Biblioteca IA · análisis de código

### `code_complexity`

Complejidad ciclomática y longitud de cada función Python (detecta las que conviene refactorizar).

- **Ámbito:** workspace
- **Firma:** `code_complexity(code?: string, path?: string, threshold?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `code` | string | no | código fuente (o usa path) |
| `path` | string | no | fichero del workspace |
| `threshold` | integer | no | marca funciones con complejidad mayor |

### `diff_text`

Diferencias entre dos textos o ficheros (diff unificado y % de similitud).

- **Ámbito:** workspace
- **Firma:** `diff_text(a?: string, b?: string, path_a?: string, path_b?: string, context?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `a` | string | no |  |
| `b` | string | no |  |
| `path_a` | string | no |  |
| `path_b` | string | no |  |
| `context` | integer | no |  |

### `docstring_stub`

Genera docstrings (estilo Google) para las funciones de un fichero Python que no los tienen.

- **Ámbito:** workspace
- **Firma:** `docstring_stub(code?: string, path?: string, use_llm?: boolean)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `code` | string | no | código fuente (o usa path) |
| `path` | string | no | fichero del workspace |
| `use_llm` | boolean | no | redactar la descripción con el modelo |

### `extract_functions`

Extrae el código fuente de funciones o clases concretas de un fichero Python.

- **Ámbito:** workspace
- **Firma:** `extract_functions(code?: string, path?: string, names?: array)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `code` | string | no | código fuente (o usa path) |
| `path` | string | no | fichero del workspace |
| `names` | array | no | nombres (vacío = lista todas) |

### `find_todos`

Busca TODO, FIXME, HACK, XXX y BUG en un fichero o carpeta del workspace.

- **Ámbito:** workspace
- **Firma:** `find_todos(path?: string, tags?: array)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no |  |
| `tags` | array | no |  |

### `format_json`

Valida y formatea JSON (bonito o compacto, con claves ordenadas); indica la línea del error.

- **Ámbito:** workspace
- **Firma:** `format_json(text?: string, path?: string, compact?: boolean, sort_keys?: boolean, out?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no |  |
| `path` | string | no |  |
| `compact` | boolean | no |  |
| `sort_keys` | boolean | no |  |
| `out` | string | no |  |

### `python_ast_summary`

Resumen estructural de un módulo Python: imports, clases, métodos, funciones y constantes.

- **Ámbito:** workspace
- **Firma:** `python_ast_summary(code?: string, path?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `code` | string | no | código fuente (o usa path) |
| `path` | string | no | fichero del workspace |

### `regex_test`

Prueba una expresión regular sobre un texto: coincidencias, grupos y sustitución opcional.

- **Ámbito:** workspace
- **Firma:** `regex_test(pattern: string, text: string, flags?: string, replace?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `pattern` | string | sí |  |
| `text` | string | sí |  |
| `flags` | string | no | i m s x |
| `replace` | string | no |  |

## Biblioteca IA · documentos y librerías

### `ai_library_guide`

Guía de las librerías de IA más útiles de Python: para qué sirven, cómo instalarlas y si funcionan en el móvil.

- **Ámbito:** workspace
- **Firma:** `ai_library_guide(query?: string, category?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `query` | string | no | tema o nombre (p. ej. 'rag', 'visión', 'torch') |
| `category` | string | no |  |

### `file_hash`

Huella (sha256, md5, sha1…) de un fichero o texto para verificar integridad.

- **Ámbito:** workspace
- **Firma:** `file_hash(path?: string, text?: string, algorithm?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no |  |
| `text` | string | no |  |
| `algorithm` | string | no |  |

### `find_duplicate_files`

Encuentra ficheros duplicados (mismo contenido) en una carpeta del workspace.

- **Ámbito:** workspace
- **Firma:** `find_duplicate_files(path?: string, min_bytes?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | no |  |
| `min_bytes` | integer | no |  |

### `html_to_text`

Convierte HTML en texto limpio legible (sin scripts ni estilos) y extrae sus enlaces.

- **Ámbito:** workspace
- **Firma:** `html_to_text(text?: string, path?: string, links?: boolean)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no |  |
| `path` | string | no | fichero del workspace |
| `links` | boolean | no |  |

### `markdown_to_text`

Quita el formato Markdown y deja texto plano (útil antes de resumir o indexar).

- **Ámbito:** workspace
- **Firma:** `markdown_to_text(text?: string, path?: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no |  |
| `path` | string | no | fichero del workspace |

### `markdown_toc`

Genera el índice (tabla de contenidos) de un documento Markdown.

- **Ámbito:** workspace
- **Firma:** `markdown_toc(text?: string, path?: string, max_level?: integer)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `text` | string | no |  |
| `path` | string | no | fichero del workspace |
| `max_level` | integer | no |  |

### `unzip_file`

Descomprime un .zip del workspace (protegido contra rutas maliciosas) o lista su contenido.

- **Ámbito:** workspace
- **Firma:** `unzip_file(path: string, dest?: string, list_only?: boolean)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `path` | string | sí |  |
| `dest` | string | no |  |
| `list_only` | boolean | no |  |

### `zip_files`

Comprime ficheros o carpetas del workspace en un .zip.

- **Ámbito:** workspace
- **Firma:** `zip_files(paths: array, out: string)`

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `paths` | array | sí |  |
| `out` | string | sí |  |
