# Hardware y drivers

## Detección automática

```bash
codeforge hardware          # informe legible
codeforge hardware --json   # para scripts
```

Ejemplo:

```
Sistema : windows x86_64
CPU     : AMD Ryzen 7 5800X · 8 núcleos / 16 hilos · avx2 fma
RAM     : 32.0 GB
Vulkan  : sí
GPU     : [nvidia] NVIDIA GeForce RTX 3060 · 12.0 GB · driver 560.94 · CUDA 12.6

Aceleración elegida : cuda  (NVIDIA NVIDIA GeForce RTX 3060 con driver 560.94 (CUDA 12.6))
Modelo recomendado  : ggml-org/Qwen2.5-VL-7B-Instruct-GGUF [Q4_K_M] con visión
Ajustes             : n_gpu_layers=-1 n_ctx=16384 hilos=7
```

Fuentes de información, sin dependencias externas: `nvidia-smi` (NVIDIA, cualquier SO), `lspci` y
`/sys/class/drm` (Linux), `Win32_VideoController` vía PowerShell (Windows), `sysctl`/`system_profiler`
(macOS), `/proc/cpuinfo` y `/proc/meminfo` (Linux/Android), `vulkaninfo` o la presencia del cargador Vulkan.

### Cómo decide

| Situación | Variante de llama.cpp |
|---|---|
| NVIDIA y driver ≥ 528.33 (Windows) / 525.60 (Linux), mínimo de CUDA 12 | **CUDA** (se compila con el CUDA Toolkit instalado; sin él, Vulkan) |
| NVIDIA con driver más antiguo, y Vulkan disponible | **Vulkan** (y recomienda actualizar el driver) |
| AMD o Intel con Vulkan | **Vulkan** |
| Apple Silicon | **Metal**, con memoria unificada (≈ 66 % de la RAM disponible para el modelo) |
| Android | **CPU** con NEON (en móviles, Vulkan con llama.cpp suele ser más lento). Ver [App Android](#app-android) |
| Sin GPU aprovechable | **CPU** con AVX2/AVX-512 si existen |

La memoria para el modelo es la VRAM (menos 700 MB de margen) si va en GPU dedicada, o el 55 % de la RAM
(45 % en Android) si va en CPU. Con ella se elige el modelo, la cuantización y el contexto
(8 K, 16 K o 32 K tokens; nunca menos de 8 K, porque el prompt del agente ronda 3–6 K tokens). Los hilos son los núcleos físicos menos uno (en Termux, como mucho 4: los
núcleos rápidos).

Para cambiar la decisión: `codeforge setup --variant vulkan`, `--repo …`, `--quant …`, o editar
`config.yaml` (`llm.n_gpu_layers`, `llm.n_ctx`, `llm.threads`).

Tras cambiar de GPU o actualizar el driver: `codeforge setup --llama`.

## App Android

La APK detecta el hardware cada vez que arranca y lo muestra en su pantalla y en la WebUI
(barra de estado y Configuración → Modelo y servidor):

| Pieza | Cómo se detecta | Qué hace con ello |
|---|---|---|
| **CPU** | `/proc/cpuinfo`: instrucciones (`i8mm`, `asimddp`) y tipo de cada núcleo (`CPU part`) | Elige llama-server i8mm (ARMv8.6) o dotprod (ARMv8.2). Usa solo los núcleos rápidos: descarta los de eficiencia Cortex-A53/A55/A510/A520, que frenan a los demás. Si no se sabe el tipo, los de frecuencia ≥ 80 % de la mayor |
| **RAM** | `ActivityManager` | Modelo (1,5B, 3B o 7B) y contexto: 8 K, 16 K con 12 GB o 32 K con 16 GB. La caché KV va en `q8_0` con flash attention, la mitad de memoria que en f16 |
| **GPU** | Nombre del driver OpenGL ES (Adreno, Mali, Immortalis, Xclipse), Vulkan del sistema y `libOpenCL.so` del fabricante | Se muestra. llama-server de la app es solo CPU: para usar la GPU hay que compilarlo con el NDK de Android (OpenCL en Adreno) |
| **NPU** | SoC y bibliotecas del fabricante: Hexagon (Snapdragon), TPU (Tensor), APU (MediaTek), NPU (Exynos) | Se muestra. llama.cpp no puede usarla: la de Qualcomm exige el SDK de Hexagon y la TPU de Google no tiene soporte |

Lo detectado queda en `data/hardware.json`. Los argumentos de llama-server que dependen del hardware se
guardan en `llm.threads` y `llm.extra_args`, así que se mantienen al cambiar de modelo desde el gestor.

## Drivers

El instalador **nunca** instala drivers: CodeForge es portable y no modifica el sistema. Comprueba el
estado y se adapta (por ejemplo, Vulkan si el driver NVIDIA es demasiado antiguo para CUDA). Si quieres
el máximo rendimiento:

```bash
codeforge drivers                       # ✓ al día · ↑ conviene actualizar · ✗ falta
codeforge drivers --install --dry-run   # muestra exactamente qué haría
codeforge drivers --install             # lo hace (pide administrador una vez)
```

### De dónde salen y cómo se verifican

| Plataforma | Fuente oficial | Verificación |
|---|---|---|
| **Windows** · NVIDIA, AMD, Intel | Canal de drivers de **Windows Update**: drivers WHQL que publica el propio fabricante. Solo se aceptan drivers de clase *Display* cuyo fabricante coincide con el de tu GPU | Firma WHQL/Authenticode comprobada por Windows |
| **Linux** · NVIDIA | Repositorio CUDA oficial de NVIDIA (`developer.download.nvidia.com`), paquete `cuda-drivers`. Ubuntu 20.04/22.04/24.04, Debian 11/12, Fedora, RHEL/Rocky/Alma 8–9 | El paquete del llavero se comprueba (mantenedor NVIDIA) y apt/dnf verifican la firma GPG de NVIDIA de cada paquete |
| **Linux** · AMD | `amdgpu-install` de `repo.radeon.com` (AMD), uso *graphics* | Descarga HTTPS de AMD; mantenedor comprobado; los paquetes vienen del repositorio de AMD firmado con GPG |
| **Linux** · Intel | Intel publica sus drivers gráficos en Mesa y el kernel: se instala Mesa Vulkan de tu distribución | Firma GPG de la distribución |
| **macOS**, **Android** | Los drivers forman parte del sistema | No hay nada que instalar |

Si Windows Update no tiene un driver más nuevo que el instalado, se muestra el enlace a la página oficial
del fabricante (NVIDIA, AMD o Intel) para descargarlo a mano.

Tras instalar un driver: **reinicia** y ejecuta `codeforge setup --llama` para pasar a la variante más rápida.
