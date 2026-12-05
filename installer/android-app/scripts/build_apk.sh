#!/bin/sh
# Construye CodeForge-Android-autonomo.apk (sin Gradle): Python 3.12 + llama-server ARM64 + CodeForge.
set -eu
W=$HOME/w; S=$W/apk; B=$W/apkbuild; OUT=$W/out/CodeForge-Android-1.9.0.apk
JAR=/usr/lib/android-sdk/platforms/android-23/android.jar
KS=$W/key/codeforge-android.jks
rm -rf $B; mkdir -p $B/assets/licenses $B/lib/arm64-v8a $B/classes $W/out $W/key
# binarios nativos (se ejecutan desde nativeLibraryDir)
aarch64-linux-gnu-strip -o $B/lib/arm64-v8a/libllama_i8mm.so $W/llama/llama-server-i8mm #: $B/lib/arm64-v8a/libllama_i8mm.so
aarch64-linux-gnu-strip -o $B/lib/arm64-v8a/libllama_dotprod.so $W/llama/llama-server-dotprod #: $B/lib/arm64-v8a/libllama_dotprod.so
cp $W/pyout/python $B/lib/arm64-v8a/libpython.so
# assets
cp $W/pyout/python312.zip $W/pyout/site-packages.zip $B/assets/
(cd $W/app && rm -f $B/assets/codeforge.zip && zip -qr9 $B/assets/codeforge.zip codeforge config.yaml README.md CHANGELOG.md docs -x '*__pycache__*')
cp $W/llama/llama.cpp/LICENSE $B/assets/licenses/llama.cpp-LICENSE.txt
cp $W/src/Python-3.12.3/LICENSE $B/assets/licenses/Python-LICENSE.txt
cp $W/src/openssl-3.0.13/LICENSE.txt $B/assets/licenses/OpenSSL-LICENSE.txt
aapt package -f -0 zip -M $S/AndroidManifest.xml -S $S/res -A $B/assets -I $JAR -F $B/app.unsigned.apk
javac -nowarn --release 8 -cp $JAR -d $B/classes $(find $S/src -name '*.java') 2>&1 | grep -v "^warning\|^Note\|JAVA_TOOL" || true
dalvik-exchange --dex --min-sdk-version=26 --output=$B/classes.dex $B/classes
(cd $B && aapt add -f app.unsigned.apk classes.dex lib/arm64-v8a/libpython.so lib/arm64-v8a/libllama_i8mm.so lib/arm64-v8a/libllama_dotprod.so >/dev/null)
zipalign -f -p 4 $B/app.unsigned.apk $B/app.aligned.apk
if [ ! -f $KS ]; then
  PASS="$(head -c 18 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 20)"
  keytool -genkeypair -keystore $KS -storepass "$PASS" -keypass "$PASS" -alias codeforge -keyalg RSA \
    -keysize 3072 -validity 10000 -dname "CN=CodeForge, O=CodeForge" >/dev/null 2>&1
  printf '%s\n' "$PASS" > $KS.pass; chmod 600 $KS $KS.pass
fi
apksigner sign --ks $KS --ks-pass file:$KS.pass --ks-key-alias codeforge --min-sdk-version 26 --out $OUT $B/app.aligned.apk
apksigner verify --print-certs $OUT | head -3
ls -la $OUT
