#!/bin/sh
# ════════════════════════════════════════════════════════════════════════════
#  Construye la APK lanzadora de CodeForge (sin Gradle).
#  Uso:  sh installer/build_apk.sh dist/CodeForge-Installer-android.sh dist/CodeForge-Android.apk
#  Requiere (Ubuntu/Debian): aapt dalvik-exchange zipalign apksigner android-sdk-platform-23 + JDK
#  Firma: clave en $CODEFORGE_KEYSTORE (por defecto build/android/codeforge-release.jks, se crea si
#  no existe, con su contraseña en .pass al lado). Guárdala: las actualizaciones deben firmarse con ella.
# ════════════════════════════════════════════════════════════════════════════
set -eu
HERE="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$HERE/installer/android"
INSTALLER="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
OUT="$(cd "$(dirname "$2")" && pwd)/$(basename "$2")"
JAR="$(ls /usr/lib/android-sdk/platforms/android-*/android.jar 2>/dev/null | sort -V | tail -n1)"
[ -n "$JAR" ] || { echo "falta android.jar (apt install android-sdk-platform-23)" >&2; exit 1; }
DX="$(command -v dalvik-exchange || command -v dx)"
KS="${CODEFORGE_KEYSTORE:-$HERE/build/android/codeforge-release.jks}"
W="$HERE/build/android/work"
rm -rf "$W"; mkdir -p "$W/assets" "$W/classes" "$(dirname "$KS")"

cp "$SRC/assets/go.sh" "$W/assets/go.sh"
cp "$INSTALLER" "$W/assets/cf.sh"          # el instalador de Android viaja dentro de la APK

# recursos + manifiesto (los assets sin comprimir: el instalador ya va comprimido)
aapt package -f -0 sh -M "$SRC/AndroidManifest.xml" -S "$SRC/res" -A "$W/assets" -I "$JAR" -F "$W/app.unsigned.apk"
# código: Java 8 → dex
javac -nowarn --release 8 -cp "$JAR" -d "$W/classes" $(find "$SRC/src" -name '*.java') 2>&1 | grep -v "^warning" || true
"$DX" --dex --min-sdk-version=24 --output="$W/classes.dex" "$W/classes"
(cd "$W" && aapt add -f app.unsigned.apk classes.dex >/dev/null)
zipalign -f -p 4 "$W/app.unsigned.apk" "$W/app.aligned.apk"

if [ ! -f "$KS" ]; then
  PASS="$(head -c 18 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 20)"
  keytool -genkeypair -keystore "$KS" -storepass "$PASS" -keypass "$PASS" -alias codeforge -keyalg RSA \
    -keysize 3072 -validity 10000 -dname "CN=CodeForge, O=CodeForge" >/dev/null 2>&1
  printf '%s\n' "$PASS" > "$KS.pass"; chmod 600 "$KS" "$KS.pass"
fi
apksigner sign --ks "$KS" --ks-pass "file:$KS.pass" --ks-key-alias codeforge --min-sdk-version 24 \
  --out "$OUT" "$W/app.aligned.apk"
apksigner verify "$OUT"
echo "✔ $(basename "$OUT") ($(du -h "$OUT" | cut -f1))"
