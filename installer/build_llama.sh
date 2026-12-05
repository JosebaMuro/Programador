#!/bin/sh
# ════════════════════════════════════════════════════════════════════════════
#  Compila llama-server para empaquetarlo con los instaladores (prebuilt/<objetivo>/).
#  Uso:  sh installer/build_llama.sh /ruta/llama.cpp [objetivos…]
#  Objetivos: linux-x64  windows-x64  linux-arm64  android-arm64  macos-arm64  macos-x64
#  Requiere (Ubuntu/Debian): cmake ninja-build g++ mingw-w64 g++-14-aarch64-linux-gnu libvulkan-dev glslc
#  macOS (compilación cruzada): pip install ziglang
#
#  Binarios PORTABLES (nunca -march=native):
#   linux-x64     CPU con todas las variantes (SSE4.2 … AVX-512/AMX, elegida al arrancar) + Vulkan
#   windows-x64   CPU con todas las variantes (MinGW-w64), con sus DLL de ejecución
#   linux-arm64   CPU con todas las variantes ARM (armv8.0 … armv9.2)
#   android-arm64 binario estático armv8-a (cualquier Android de 64 bits, en Termux)
#   macos-arm64   Apple Silicon (M1+), solo CPU, estático, compilado con zig (Metal requiere el SDK de
#   macos-x64     Intel (Haswell+), solo CPU      Apple: con conexión se usa la versión oficial, con Metal)
#  Linux: libstdc++ estática + installer/compat (glibc_compat.h, glibc_shim.c) → glibc 2.34 o superior
#  (Ubuntu 22.04+, Debian 12+, RHEL 9+, Fedora 35+, Raspberry Pi OS 12+), aunque se compile en una más nueva.
# ════════════════════════════════════════════════════════════════════════════
set -eu
SRC="$(cd "${1:?ruta a llama.cpp}" && pwd)"; shift
HERE="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$HERE/prebuilt"
TARGETS="${*:-linux-x64 windows-x64 linux-arm64 android-arm64}"
JOBS="${JOBS:-$(nproc 2>/dev/null || echo 2)}"
COMMIT="$(git -C "$SRC" rev-parse --short HEAD 2>/dev/null || echo "${LLAMA_COMMIT:-desconocido}")"
GEN=""; command -v ninja >/dev/null && GEN="-G Ninja"
# sin CURL ni OpenSSL: CodeForge solo habla con llama-server en 127.0.0.1 y así no depende de libssl
COMMON="-DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF -DLLAMA_OPENSSL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DGGML_NATIVE=OFF -DLLAMA_BUILD_APP=OFF -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF"
RPATH="-DCMAKE_INSTALL_RPATH=\$ORIGIN -DCMAKE_BUILD_WITH_INSTALL_RPATH=ON"

log() { printf '\n▶ [%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

variant_targets() {  # objetivos ggml-cpu-* que genera GGML_CPU_ALL_VARIANTS
  cmake --build "$1" --target help 2>/dev/null | sed -n 's/^\(ggml-cpu-[A-Za-z0-9_.]*\): .*/\1/p' \
    | grep -v -- '-feats$' | sort -u | tr '\n' ' '
}

portable_cache() {  # portable_cache CC CXX NOMBRE -> ruta a un fichero de caché inicial de CMake
  O="$SRC/.compat-$3"; mkdir -p "$O"
  "$1" -std=c11 -O2 -fPIC -c "$HERE/installer/compat/glibc_shim.c" -o "$O/glibc_shim.o"
  cat > "$O/portable.cmake" <<EOF
set(CMAKE_C_COMPILER "$1" CACHE STRING "")
set(CMAKE_CXX_COMPILER "$2" CACHE STRING "")
set(CMAKE_C_FLAGS "-include $HERE/installer/compat/glibc_compat.h" CACHE STRING "")
set(CMAKE_CXX_FLAGS "-include $HERE/installer/compat/glibc_compat.h" CACHE STRING "")
set(CMAKE_EXE_LINKER_FLAGS "-static-libstdc++ $O/glibc_shim.o" CACHE STRING "")
set(CMAKE_SHARED_LINKER_FLAGS "-static-libstdc++ $O/glibc_shim.o" CACHE STRING "")
set(CMAKE_MODULE_LINKER_FLAGS "-static-libstdc++ $O/glibc_shim.o" CACHE STRING "")
set(GGML_OPENMP OFF CACHE BOOL "")
EOF
  echo "$O/portable.cmake"
}

collect() {  # collect BUILD_DIR DEST
  rm -rf "$2"; mkdir -p "$2"
  for f in "$1"/bin/llama-server "$1"/bin/llama-server.exe "$1"/bin/*.so* "$1"/bin/*.dll; do
    [ -e "$f" ] && cp -P "$f" "$2/"
  done
  printf 'llama.cpp %s\ncompilado %s\nobjetivo %s\n' "$COMMIT" "$(date -u +%Y-%m-%dT%H:%MZ)" "$(basename "$2")" > "$2/BUILD_INFO.txt"
  add_licenses "$2"
}

add_licenses() {  # licencia MIT de llama.cpp/ggml y de sus componentes incluidos (obligatorio al redistribuir)
  mkdir -p "$1/licenses"
  cp "$SRC/LICENSE" "$1/licenses/LICENSE-llama.cpp.txt"
  [ -d "$SRC/licenses" ] && for f in "$SRC"/licenses/*; do cp "$f" "$1/licenses/$(basename "$f").txt"; done
  return 0
}

strip_dir() {  # strip_dir HERRAMIENTA DIR
  for f in "$2"/*; do
    if [ -f "$f" ] && [ ! -L "$f" ] && [ "${f%.txt}" = "$f" ]; then "$1" --strip-unneeded "$f" 2>/dev/null || true; fi
  done
}

max_glibc() {
  for f in "$1"/*; do [ -L "$f" ] || objdump -T "$f" 2>/dev/null || true; done | grep -oE 'GLIBC_[0-9.]+' | sort -uV | tail -n1
}

build_linux_x64() {
  B="$SRC/build-cf-linux-x64"; rm -rf "$B"
  CACHE="$(portable_cache gcc g++ linux-x64)"
  VK="-DGGML_VULKAN=ON"; command -v glslc >/dev/null || VK=""
  log "linux-x64: configurando (variantes de CPU${VK:+ + Vulkan}, glibc 2.34+)"
  # shellcheck disable=SC2086
  cmake -C "$CACHE" -S "$SRC" -B "$B" $GEN $COMMON $RPATH -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON \
    -DBUILD_SHARED_LIBS=ON $VK > "$B.cfg.log" 2>&1
  T="llama-server $(variant_targets "$B") ${VK:+ggml-vulkan}"
  log "linux-x64: compilando $T"
  # shellcheck disable=SC2086
  cmake --build "$B" -j "$JOBS" --target $T
  collect "$B" "$OUT/linux-x64"; strip_dir strip "$OUT/linux-x64"
  log "linux-x64: glibc requerida $(max_glibc "$OUT/linux-x64")"
}

build_windows_x64() {
  B="$SRC/build-cf-windows-x64"; rm -rf "$B"
  log "windows-x64: configurando (MinGW-w64, variantes de CPU)"
  # shellcheck disable=SC2086
  cmake -S "$SRC" -B "$B" $GEN $COMMON -DCMAKE_SYSTEM_NAME=Windows -DCMAKE_SYSTEM_PROCESSOR=x86_64 \
    -DCMAKE_C_COMPILER=x86_64-w64-mingw32-gcc-posix -DCMAKE_CXX_COMPILER=x86_64-w64-mingw32-g++-posix \
    -DCMAKE_RC_COMPILER=x86_64-w64-mingw32-windres -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON \
    "-DCMAKE_C_FLAGS=-include $HERE/installer/compat/mingw_compat.h" \
    -DBUILD_SHARED_LIBS=ON -DGGML_OPENMP=OFF > "$B.cfg.log" 2>&1
  T="llama-server $(variant_targets "$B")"
  log "windows-x64: compilando $T"
  # shellcheck disable=SC2086
  cmake --build "$B" -j "$JOBS" --target $T
  collect "$B" "$OUT/windows-x64"
  for d in libstdc++-6.dll libgcc_s_seh-1.dll; do  # DLL de ejecución de MinGW, junto al ejecutable
    f="$(ls /usr/lib/gcc/x86_64-w64-mingw32/*-posix/$d 2>/dev/null | head -n1)"; [ -n "$f" ] && cp "$f" "$OUT/windows-x64/"
  done
  cp /usr/x86_64-w64-mingw32/lib/libwinpthread-1.dll "$OUT/windows-x64/"
  for c in mingw-w64-common:COPYING-mingw-w64-runtime gcc-mingw-w64-base:COPYING-gcc-runtime; do  # licencias de las DLL
    [ -f "/usr/share/doc/${c%%:*}/copyright" ] && cp "/usr/share/doc/${c%%:*}/copyright" "$OUT/windows-x64/licenses/${c#*:}.txt"
  done
  strip_dir x86_64-w64-mingw32-strip "$OUT/windows-x64"
}

build_linux_arm64() {
  B="$SRC/build-cf-linux-arm64"; rm -rf "$B"
  # GCC 14+ para las variantes ARMv9.2 (+sme); si no está, GCC por defecto
  ACC=aarch64-linux-gnu-gcc; ACXX=aarch64-linux-gnu-g++
  command -v aarch64-linux-gnu-g++-14 >/dev/null && { ACC=aarch64-linux-gnu-gcc-14; ACXX=aarch64-linux-gnu-g++-14; }
  CACHE="$(portable_cache "$ACC" "$ACXX" linux-arm64)"
  ARM="-DCMAKE_SYSTEM_NAME=Linux -DCMAKE_SYSTEM_PROCESSOR=aarch64"
  log "linux-arm64: configurando (cruzado, variantes ARM, glibc 2.34+)"
  # shellcheck disable=SC2086
  if cmake -C "$CACHE" -S "$SRC" -B "$B" $GEN $COMMON $ARM $RPATH -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON \
       -DBUILD_SHARED_LIBS=ON > "$B.cfg.log" 2>&1; then
    T="llama-server $(variant_targets "$B")"
  else
    log "linux-arm64: sin variantes ARM en esta versión; armv8.2-a+dotprod"
    rm -rf "$B"
    # shellcheck disable=SC2086
    cmake -C "$CACHE" -S "$SRC" -B "$B" $GEN $COMMON $ARM $RPATH -DGGML_CPU_ARM_ARCH=armv8.2-a+dotprod \
      -DBUILD_SHARED_LIBS=ON > "$B.cfg.log" 2>&1
    T="llama-server"
  fi
  log "linux-arm64: compilando $T"
  # shellcheck disable=SC2086
  cmake --build "$B" -j "$JOBS" --target $T
  collect "$B" "$OUT/linux-arm64"; strip_dir aarch64-linux-gnu-strip "$OUT/linux-arm64"
  log "linux-arm64: glibc requerida $(max_glibc "$OUT/linux-arm64")"
}

build_android_arm64() {
  B="$SRC/build-cf-android-arm64"; rm -rf "$B"
  log "android-arm64: configurando (estático armv8-a)"
  # shellcheck disable=SC2086
  cmake -S "$SRC" -B "$B" $GEN $COMMON -DCMAKE_SYSTEM_NAME=Linux -DCMAKE_SYSTEM_PROCESSOR=aarch64 \
    -DCMAKE_C_COMPILER=aarch64-linux-gnu-gcc -DCMAKE_CXX_COMPILER=aarch64-linux-gnu-g++ \
    -DGGML_CPU_ARM_ARCH=armv8-a -DBUILD_SHARED_LIBS=OFF -DGGML_BACKEND_DL=OFF -DGGML_OPENMP=OFF \
    -DCMAKE_EXE_LINKER_FLAGS=-static > "$B.cfg.log" 2>&1
  log "android-arm64: compilando llama-server"
  cmake --build "$B" -j "$JOBS" --target llama-server
  collect "$B" "$OUT/android-arm64"; strip_dir aarch64-linux-gnu-strip "$OUT/android-arm64"
}

zig_wrappers() {  # zig_wrappers TRIPLE CPU -> carpeta con cc/c++/ar/ranlib que llaman a zig
  W="$SRC/.zig-$1"; mkdir -p "$W"
  PY="$(command -v python3)"
  "$PY" -m ziglang version >/dev/null 2>&1 || { echo "falta zig: pip install ziglang" >&2; return 1; }
  for t in cc c++; do printf '#!/bin/sh\nexec "%s" -m ziglang %s -target %s -mcpu=%s "$@"\n' "$PY" "$t" "$1" "$2" > "$W/$t"; done
  for t in ar ranlib; do printf '#!/bin/sh\nexec "%s" -m ziglang %s "$@"\n' "$PY" "$t" > "$W/$t"; done
  printf '#!/bin/sh\nexit 0\n' > "$W/install_name_tool"   # no se usa: binario estático
  chmod +x "$W"/*; echo "$W"
}

build_macos() {  # build_macos arm64|x64
  # macOS 11 Big Sur o superior (el primero con Apple Silicon; en Intel, Macs de 2013 en adelante)
  case "$1" in arm64) TRIPLE=aarch64-macos.11.0; CPU=apple_m1; PROC=arm64 ;; x64) TRIPLE=x86_64-macos.11.0; CPU=haswell; PROC=x86_64 ;; esac
  B="$SRC/build-cf-macos-$1"; rm -rf "$B"
  W="$(zig_wrappers "$TRIPLE" "$CPU")"
  log "macos-$1: configurando (zig $TRIPLE, CPU $CPU, estático)"
  # shellcheck disable=SC2086
  cmake -S "$SRC" -B "$B" $GEN $COMMON -DCMAKE_SYSTEM_NAME=Darwin -DCMAKE_SYSTEM_PROCESSOR=$PROC \
    -DCMAKE_OSX_ARCHITECTURES=$PROC -DCMAKE_OSX_SYSROOT=/ -DCMAKE_INSTALL_NAME_TOOL="$W/install_name_tool" \
    -DCMAKE_C_COMPILER="$W/cc" -DCMAKE_CXX_COMPILER="$W/c++" -DCMAKE_AR="$W/ar" -DCMAKE_RANLIB="$W/ranlib" \
    -DGGML_METAL=OFF -DGGML_ACCELERATE=OFF -DGGML_BLAS=OFF -DGGML_OPENMP=OFF -DBUILD_SHARED_LIBS=OFF \
    > "$B.cfg.log" 2>&1
  log "macos-$1: compilando llama-server"
  cmake --build "$B" -j "$JOBS" --target llama-server
  collect "$B" "$OUT/macos-$1"
}

for t in $TARGETS; do
  case "$t" in
    linux-x64) build_linux_x64 ;;
    windows-x64) build_windows_x64 ;;
    linux-arm64) build_linux_arm64 ;;
    android-arm64) build_android_arm64 ;;
    macos-arm64) build_macos arm64 ;;
    macos-x64) build_macos x64 ;;
    *) echo "objetivo desconocido: $t" >&2; exit 2 ;;
  esac
  log "$t: listo ($(du -sh "$OUT/$t" | cut -f1))"
done
log "Todo compilado en $OUT (llama.cpp $COMMIT)"
