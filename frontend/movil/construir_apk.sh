#!/usr/bin/env bash
# Construye el APK de depuración. Necesita: Node 22+, JDK 21 y el Android SDK (variable ANDROID_HOME).
set -euo pipefail
cd "$(dirname "$0")"
command -v node >/dev/null || { echo "Falta Node.js 22 o superior: https://nodejs.org"; exit 1; }
command -v java >/dev/null || { echo "Falta el JDK 21 (por ejemplo, Temurin)."; exit 1; }
[ -n "${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}" ] || { echo "Define ANDROID_HOME con la carpeta del Android SDK (se instala con Android Studio)."; exit 1; }
npm install
[ -d android ] || npm run android:agregar
npm run apk
echo
echo "Listo: movil/android/app/build/outputs/apk/debug/app-debug.apk"
echo "Cópialo al teléfono (o conéctalo por USB y ejecuta: adb install -r <ese archivo>)."
