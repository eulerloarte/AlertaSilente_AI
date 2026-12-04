@echo off
REM Sirve la aplicacion para el celular (misma red Wi-Fi). Muestra la direccion y el codigo QR.
cd /d "%~dp0.."
if not exist backend\.venv\Scripts\python.exe ( echo Primero ejecuta INSTALAR_Y_EJECUTAR.bat & pause & exit /b 1 )
backend\.venv\Scripts\python backend/main.py web --lan
pause
