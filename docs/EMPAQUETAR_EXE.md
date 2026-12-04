# Empaquetar AlertaSilente AI como ejecutable

## Estado verificado (sin exagerar)

| Plataforma | Estado |
|---|---|
| **Windows (.exe)** | **NO compilado ni probado.** PyInstaller no hace compilación cruzada y el entorno de desarrollo es Linux. Se entregan los archivos necesarios y el procedimiento. |
| Linux (humo) | **Sí compilado y probado** con PyInstaller 6.22.3 en Linux: `dist/AlertaSilente/AlertaSilente-cli doctor` y `demo-algoritmos --algoritmo A5` funcionan desde el ejecutable (carpeta de ≈ 470 MB). Es solo una prueba de que la especificación está bien armada; **no es un entregable de Windows.** |

## Cómo generar el .exe de Windows (tú, en Windows)

Requisitos: Windows 10/11 de 64 bits, Python 3.10–3.13 en el PATH, internet para `pip`.

```bat
packaging\build_windows.bat
```
El script crea un entorno `.venv-build`, instala `requirements-dev.txt`, **ejecuta las pruebas**, corre `pyinstaller packaging\AlertaSilente.spec` y hace una prueba rápida (`doctor`, `demo-algoritmos`). Resultado en `dist\AlertaSilente\`:
- `AlertaSilente.exe` — interfaz (doble clic; sin argumentos abre la GUI).
- `AlertaSilente-cli.exe` — consola (`doctor`, `demo-algoritmos`, `history`, …).

La carpeta incluye el modelo YAMNet, el mapa de clases y las muestras, así que **no necesita Python ni internet** para detectar sonidos. Comprime toda la carpeta `dist\AlertaSilente` para llevarla a otro PC.

### Alternativa sin Windows local
En GitHub, `.github/workflows/build-windows.yml` compila en un servidor Windows (ejecución manual «Run workflow» o al subir una etiqueta `v*`) y publica la carpeta como artefacto. **No se ha ejecutado** desde este entorno (no hay cuenta/repositorio conectado).

## Prueba en un PC limpio (lista de verificación)
1. Copiar la carpeta a un PC sin Python.
2. `AlertaSilente-cli.exe doctor` → «Todo lo obligatorio está listo».
3. `AlertaSilente-cli.exe demo-algoritmos --algoritmo todos`.
4. Abrir `AlertaSilente.exe` → pestaña «Monitoreo» → «Simular timbre».
5. Si el antivirus bloquea el ejecutable (falso positivo frecuente en PyInstaller), añadir excepción o usar `herramientas/INSTALAR_Y_EJECUTAR.bat`.

## Opcionales no incluidos por defecto
`faster-whisper` (subtítulos), `pyttsx3` (voz), `sounddevice` (micrófono; en Windows funciona con pip). Si faltan, `doctor` lo indica y la app sigue funcionando sin esas funciones.

## Cómo reproducir la prueba de Linux
```bash
pip install -r requirements-dev.txt
pyinstaller --noconfirm --clean packaging/AlertaSilente.spec
dist/AlertaSilente/AlertaSilente-cli doctor
```
