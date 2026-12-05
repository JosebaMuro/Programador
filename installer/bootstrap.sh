#!/bin/sh
# ════════════════════════════════════════════════════════════════════════════
#  CodeForge · instalador autoextraíble para Linux, macOS y Android (Termux)
#  Uso:  sh CodeForge-Installer-<plataforma>   [--dir CARPETA] [opciones del instalador]
#  No pregunta nada. Todo queda en una carpeta portable (por defecto ~/CodeForge).
# ════════════════════════════════════════════════════════════════════════════
set -eu
PBS_REPO="astral-sh/python-build-standalone"   # Python portable oficial (usado por uv/Rye/pipx)
PY_SERIES="3.12"

TARGET="${CODEFORGE_HOME:-$HOME/CodeForge}"
PASS=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dir) TARGET="$2"; shift 2 ;;
    --dir=*) TARGET="${1#--dir=}"; shift ;;
    *) PASS="$PASS '$(printf %s "$1" | sed "s/'/'\\\\''/g")'"; shift ;;
  esac
done

say()  { printf '%s\n' "▶ $*"; }
warn() { printf '%s\n' "⚠ $*" >&2; }
die()  { printf '%s\n' "✗ $*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }
fetch() {  # fetch URL [DESTINO]
  if have curl; then
    if [ -n "${2:-}" ]; then curl -fL --retry 3 --connect-timeout 20 -o "$2" "$1"; else curl -fsSL --retry 3 --connect-timeout 20 "$1"; fi
  elif have wget; then
    if [ -n "${2:-}" ]; then wget -q -O "$2" "$1"; else wget -q -O - "$1"; fi
  else die "Se necesita curl o wget"; fi
}
sha256() { if have sha256sum; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }

OS="$(uname -s)"; ARCH="$(uname -m)"
TERMUX=0; case "${PREFIX:-}" in *com.termux*) TERMUX=1 ;; esac

echo "════════ CodeForge · instalación desatendida ════════"
echo "Destino: $TARGET   ·   Sistema: $OS $ARCH$( [ $TERMUX = 1 ] && echo ' (Termux)')"
mkdir -p "$TARGET"
TARGET="$(CDPATH= cd -- "$TARGET" && pwd)"

# ── 1. extraer el programa ──────────────────────────────────────────────────
LINE=$(awk '/^__CODEFORGE_PAYLOAD_BELOW__$/ { print NR + 1; exit 0 }' "$0")
if [ -n "$LINE" ] && [ "$(tail -n +"$LINE" "$0" | head -c 2 | wc -c)" -gt 1 ]; then
  say "Extrayendo CodeForge"
  PAYLOAD="$TARGET/.payload"
  rm -rf "$PAYLOAD"; mkdir -p "$PAYLOAD"
  tail -n +"$LINE" "$0" | tar xzf - -C "$PAYLOAD" || die "No se pudo extraer el programa"
else   # ejecutado desde una copia del código fuente: instalación en esa misma carpeta
  PAYLOAD="$TARGET"
  [ -f "$PAYLOAD/installer/install.py" ] || die "Instalador dañado (sin datos) o --dir no apunta al código fuente"
fi

# ── 2. Python ───────────────────────────────────────────────────────────────
PY=""
if [ $TERMUX = 1 ]; then
  say "Termux: instalando Python y llama.cpp desde los repositorios de Termux"
  export DEBIAN_FRONTEND=noninteractive
  APT_OPTS="-y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold"
  apt-get update $APT_OPTS </dev/null >/dev/null 2>&1 || true
  apt-get install $APT_OPTS python git cmake clang llama-cpp </dev/null \
    || apt-get install $APT_OPTS python </dev/null || die "No se pudo instalar Python en Termux"
  PY="$(command -v python3)"
else
  case "$OS-$ARCH" in
    Linux-x86_64)            TRIPLE="x86_64-unknown-linux-gnu" ;;
    Linux-aarch64|Linux-arm64) TRIPLE="aarch64-unknown-linux-gnu" ;;
    Darwin-arm64)            TRIPLE="aarch64-apple-darwin" ;;
    Darwin-x86_64)           TRIPLE="x86_64-apple-darwin" ;;
    *) TRIPLE="" ;;
  esac
  if [ -x "$TARGET/python/bin/python3" ] && "$TARGET/python/bin/python3" -c 'import sys; assert sys.version_info >= (3,10)' 2>/dev/null; then
    PY="$TARGET/python/bin/python3"; say "Python portable ya presente"
  elif [ -n "${CODEFORGE_PYTHON_ARCHIVE:-}" ] && [ -f "$CODEFORGE_PYTHON_ARCHIVE" ]; then
    say "Python portable desde $CODEFORGE_PYTHON_ARCHIVE (sin conexión)"
    tar xzf "$CODEFORGE_PYTHON_ARCHIVE" -C "$TARGET" && PY="$TARGET/python/bin/python3"
  elif [ -n "$TRIPLE" ]; then
    say "Descargando Python $PY_SERIES portable ($TRIPLE)"
    PAT="cpython-$(echo $PY_SERIES | sed 's/\./\\./')\.[0-9]+(\+|%2B)[0-9]+-$TRIPLE-install_only\.tar\.gz"
    URL="$(fetch "https://api.github.com/repos/$PBS_REPO/releases/latest" 2>/dev/null | grep -oE "https://[^\"]*$PAT" | head -n1 || true)"
    if [ -z "$URL" ]; then   # plan B sin API (límite de peticiones)
      TAG="$( (curl -fsSLI -o /dev/null -w '%{url_effective}' "https://github.com/$PBS_REPO/releases/latest" 2>/dev/null || true) | sed 's#.*/##')"
      [ -n "$TAG" ] && NAME="$(fetch "https://github.com/$PBS_REPO/releases/expanded_assets/$TAG" 2>/dev/null | grep -oE "$PAT" | head -n1 || true)" || NAME=""
      [ -n "${NAME:-}" ] && URL="https://github.com/$PBS_REPO/releases/download/$TAG/$NAME"
    fi
    [ -n "$URL" ] || warn "No se pudo consultar GitHub para descargar Python portable"
    if [ -n "$URL" ]; then
      mkdir -p "$TARGET/.cache"; ARCHIVE="$TARGET/.cache/python.tar.gz"
      if ! fetch "$URL" "$ARCHIVE"; then warn "No se pudo descargar Python portable ($URL)"; else
        FILE="$(basename "$URL" | sed 's/%2B/+/g')"
        EXPECTED="$(fetch "$(dirname "$URL")/SHA256SUMS" 2>/dev/null | grep " $FILE\$" | cut -d' ' -f1 || true)"
        [ -z "$EXPECTED" ] && EXPECTED="$(fetch "$URL.sha256" 2>/dev/null | cut -d' ' -f1 || true)"
        if [ -n "$EXPECTED" ]; then
          [ "$(sha256 "$ARCHIVE")" = "$EXPECTED" ] || die "SHA-256 de Python no coincide: descarga corrupta o manipulada"
          echo "  ✓ SHA-256 verificado"
        else
          warn "No se pudo obtener el SHA-256 publicado; se continúa con la descarga HTTPS de GitHub"
        fi
        rm -rf "$TARGET/python"; tar xzf "$ARCHIVE" -C "$TARGET" && PY="$TARGET/python/bin/python3"
        rm -f "$ARCHIVE"
      fi
    fi
  fi
  if [ -z "$PY" ] || [ ! -x "$PY" ]; then   # último recurso: Python del sistema
    for c in python3.13 python3.12 python3.11 python3.10 python3; do
      if have "$c" && "$c" -c 'import sys; assert sys.version_info >= (3,10)' 2>/dev/null; then PY="$(command -v $c)"; break; fi
    done
    [ -n "$PY" ] || die "No se pudo obtener Python 3.10+ (sin conexión a GitHub y sin Python en el sistema)"
    warn "Se usará el Python del sistema ($PY): la instalación no será totalmente portable"
  fi
fi

# ── 3. instalador común ─────────────────────────────────────────────────────
say "Ejecutando el instalador"
eval "set -- $PASS"
if [ "$PAYLOAD" = "$TARGET" ]; then
  exec "$PY" "$TARGET/installer/install.py" --root "$TARGET" "$@"
fi
exec "$PY" "$PAYLOAD/installer/install.py" --root "$TARGET" --payload "$PAYLOAD" "$@"
exit 0
__CODEFORGE_PAYLOAD_BELOW__
