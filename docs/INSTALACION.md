# Instalación

CodeForge se instala **sin preguntar nada** y queda **entero en una carpeta portable**: su propio Python,
dependencias, llama.cpp, el modelo, tu memoria y tus proyectos. No instala servicios, no toca el
registro ni el PATH y no necesita permisos de administrador.

## Descarga e instalación

| Sistema | Fichero | Cómo |
|---|---|---|
| **Windows 10/11** (x64 o ARM64) | `CodeForge-Installer-windows.exe` | Doble clic. Instala en `%USERPROFILE%\CodeForge` y crea los accesos «CodeForge» en el escritorio y el menú Inicio |
| Windows portable (USB) | `CodeForge-portable-windows.zip` | Descomprime donde quieras y ejecuta `INSTALAR.cmd`: se instala en esa misma carpeta |
| **Linux** (PC Intel/AMD) | `CodeForge-Installer-linux-x64.run` | `sh CodeForge-Installer-linux-x64.run` |
| **Linux ARM64** (Raspberry Pi 4/5, servidores ARM) | `CodeForge-Installer-linux-arm64.run` | `sh CodeForge-Installer-linux-arm64.run` |
| **macOS** (Apple Silicon o Intel) | `CodeForge-Installer-macos.command` | En Terminal: `sh CodeForge-Installer-macos.command` |
| **Android** (recomendado) | `CodeForge-Android-1.5.3.apk` | App **autónoma**: instálala y ábrela. Lleva Python y llama-server dentro (sin Termux), detecta el procesador, descarga el modelo que cabe en tu RAM y abre la WebUI. Optimizada para Snapdragon serie 8 (8 Gen 1 … 8 Elite) y Google Tensor |
| Android (Termux) | `CodeForge-Installer-android.sh` | En [Termux](https://f-droid.org/packages/com.termux/) (de F-Droid): `sh CodeForge-Installer-android.sh` |

**La APK** es autónoma (`com.codeforge.local`): Python 3.12 y llama-server ARM64 van dentro de la app y se ejecutan
sin Termux. Elige sola la variante de llama-server (`i8mm` en Snapdragon 8 Gen 1 … 8 Elite y Tensor G3/G4,
`dotprod` en los anteriores), descarga el modelo que cabe en tu RAM (Qwen2.5-VL 7B con 12 GB o más, VL 3B con 8 GB,
Coder 1.5B con menos) y conserva tu configuración, modelos y workspace al actualizarla. Solo CPU. Para instalarla,
Android pedirá permitir «instalar apps de fuentes desconocidas». Cómo se compila: `installer/android-app/README.md`.

Comprueba la integridad con `SHA256SUMS.txt` (`sha256sum -c SHA256SUMS.txt` o
`Get-FileHash` en Windows).

> **Avisos del sistema la primera vez.** Los instaladores no están firmados con un certificado comercial:
> Windows SmartScreen puede mostrar «Windows protegió su PC» → *Más información* → *Ejecutar de todas formas*.
> En macOS, si haces doble clic en el `.command`, Gatekeeper lo bloquea; ábrelo con clic derecho → *Abrir*, o
> ejecútalo con `sh` en Terminal como arriba (así no aparece el aviso).

### Opciones (todas opcionales)

```bash
sh CodeForge-Installer-linux-x64.run --dir /ruta/CodeForge      # otra carpeta (Windows: instalador.exe /D=C:\ruta)
sh CodeForge-Installer-linux-x64.run --repo usuario/repo-GGUF --quant Q5_K_M   # otro modelo
sh CodeForge-Installer-linux-x64.run --variant vulkan           # forzar cuda | vulkan | metal | cpu
sh CodeForge-Installer-linux-x64.run --no-browser               # sin Chromium (≈150 MB menos)
sh CodeForge-Installer-linux-x64.run --skip-model               # el modelo lo pones tú después
```

El `.exe` admite `/S` (totalmente silencioso, sin ventana) y `/D=C:\ruta` (destino).

## Qué hace el instalador

1. **Python portable**: descarga CPython 3.12 de
   [python-build-standalone](https://github.com/astral-sh/python-build-standalone) (el que usan uv y Rye),
   **verifica su SHA-256** y lo deja en `CodeForge/python`. En Android usa el Python de Termux. Si no hay
   conexión con GitHub, usa el Python 3.10+ del sistema dentro de un entorno propio (`.venv`).
2. **Dependencias** de Python dentro de esa carpeta.
3. **Hardware** (`codeforge hardware`): CPU y extensiones (AVX2/AVX-512/NEON), RAM, GPU NVIDIA/AMD/Intel/Apple,
   VRAM, versión de driver, CUDA/Vulkan/Metal.
4. **llama.cpp compilado en tu equipo**, propio y portable. El instalador lleva el código fuente de llama.cpp
   (commit fijado `5c8854f`, 4 MB) y lo compila durante la instalación **sin `-march=native`**: incluye todas las
   variantes de CPU (de SSE4.2 a AVX-512/AMX, o de ARMv8.0 a ARMv9) y elige la mejor al arrancar, así que la
   carpeta sigue funcionando si la llevas a otro equipo. Añade la GPU si está su SDK:

   | Equipo | Se compila con | Necesita |
   |---|---|---|
   | NVIDIA con driver compatible con CUDA 12 | CUDA (y copia `cudart`/`cuBLAS` a `bin/`) | CUDA Toolkit (`nvcc`); en Windows, Visual Studio Build Tools |
   | AMD, Intel, o NVIDIA sin CUDA Toolkit | Vulkan | Vulkan SDK (`glslc` y cabeceras; en Linux `libvulkan-dev glslc`) |
   | Mac con Apple Silicon | Metal (biblioteca embebida) | Xcode Command Line Tools |
   | Resto | CPU (todas las variantes) | compilador C++ |

   `cmake` y `ninja` se instalan solos dentro de la carpeta (PyPI); en Termux, `clang` y `cmake` con `pkg`. El
   compilador de C++ no se instala solo, porque necesitaría administrador: Linux suele traerlo
   (`build-essential` / `gcc-c++`); en Windows son las *Build Tools* de Visual Studio o MinGW-w64, y en macOS las
   *Command Line Tools*. Tarda de 5 a 30 minutos según el equipo (más con CUDA); el progreso sale en pantalla y
   el registro completo en `data/llama-build.log`.

   **Si no se puede compilar** (sin compilador), se usa el `llama-server` que viaja ya compilado en el
   instalador, del mismo commit y también portable:

   | Instalador | `llama-server` incluido |
   |---|---|
   | Windows | x64: CPU (14 variantes) |
   | Linux x64 | CPU (14 variantes) + Vulkan. Requiere glibc 2.34+ (Ubuntu 22.04+, Debian 12+, RHEL 9+, Fedora 35+) |
   | Linux ARM64 | CPU (variantes ARMv8.0 … ARMv9.2). Requiere glibc 2.34+ (Raspberry Pi OS 12+, Ubuntu 22.04+) |
   | Android | ARM64 estático |
   | macOS | Apple Silicon (ARM64) e Intel (x64): CPU, macOS 11+ |

   Con una GPU NVIDIA o un Mac, compilar es lo que activa la GPU (el incluido es solo CPU, salvo Vulkan en
   Linux x64). Si instalas el compilador después: `codeforge setup --llama`. No se descargan binarios de terceros.
5. **Modelo**: descarga los pesos GGUF de Hugging Face según la memoria disponible. La descarga es
   reanudable (si se corta, al repetir la instalación sigue donde iba) y se **verifica con el SHA-256** publicado
   en Hugging Face; con visión, también el proyector `mmproj`. Se puede usar un espejo con la variable estándar
   `HF_ENDPOINT`:

   | Memoria para el modelo (VRAM o RAM) | Modelo |
   |---|---|
   | ≥ 14 GB | Qwen2.5-VL-7B-Instruct Q8_0 (visión) |
   | ≥ 7 GB | Qwen2.5-VL-7B-Instruct Q4_K_M (visión) |
   | ≥ 4,5 GB | Qwen2.5-VL-3B-Instruct Q4_K_M (visión) |
   | menos | Qwen2.5-Coder-1.5B-Instruct Q4_K_M |

   Si un repositorio no está disponible, prueba el siguiente de la lista; si una cuantización no existe, la más
   parecida.
6. **Ajuste**: escribe en `config.yaml` las capas en GPU, el contexto y los hilos adecuados.
7. **Prueba**: arranca el modelo y le pide una respuesta JSON; el resultado sale en el informe.
8. **PyBox**: comprueba el aislamiento y crea el Python del contenedor con pytest.
9. **Drivers**: solo **comprueba** (no instala nada); si un driver más nuevo daría más rendimiento, lo indica.
10. **Lanzadores** e **informe** `INSTALL_REPORT.txt`.

Tarda lo que la compilación de llama.cpp (5–30 min) más lo que tarde en bajar el modelo (1–8 GB).

## Después de instalar

| Sistema | Interfaz web | Terminal |
|---|---|---|
| Windows | acceso «CodeForge» o `Iniciar CodeForge.cmd` | `codeforge.cmd run "tarea"` |
| Linux | `CodeForge-WebUI.sh` | `./codeforge.sh run "tarea"` |
| macOS | `CodeForge.command` | `./codeforge.sh run "tarea"` |
| Android | `./CodeForge-WebUI.sh` (abre en el navegador del móvil) o el widget de Termux | `./codeforge.sh run "tarea"` |

Para no escribir la ruta, añade un alias: `alias codeforge=~/CodeForge/codeforge.sh`.

## Drivers (opcional)

```bash
codeforge drivers                     # estado de cada GPU y su driver
codeforge drivers --install --dry-run # qué haría, sin cambiar nada
codeforge drivers --install           # instala desde la fuente oficial (pide administrador una vez)
codeforge setup --llama               # tras reiniciar: elige de nuevo la variante más rápida
```

Detalles en [Hardware y drivers](HARDWARE_Y_DRIVERS.md).

## Portabilidad

La carpeta se puede mover o copiar (por ejemplo, a un disco USB) y sigue funcionando: los lanzadores
localizan la carpeta en la que están y todas las rutas de `config.yaml` son relativas. Para llevarla a otro
equipo **del mismo sistema operativo**, cópiala y ejecuta `codeforge setup --llama` si el hardware cambia
(otra GPU).

## Instalación sin conexión

El código de llama.cpp y un `llama-server` ya compilado vienen dentro del instalador. Para lo demás (sobre todo
el modelo), copia junto al instalador lo que no se pueda descargar y pásalo como opción:

```bash
CODEFORGE_PYTHON_ARCHIVE=cpython-3.12.x-…-install_only.tar.gz \
sh CodeForge-Installer-linux-x64.run --model-file modelo.gguf --mmproj-file mmproj.gguf \
   --llama-bin carpeta-con-llama-server --wheels carpeta-de-wheels
```

## Actualizar

Ejecuta el instalador de la versión nueva sobre la misma carpeta. Conserva `config.yaml` (la versión nueva
queda como `config.yaml.nuevo`), la memoria (`data/`), tus proyectos (`workspace/`), el modelo y llama.cpp.

## Desinstalar

Borra la carpeta. En Windows también puedes usar «Desinstalar CodeForge.exe» de la carpeta, que conserva
`workspace/` (tus proyectos) y `data/` (la memoria).

## Instalación para desarrollo

```bash
git clone … && cd codeforge
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt && pip install -e .
codeforge setup              # llama.cpp + modelo para tu hardware
pytest -q                    # pruebas
sh installer/build_llama.sh ../llama.cpp   # compilar llama-server para incluirlo (prebuilt/; macOS necesita pip install ziglang)
LLAMA_SRC=../llama.cpp python installer/build.py   # generar los instaladores con el código de llama.cpp (el .exe necesita makensis)
```
