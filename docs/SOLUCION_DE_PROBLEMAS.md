# Solución de problemas

Empieza siempre por:

```bash
codeforge doctor     # dependencias, modelo, llama-server, PyBox, hardware y drivers
```

y mira `INSTALL_REPORT.txt` (instalación) o `data/llama-server.log` (modelo).

| Síntoma | Causa probable | Solución |
|---|---|---|
| La tarea acaba en `failed` con «La verificación falló» | El agente no completó algo comprobable: falta un fichero nombrado, hay un error de sintaxis o fallan los tests | Lee el motivo de la última verificación; divide la tarea o usa un modelo mayor |
| Aparece muchas veces «🔁 Bucle detectado» | El modelo no da para la tarea y repite acciones | Tareas más pequeñas, o un modelo de 7 B o más (mejor Qwen3-Coder-30B-A3B) |
| «llm.server_url apunta a otra máquina» | `server_url` no es de este equipo | Vuelve a `http://127.0.0.1:8080`, o `llm.allow_remote: true` si es tu propio llama-server en otro equipo |
| «Modo sin conexión: … está desactivada» | `offline: true` | Es lo esperado; quita `offline` si quieres que use internet |
| «La edición introduce un error de sintaxis … NO se ha aplicado» | Guardia de sintaxis | Normal: el agente lo ve y corrige la edición en el paso siguiente |
| Windows: «Windows protegió su PC» | Instalador sin certificado comercial | *Más información* → *Ejecutar de todas formas* |
| macOS: «no se puede abrir porque es de un desarrollador no identificado» | Gatekeeper | Clic derecho → *Abrir*, o `sh CodeForge-Installer-macos.command` en Terminal |
| El instalador dice que usa el Python del sistema | Sin acceso a GitHub al instalar | Funciona igual; para que la carpeta sea portable, reinstala con conexión |
| El informe dice «no se compila: sin compilador C++» | Falta el compilador | Funciona igual con el binario incluido (CPU). Para compilar con tu GPU, instala el compilador (y el CUDA Toolkit o el Vulkan SDK) y ejecuta `codeforge setup --llama` |
| La compilación de llama.cpp falla | Ver `data/llama-build.log` | Se usa el binario incluido; `codeforge setup --llama` lo reintenta |
| `✗ modelo` en `doctor` | La descarga falló | `codeforge setup --model` (o `--model-file x.gguf` con uno descargado a mano) |
| `llama-server terminó al arrancar` | Variante incompatible, VRAM insuficiente o modelo dañado | Mira las últimas líneas del error / `data/llama-server.log`; prueba `codeforge setup --variant vulkan` o `--variant cpu`, o baja `llm.n_ctx` / `llm.n_gpu_layers` |
| Va lento teniendo GPU | Se eligió CPU o Vulkan por el driver | `codeforge hardware` lo explica; `codeforge drivers --install` y luego `codeforge setup --llama` |
| Sin memoria de GPU (`out of memory`) | Modelo o contexto demasiado grandes | Reduce `llm.n_ctx`, pon `llm.n_gpu_layers` a un número (p. ej. 20) o usa una cuantización menor (`codeforge setup --quant Q4_K_S`) |
| `PyBox: local` en Linux | Namespaces de usuario bloqueados | Ver [PyBox](PYBOX.md) (sysctl en Ubuntu ≥ 23.10) |
| Las herramientas de visión dicen que el modelo no tiene visión | Modelo sin `mmproj` | Usa un modelo con visión (`codeforge setup --model`) o ignóralo |
| `browser` no funciona | Chromium no instalado | `codeforge setup --browser` |
| `ratón/teclado` en rojo en `doctor` | Equipo sin escritorio gráfico, o falta permiso | En macOS: Ajustes → Privacidad → Accesibilidad y Grabación de pantalla para Terminal |
| La WebUI no abre | Puerto ocupado | `codeforge webui --port 7861` |
| El agente repite la misma acción | Modelo pequeño | El agente lo detecta y replanifica; un modelo mayor ayuda (`--repo`, `--quant`) |
| Quiero empezar de cero la memoria | — | Borra `data/memory.db` (se recrea vacía) |

## Android (Termux)

- Instala Termux desde **F-Droid** (la versión de Google Play está desactualizada).
- Si `pkg` falla: `termux-change-repo` y elige otro espejo.
- Para abrir la WebUI en el navegador del móvil instala `termux-api` (`pkg install termux-api` y la app
  Termux:API); si no, abre `http://127.0.0.1:7860` a mano.
- El modelo por defecto en móviles es pequeño (1,5B); con 12 GB de RAM o más puedes probar
  `codeforge setup --repo ggml-org/Qwen2.5-VL-3B-Instruct-GGUF`.

## Pruebas

```bash
pytest -q                                   # 20 pruebas (sin modelo)
CODEFORGE_LLAMA_BIN=bin/llama-server CODEFORGE_TEST_MODEL=models/x.gguf \
  pytest -q tests/test_integration_llama.py # contra llama-server real
```
