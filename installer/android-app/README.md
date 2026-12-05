# APK autónoma de Android (`com.codeforge.local`)

App que lleva dentro **Python 3.12** (estático, musl, ARM64) y **llama-server** (dos variantes: `i8mm` para
Snapdragon 8 Gen 1 … 8 Elite y Google Tensor G3/G4, `dotprod` para SD 865/888 y Tensor G1/G2, elegida al arrancar
leyendo `/proc/cpuinfo`). No necesita Termux. Al primer arranque detecta el hardware, descarga el modelo que
cabe en la RAM (verificado con SHA-256) y abre la WebUI dentro de la app. Solo CPU.

## Compilar (Linux x86-64, sin Gradle)

Los scripts usan el espacio de trabajo `$HOME/w` (fuentes en `$HOME/w/src`, envoltorios de zig `zcc`/`zcxx`/`zar`/
`zranlib` de `scripts/bin/` copiados a `$HOME/w/bin`, `pip install ziglang`). Orden:

1. `scripts/build_deps.sh` — zlib, bzip2, xz, libffi, sqlite y OpenSSL estáticos para aarch64-linux-musl.
2. `scripts/build_python.sh` — CPython 3.12 estático (módulos incluidos en el binario).
3. `python3.12 scripts/make_pyzip.py STDLIB WHEELS PYYAML_SDIST OUT` — `python312.zip` y `site-packages.zip`.
4. `scripts/build_llama.sh` — llama-server `i8mm` y `dotprod` (llama.cpp `5c8854f`, el de `vendor/`).
5. `scripts/build_apk.sh` — aapt, javac (`--release 8`), dalvik-exchange, zipalign y apksigner (v2/v3).
   Copia la carpeta `codeforge/`, `config.yaml` y `docs/` del proyecto dentro de la APK.

**Firma:** `build_apk.sh` crea la clave la primera vez (`$HOME/w/key/codeforge-android.jks`). Guárdala: las
actualizaciones deben firmarse con la misma clave para instalarse encima sin perder datos.

La APK compilada se deja en `prebuilt/android-app/` y `installer/build.py` la copia a `dist/`.
