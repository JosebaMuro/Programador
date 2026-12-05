# Manual de usuario de CodeForge 1.9

CodeForge es un **programador autónomo**. Le describes lo que quieres («crea una API de tareas con tests»,
«arregla este error») y él solo planifica, escribe el código, lo ejecuta en un contenedor aislado, lo prueba,
corrige lo que falle y te entrega el resultado comprobado.

Desde la 1.9 el modelo predeterminado es **[FreeLLMAPI](FREELLMAPI.md)**: un router en tu equipo que usa
gratis los modelos grandes de decenas de proveedores (Gemini, Groq, Mistral…). Si no lo tienes instalado,
no hay conexión o se agotan los proveedores, CodeForge usa **solo tu equipo** con
[llama.cpp](https://github.com/ggml-org/llama.cpp), sin cortar la tarea. Con `offline: true` (o
`codeforge freellmapi local`) **nada sale de tu máquina** (ver la [sección 13](#13-trabajar-100--sin-conexión)).

Este manual explica cómo instalarlo, cómo usarlo día a día y cómo sacarle partido. Para los detalles
técnicos de cada pieza, mira el [índice de la documentación](INDICE.md).

---

## Índice

1. [Qué necesitas](#1-qué-necesitas)
2. [Instalar](#2-instalar)
3. [Primer arranque](#3-primer-arranque)
4. [Tu primera tarea](#4-tu-primera-tarea)
5. [Cómo trabaja el agente](#5-cómo-trabaja-el-agente)
6. [La interfaz web, pestaña a pestaña](#6-la-interfaz-web-pestaña-a-pestaña)
7. [La línea de comandos](#7-la-línea-de-comandos)
8. [Trabajar con un proyecto tuyo](#8-trabajar-con-un-proyecto-tuyo)
9. [Cómo pedir las cosas para que salgan bien](#9-cómo-pedir-las-cosas-para-que-salgan-bien)
10. [El chat y la memoria](#10-el-chat-y-la-memoria)
11. [Modelos: cuál usar y cómo cambiarlo](#11-modelos-cuál-usar-y-cómo-cambiarlo)
12. [Seguridad y permisos](#12-seguridad-y-permisos)
13. [Trabajar 100 % sin conexión](#13-trabajar-100--sin-conexión)
14. [La app de Android](#14-la-app-de-android)
15. [Deshacer cambios y recuperar trabajo](#15-deshacer-cambios-y-recuperar-trabajo)
16. [Problemas frecuentes](#16-problemas-frecuentes)
17. [Glosario](#17-glosario)

---

## 1. Qué necesitas

| | Mínimo | Recomendado |
|---|---|---|
| Sistema | Windows 10/11, macOS 11+, Linux (glibc 2.34+), Android 8+ de 64 bits | — |
| Memoria | 8 GB de RAM | 16 GB o más (32 GB para el mejor modelo de programación) |
| Disco | 6 GB libres | 25 GB si quieres el modelo grande |
| GPU | No hace falta | NVIDIA (CUDA), AMD/Intel (Vulkan) o Apple Silicon (Metal) aceleran mucho |
| Internet | Solo para la instalación (descargar el modelo) | — |

El instalador mira tu hardware y elige el modelo que cabe:

| Memoria disponible para el modelo | Modelo que instala | Visión |
|---|---|---|
| 20 GB o más (≈ 36 GB de RAM, o una GPU de 24 GB) | **Qwen3-Coder-30B-A3B** (el mejor para programar; rápido incluso sin GPU) | no |
| 14–20 GB | Qwen2.5-VL-7B en Q8 | sí |
| 7–14 GB | Qwen2.5-VL-7B en Q4 | sí |
| 4,5–7 GB | Qwen2.5-VL-3B | sí |
| menos | Qwen2.5-Coder-1.5B | no |

«Visión» significa que el agente puede **ver** imágenes: capturas de pantalla, mockups, errores.
Puedes cambiar de modelo cuando quieras (sección 11).

> **Importante:** la calidad del agente depende sobre todo del modelo. Con modelos de 1–3 B de parámetros
> resuelve tareas sencillas; para proyectos reales, usa uno de 7 B o más, y si tu equipo lo permite, el
> Qwen3-Coder-30B-A3B.

## 2. Instalar

Descarga el fichero de tu sistema de la carpeta de la versión y ejecútalo. **No pregunta nada**: detecta el
hardware, prepara llama.cpp (compilándolo con CUDA/Vulkan/Metal si tienes su SDK; si no, usa el que viene
ya compilado), descarga el modelo comprobando su huella SHA-256 y lo deja todo en una carpeta portable.

| Sistema | Fichero | Cómo |
|---|---|---|
| **Windows** | `CodeForge-Installer-windows.exe` (también dentro de `CodeForge-Installer-windows.zip`) | Doble clic. No pide administrador. Crea el acceso directo «CodeForge» |
| Windows portable | `CodeForge-portable-windows.zip` | Descomprime donde quieras y doble clic en `INSTALAR.cmd` |
| **Linux** | `CodeForge-Installer-linux-x64.run` (o `-linux-arm64.run`) | `sh CodeForge-Installer-linux-x64.run` |
| **macOS** | `CodeForge-Installer-macos.command` | En Terminal: `sh CodeForge-Installer-macos.command` |
| **Android** | `CodeForge-Android-1.9.0.apk` | Ver la [sección 14](#14-la-app-de-android) |
| Android con Termux | `CodeForge-Installer-android.sh` | En Termux: `sh CodeForge-Installer-android.sh` |

Por defecto se instala en `~/CodeForge` (en Windows, `%USERPROFILE%\CodeForge`). Para otra carpeta:
`--dir RUTA`. Antes de instalar puedes comprobar que el fichero no está dañado con `SHA256SUMS.txt`.

Al terminar verás un resumen y quedará `INSTALL_REPORT.txt` con lo que se hizo.
Opciones avanzadas, instalación sin conexión y desinstalación: [Instalación](INSTALACION.md).

## 3. Primer arranque

- **Windows**: acceso directo **CodeForge** del escritorio o del menú Inicio.
- **macOS**: doble clic en `CodeForge.command` de la carpeta de instalación.
- **Linux**: `~/CodeForge/CodeForge-WebUI.sh`.
- **Android**: abre la app.

Se abre el navegador en `http://127.0.0.1:7860` con la interfaz de CodeForge. La primera vez tarda un poco
más porque carga el modelo en memoria. Arriba verás el estado: un punto verde junto a «FreeLLMAPI» quiere
decir que usa el router (con cuántos modelos listos); si pone «→ local», está usando llama.cpp de tu equipo,
y un punto verde junto a «llama-server» quiere decir que ese modelo local está listo.

Para usar FreeLLMAPI hay que instalarlo y darle a CodeForge su clave una vez (5 minutos):
`codeforge freellmapi instalar`, añade en su panel las claves gratuitas de los proveedores y luego
`codeforge freellmapi clave freellmapi-…`. Paso a paso en [FreeLLMAPI](FREELLMAPI.md).

Si algo no va, ejecuta el diagnóstico:

```bash
~/CodeForge/codeforge.sh doctor        # Windows: codeforge.cmd doctor
```

## 4. Tu primera tarea

1. Ve a la pestaña **Tarea**.
2. Escribe, por ejemplo:

    > Crea `calculadora.py` con funciones suma, resta, multiplica y divide (que divida entre cero lance
    > ValueError) y un `test_calculadora.py` con pytest. Los tests deben pasar.

3. Pulsa **Ejecutar** (o `Ctrl+Enter`).

Verás en directo lo que hace: el **plan**, cada **acción** con lo que piensa, el **resultado** de cada paso,
la **verificación** y lo que **aprende**. Al final aparece el resumen con los ficheros creados. Los
encontrarás en la carpeta `workspace/` (también en la pestaña **Workspace**).

Si el agente necesita hacer algo **fuera** de su contenedor (en tu sistema), te pedirá permiso con un
aviso **⚠ Permiso requerido**: *Permitir* o *Denegar*. Si le falta información, te preguntará.

## 5. Cómo trabaja el agente

```
recuerda ─► planifica ─► actúa ─► ejecuta ─┬─► actúa       (siguiente paso)
               ▲                           ├─► planifica   (fallos o bucle)
               └───────────────────────────┤
                                           ├─► verifica ─┬─► aprende ─► FIN
                                           │             └─► actúa (falta algo)
                                           └─► aprende     (límite de pasos)
```
1. **Recuerda**: busca en su memoria lecciones y procedimientos de tareas parecidas, y hace un **mapa de
   tu código** (qué ficheros hay y qué funciones tiene cada uno).
2. **Planifica**: divide el objetivo en pasos y fija **criterios de éxito comprobables**.
3. **Actúa y ejecuta**: en cada paso elige una herramienta (leer, escribir, editar, ejecutar, probar,
   buscar…), la usa y mira el resultado. Si algo falla, lee el error y corrige.
4. **Verifica con evidencia**: cuando cree que ha terminado, CodeForge **lo comprueba de verdad** antes
   de aceptarlo:
    - que ha hecho trabajo real (ficheros creados o cambiados),
    - que existen los ficheros que nombraste en la tarea,
    - que lo que ha cambiado no tiene errores de sintaxis (Python, JSON, YAML, TOML, shell, JavaScript),
    - que **pasan los tests** del proyecto (Python, Node, Go o Rust), y que existen si los pediste.

    Si algo no se cumple, el agente recibe el motivo y sigue trabajando. Solo cuando todo pasa, el propio
    modelo revisa los criterios de éxito.

5. **Aprende**: guarda lecciones útiles y, si la tarea salió bien con pruebas que lo demuestran, un
   procedimiento reutilizable para la próxima vez.

**Si se atasca** (repite lo mismo, alterna entre dos acciones, recibe el mismo error una y otra vez o solo
lee sin hacer nada), CodeForge lo detecta, le explica el problema y le obliga a replantear el plan. Lo
verás como **🔁 Bucle detectado**.

**Estados finales**: `done` (terminado y verificado), `failed` (no lo consiguió; lee la verificación para
saber por qué), `max_steps` (se acabaron los pasos; puedes reanudar o subir `agent.max_steps`),
`stopped` (lo paraste tú).

## 6. La interfaz web, pestaña a pestaña

**Chat** — conversación normal con CodeForge. Pregúntale, pídele que te explique algo o cuéntale cosas
para que las recuerde. Puede usar herramientas si hace falta. Ver la [sección 10](#10-el-chat-y-la-memoria).

**Tarea** — aquí se le encargan trabajos de programación. *📎 Imagen* adjunta una captura o un mockup.
*Detener* para la tarea al terminar el paso en curso. Cada paso se puede desplegar para ver el resultado
completo.

**Configuración** — los ajustes más usados en un formulario y, debajo, el `config.yaml` completo. Al
guardar se hace copia (`config.yaml.bak`) y se aplica en la siguiente tarea. Tarjetas:
- **Modelos**: ver, activar, descargar e importar modelos (sección 11).
- **Dónde se carga cada componente**: elegir RAM o VRAM para cada parte del modelo.
- **Memoria en grafo**: ver y editar todo lo que CodeForge sabe.

**Herramientas** — las 145 herramientas, con su tasa de éxito y su código. Abajo, las que ha creado el
propio agente, con su historial: puedes revertirlas o desactivarlas.

**Memoria** — lecciones con su puntuación, procedimientos aprendidos, historial de tareas.

**Workspace** — explorador de los ficheros del workspace; pulsa uno para verlo y editarlo.

Arriba a la derecha eliges el **tema visual** (7 incluidos, claro/oscuro). Ver [Temas](TEMAS.md).

**Acceder desde otro equipo o el móvil** de tu casa: arranca con
`codeforge webui --host 0.0.0.0 --token UNA-CLAVE` y abre `http://IP-DEL-EQUIPO:7860/?token=UNA-CLAVE`.

## 7. La línea de comandos

El lanzador está en la carpeta de instalación: `codeforge.sh` (Linux, macOS, Android) o `codeforge.cmd`
(Windows). Aquí se escribe `codeforge` para abreviar.

```bash
codeforge run "crea una API REST de tareas con FastAPI, SQLite y tests"
codeforge run "arregla el bug de esta captura" --image error.png
codeforge run "añade paginación a /tareas y sus tests" --workspace ~/proyectos/api
codeforge chat                # varias tareas seguidas, con la misma memoria
codeforge resume workspace/.codeforge/checkpoints/task_1793684519.json
codeforge webui --open        # la interfaz web
codeforge doctor              # diagnóstico
codeforge hardware            # qué hardware detectó y qué decidió
codeforge modelos             # gestor de modelos
codeforge memory              # lo aprendido
codeforge tools               # catálogo de herramientas
```

| Opción de `run` / `chat` | Qué hace |
|---|---|
| `--image RUTA` | Adjunta una imagen (repetible) |
| `--workspace DIR` | Trabaja en esa carpeta en lugar de `workspace/` |
| `--unattended` | No te hará preguntas: decide él y lo documenta |
| `--yes` | Permite acciones en tu sistema **sin preguntar** (solo en una máquina de pruebas) |
| `--safe` | Prohíbe cualquier acción fuera del contenedor |

`Ctrl+C` interrumpe; la tarea se puede reanudar con `codeforge resume` y el checkpoint que indica.
Referencia completa: [Guía de uso](GUIA_DE_USO.md).

## 8. Trabajar con un proyecto tuyo

1. Indica la carpeta del proyecto: `codeforge run "…" --workspace RUTA`, o en `config.yaml` la línea
   `workspace: {root: C:/Users/yo/proyectos/mi-app}`.

2. **Recomendado: que sea un repositorio git.** CodeForge hará un commit `codeforge: <tarea>` por cada
   tarea terminada y verificada, así que siempre puedes ver qué cambió (`git show`) y deshacerlo
   (`git revert HEAD`). Nunca hace push. Se desactiva con `agent.auto_commit: false`.
3. Si el proyecto tiene tests, el agente los ejecuta para verificar; si no tiene, pídele que los cree.

Antes de tocar nada, el agente mira el **mapa del repositorio** (los ficheros más usados con sus funciones)
y, si hace falta, el grafo del código («¿quién llama a esta función?», «¿qué se rompe si la cambio?»).

## 9. Cómo pedir las cosas para que salgan bien

- **Di qué resultado esperas y cómo comprobarlo.** «Debe pasar `pytest`», «el script debe imprimir el
  total», «la página debe mostrar la lista». El agente lo convierte en criterios y los comprueba.
- **Nombra los ficheros** si te importa cómo se llamen: CodeForge verifica que existan al final.
- **Pide tests** para cualquier código que vaya a durar: con tests, la verificación es automática y fiable.
- **Una tarea, un objetivo.** Mejor tres tareas seguidas en `codeforge chat` que una enorme.
- **Adjunta imágenes** cuando ayuden (con un modelo con visión): mockups, errores, diagramas.
- **Para errores**, pega el mensaje completo o adjunta la captura, y di cómo reproducirlo.

| Así no | Así sí |
|---|---|
| «Hazme una web» | «Crea `index.html`, `estilos.css` y `app.js` con una lista de tareas que se guarde en localStorage» |
| «Arregla el programa» | «Al ejecutar `python main.py` sale `KeyError: 'id'`; arréglalo y añade un test que lo cubra» |
| «Mejora el código» | «Divide `utils.py` en `fechas.py` y `texto.py` sin cambiar el comportamiento; los tests deben seguir pasando» |

## 10. El chat y la memoria

En **Chat** puedes conversar, preguntar o enseñarle cosas («mi proyecto usa PostgreSQL 16»,
«prefiero tabulaciones»). Lo que aprende queda en su **memoria en grafo** y lo usa en las tareas.

Comandos del chat: `/aprende <texto>`, `/memoria <consulta>`, `/olvida <concepto>`, `/resumen`,
`/modelos`, `/ayuda`. Puedes pegar textos enormes: se trocean, se guardan como documento y luego le
puedes preguntar por ellos.

La memoria está en `data/memory.db`. En **Configuración → Memoria en grafo** puedes verla dibujada,
corregirla, fusionar duplicados, exportarla e importarla. CodeForge solo guarda como «procedimiento»
lo que se comprobó que funcionaba, para no aprender cosas mal.

## 11. Modelos: cuál usar y cómo cambiarlo

**Predeterminado: FreeLLMAPI.** `codeforge freellmapi` dice si responde y cuántos modelos tiene listos;
`codeforge freellmapi modelo auto:smart` prioriza los más capaces y `auto:<perfil>` usa una cadena que hayas
creado en su panel (por ejemplo, solo modelos de código). En la WebUI: Configuración → campos «FreeLLMAPI».
Para no usarlo: `codeforge freellmapi local`. Guía: [FreeLLMAPI](FREELLMAPI.md).

**Modelo local (respaldo).** En **Configuración → Modelos** (o `codeforge modelos`) tienes todos tus modelos: activar uno, descargar de
Hugging Face o de una URL, importar los que ya tengas (también de las carpetas de ComfyUI o Automatic1111)
y borrar. Al activar un modelo de lenguaje se empareja su `mmproj` (visión) y se ajusta el contexto;
pulsa *Aplicar y reiniciar*.

Recomendaciones para programar:

| Tu equipo | Modelo |
|---|---|
| 32 GB de RAM o GPU de 24 GB | Qwen3-Coder-30B-A3B-Instruct (Q4_K_M) |
| 16 GB | Qwen2.5-Coder-14B-Instruct (Q4_K_M), o Qwen2.5-VL-7B si quieres visión |
| 8–12 GB | Qwen2.5-Coder-7B-Instruct (Q4_K_M) o Qwen2.5-VL-7B |
| Móvil | El que elige la app según la RAM |

Más contexto (`llm.n_ctx`) deja al agente ver más historial; cada duplicación gasta más memoria. Con
16 K va bien para la mayoría de tareas. Detalles: [Gestor de modelos](MODELOS.md) y
[Hardware y drivers](HARDWARE_Y_DRIVERS.md).

## 12. Seguridad y permisos

- **El contenedor (PyBox).** Todo lo que el agente ejecuta va dentro de un contenedor propio que solo ve
  la carpeta del workspace y no tiene red (salvo para instalar paquetes). En Linux usa namespaces y
  seccomp, en macOS Seatbelt, en Windows Job Objects. Ver [PyBox](PYBOX.md).
- **Tu sistema.** Lo que salga del contenedor (comandos en tu equipo, ficheros fuera del workspace, ratón,
  teclado, abrir aplicaciones) depende de `safety.mode`:
  - `ask` (por defecto): te pregunta cada vez,
  - `safe`: lo prohíbe todo,
  - `auto`: lo permite sin preguntar (solo en una máquina de pruebas o una VM).
- **Nada se borra de verdad.** `delete_path` mueve a `workspace/.codeforge/trash/`, y cada fichero se copia
  antes de editarlo.
- **Descargas verificadas.** Modelos y Python portable se comprueban con SHA-256.

Más en [Seguridad](SEGURIDAD.md).

## 13. Trabajar 100 % sin conexión

Por defecto CodeForge usa **FreeLLMAPI**, que corre en tu equipo pero **reenvía el texto de cada petición
(tu tarea y el código que lee el agente) a proveedores en la nube**. Para que nada salga de tu máquina:

- `offline: true` en `config.yaml`: no usa FreeLLMAPI y además corta la red de las herramientas, o
- `codeforge freellmapi local`: solo llama.cpp local (las herramientas con internet siguen disponibles).

En ambos casos CodeForge solo habla con el llama-server de tu propia máquina. Si en `config.yaml` alguien
pusiera la dirección de un servidor externo (llama-server o FreeLLMAPI), CodeForge no arranca y lo explica
(para uno tuyo en otro equipo de tu red existe `llm.allow_remote: true`).

Algunas herramientas sí usan internet si el agente las elige: buscar en la web, descargar una página o un
fichero, el navegador e instalar paquetes. Para cortarlo todo:

```yaml
offline: true
```

Con eso FreeLLMAPI no se usa y esas herramientas ni se le ofrecen al modelo ni se pueden ejecutar, y el agente resuelve las tareas
con lo que hay en tu equipo. Para buscar en la web sin depender de terceros, puedes montar un SearXNG
local y poner `web.searxng_url`.

Para **instalar sin conexión**, descarga antes el modelo y el instalador en otro equipo: ver
[Instalación sin conexión](INSTALACION.md#instalación-sin-conexión).

## 14. La app de Android

`CodeForge-Android-1.9.0.apk` es una app autónoma (no necesita Termux): lleva dentro Python y llama.cpp.

1. Copia la APK al móvil y ábrela. Android pedirá permitir «instalar apps desconocidas» para el gestor de
   ficheros o el navegador que uses: acéptalo.
2. Al abrirla detecta el procesador (usa solo los núcleos rápidos), elige y descarga el modelo que cabe en
   tu RAM y abre la interfaz web dentro de la app.
3. Se usa igual que en el PC: Chat, Tarea, Configuración…
4. En el móvil no hay FreeLLMAPI, así que usa el modelo local. Si tienes FreeLLMAPI en tu PC, puedes usarlo
   desde el móvil en tu red de casa: ver [FreeLLMAPI](FREELLMAPI.md#ponerlo-en-marcha-una-vez).

> **Si tenías instalada la 1.5.3 o anterior**: esta versión está firmada con una clave nueva (la antigua se
> perdió), así que Android no la deja instalarse encima. **Desinstala la versión anterior una vez** y luego
> instala la 1.9.0. Se borran los modelos descargados en el móvil y la memoria del agente; la app vuelve a
> descargar el modelo al abrirla. Las siguientes versiones ya se instalarán encima sin perder nada.

Por ahora la app usa la **CPU** (la GPU y la NPU se detectan, pero aún no se aprovechan). Está optimizada
para toda la familia **Snapdragon 8** (865/870, 888, 8 Gen 1, 8+ Gen 1, 8 Gen 2, 8s Gen 3, 8 Gen 3, 8s Gen 4,
8 Elite, 8 Gen 5 y 8 Elite Gen 5) y para Google Tensor:

- Reconoce el chip y sus núcleos rápidos; los núcleos de eficiencia (A510, A520, A55) quedan fuera y la IA se
  fija solo a los rápidos.
- **Autoajuste**: la primera vez que usas un modelo verás «Ajustando la IA a tu procesador (solo la primera
  vez)». Durante ~1 minuto prueba 2 o 3 repartos de hilos, mide la velocidad real y se queda con el más rápido.
  El resultado aparece en Configuración → Dónde se carga cada componente, junto al botón **Volver a ajustar**
  (útil si cambias de funda, de modo de rendimiento o notas el móvil más lento). Se guarda en `data/tuning.json`.

## 15. Deshacer cambios y recuperar trabajo

| Quiero… | Cómo |
|---|---|
| Deshacer la última tarea (workspace con git) | `git revert HEAD` en la carpeta del proyecto |
| Recuperar un fichero que editó el agente | Pídele «restaura `fichero.py`» (usa `undo_file`) o mira `workspace/.codeforge/backups/` |
| Recuperar algo que borró | `workspace/.codeforge/trash/` |
| Seguir una tarea interrumpida | `codeforge resume <checkpoint>` (la ruta aparece al final de cada tarea) |
| Volver a una versión anterior de una herramienta creada por el agente | Pestaña Herramientas → *Revertir* |
| Volver a la configuración anterior | `config.yaml.bak` |

## 16. Problemas frecuentes

| Síntoma | Qué hacer |
|---|---|
| «llama-server no responde» | `codeforge doctor`; mira `data/llama-server.log`. Suele ser falta de memoria: usa un modelo más pequeño o baja `llm.n_ctx` |
| Va muy lento | Sin GPU es normal con modelos de 7 B o más. Prueba Qwen3-Coder-30B-A3B (MoE, más rápido de lo que parece) o un modelo más pequeño; `codeforge hardware` dice si usa tu GPU |
| Termina en `failed` | Lee la última **Verificación**: dice qué falta (un fichero, un test que falla…). Reformula la tarea o divídela |
| 🔁 Bucle detectado muchas veces | El modelo no da para esa tarea: divídela en pasos más pequeños o usa un modelo mayor |
| «El contexto del modelo es demasiado pequeño» | Sube `llm.n_ctx` (16384 o 32768) |
| No ve las imágenes | El modelo activo no tiene visión (falta `mmproj`): activa uno de visión en Modelos |
| La APK no se instala encima | Desinstala la versión anterior (ver sección 14) |
| «llm.server_url apunta a otra máquina» | Has puesto un servidor externo; CodeForge solo usa modelos locales. Vuelve a `http://127.0.0.1:8080` |

Más casos: [Solución de problemas](SOLUCION_DE_PROBLEMAS.md).

## 17. Glosario

- **Agente**: la parte de CodeForge que decide y ejecuta los pasos de una tarea.
- **Workspace**: la carpeta donde trabaja el agente (tus proyectos).
- **PyBox**: el contenedor propio, escrito en Python, donde se ejecuta el código.
- **llama.cpp / llama-server**: el motor que ejecuta el modelo de IA en tu equipo.
- **GGUF**: el formato de fichero de los modelos que usa llama.cpp.
- **Contexto (`n_ctx`)**: cuánto texto puede tener en cuenta el modelo a la vez, en tokens.
- **Herramienta**: una acción que el agente sabe hacer (leer un fichero, ejecutar tests…). Puede crear
  las suyas.
- **Verificación con evidencia**: las comprobaciones reales (ficheros, sintaxis, tests) que CodeForge hace
  antes de dar una tarea por terminada.
- **Checkpoint**: el estado guardado de una tarea, para reanudarla.
- **mmproj**: el fichero que da visión a un modelo de lenguaje.
