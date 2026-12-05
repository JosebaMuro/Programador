#!/bin/sh
# Reconstruye la APK cambiando solo el código de CodeForge y el lado Java, reutilizando de una APK anterior
# los binarios nativos (Python 3.12 estático, llama-server i8mm/dotprod) y los zips de Python.
# Uso:  sh installer/android-app/scripts/repack_apk.sh APK_ANTERIOR SALIDA.apk KEYSTORE.jks
#       (la contraseña en KEYSTORE.jks.pass, alias "codeforge"). Requiere aapt, javac, dalvik-exchange,
#       zipalign, apksigner y android.jar (apt install aapt dalvik-exchange zipalign apksigner android-sdk-platform-23)
set -eu
OLD="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"; OUT="$2"; KS="$3"
HERE="$(cd "$(dirname "$0")/../../.." && pwd)"; S="$HERE/installer/android-app"
JAR=/usr/lib/android-sdk/platforms/android-23/android.jar
B="$(mktemp -d)"; mkdir -p "$B/old" "$B/assets" "$B/lib/arm64-v8a" "$B/classes"
(cd "$B/old" && unzip -q "$OLD")
cp "$B"/old/lib/arm64-v8a/*.so "$B/lib/arm64-v8a/"
cp "$B/old/assets/python312.zip" "$B/old/assets/site-packages.zip" "$B/assets/"; cp -r "$B/old/assets/licenses" "$B/assets/"
(cd "$HERE" && zip -qr9 "$B/assets/codeforge.zip" codeforge config.yaml README.md CHANGELOG.md docs -x '*__pycache__*' -x 'docs/*.pdf')
aapt package -f -0 zip -M "$S/AndroidManifest.xml" -S "$S/res" -A "$B/assets" -I "$JAR" -F "$B/app.unsigned.apk"
javac -nowarn --release 8 -cp "$JAR" -d "$B/classes" $(find "$S/src" -name '*.java') 2>&1 | grep -v "^warning\|^Note\|JAVA_TOOL" || true
dalvik-exchange --dex --min-sdk-version=26 --output="$B/classes.dex" "$B/classes"
(cd "$B" && aapt add -f app.unsigned.apk classes.dex lib/arm64-v8a/libpython.so lib/arm64-v8a/libllama_i8mm.so lib/arm64-v8a/libllama_dotprod.so >/dev/null)
zipalign -f -p 4 "$B/app.unsigned.apk" "$B/app.aligned.apk"
apksigner sign --ks "$KS" --ks-pass "file:$KS.pass" --ks-key-alias codeforge --min-sdk-version 26 --out "$OUT" "$B/app.aligned.apk"
apksigner verify --print-certs "$OUT" | head -2
rm -rf "$B"
