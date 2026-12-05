# Seguridad

CodeForge ejecuta código y puede controlar tu equipo, así que tiene varias capas de protección.

## 0. Adónde va tu código

Con el backend predeterminado (**FreeLLMAPI**) el texto de cada petición (la tarea, el código y los ficheros
que lee el agente, capturas si hay visión) se envía al proveedor en la nube que elija el router, con las
condiciones de su nivel gratuito. Las claves de los proveedores se quedan cifradas en FreeLLMAPI, en tu
equipo; CodeForge solo guarda la clave unificada. La memoria del agente (embeddings) no sale del equipo.
Para proyectos privados: `offline: true` o `codeforge freellmapi local` (solo llama.cpp local). Ver
[FreeLLMAPI](FREELLMAPI.md).

## 1. Política de acciones en el anfitrión (`safety.mode`)

| Modo | Comandos en el anfitrión, ficheros fuera del workspace, ratón, teclado, apps, procesos |
|---|---|
| `safe` | **Prohibidos** |
| `ask` (por defecto) | **Te pregunta** antes (en la terminal o con un aviso *Permitir / Denegar* en la WebUI). Para cada herramienta de sistema basta un permiso por sesión; los comandos `run_shell target=host` se preguntan **siempre** |
| `auto` | Sin preguntar. Úsalo solo en una máquina virtual o un equipo de pruebas |

`--safe` y `--yes` en la línea de comandos cambian el modo para una ejecución.

## 2. Comandos prohibidos siempre

`safety.deny_patterns` bloquea en cualquier modo, también dentro del contenedor: `rm -rf /`, `mkfs`,
fork bombs, `dd` hacia dispositivos, `format`, `shutdown`, `reboot` y borrados de `\windows`.

## 3. PyBox

Todo el código que escribe el agente se ejecuta en el contenedor: solo ve y modifica el workspace, sin red
por defecto, con límites y filtro de syscalls. Ver [PyBox](PYBOX.md).

## 4. Nada se pierde

- Cada edición guarda una copia (`undo_file` la restaura).
- `delete_path` mueve a `workspace/.codeforge/trash`, nunca borra.
- Las herramientas que crea el agente se versionan y se pueden revertir.
- Checkpoints tras cada paso.

## 5. Herramientas creadas por el agente

Antes de publicarse pasan análisis estático y sus tests en un PyBox desechable sin red ni acceso a tu disco.
Si necesitan actuar sobre el anfitrión deben declararlo (`scope="host"`), y entonces pasan por la política.

## 6. WebUI

Escucha solo en `127.0.0.1`. Para usarla desde otro equipo: `--host 0.0.0.0 --token CLAVE` (sin token
avisa del riesgo). El explorador de ficheros no sale del workspace. Los temas propios se validan: solo
aceptan colores y fuentes, nunca CSS arbitrario.

## 7. Descargas e instalación

- Python portable: SHA-256 comprobado con el publicado en su versión de GitHub.
- llama.cpp: se compila en tu equipo desde el código fuente que lleva el instalador (commit fijado). Si no se
  puede compilar, se usa el binario incluido, compilado del mismo commit. No se descargan binarios de terceros.
- Modelos: SHA-256 comprobado con el de Hugging Face (LFS).
- Drivers: solo fuentes oficiales y con verificación (ver [Hardware y drivers](HARDWARE_Y_DRIVERS.md)).
- El instalador no pide administrador ni modifica el sistema.

## 8. Ratón y teclado

PyAutoGUI tiene *failsafe*: lleva el ratón a una esquina de la pantalla para abortar cualquier acción.

## Recomendaciones

- Mantén `safety.mode: ask` salvo en máquinas de pruebas.
- No des `extra_rw` a carpetas importantes.
- Revisa con `codeforge tools` / la WebUI las herramientas que ha creado el agente.
