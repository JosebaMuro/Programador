# Instalar CodeForge 1.9.0

| Sistema | Fichero | Cómo |
|---|---|---|
| **Windows 10/11** | `CodeForge-Installer-windows.exe` (o dentro de `CodeForge-Installer-windows.zip`) | Doble clic. No pide administrador ni pregunta nada. Crea el acceso directo «CodeForge» |
| Windows (portable) | `CodeForge-portable-windows.zip` | Descomprime donde quieras (p. ej. `Escritorio\Claude\CodeForge`) y doble clic en `INSTALAR.cmd` |
| Windows (solo el motor) | `llama-server-windows-x64.zip` | `llama-server.exe` con sus DLL, por si lo quieres usar aparte (ya va dentro de los dos anteriores) |
| **Android** | `CodeForge-Android-1.9.0.apk` | Instala la APK (permite «fuentes desconocidas»). **Si tienes la 1.5.3 o anterior, desinstálala primero una vez**: esta versión va firmada con una clave nueva (se borran los modelos del móvil; la app los vuelve a descargar). Al abrirla descarga el modelo y arranca |
| Android (Termux) | `CodeForge-Installer-android.sh` | En Termux: `sh CodeForge-Installer-android.sh` |
| **Linux** (Intel/AMD) | `CodeForge-Installer-linux-x64.run` | `sh CodeForge-Installer-linux-x64.run` |
| Linux ARM64 (Raspberry Pi 4/5…) | `CodeForge-Installer-linux-arm64.run` | `sh CodeForge-Installer-linux-arm64.run` |
| **macOS** 11+ (Apple Silicon e Intel) | `CodeForge-Installer-macos.command` | En Terminal: `sh CodeForge-Installer-macos.command` |
| Código fuente | `CodeForge-source.zip` | Todo el proyecto, documentación y pruebas |

Los instaladores de PC detectan el hardware, compilan llama.cpp en tu equipo (con CUDA, Vulkan o Metal si hay
SDK; si no, usan el `llama-server` incluido), descargan el modelo adecuado y lo dejan todo en una carpeta
portable. Después: acceso directo «CodeForge» (Windows), `CodeForge.command` (macOS) o `CodeForge-WebUI.sh`
(Linux) abren la WebUI, que empieza en la pestaña **Chat**.

**Empieza por el [manual de usuario](docs/MANUAL_DE_USUARIO.md)** (también `MANUAL_DE_USUARIO.pdf`).

**Novedad de la 1.9: FreeLLMAPI es el modelo predeterminado** (modelos grandes gratis de decenas de
proveedores, vía un router en tu equipo). Instálalo y dale la clave una vez: `codeforge freellmapi instalar`
y `codeforge freellmapi clave freellmapi-…` (guía: [docs/FREELLMAPI.md](docs/FREELLMAPI.md)). Hasta entonces, o
sin conexión, CodeForge usa el modelo local como siempre. Para no usarlo nunca: `codeforge freellmapi local`.

Novedad de la 1.8: la app de Android se ajusta sola a cada Snapdragon 8 (865 … 8 Elite Gen 5): usa solo los
núcleos rápidos y, la primera vez con cada modelo, mide y elige el reparto de hilos más rápido.
Desde la 1.7 el agente comprueba de verdad su trabajo antes de darlo por terminado. Ver [CHANGELOG.md](CHANGELOG.md).

Comprueba las descargas con `SHA256SUMS.txt`. Detalles: [docs/INSTALACION.md](docs/INSTALACION.md).
