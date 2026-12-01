#!/bin/bash
# Сборка Android-обёртки мини-приложения «Грузовые предложения» в APK.
#
# Инструменты ставятся в ~/tools (без Homebrew):
#   ~/tools/jdk17            — JDK 17
#   ~/tools/android-sdk      — Android SDK (build-tools, platform)
#
# Собираем без Gradle: aapt2 → javac → d8 → zipalign → apksigner.
set -e

HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$HOME/tools"
JDK="$TOOLS/jdk17/Contents/Home"
SDK="$TOOLS/android-sdk"
BUILD="$HERE/build"
APP="$HERE/app/src/main"
OUT="$HERE/../cargo-android.apk"

export JAVA_HOME="$JDK"
export PATH="$JDK/bin:$SDK/cmdline-tools/latest/bin:$SDK/build-tools/34.0.0:$PATH"

[ -x "$JDK/bin/javac" ] || { echo "Нет JDK: $JDK"; exit 1; }
[ -d "$SDK/platforms/android-34" ] || { echo "Нет SDK: $SDK"; exit 1; }

BUILD_TOOLS="$SDK/build-tools/34.0.0"
ANDROID_JAR="$SDK/platforms/android-34/android.jar"
KEYSTORE="$HERE/debug.keystore"

rm -rf "$BUILD"
mkdir -p "$BUILD/compiled" "$BUILD/classes" "$BUILD/dex" "$BUILD/gen"

echo "→ ресурсы"
"$BUILD_TOOLS/aapt2" compile --dir "$APP/res" -o "$BUILD/compiled/res.zip"

echo "→ манифест и ресурсы"
"$BUILD_TOOLS/aapt2" link \
  -o "$BUILD/base.apk" \
  -I "$ANDROID_JAR" \
  --manifest "$APP/AndroidManifest.xml" \
  -R "$BUILD/compiled/res.zip" \
  --auto-add-overlay \
  --java "$BUILD/gen" \
  --min-sdk-version 21 \
  --target-sdk-version 34 \
  --version-code 1 \
  --version-name 1.0

echo "→ java"
find "$APP/java" "$BUILD/gen" -name "*.java" > "$BUILD/sources.txt"
"$JDK/bin/javac" -nowarn -source 8 -target 8 \
  -bootclasspath "$ANDROID_JAR" \
  -d "$BUILD/classes" @"$BUILD/sources.txt" 2>&1 | grep -v "bootstrap class path" || true

echo "→ dex"
find "$BUILD/classes" -name "*.class" > "$BUILD/classes.txt"
"$BUILD_TOOLS/d8" --release --min-api 21 --lib "$ANDROID_JAR" \
  --output "$BUILD/dex" @"$BUILD/classes.txt"

echo "→ сборка apk"
cp "$BUILD/base.apk" "$BUILD/app.apk"
(cd "$BUILD/dex" && zip -q -u "$BUILD/app.apk" classes.dex)
"$BUILD_TOOLS/zipalign" -f 4 "$BUILD/app.apk" "$BUILD/aligned.apk"

if [ ! -f "$KEYSTORE" ]; then
  echo "→ ключ для подписи"
  "$JDK/bin/keytool" -genkeypair -v -keystore "$KEYSTORE" \
    -storepass android -keypass android -alias cargo \
    -keyalg RSA -keysize 2048 -validity 10950 \
    -dname "CN=Cargo Android, OU=Logistics, O=Logistics, L=Kyiv, C=UA" >/dev/null 2>&1
fi

echo "→ подпись"
"$BUILD_TOOLS/apksigner" sign \
  --ks "$KEYSTORE" --ks-pass pass:android --key-pass pass:android \
  --v1-signing-enabled true --v2-signing-enabled true \
  --out "$OUT" "$BUILD/aligned.apk"

"$BUILD_TOOLS/apksigner" verify --print-certs "$OUT" | head -3
ls -lh "$OUT"
echo "Готово: $OUT"
