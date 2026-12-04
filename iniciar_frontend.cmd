@echo off
setlocal
cd /d "%~dp0"
if not exist "%ProgramFiles%\nodejs\node.exe" goto missing
if not defined ALERTASILENTE_OPEN_BROWSER set "ALERTASILENTE_OPEN_BROWSER=1"
"%ProgramFiles%\nodejs\node.exe" scripts\serve_frontend.mjs
exit /b %errorlevel%
:missing
echo No se encontro Node.js en su ubicacion habitual. Instala Node.js LTS.
exit /b 1
