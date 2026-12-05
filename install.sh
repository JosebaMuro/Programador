#!/bin/sh
# Instala CodeForge EN ESTA CARPETA desde el código fuente (mismo proceso que los instaladores).
# Sin preguntas; opciones: ver docs/INSTALACION.md (p. ej. --no-browser, --model-file x.gguf)
HERE="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
exec sh "$HERE/installer/bootstrap.sh" --dir "$HERE" "$@"
