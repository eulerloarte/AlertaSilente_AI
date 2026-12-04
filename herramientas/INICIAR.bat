@echo off
REM Abre la aplicacion de escritorio (ya instalada con INSTALAR_Y_EJECUTAR.bat)
cd /d "%~dp0.."
if not exist backend\.venv\Scripts\python.exe ( echo Primero ejecuta INSTALAR_Y_EJECUTAR.bat & pause & exit /b 1 )
backend\.venv\Scripts\python backend/main.py gui
