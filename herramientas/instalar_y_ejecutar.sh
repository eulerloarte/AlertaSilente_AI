#!/usr/bin/env bash
# Instalación automática y arranque en Linux/macOS (necesita Python 3.10 o más nuevo)
cd "$(dirname "$0")/.."
PY=$(command -v python3 || command -v python) || { echo "No se encontró Python 3. Instálalo desde https://www.python.org/downloads/"; exit 1; }
"$PY" herramientas/instalar.py --ejecutar
