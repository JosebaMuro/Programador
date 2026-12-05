# Referencia de configuración

Toda la configuración está en `config.yaml` (en la raíz del proyecto, o la que indiques con
`--config` o la variable `CODEFORGE_CONFIG`). Todas las claves son opcionales: lo que no pongas toma
el valor por defecto de `codeforge/config.py`. Las rutas relativas se resuelven desde la carpeta del
`config.yaml`. También se puede editar desde la pestaña **Configuración** de la WebUI.

## `llm` — el modelo

| Clave | Por defecto | Descripción |
|---|---|---|
| `backend` | `freellmapi` | `freellmapi`: router [FreeLLMAPI](FREELLMAPI.md) (niveles gratuitos de muchos proveedores) con llama.cpp local de respaldo automático. `server`: solo llama-server por HTTP, 100 % local (visión, JSON por esquema, embeddings). `inproc`: llama-cpp-python en el mismo proceso. `mock`: respuestas simuladas para pruebas |
| `freellmapi` | ver abajo | Ajustes de FreeLLMAPI: `url` (vacío = buscar en `127.0.0.1:3001` y `:31415`), `api_key` (clave unificada `freellmapi-…`; también `FREELLMAPI_API_KEY`), `model` (`auto`, `auto:fast`, `auto:smart`, `auto:<perfil>` o un id), `vision` (`true`: enviar imágenes), `fallback` (`true`: si falla, llama.cpp local), `timeout` (`300` s). Ver [FreeLLMAPI](FREELLMAPI.md) |
| `local_backend` | `server` | Respaldo local de `freellmapi`: `server` (llama-server) o `inproc` (llama-cpp-python) |
| `server_url` | `http://127.0.0.1:8080` | Dirección de llama-server. Si no responde, CodeForge lo arranca solo |
| `server_bin` | `""` | Ruta a `llama-server` (la escribe el instalador: `bin/llama-server`). Vacío: `bin/` de la carpeta o el PATH |
| `threads` | `0` | Hilos de CPU para el modelo (el instalador pone los núcleos físicos menos uno). `0` = automático |
| `extra_args` | `[]` | Argumentos extra para llama-server. La app Android escribe aquí los suyos (hilos de lote, caché KV en `q8_0`, un solo usuario) para que se mantengan al cambiar de modelo |
| `model_path` | `models/model.gguf` | Modelo GGUF |
| `mmproj_path` | `""` | Proyector multimodal. Vacío = sin visión |
| `embed_model_path` | `""` | Modelo GGUF de embeddings (memoria y grafo). Con `server` se arranca un segundo llama-server `--embeddings` en el puerto siguiente. Sin él: el servidor principal o un embedding por hashing |
| `lora_paths` | `[]` | Adaptadores LoRA GGUF del modelo de lenguaje (`--lora`) |
| `n_ctx` | `16384` | Tamaño de contexto en tokens |
| `n_gpu_layers` | `-1` | Capas en GPU: `-1` todas, `0` solo CPU |
| `placement` | todo `auto` | Dónde se carga cada componente del modelo de lenguaje. Ver [Dónde se carga cada componente](#dónde-se-carga-cada-componente-ram-o-vram) |
| `temperature` | `0.2` | Baja = más determinista (recomendado para programar) |
| `max_tokens` | `2048` | Máximo de tokens por respuesta |
| `timeout` | `600` | Segundos de espera por respuesta del modelo |
| `allow_remote` | `false` | CodeForge **solo** habla con un llama-server o un FreeLLMAPI de esta misma máquina (`127.0.0.1`, `localhost`): si `server_url` o `freellmapi.url` apuntan a otro sitio, no arranca. Ponlo a `true` solo si corren en **otro equipo tuyo** de tu red. Las peticiones al modelo ignoran el proxy del sistema. Ojo: FreeLLMAPI corre aquí, pero reenvía las peticiones a proveedores en la nube |

## `offline` — sin conexión

| Clave | Por defecto | Descripción |
|---|---|---|
| `offline` | `false` | `true` desactiva todas las herramientas que usan internet (`web_search`, `fetch_url`, `download_file`, `browser`, `install_package`): ni se le ofrecen al modelo ni se pueden ejecutar. Además **no se usa FreeLLMAPI**: la inferencia es solo llama.cpp local |

## `agent` — el comportamiento

| Clave | Por defecto | Descripción |
|---|---|---|
| `max_steps` | `40` | Pasos máximos por tarea |
| `replan_after_failures` | `3` | Fallos seguidos antes de replanificar desde cero |
| `observation_max_chars` | `6000` | Caracteres de cada resultado que ve el modelo (el resto se resume con «…») |
| `verify_with_tests` | `true` | Al pedir `finish`: comprobaciones con evidencia (ficheros nombrados en la tarea, sintaxis de lo cambiado, tests de Python/Node/Go/Rust). Ver [Arquitectura](ARQUITECTURA.md#verificación-con-evidencia) |
| `auto_commit` | `true` | Si el workspace es un repositorio git, cada tarea verificada queda en un commit `codeforge: …` (se deshace con `git revert`). Nunca hace push |
| `language` | `es` | Idioma de las respuestas del agente |

## `workspace`

| Clave | Por defecto | Descripción |
|---|---|---|
| `root` | `workspace` | Directorio de trabajo. `--workspace` lo cambia para una ejecución |

## `sandbox` — PyBox

| Clave | Por defecto | Descripción |
|---|---|---|
| `mode` | `auto` | `auto`: PyBox si el sistema lo permite, si no `local`. `pybox`: obligatorio (error si no se puede). `local`: subproceso con límites, sin aislamiento |
| `network` | `false` | Red dentro del contenedor. `install_package` la abre solo durante la instalación |
| `timeout` | `180` | Segundos máximos por comando (al vencer, muere todo el contenedor) |
| `cpu_seconds` | `120` | Tiempo de CPU por proceso |
| `memory_mb` | `2048` | Memoria (rlimit, o cgroup si hay systemd) |
| `pids` | `256` | Procesos máximos |
| `cpus` | `2` | Núcleos (solo con cgroups) |
| `file_mb` | `2048` | Tamaño máximo de un fichero escrito |
| `tmp_mb` | `512` | Tamaño del `/tmp` en memoria del contenedor |
| `cgroups` | `auto` | `auto`: usa `systemd-run` para límites cgroup si existe. `off`: solo rlimits |
| `seccomp` | `true` | Filtro de syscalls (ver [PyBox](PYBOX.md)) |
| `python_env` | `true` | Python propio del contenedor en `<workspace>/.venv` |
| `python_packages` | `[pytest]` | Paquetes que se instalan en ese entorno al crearlo |
| `extra_ro` | `[]` | Rutas del anfitrión visibles dentro en solo lectura (p. ej. `[~/datasets]`) |
| `extra_rw` | `[]` | Rutas del anfitrión escribibles dentro |
| `state_dir` | `data/pybox` | Estado interno de PyBox |

## `safety` — acciones en tu equipo

| Clave | Por defecto | Descripción |
|---|---|---|
| `mode` | `ask` | `safe`: nada fuera del workspace/contenedor. `ask`: pide confirmación. `auto`: sin preguntar |
| `deny_patterns` | (lista) | Expresiones regulares de comandos que se bloquean **siempre**, en cualquier modo (`rm -rf /`, `mkfs`, fork bombs, `shutdown`…) |

## `memory`

| Clave | Por defecto | Descripción |
|---|---|---|
| `db` | `data/memory.db` | Base de datos SQLite de la memoria |
| `top_k` | `6` | Lecciones que se recuperan por tarea |
| `context_tokens` | `0` | Tokens de contexto que gestiona el gestor de memoria (`0` = `llm.n_ctx`). Bájalo para respuestas más rápidas en el móvil |
| `graph_nodes` | `6` | Nodos del grafo de memoria que se añaden a cada prompt (con sus relaciones) |
| `big_message_share` | `0.5` | Un mensaje mayor que esta fracción del contexto se trocea: los fragmentos van al grafo y en la conversación queda su resumen |

## `chat`

| Clave | Por defecto | Descripción |
|---|---|---|
| `tools` | `true` | El chat puede usar herramientas (si no, solo conversa) |
| `max_tool_calls` | `4` | Herramientas que puede usar por mensaje antes de responder |
| `auto_learn` | `smart` | `smart`: aprende de tus afirmaciones (no de las preguntas). `always`: de todo. `off`: solo con `/aprende` |
| `temperature` | `0.4` | Temperatura de las respuestas del chat |

## `tools`

| Clave | Por defecto | Descripción |
|---|---|---|
| `user_dir` | `data/tools` | Carpeta de herramientas creadas por el agente (o por ti) |
| `auto_reload` | `true` | Recargar en caliente los plugins que cambien en disco |
| `select` | `true` | Enviar al modelo solo las herramientas relevantes (básicas + las de IA que encajan). `false` = todas |
| `ia_top_k` | `10` | Herramientas de la biblioteca de IA que se envían en cada paso |

## `models` — gestor de modelos

Ver [Gestor de modelos](MODELOS.md).

| Clave | Por defecto | Descripción |
|---|---|---|
| `dir` | `models` | Carpeta de modelos de CodeForge: descargas e importaciones van a `models/<tipo>/` |
| `extra_dirs` | `[]` | Otras carpetas que se vigilan (p. ej. las de ComfyUI o Automatic1111). Sus ficheros no se borran desde CodeForge |
| `state` | `data/models.json` | Tipos corregidos a mano, alias, notas y caché de cabeceras |

## `image` — imágenes con stable-diffusion.cpp

Lo rellena el gestor de modelos al activar; puedes ajustarlo a mano.

| Clave | Por defecto | Descripción |
|---|---|---|
| `sd_bin` | `""` | Ruta a `sd-cli` de stable-diffusion.cpp. Vacío: `bin/` de la carpeta o el PATH |
| `model` | `""` | Checkpoint activo (SD 1.5, SDXL, SD3, Flux; `.safetensors` o `.gguf`) |
| `vae` | `""` | VAE aparte |
| `loras` | `[]` | LoRA activas con su peso: `[{path: models/lora/x.safetensors, weight: 0.8}]` |
| `controlnet` | `""` | ControlNet activo (se usa cuando das una imagen guía) |
| `upscaler` | `""` | Modelo de escalado ESRGAN |
| `clip_l` | `""` | Codificador CLIP-L (Flux, SD3) |
| `clip_g` | `""` | Codificador CLIP-G (SD3) |
| `t5xxl` | `""` | Codificador T5-XXL (Flux, SD3) |
| `text_llm` | `""` | Codificador basado en LLM (Qwen-Image y similares) |
| `embd_dir` | `""` | Carpeta de embeddings de textual inversion |
| `width` | `0` | Ancho por defecto (`0`: 512, o 1024 en SDXL/SD3/Flux) |
| `height` | `0` | Alto por defecto |
| `steps` | `0` | Pasos (`0`: 20, o 4 en Flux schnell) |
| `cfg_scale` | `0` | CFG (`0`: 7, o 1 en Flux) |
| `sampler` | `""` | Método de muestreo de sd.cpp (`euler_a`, `euler`, `dpm++2m`…). Vacío: el suyo |
| `threads` | `0` | Hilos de CPU (`0` = automático) |
| `placement` | todo `auto` | Dónde se cargan el modelo de imagen y sus piezas. Ver la sección siguiente |

## Dónde se carga cada componente (RAM o VRAM)

En Windows, Linux y Mac puedes decidir qué va a la memoria de la tarjeta gráfica (VRAM: rápida, limitada) y
qué a la del equipo (RAM: más grande, más lenta). Desde la WebUI: **Configuración → Dónde se carga cada
componente → Guardar y reiniciar**. O en `config.yaml`:

```yaml
llm:
  placement: {model: 28, kv_cache: ram, moe: auto, vision: auto, embeddings: ram}
image:
  placement: {model: auto, text_encoders: ram, vae: auto, controlnet: auto}
```

Cada valor es `auto` (decide llama.cpp o stable-diffusion.cpp), `vram` o `ram`:

| Componente | Clave (`llm.placement` / `image.placement`) | `ram` hace | Notas |
|---|---|---|---|
| Modelo de lenguaje | `model` (llm) | `-ngl 0` | `vram` = todas las capas. Un número = esas capas en VRAM y el resto en RAM. `auto` = `n_gpu_layers` |
| Caché de contexto | `kv_cache` (llm) | `--no-kv-offload` | Libera VRAM para más capas a cambio de velocidad |
| Expertos MoE | `moe` (llm) | `--cpu-moe` | Un número = expertos de esas primeras capas en RAM (`--n-cpu-moe`). Ideal para MoE grandes con poca VRAM |
| Visión | `vision` (llm) | `--no-mmproj-offload` | El proyector `mmproj` |
| Embeddings | `embeddings` (llm) | `-ngl 0` en el segundo servidor | |
| Modelo de imagen | `model` (image) | `--offload-to-cpu` | Queda en RAM y pasa a VRAM solo mientras genera |
| Codificadores de texto | `text_encoders` (image) | `--clip-on-cpu` | CLIP, T5 o el LLM de texto |
| VAE | `vae` (image) | `--vae-on-cpu` | |
| ControlNet | `controlnet` (image) | `--control-net-cpu` | |

En la app de Android no hay VRAM aparte (la memoria es compartida): ahí lo que se elige es el acelerador.

## `android` — la app de Android

| Clave | Por defecto | Descripción |
|---|---|---|
| `accel` | `auto` | Acelerador: `auto` (mide y elige el más rápido), `cpu`, `gpu` o `npu`. También en Configuración → Dónde se carga cada componente. Si el elegido no está disponible en tu móvil o en la versión de la app, usa la CPU y lo dice |
| `autotune` | `auto` | Autoajuste del procesador: la primera vez que se usa un modelo en el móvil, CodeForge prueba 2-3 combinaciones de hilos (generación y lectura del prompt, con los hilos fijados a los núcleos rápidos) y se queda con la más rápida medida (~1 min). `off` lo desactiva; `again` (botón «Volver a ajustar») repite la medida en el siguiente arranque. El resultado queda en `data/tuning.json` |

## `web`

| Clave | Por defecto | Descripción |
|---|---|---|
| `user_agent` | `Mozilla/5.0 (CodeForge local agent)` | User-Agent de las peticiones |
| `timeout` | `25` | Segundos por petición |
| `headless` | `true` | Navegador oculto. `false` para verlo trabajar |
| `searxng_url` | — | Instancia local de SearXNG para buscar sin depender de terceros. Sin ella se usa DuckDuckGo |

## `webui`

| Clave | Por defecto | Descripción |
|---|---|---|
| `theme` | `forja` | Tema visual (ver [Temas](TEMAS.md)) |
| `theme_mode` | `auto` | `auto` (sigue al sistema), `light`, `dark` |
| `themes_dir` | `data/themes` | Carpeta de temas propios en JSON |
| `avatar` | `""` | Vacío: grafo de conocimiento animado. O ruta a una imagen propia |

Los valores de `llm` (`n_gpu_layers`, `n_ctx`, `threads`, `server_bin`, `model_path`, `mmproj_path`) los ajusta
el instalador según tu hardware; `codeforge setup` los vuelve a calcular.

## Ejemplo: máquina potente, agente desatendido en una VM

```yaml
llm:
  model_path: models/Qwen2.5-Coder-32B-Instruct-Q4_K_M.gguf
  mmproj_path: ""
  n_ctx: 32768
agent:
  max_steps: 80
sandbox:
  memory_mb: 8192
  pids: 1024
  timeout: 900
safety:
  mode: auto
```
