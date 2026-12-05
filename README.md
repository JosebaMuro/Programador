# CodeForge — programador autónomo (FreeLLMAPI + llama.cpp local)

CodeForge es un agente de programación que usa por defecto **[FreeLLMAPI](docs/FREELLMAPI.md)** (los niveles
gratuitos de decenas de proveedores detrás de un router en tu equipo) y, si no está disponible o trabajas sin
conexión, **llama.cpp en tu equipo** ([llama.cpp](https://github.com/ggml-org/llama.cpp)): planifica, escribe código, lo ejecuta en su propio
contenedor, lo prueba, lo depura, **ve** la pantalla y las webs, controla el sistema (con tu permiso),
**aprende** de cada tarea y **crea y mejora sus propias herramientas**. Con `offline: true` o
`codeforge freellmapi local`, todo se queda en tu máquina.

También es un **chat**: pregúntale, pídele que te enseñe o cuéntale cosas y las recordará en su **memoria en
grafo** (con gestor completo en Configuración). Un gestor de memoria mantiene cada conversación dentro del límite
de tokens del modelo (resume lo antiguo y trocea los textos enormes) y tiene una **biblioteca de 100
herramientas de IA** en Python puro (texto, RAG, datos, estadística, ML, código, documentos).

## Instalar

Descarga el instalador de tu sistema y ejecútalo. **No pregunta nada**: detecta tu hardware, **compila
llama.cpp en tu equipo** (portable, con CUDA, Vulkan o Metal si hay su SDK; si no hay compilador, usa el que
viene ya compilado), **descarga el modelo** que cabe en tu equipo (verificado con SHA-256) y lo deja todo en
**una carpeta portable**.

| Sistema | Instalador |
|---|---|
| Windows 10/11 | `CodeForge-Installer-windows.exe` (o `CodeForge-portable-windows.zip` → `INSTALAR.cmd`) |
| Linux (PC Intel/AMD) | `sh CodeForge-Installer-linux-x64.run` |
| Linux ARM64 (Raspberry Pi 4/5…) | `sh CodeForge-Installer-linux-arm64.run` |
| macOS | `sh CodeForge-Installer-macos.command` |
| Android | `CodeForge-Android-1.9.0.apk` (app autónoma, sin Termux; ARM64, optimizada para Snapdragon 8 y Google Tensor) o `sh CodeForge-Installer-android.sh` en Termux |

Detalles, opciones y modo sin conexión: [docs/INSTALACION.md](docs/INSTALACION.md).

## Usar

- **Interfaz web**: acceso directo «CodeForge» (Windows), `CodeForge.command` (macOS), `CodeForge-WebUI.sh`
  (Linux/Android). Lanza tareas, ve el progreso en vivo, responde a los permisos, configura, elige tema.
- **Terminal**:

```bash
./codeforge.sh run "crea una API REST de tareas con FastAPI, SQLite y tests"
./codeforge.sh run "reproduce esta pantalla en HTML y CSS" --image mockup.png
./codeforge.sh chat           # varias tareas seguidas
./codeforge.sh doctor         # diagnóstico
./codeforge.sh freellmapi     # estado del modelo predeterminado (FreeLLMAPI) · clave · instalar
./codeforge.sh hardware       # qué hardware detectó y cómo lo aprovecha
./codeforge.sh drivers        # estado de los drivers (y --install para actualizarlos)
```

(En Windows, `codeforge.cmd` en lugar de `./codeforge.sh`.) Guía completa: [docs/GUIA_DE_USO.md](docs/GUIA_DE_USO.md).

## Qué hay dentro

| | |
|---|---|
| **Agente con grafo de razonamiento** | recuerda → planifica → actúa → ejecuta → verifica (lint, tests, autoevaluación) → reflexiona; replanifica tras fallos, detecta bucles, checkpoints reanudables |
| **llama.cpp** | `llama-server` con visión (`mmproj`) y salida JSON forzada por gramática: el modelo no puede inventarse herramientas ni olvidar argumentos |
| **Aprendizaje** | memoria SQLite con lecciones puntuadas (refuerzo y olvido), procedimientos reutilizables y fiabilidad de cada herramienta |
| **Grafo de código** | quién llama a qué y qué se rompe si cambias algo |
| **PyBox** | contenedor propio en Python: namespaces + seccomp en Linux, Seatbelt en macOS, Job Objects en Windows |
| **145 herramientas** | ficheros (edición tolerante con guardia de sintaxis), ejecución y tests, paquetes, git, web y navegador, pantalla, ratón y teclado, visión, memoria, mapa del repositorio, 100 de IA |
| **Verificación con evidencia** | no da nada por terminado sin comprobarlo: ficheros pedidos, sintaxis, tests (Python, Node, Go, Rust); detector de bucles; un commit git por tarea |
| **FreeLLMAPI predeterminado** | modelos grandes gratis vía [FreeLLMAPI](docs/FREELLMAPI.md); respaldo automático a llama.cpp local; `codeforge freellmapi` para instalarlo y darle la clave |
| **Local cuando quieras** | `offline: true` (o `codeforge freellmapi local`): solo modelos de tu máquina y sin red en las herramientas |
| **Herramientas auto-actualizables** | el agente escribe plugins con tests, se validan en un PyBox desechable, se versionan y se revierten |
| **Hardware y drivers** | ajuste automático a CPU/GPU/VRAM; drivers desde fuentes oficiales y verificados, solo si los pides |
| **WebUI** | progreso en vivo, permisos, configuración, herramientas, memoria, ficheros, 7 temas y avatar animado |

## Documentación

**[Manual de usuario](docs/MANUAL_DE_USUARIO.md)** (empieza aquí) · [Índice completo](docs/INDICE.md) · [Instalación](docs/INSTALACION.md) · [Guía de uso](docs/GUIA_DE_USO.md) ·
[Configuración](docs/CONFIGURACION.md) · [FreeLLMAPI](docs/FREELLMAPI.md) · [Hardware y drivers](docs/HARDWARE_Y_DRIVERS.md) · [PyBox](docs/PYBOX.md) ·
[Herramientas](docs/HERRAMIENTAS.md) · [Temas](docs/TEMAS.md) · [Seguridad](docs/SEGURIDAD.md) ·
[Arquitectura](docs/ARQUITECTURA.md) · [API](docs/API_WEBUI.md) · [Problemas](docs/SOLUCION_DE_PROBLEMAS.md) ·
[Créditos](docs/CREDITOS.md) · [Cambios](CHANGELOG.md)

## Desarrollo

```bash
pip install -r requirements.txt && pip install -e .
pytest -q                                   # pruebas (sin modelo)
sh installer/build_llama.sh ../llama.cpp    # compila llama-server portable para incluirlo (prebuilt/)
LLAMA_SRC=../llama.cpp python installer/build.py   # instaladores en dist/, con el código de llama.cpp (el .exe necesita makensis)
```
