# Preparación para Vercel y GitHub

## Estado real

La raíz del proyecto contiene `vercel.json`, `api/index.py`, `requirements.txt` y `package.json`. `frontend/web/` contiene HTML, CSS, JavaScript y los modelos que se ejecutan en el navegador. El script `scripts/build_frontend.mjs` copia los archivos públicos a `dist/`, excluyendo archivos de entorno. El servidor local antiguo sigue en `backend/` y conserva su SQLite, sus librerías y la aplicación de escritorio.

La función Vercel actual es **parcial**. Implementa:

- `GET /api/health`: diagnóstico de la conexión y de las tablas necesarias.
- `POST /api/algorithms/threshold`: calcula un umbral con `Settings.threshold_for` del backend.
- `POST /api/algorithms/wer`: calcula WER con el algoritmo existente. Si el encabezado `Accept` es `text/event-stream`, envía eventos `progress` y `result`.
- Cuentas con contraseña, sesiones, historial por cuenta, perfil y operaciones de salas y turnos usan PostgreSQL. Las invitaciones con QR usan el código vigente de la sala. Los eventos de sala usan SSE con conexiones finitas y cursor.
- Consulta de las cuentas compartidas para administradores autenticados. Los cambios administrativos, la eliminación de usuario, la autenticación facial, la exportación/importación, la sincronización con dispositivos y push siguen pendientes.

El proyecto original no contiene un motor de workflows ni WebSockets que migrar. Su servidor local ya usa HTTP y SSE y conserva SQLite y estado en memoria. La API cloud tiene sesiones, mensajes de sala, manos e intentos persistidos; todavía no implementa presencia compartida ni distribución de las alertas de la PC.

El [estado de migración a Neon](PLAN_MIGRACION_NEON.md) detalla la copia, verificaciones y funciones pendientes. El modo anfitrión y los dispositivos físicos permanecen en los clientes. El SQLite local no se sincroniza automáticamente con Neon: no ejecutar ambos como almacenes compartidos suponiendo que sus cambios se replicarán.

## Probar frontend y API por separado

Desde la raíz en PowerShell, con Node.js 22 o superior y el entorno Python del proyecto:

```powershell
# Terminal 1: API compartida en el puerto 8001
.\iniciar_backend.cmd
```

```powershell
# Terminal 2: interfaz en el puerto 3000, con proxy local a /api
.\iniciar_frontend.cmd
```

Abre `http://localhost:3000/`. Si Neon está disponible, usa las cuentas migradas de SQLite. Las cuentas creadas anteriormente en modo local dentro del navegador permanecen en ese navegador y no forman parte de la copia SQLite. Para usar otro puerto de API, configura `ALERTASILENTE_DEV_API_PORT` con el mismo valor en ambas terminales. Para comprobar la API:

```powershell
Invoke-RestMethod http://localhost:3000/api/health
$body = @{ reference = 'hola mundo'; hypothesis = 'hola' } | ConvertTo-Json
Invoke-RestMethod http://localhost:3000/api/algorithms/wer -Method Post -ContentType 'application/json' -Body $body
```

El servidor local carga `DATABASE_URL` desde `.env.local`, que está excluido de Git. Una variable de entorno existente tiene prioridad. El iniciador instala el controlador PostgreSQL y la biblioteca de QR en el entorno Python del proyecto cuando faltan. En Vercel configura `DATABASE_URL` como variable privada del proyecto; `.env.local` no se despliega. No envíes la cadena a JavaScript ni la incluyas en Git.

Detén cada terminal con `Ctrl+C`. Para la versión de escritorio completa y su SQLite, usa `python backend/main.py gui`; no es la función serverless.

## Probar con Vercel CLI

Instala Node.js con npm y ejecuta desde la raíz:

```powershell
npx vercel@latest dev --local --listen 127.0.0.1:3000
```

`--local` evita vincular un proyecto durante esta prueba. En este equipo se comprobó Vercel CLI 68.6.0: validó la configuración, pero no terminó de iniciar porque Windows rechazó la creación de enlaces simbólicos (`EPERM`). No se modificó la configuración del sistema. Usa la prueba con dos terminales anterior mientras se resuelve ese permiso en el entorno. La CLI real y el empaquetado de la función todavía deben verificarse antes de publicar.

## Configuración en Vercel

Conecta un repositorio GitHub al proyecto Vercel y usa como Root Directory la raíz del repositorio. `vercel.json` ejecuta el build del frontend, usa `dist/`, enruta `/api/...` a la función Python y define cabeceras sin caché. La función instala psycopg y excluye modelos, muestras, datos locales y dependencias de escritorio. Se configuró `maxDuration` en 60 segundos: los cálculos actuales no requieren 300; cualquier flujo largo futuro necesita justificar su duración y respetar el plan y Fluid Compute. Todavía no se ha medido el tamaño real del bundle en un build de Vercel.

## Subir a GitHub cuando quieras

Crea primero un repositorio vacío en GitHub y reemplaza la URL del ejemplo:

```powershell
git init
git add .
git status --short
git commit -m "Preparar frontend y API para Vercel"
git branch -M main
git remote add origin https://github.com/TU_USUARIO/AlertaSilente_IA.git
git push -u origin main
```

Revisa `git status` antes del commit. `.gitignore` y `.vercelignore` excluyen datos locales, respaldos, entornos, claves y APK. Al conectar ese repositorio en Vercel, las siguientes subidas pueden activar despliegues según la configuración del proyecto. El estado actual es adecuado para una vista previa local, no para dar por operativas las cuentas compartidas. Revisa también [licencias y atribuciones](../LICENCIAS_Y_ATRIBUCIONES.md), incluidas las muestras y fotos de prueba.

## Referencias oficiales

- [Funciones Python en `/api`](https://vercel.com/docs/functions/runtimes/python/api-directory).
- [Configuración de funciones y duración](https://vercel.com/docs/functions/configuring-functions/duration).
- [Límites de funciones](https://vercel.com/docs/functions/limitations).
- [Vercel CLI en desarrollo](https://vercel.com/docs/cli/dev).
