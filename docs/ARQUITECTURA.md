# Arquitectura y ejecución

## Estructura actual

```text
api/
  index.py                Función HTTP/SSE sin estado para Vercel
backend/
  main.py                 Comandos de aplicación
  alertasilente/          Servicios, API HTTP, lógica, cuentas y SQLite
  models/                 Modelos de audio y rostro
  samples/                Muestras para demos y evaluación
  data/                   Datos locales SQLite (no se versionan)
  .venv/                  Entorno Python de esta computadora (no se versiona)
  requirements*.txt       Dependencias Python existentes
  .env.example            Referencia de configuración, no se carga sola
frontend/
  web/                    HTML, CSS, JavaScript, recursos y PWA
  desktop/gui/            Ventana PySide6 y versión clásica
  movil/                  App Capacitor y dependencias Node
  android/                Implementación Android nativa Kotlin
vercel.json               Enrutamiento, build y configuración de funciones
requirements.txt          Dependencias de la función (psycopg para PostgreSQL)
package.json              Comandos Node del frontend
herramientas/             Instalador opcional y lanzadores para Windows y Linux/macOS
entregables/              APK y ZIP de ediciones anteriores
scripts/                  Generación, evaluación y herramientas compartidas
tests/                    Pruebas Python y JavaScript
```

La ventana de escritorio abre la misma interfaz web que el servidor proporciona al navegador. El backend mantiene los imports existentes de la interfaz Qt mediante la ruta de paquete compartida; no se ha cambiado el framework. Capacitor empaqueta `frontend/web/` y reutiliza partes de `frontend/android/`. El frontend también analiza audio localmente; por eso esta separación organiza el proyecto sin convertirlo en dos servicios independientes.

## Componentes y dependencias

El backend usa Python y el servidor HTTP de la biblioteca estándar, no un framework web externo. `app.py` reúne los servicios; `webserver.py` atiende las rutas `/api/`, sesiones y archivos web; `database.py` crea y consulta SQLite. `accounts.py`, `face.py`, `face_match.py`, `privacy.py`, `rooms.py`, `device_sync.py` y `remote.py` implementan cuentas, rostro, privacidad, salas y conexión de dispositivos. El servidor distingue el acceso local de las funciones del anfitrión y usa HTTPS cuando se habilita la red local.

La detección de sonidos se distribuye entre `audio_io.py`, `audio_validation.py`, `features.py`, `classifier.py`, `pipeline.py`, `alert_engine.py`, `adaptation.py`, `ambient.py` y `custom_sounds.py`. El dictado y la voz usan `dictation.py`, `transcription.py`, `tts.py` y `social_voice.py`. Los demás módulos aportan configuración, notificaciones, diagnóstico, evaluación, simulación, modelos de datos e iconos compartidos. NumPy, SciPy, SoundFile y LiteRT forman el núcleo; PySide6, sonido, cifrado, reconocimiento facial y voz siguen siendo grupos opcionales existentes.

La interfaz web usa HTML, CSS y módulos JavaScript sin incorporar un framework nuevo. `app.js` organiza la aplicación; los módulos `accounts*`, `auth`, `face*`, `rooms`, `devices` y `places` implementan las pantallas y sus funciones; `audio`, `yamnet`, `engine`, `monitor`, `ambient` y `adaptation` procesan el sonido en el cliente. `store.js`, `dictation.js`, `media-tools.js`, `kit.js` e `icons.js` aportan almacenamiento y utilidades. `scripts/build_web_assets.py` genera recursos compartidos desde las reglas e iconos Python. El escritorio usa PySide6/QtWebEngine, Capacitor mantiene sus dependencias en `frontend/movil/package.json` y la variante nativa usa Gradle/Kotlin.

Las pruebas y scripts se mantienen compartidos porque comprueban contratos entre Python, JavaScript y Kotlin. Las muestras están en `backend/samples/` y la documentación académica en `docs/`; los APK y el ZIP históricos son artefactos entregados previamente y no se reconstruyeron.

## Datos y variables de entorno

El esquema SQLite está en `backend/alertasilente/database.py`. Las cuentas y eventos se guardan en `alertasilente.db` dentro del directorio de datos, junto a registros, certificados y perfil de la ventana. En nuevas instalaciones se usa `backend/data/`. En una instalación antigua, si existen `data/` en la raíz y `frontend/`, se mantiene temporalmente esa ubicación para no perder datos. La variable de entorno opcional `ALERTASILENTE_DATA_DIR` tiene prioridad y permite elegir otra carpeta. El ejecutable empaquetado usa, por defecto, la carpeta de datos del sistema. El archivo `backend/.env.example` solo documenta la variable; no se incorpora un cargador nuevo. `QT_QPA_PLATFORM` y `ALERTASILENTE_TEST_BROWSER` se usan en pruebas.

En esta instalación, la base y el perfil se copiaron a `backend/data/` tras cerrar la aplicación. Se cotejaron los archivos y se comprobó la integridad de SQLite. Los originales y el respaldo permanecen en una carpeta local ignorada por Git dentro de `entregables/`; pueden contener datos personales y no deben publicarse. `ALERTASILENTE_SECURE_COOKIES=1` activa cookies `Secure` cuando un proxy HTTPS confiable termina TLS antes del servidor Python. No habilites esa opción para HTTP local sin HTTPS.

## Comandos desde la raíz

```bash
python herramientas/instalar.py --ejecutar
pip install -r backend/requirements.txt
python backend/main.py doctor
python backend/main.py gui --simulate
python backend/main.py web
python -m pytest -q
node --test tests/web/*.test.mjs
python scripts/build_web_assets.py --check
python scripts/make_golden_vectors.py --check
```

El punto de entrada es `backend/main.py`. Los instaladores y lanzadores opcionales `.bat` y `.sh` están en `herramientas/`. Para compilar Capacitor, entra en `frontend/movil/`; las pruebas y herramientas compartidas permanecen en la raíz. La documentación académica histórica puede contener rutas anteriores.

## Ejecución local en Windows (PowerShell)

Desde la carpeta raíz del proyecto, prepara el entorno una vez:

```powershell
py -3 -m venv backend/.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
```

El servidor Python entrega tanto la API como la web. Inicia ambos con un solo comando y abre `http://localhost:8000/`:

```powershell
.\backend\.venv\Scripts\python.exe backend/main.py web --http --port 8000
```

Usa `Ctrl+C` para detenerlo. Si es una instalación nueva, primero crea la cuenta administradora con `.\backend\.venv\Scripts\python.exe backend/main.py cuenta crear`, o inicia la aplicación de escritorio con `.\backend\.venv\Scripts\python.exe backend/main.py gui`. La ventana de escritorio usa el modo anfitrión, necesario para las funciones propias de la PC; el comando `web` sirve la modalidad de navegador y no habilita esas funciones locales.

## Vercel y persistencia

La raíz del repositorio contiene `vercel.json`, la función `api/index.py` y la compilación estática de `frontend/web/`. La API utiliza PostgreSQL para cuentas, sesiones, historial y operaciones principales de salas. Algunas capacidades siguen respondiendo 503; consulta [PLAN_MIGRACION_NEON.md](PLAN_MIGRACION_NEON.md). La aplicación de escritorio conserva su SQLite independiente. [PREPARACION_DESPLIEGUE.md](PREPARACION_DESPLIEGUE.md) explica la prueba y los comandos de GitHub. No se ha publicado ningún servicio.
