@echo off
chcp 65001 >nul
REM Instalacion automatica y arranque en Windows (necesita Python 3.10 o mas nuevo)
cd /d "%~dp0.."
set PY=python
py -3 --version >nul 2>nul && set PY=py -3
%PY% --version >nul 2>nul || (
  echo No se encontro Python. Descargalo de https://www.python.org/downloads/ y marca "Add Python to PATH".
  pause
  exit /b 1
)
%PY% herramientas/instalar.py --ejecutar
pause
