# Cambios

## 1.9.1 — 2026-12-06
**Arreglo en Windows: `codeforge.cmd` se llamaba a sí mismo en bucle** («RECURSIÓN DE ARCHIVO POR LOTES supera los
límites de la PILA») y CodeForge no arrancaba.
- Causa: el instalador escribía `codeforge.cmd` (terminal) y `CodeForge.cmd` (interfaz web). Windows no distingue
  mayúsculas en los nombres de archivo, así que el segundo sobrescribía al primero y quedaba un lanzador que se
  llamaba a sí mismo.
- El lanzador de la interfaz web se llama ahora **`Iniciar CodeForge.cmd`** (los accesos directos del menú Inicio y
  del escritorio apuntan a él).
- `codeforge.cmd` sin argumentos abre la interfaz web, así que los accesos directos antiguos a `CodeForge.cmd`
  siguen funcionando tras actualizar.
- Los `.cmd` se escriben con fin de línea CRLF simple (antes quedaban con `\r\r\n`).
- Solo cambia Windows: Linux, macOS, Termux y la app Android siguen en 1.9.0.

## 1.9.0 — 2026-12-04
**FreeLLMAPI como modelo predeterminado**, con llama.cpp local de respaldo.
- Nuevo backend `llm.backend: freellmapi` (el predeterminado): habla con
  [FreeLLMAPI](https://github.com/tashfeenahmed/freellmapi), un router que corre en tu equipo y reparte cada
  petición entre los niveles gratuitos de decenas de proveedores (Gemini, Groq, Cerebras, Mistral, OpenRouter…)
  con una sola clave. Autodetecta `127.0.0.1:3001` (Docker) y `:31415` (app de escritorio).
- **Respaldo automático**: si FreeLLMAPI no está, falta la clave o se agotan los proveedores a mitad de tarea,
  CodeForge sigue con llama.cpp local sin cortar y vuelve a probar FreeLLMAPI cada 5 minutos.
  `offline: true` no lo usa nunca; `codeforge freellmapi local` vuelve al modo 100 % local.
- Los embeddings de la memoria siguen siendo locales.
- `codeforge freellmapi`: estado, `clave`, `url`, `modelo`, `instalar` (Microsoft Store vía winget en Windows,
  script oficial con Docker en Linux/macOS), `panel`, `probar`, `local`, `usar`. `doctor` lo comprueba.
- WebUI: indicador de FreeLLMAPI en la barra de estado (modelos listos, o «→ local» si usa el respaldo) y campos
  de URL, clave (oculta), modelo y respaldo en Configuración. La configuración por formulario admite ya claves
  anidadas (`llm.freellmapi.api_key`).
- Guía nueva: [docs/FREELLMAPI.md](docs/FREELLMAPI.md).

## 1.8.0 — 2026-11-12
Snapdragon 8 a fondo (CPU).
- **Perfiles por SoC** (app Android): Snapdragon 865/870, 888, 8 Gen 1, 8+ Gen 1, 8 Gen 2, 8s Gen 3, 8 Gen 3,
  8s Gen 4, 8 Elite, 8 Gen 5 y 8 Elite Gen 5 se reconocen por `SOC_MODEL` o nombre de plataforma y se muestran
  con su reparto de núcleos.
- **Núcleos rápidos** detectados con `cpu_capacity` del kernel (y, si falta, tipo de núcleo o frecuencia): los
  A510/A520/A55 quedan fuera y los hilos de llama-server se **fijan** a los rápidos (`-C`/`-Cb`).
- **Autoajuste** la primera vez que se usa un modelo: prueba 2-3 combinaciones de hilos de generación (`-t`) y de
  lectura del prompt (`-tb`, también con todos los núcleos) y guarda la más rápida en `data/tuning.json`.
  `android.autotune: auto | off | again`; botón «Volver a ajustar» en Configuración.
- `--cache-reuse 256` (reutiliza el prompt del agente aunque cambie el historial; con modelos sin visión).
- Termux: mismas reglas de núcleos rápidos y argumentos en `codeforge setup`.

## 1.7.0 — 2026-11-03
Un agente que **termina de verdad** lo que dice haber terminado, y que funciona mejor con modelos locales.
- **Verificación con evidencia.** Con un modelo pequeño real, la 1.5.3 aceptaba «terminado» en el primer
  paso sin haber creado nada. Ahora `finish` solo se acepta si hubo trabajo real, existen los ficheros que
  nombra la tarea, lo cambiado no tiene errores de sintaxis (Python, JSON, YAML, TOML, shell, JavaScript) y
  pasan los tests (pytest/unittest, `npm test`, `go test`, `cargo test`); si la tarea pide tests, tienen que
  existir. Detecta también lo creado con comandos de shell.
- **Detector de bucles** (idea de OpenHands): misma acción 3 veces, dos acciones alternándose, el mismo
  error repetido u 8 pasos solo leyendo → aviso al modelo y replanificación inmediata.
- **Edición más robusta** (ideas de aider y SWE-agent): `edit_file` tolera sangría distinta y espacios
  finales; nueva `edit_lines` por números de línea; una edición que rompe la sintaxis no se aplica y el modelo
  ve el error; cada edición devuelve su diff; `read_file` por ventanas de 400 líneas.
- **Mapa del repositorio** (idea de aider): nueva herramienta `repo_map` y el agente lo recibe al empezar:
  ficheros más usados con sus clases y funciones (firma y línea).
- **Un commit por tarea** si el workspace es un repositorio git (`agent.auto_commit`), para deshacer con
  `git revert`. Nunca hace push.
- **Inferencia solo local, garantizada**: CodeForge se niega a usar un `llm.server_url` de otra máquina salvo
  `llm.allow_remote: true`, y las peticiones al modelo ignoran el proxy del sistema. Nuevo **`offline: true`**
  que desactiva todas las herramientas con internet.
- **Aprendizaje más limpio**: los procedimientos solo se guardan con evidencia real (tests o ficheros) y se
  descartan lecciones vacías.
- **Mejor modelo para equipos grandes**: con 20 GB o más para el modelo se instala Qwen3-Coder-30B-A3B (MoE,
  rápido incluso en CPU).
- **Manual de usuario** completo ([docs/MANUAL_DE_USUARIO.md](docs/MANUAL_DE_USUARIO.md), también en PDF) y
  [créditos](docs/CREDITOS.md).
- Android: versión 1.7.0 (versionCode 170) firmada con la **clave nueva**; si tienes la 1.5.3 o anterior,
  desinstálala una vez antes de instalar esta.
- Corregido: el grafo de código ignoraba todo el proyecto si la ruta del workspace contenía una carpeta
  llamada `build`, `dist` o `venv`.

## 1.5.3 — 2026-10-20
- **Imágenes que siguen el prompt.** Los prompts en español se traducen al inglés con el modelo local
  (CLIP solo entiende inglés). Por encima de la resolución de entrenamiento del modelo ya no salen imágenes
  «fractales»: se genera a su tamaño y se amplía con un segundo pase si `sd-cli` lo admite. Flux y SD3 sin
  sus codificadores de texto o VAE ya no generan manchas: CodeForge dice qué falta. Registro en
  `data/sd-cli.log`.

## 1.5.2 — 2026-10-20
- **Dónde se carga cada componente** (Windows, Linux y Mac): en Configuración, o en `llm.placement` e
  `image.placement`, eliges VRAM o RAM para el modelo de lenguaje (o cuántas capas van a VRAM), la caché de
  contexto, los expertos MoE, la visión, los embeddings, y el modelo de imagen, sus codificadores de texto, el
  VAE y el ControlNet. Ver [Configuración](docs/CONFIGURACION.md#dónde-se-carga-cada-componente-ram-o-vram).
- **Android: acelerador a mano** (`android.accel`: auto, CPU, GPU o NPU), en la misma tarjeta. Esta versión de
  la app aún trae solo llama-server para CPU; si eliges otro, lo dice y usa la CPU.

## 1.5.1 — 2026-10-15
- **Android: detección de CPU, GPU y NPU.** La app reconoce el tipo de cada núcleo y usa solo los rápidos
  (descarta Cortex-A510/A520/A55, que frenaban la generación en Snapdragon 8 Gen 1–3 y Tensor), lee la GPU
  (Adreno, Mali, Immortalis…), Vulkan y OpenCL, y la NPU (Hexagon, TPU, APU). Lo muestra en su pantalla y en
  la WebUI y lo guarda en `data/hardware.json`.
- **Android: ajuste según el hardware.** Contexto según la RAM (8 K, 16 K con 12 GB, 32 K con 16 GB), caché
  KV en `q8_0` con flash attention y un solo usuario. Los mismos argumentos se aplican al cambiar de modelo
  desde el gestor (nueva clave `llm.extra_args`).
- La GPU y la NPU se detectan pero aún no se usan: llama-server de la app es solo CPU (ver
  [Hardware y drivers](docs/HARDWARE_Y_DRIVERS.md#app-android)).

## 1.5.0 — 2026-10-14
- **Gestor de modelos** (Configuración → Modelos, `codeforge modelos`, `/modelos` en el chat): todos tus
  modelos en un sitio: lenguaje, visión (mmproj), embeddings, imagen (SD 1.5, SD 2, SDXL, SD3, Flux), LoRA,
  ControlNet, VAE, codificadores de texto (CLIP, T5), textual inversion, escalado (ESRGAN) y Whisper. Reconoce
  el tipo, la familia, la cuantización, los parámetros y el contexto leyendo solo la cabecera (GGUF y
  safetensors; los `.ckpt` nunca se des-serializan). Activar cada uno en su papel, varias LoRA con peso,
  corregir el tipo, alias y notas, buscar y descargar de Hugging Face (con SHA-256) o de una URL, vigilar
  carpetas de ComfyUI o Automatic1111, importar y borrar.
- Al activar un modelo de lenguaje se empareja solo su `mmproj` y se ajusta el contexto a su máximo;
  *Aplicar y reiniciar* recarga llama-server, también en la app de Android.
- **Embeddings de verdad**: con `llm.embed_model_path` se arranca un segundo llama-server `--embeddings`.
  **LoRA para el modelo de lenguaje** con `llm.lora_paths`.
- **Imágenes** con stable-diffusion.cpp (`sd-cli`, no incluido): herramienta `generate_image` (txt2img,
  img2img y ControlNet) con el modelo, VAE, LoRA y codificadores activos; prueba desde la WebUI.
- Nuevas secciones `models` e `image` en `config.yaml`; herramientas `installed_models`, `activate_model`,
  `generate_image`.
- Al escribir listas en `config.yaml` ya no se parten en varias líneas.

## 1.4.0 — 2026-10-13
- **Chat** (pestaña inicial): conversaciones guardadas en las que puedes preguntar, pedir que te enseñe o
  contarle cosas para que aprenda. Usa herramientas cuando hace falta (máx. 4 por mensaje), muestra el uso del
  contexto y tiene comandos `/aprende`, `/memoria`, `/olvida`, `/resumen`, `/ayuda`.
- **Memoria en grafo**: conceptos, hechos, personas, proyectos, preferencias, lecciones y documentos unidos por
  relaciones. El chat aprende de tus afirmaciones, el agente la consulta al empezar y guarda lo aprendido al
  terminar. **Gestor completo en Configuración**: dibujo interactivo, búsqueda, edición, relaciones, fusión de
  duplicados, enseñar textos, importar/exportar JSON, importar la memoria clásica, olvidar lo irrelevante.
- **Gestor de memoria y del límite de tokens**: cada mensaje se arma para que quepa en el contexto; lo antiguo
  se resume solo, los mensajes enormes se trocean y se guardan en el grafo como documento, y los textos de
  cualquier tamaño se procesan por partes (`map_reduce`). Cuenta exacta de tokens con `/tokenize`.
- **Biblioteca de 100 herramientas de IA** en Python puro (texto, RAG, LLM, datos, matemáticas, ML, código,
  documentos) + `find_tools`, `graph_link`, `graph_search`. En cada paso solo se envían al modelo las
  relevantes (`tools.select`, `tools.ia_top_k`), también en la gramática JSON.
- Nuevas claves: `memory.context_tokens`, `memory.graph_nodes`, `memory.big_message_share`, sección `chat`,
  `tools.select`, `tools.ia_top_k`.

## 1.3.0 — 2026-10-12
- **APK de Android autónoma** (`com.codeforge.local`): lleva Python 3.12 y llama-server compilados para ARM64
  (variantes i8mm y dotprod, elegidas al arrancar), sin Termux. Optimizada para Snapdragon 8 Gen 1 a 8 Elite y
  Google Tensor; descarga el modelo adecuado a la RAM del móvil.

## 1.2.3 — 2026-10-12
- **llama.cpp se compila en tu equipo durante la instalación**, propio y portable: el instalador lleva su código
  fuente (commit fijado `5c8854f`, 4 MB, en `vendor/`) y lo compila sin `-march=native`, con todas las
  variantes de CPU elegidas al arrancar y con CUDA, Vulkan o Metal si está su SDK. `cmake` y `ninja` se instalan
  solos (PyPI; en Termux, `pkg`). Con CUDA se copian `cudart` y `cuBLAS` a `bin/` para que la carpeta siga
  siendo portable. Progreso en pantalla y registro en `data/llama-build.log`.
- Si no hay compilador, se usa el `llama-server` incluido (mismo commit). Ya no se descargan binarios de
  llama.cpp de terceros.
- Descarga de los pesos del modelo: admite espejos con `HF_ENDPOINT` y tiene una prueba propia (API de Hugging
  Face, reanudación de una descarga cortada, repositorio de respaldo y rechazo si el SHA-256 no coincide).

## 1.2.2 — 2026-10-12
- **APK para Android** (`CodeForge-Android.apk`): lanzador que lleva dentro el instalador de Android, lo sirve a
  Termux en `127.0.0.1:8765` (una sola línea que copia la app) y muestra la WebUI dentro de la app.
  `installer/build_apk.sh` la construye sin Gradle (aapt, dx, apksigner).
- El instalador de Linux se separa en `linux-x64` y `linux-arm64` (cada uno lleva solo sus binarios).
- **llama-server para macOS** incluido: Apple Silicon (ARM64) e Intel (x64), solo CPU, macOS 11+, compilado con
  zig y firmado ad-hoc. Es el respaldo sin conexión; con conexión se sigue usando el oficial con Metal.
- Verificación de los binarios incluidos: Linux x64 (pruebas de integración con llama-server real), Linux ARM64 y
  Android (servidor y JSON por gramática bajo emulación QEMU, en ARMv8.0 y ARMv8.2), Windows x64 (servidor y JSON
  por gramática bajo Wine). macOS: estructura Mach-O, firma y dependencias comprobadas (no ejecutable aquí).
- La prueba de integración tolera que un modelo de pesos aleatorios no cierre una cadena antes de `max_tokens`.

## 1.2.1 — 2026-10-11
- **llama-server compilado e incluido en los instaladores**, del mismo commit de llama.cpp y portable (sin
  `-march=native`): Linux x64 (14 variantes de CPU elegidas al arrancar + Vulkan), Windows x64 (14 variantes,
  MinGW, con sus DLL), Linux ARM64 (variantes ARM) y Android ARM64 (estático). La instalación ya no necesita
  GitHub para llama.cpp en esas plataformas; CUDA y macOS siguen usando el binario oficial descargado, con el
  incluido como respaldo.
- `installer/build_llama.sh` para regenerar los binarios.

## 1.2.0 — 2026-10-11
- **Instaladores desatendidos y portables** para Windows (`.exe` y `.zip` portable), macOS (`.command`),
  Linux (`.run`) y Android/Termux (`.sh`). No preguntan nada: Python portable oficial verificado con
  SHA-256, dependencias, llama.cpp y modelo elegidos según el hardware, prueba final del modelo.
- **Detección de hardware** (`codeforge hardware`): CPU, RAM, GPU NVIDIA/AMD/Intel/Apple, VRAM, driver,
  Vulkan/CUDA/Metal. Elige variante de llama.cpp, modelo, cuantización, `n_gpu_layers`, contexto e hilos.
- **Drivers** (`codeforge drivers [--install] [--dry-run]`): comprobación y, a petición, instalación desde
  fuentes oficiales (Windows Update WHQL, repositorio CUDA de NVIDIA, repo.radeon.com de AMD) con verificación.
- **Aprovisionamiento** (`codeforge setup`): reinstala llama.cpp/modelo, descargas reanudables con SHA-256,
  modo sin conexión (`--model-file`, `--llama-bin`).
- **Temas visuales** de la WebUI (7 incluidos, entre ellos *Holograma*) y temas propios en JSON con efectos.
- **Avatar** animado con forma de grafo de conocimiento que crece con lo aprendido; admite imagen propia.
- Esquemas JSON por herramienta: la gramática de llama.cpp obliga a enviar los argumentos obligatorios.
- El agente ya no se detiene si el modelo devuelve algo inválido: reintenta, replanifica y sigue.
- Prompts que se adaptan al contexto del modelo (historial resumido, resultados recortados, catálogo
  compacto) y reintento automático si el servidor rechaza una petición por tamaño. Contexto mínimo 8 K.
- El Python del contenedor se repara solo si mueves la carpeta.
- Probado contra `llama-server` real (pruebas de integración opcionales en `tests/test_integration_llama.py`).
- La WebUI conserva los comentarios de `config.yaml` al guardar.

## 1.1.0
- **PyBox**: contenedor propio en Python (namespaces + seccomp en Linux, Seatbelt en macOS, Job Objects en
  Windows) en lugar de Docker. Python propio del contenedor por workspace.
- **WebUI** de uso y configuración.

## 1.0.0
- Agente autónomo con grafo de razonamiento, memoria y aprendizaje, visión, grafo de código,
  control del sistema y web, y herramientas auto-actualizables.
