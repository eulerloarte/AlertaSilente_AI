@echo off
REM Genera el ejecutable de Windows. Ejecutar en Windows, en la raiz del proyecto, con Python 3.10-3.13 en el PATH.
setlocal
if not exist .venv-build ( python -m venv .venv-build )
call .venv-build\Scripts\activate
python -m pip install --upgrade pip
pip install -r backend\requirements-dev.txt || goto :error
python -m pytest -q || goto :error
pyinstaller --noconfirm --clean packaging\AlertaSilente.spec || goto :error
echo.
echo === Prueba rapida del ejecutable ===
dist\AlertaSilente\AlertaSilente-cli.exe doctor
dist\AlertaSilente\AlertaSilente-cli.exe demo-algoritmos --algoritmo A5 || goto :error
echo.
echo Listo: dist\AlertaSilente\AlertaSilente.exe (interfaz) y AlertaSilente-cli.exe (consola)
echo Comprime la carpeta dist\AlertaSilente completa para llevarla a otro PC (no hace falta instalar Python).
exit /b 0
:error
echo.
echo *** FALLO: revisa el mensaje anterior ***
exit /b 1
