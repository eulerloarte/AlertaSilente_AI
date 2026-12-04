@echo off
setlocal
cd /d "%~dp0"
set "ALERTASILENTE_PYTHON=%~dp0backend\.venv\Scripts\python.exe"
if not exist "%ALERTASILENTE_PYTHON%" (
    py -3 -m venv backend\.venv
    if errorlevel 1 exit /b 1
)
"%ALERTASILENTE_PYTHON%" -c "import psycopg, segno" >nul 2>&1
if errorlevel 1 (
    "%ALERTASILENTE_PYTHON%" -m pip install -r requirements.txt
    if errorlevel 1 exit /b 1
)
"%ALERTASILENTE_PYTHON%" scripts\serve_api.py %*
exit /b %errorlevel%
