#!/usr/bin/env bash
# Abre la aplicación de escritorio (ya instalada con instalar_y_ejecutar.sh)
cd "$(dirname "$0")/.."
[ -x backend/.venv/bin/python ] || { echo "Primero ejecuta ./herramientas/instalar_y_ejecutar.sh"; exit 1; }
exec backend/.venv/bin/python backend/main.py gui
