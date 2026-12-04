#!/usr/bin/env bash
# Sirve la aplicación para el celular (misma red Wi-Fi). Muestra la dirección y el código QR.
cd "$(dirname "$0")/.."
[ -x backend/.venv/bin/python ] || { echo "Primero ejecuta ./herramientas/instalar_y_ejecutar.sh"; exit 1; }
exec backend/.venv/bin/python backend/main.py web --lan
