# CodeForge · arranque desde la app de Android (se ejecuta en Termux con: curl -fsS 127.0.0.1:8765/go | sh)
# La primera vez instala CodeForge con el instalador que lleva la app; después solo lo arranca.
set -e
APP=http://127.0.0.1:8765
CF="$HOME/CodeForge"
if [ ! -x "$CF/codeforge.sh" ]; then
  echo "▶ Descargando el instalador desde la app CodeForge…"
  f="${TMPDIR:-$PREFIX/tmp}/codeforge-installer.sh"
  curl -fsS "$APP/cf.sh" -o "$f"
  sh "$f"            # el instalador necesita ejecutarse desde un fichero (se lee a sí mismo)
  rm -f "$f"
fi
if curl -fs http://127.0.0.1:7860/api/status >/dev/null 2>&1; then
  echo "✔ CodeForge ya está en marcha. Vuelve a la app."
  exit 0
fi
command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock || true
mkdir -p "$CF/data"
nohup "$CF/codeforge.sh" webui > "$CF/data/webui.log" 2>&1 &
echo "✔ CodeForge en marcha en http://127.0.0.1:7860 — vuelve a la app CodeForge."
echo "  (para pararlo: pkill -f 'codeforge webui')"
