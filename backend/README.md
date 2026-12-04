# Backend

El paquete `alertasilente/` contiene servidor HTTP y API (`webserver.py`), servicios, lógica de alertas, cuentas, persistencia SQLite (`database.py`), configuración y procesamiento de audio. `models/` contiene modelos locales y `samples/` contiene muestras de audio. `data/` y `.venv/` son locales y se excluyen de Git. `requirements*.txt` conserva las dependencias Python.

Desde la raíz, ejecuta `.\iniciar_backend.cmd` para iniciar la API compartida con Neon en el puerto 8001. El punto de entrada de la aplicación de escritorio y del servidor SQLite es `python backend/main.py`.

La configuración de rutas y las variables opcionales `ALERTASILENTE_DATA_DIR` y `ALERTASILENTE_SECURE_COOKIES` se describen en `../docs/ARQUITECTURA.md`. El archivo `.env.example` es una referencia: no se carga automáticamente.
