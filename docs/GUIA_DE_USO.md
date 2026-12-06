# Guía de uso

CodeForge se usa de tres formas, que comparten la misma memoria, herramientas y workspace:
la **línea de comandos**, la **sesión interactiva** y la **WebUI**.

## Línea de comandos

Tras instalar, el lanzador está en la carpeta de CodeForge: `codeforge.sh` (Linux, macOS, Android) o
`codeforge.cmd` (Windows). En esta guía se escribe `codeforge` para abreviar
(`alias codeforge=~/CodeForge/codeforge.sh`).

```
codeforge [--config RUTA] <comando> [opciones]
```

| Comando | Para qué |
|---|---|
| `run "<tarea>"` | Ejecuta una tarea de principio a fin |
| `chat` | Sesión interactiva: varias tareas seguidas |
| `resume <checkpoint.json>` | Reanuda una tarea interrumpida |
| `webui` | Interfaz web |
| `tools` | Catálogo de herramientas (integradas + creadas por el agente) |
| `memory` | Lo aprendido: lecciones, procedimientos, fiabilidad de herramientas, historial |
| `doctor` | Diagnóstico del entorno |
| `hardware [--json]` | Hardware detectado y ajustes elegidos |
| `drivers [--install] [--dry-run]` | Estado de los drivers de GPU; instalación desde la fuente oficial |
| `setup [--llama] [--model] [--variant V] [--repo R] [--quant Q] [--browser]` | Reinstalar llama.cpp / el modelo / Chromium adecuados al hardware |
| `sandbox status \| setup \| shell \| exec "<cmd>"` | Gestionar el contenedor PyBox |
| `freellmapi [acción]` | Modelo predeterminado [FreeLLMAPI](FREELLMAPI.md): estado, `clave`, `url`, `modelo`, `instalar`, `panel`, `probar`, `local`, `usar` |
| `modelos [acción]` (o `models`) | Gestor de modelos: `lista`, `activar`, `descargar`, `buscar`, `importar`, `carpeta`, `borrar`, `aplicar`, `imagen`… Ver [Gestor de modelos](MODELOS.md) |

Opciones de `run`, `chat` y `resume`:

| Opción | Efecto |
|---|---|
| `--image RUTA` | Adjunta una imagen de referencia (repetible): captura de un error, un mockup, un diagrama |
| `--workspace DIR` | Usa otro directorio de trabajo |
| `--yes` | Permite acciones en el anfitrión **sin preguntar** (solo en una VM o equipo de pruebas) |
| `--safe` | Prohíbe cualquier acción en el anfitrión |
| `--unattended` | El agente no te hará preguntas: decide y documenta |

### Ejemplos

```bash
codeforge run "crea una API REST de tareas con FastAPI, SQLite y tests"
codeforge run "añade paginación al endpoint /tareas y actualiza los tests" --workspace ~/proyectos/api
codeforge run "reproduce esta pantalla en HTML y CSS" --image mockup.png
codeforge run "este error sale al arrancar; arréglalo" --image error.png
codeforge run "descarga el CSV de https://… y genera un informe con gráficas" --unattended
codeforge run "abre el editor de texto del sistema y escribe 'hola'" --yes
```

### Lo que verás

```
🧠 Memoria: 3 lecciones, 1 procedimientos relevantes
📋 PLAN
  1. …
💭 pensamiento del agente
⚙  herramienta {argumentos}
  ✓ resultado (o ✗ error)
🔁 Bucle detectado: …            (si se atasca: se replanifica solo)
🔎 Verificación: superada (existe app.py; 2 fichero(s) cambiados; tests python superados)
📦 Commit git: codeforge: …     (si el workspace es un repositorio git)
📚 Aprendido: 2 lecciones, skill «…»
══ Estado: done · 9 pasos ══
```

Estados finales: `done` (verificado), `max_steps` (límite de pasos), `failed`, `stopped` (detenido
desde la WebUI) o `aborted`.

### Interrumpir y reanudar

`Ctrl+C` detiene la tarea. Tras cada paso se guarda un checkpoint en
`workspace/.codeforge/checkpoints/task_<fecha>.json`:

```bash
codeforge resume workspace/.codeforge/checkpoints/task_1760171234.json
```

### Sesión interactiva

```bash
codeforge chat
tú › crea un módulo de utilidades de fechas con tests
tú › /img captura.png          # adjunta imagen a la siguiente tarea
tú › ahora añade soporte de zonas horarias
tú › /salir
```

### El contenedor desde la línea de comandos

```bash
codeforge sandbox status                     # qué aislamiento hay y por qué
codeforge sandbox setup                      # (re)crear el Python del contenedor
codeforge sandbox shell                      # entrar en el contenedor
codeforge sandbox shell --network            # … con red
codeforge sandbox exec "python -m pytest -q" # ejecutar algo dentro
```

## WebUI

El lanzador gráfico (`Iniciar CodeForge.cmd`, `CodeForge.command`, `CodeForge-WebUI.sh` o el acceso directo) hace
exactamente esto:

```bash
codeforge webui --open                       # http://127.0.0.1:7860
codeforge webui --host 0.0.0.0 --token CLAVE # accesible en tu red local (con token)
```

Desde otro equipo o el móvil: `http://IP-DEL-EQUIPO:7860/?token=CLAVE`.

### Pestañas

**Chat** (la pestaña inicial). Conversa con CodeForge: pregúntale, pídele que te explique o te enseñe algo,
o cuéntale cosas para que las aprenda. Cada conversación se guarda (selector de arriba, *＋ Nueva*). Cuando
hace falta, usa herramientas (verás *🔧 nombre* bajo la respuesta, desplegable) y lo que aprende de ti
aparece como *🧠 aprendido*. La barra fina muestra cuánto contexto del modelo ocupa el mensaje; cuando la
conversación no cabe, lo más antiguo se resume solo (🗜) sin perder nada. Puedes pegar textos enormes: se
trocean, se guardan en la memoria como documento y luego puedes preguntar por ellos.
Comandos: `/aprende <texto>`, `/memoria <consulta>`, `/olvida <concepto>`, `/resumen`, `/modelos [tipo]`, `/ayuda`.
En *⋯*: renombrar, *🧠 Aprender de esta conversación*, exportar a Markdown y borrar.

**Tarea.** Escribe la tarea y pulsa *Ejecutar* (o `Ctrl+Enter`). *📎 Imagen* adjunta capturas o
mockups. El progreso aparece en vivo: plan, cada acción con sus argumentos, resultados (desplegables),
capturas de pantalla o del navegador, verificación, aprendizaje y resultado final. Cuando el agente
necesita hacer algo en tu equipo aparece un aviso **⚠ Permiso requerido** con *Permitir / Denegar*;
si te hace una pregunta, aparece un cuadro para responder. *Detener* para la tarea al terminar el paso actual.

**Configuración.** Formulario con los ajustes principales (modelo, mmproj, contexto, capas en GPU,
temperatura, pasos, PyBox, política del anfitrión…) y, debajo, el `config.yaml` completo editable.
Al guardar se crea `config.yaml.bak` y el agente se recarga para la siguiente tarea (si hay una en
curso, se aplica al terminar). *Arrancar llama-server* lo inicia con la configuración actual.
La tarjeta **Modelos** gestiona todos tus modelos (lenguaje, visión, embeddings, imagen, LoRA,
ControlNet, VAE, codificadores, escalado y voz): ver los activos, activar, ajustar el peso de cada LoRA,
corregir el tipo, buscar y descargar de Hugging Face o de una URL, vigilar carpetas de otras apps,
importar, borrar y probar una imagen. Ver [Gestor de modelos](MODELOS.md).
La tarjeta **Memoria en grafo** es el gestor completo de lo que sabe CodeForge: dibujo interactivo del
grafo (pulsa un nodo), búsqueda y filtro por tipo, editar etiqueta/tipo/peso/contenido, ver y borrar
relaciones, fusionar duplicados, añadir nodos y relaciones, *Enseñar un texto* (el modelo extrae el
conocimiento), exportar/importar JSON, importar la memoria clásica, olvidar lo irrelevante, recalcular
embeddings y vaciar.

**Herramientas.** Todas las herramientas con su ámbito (workspace / sandbox / host), su firma y su
tasa de éxito. Pulsa un nombre para ver su código fuente. Abajo, los plugins que ha creado el agente
con su historial de versiones y botones para *Revertir* o *Desactivar*.

**Memoria.** Lecciones con su puntuación, procedimientos (skills), historial de tareas y fiabilidad
de cada herramienta.

**Workspace.** Explorador de ficheros del workspace. Pulsa un fichero para verlo y editarlo.

La barra superior muestra en todo momento: estado de llama-server, modelo (👁 si tiene visión),
backend de PyBox, política del anfitrión, si el agente está trabajando, y el **tema visual** con su modo
claro/oscuro. El **avatar** (grafo de conocimiento junto al cuadro de tarea) refleja lo que hace el agente y
crece con lo aprendido. Ver [Temas y avatar](TEMAS.md).

## Cómo pedir las cosas

- **Sé concreto con el resultado esperado**: "API con FastAPI, SQLite, endpoints CRUD y tests con pytest"
  funciona mejor que "hazme una API".
- **Di cómo comprobarlo**: "debe pasar `pytest`", "el script debe imprimir el total". El agente los
  convierte en criterios de éxito y los verifica antes de terminar.
- **Para proyectos existentes**, indica el workspace con `--workspace`. El agente mira el mapa del repositorio
  (`repo_map`) y usa `code_graph` para entenderlo antes de tocarlo. Si es un repositorio git, cada tarea
  terminada queda en un commit propio.
- **Las imágenes ayudan**: un mockup, la captura de un error o un diagrama ahorran mucha explicación.
- **Tareas largas**: sube `agent.max_steps` (por defecto 40).

## Dónde queda cada cosa

| Ruta | Contenido |
|---|---|
| `workspace/` | Tus proyectos: lo que crea y edita el agente |
| `workspace/.venv/` | Python propio del contenedor (paquetes que instala el agente) |
| `workspace/.codeforge/checkpoints/` | Checkpoints para reanudar tareas |
| `workspace/.codeforge/backups/` | Copia de cada fichero antes de editarlo (`undo_file`) |
| `workspace/.codeforge/trash/` | Lo que borra el agente (`delete_path` nunca borra de verdad) |
| `workspace/.codeforge/shots/` | Capturas de pantalla y del navegador |
| `data/memory.db` | Memoria a largo plazo (SQLite) |
| `data/tools/` | Herramientas creadas por el agente (y su historial en `_versions/`) |
| `data/pybox/` | Estado interno de PyBox |
| `data/llama-server.log` | Registro del servidor del modelo |
| `data/hardware.json` | Hardware detectado y decisiones de ajuste |
| `models/` | Tus modelos (`models/<tipo>/` para lo descargado o importado desde el gestor) |
| `data/models.json` | Tipos corregidos, alias y notas de los modelos |
| `workspace/imagenes/` | Imágenes generadas |
| `data/themes/` | Tus temas visuales |
| `python/`, `bin/`, `models/` | Python portable, llama.cpp y el modelo |
| `INSTALL_REPORT.txt` | Informe de la instalación |
