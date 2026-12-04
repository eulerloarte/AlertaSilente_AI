# AlertaSilente AI — app Android instalable (Capacitor)

Convierte la carpeta `web/` del proyecto en una **aplicación Android real** (un `.apk` que se instala y aparece en el menú del teléfono),
no una página que se abre en el navegador. Todo va dentro de la app: la interfaz, el modelo YAMNet, el reconocimiento facial y las cuentas
(guardadas en el teléfono). **No necesita la PC** ni internet para funcionar.

## Instalar la copia compilada

El APK de la edición 5 (`entregables/AlertaSilente-edicion5.apk`) se entrega junto al ZIP del proyecto, firmado en modo depuración. Cópialo al teléfono y ábrelo para instalar. **Si ya tienes una versión anterior, desinstálala primero**: está firmada con otra clave y Android no deja actualizarla encima. Las cuentas guardadas solo en el teléfono se pierden; vuelve a crearlas.

## Escuchar con pantalla bloqueada

El generador integra el servicio Kotlin y el plugin MonitorAmbiental en Capacitor. En Dispositivos se inicia desde primer plano con permiso de micrófono y notificaciones. La notificación persistente incluye Detener. El botón de Inicio activa el monitor web. Para salas abre el enlace HTTPS de la PC en el navegador. Web Push requiere una PWA con service worker.
La compilación del APK necesita el SDK; la escucha, los permisos y el consumo con la pantalla bloqueada requieren comprobación en el teléfono que se utilizará en la feria.

## Lo que necesitas (en una PC con Windows, Linux o macOS)
1. **Node.js 22 o superior** — https://nodejs.org
2. **JDK 21** (por ejemplo Temurin) — https://adoptium.net
3. **Android SDK** (lo trae *Android Studio*, https://developer.android.com/studio). Define `ANDROID_HOME` con su carpeta (en Windows suele ser `%LOCALAPPDATA%\Android\Sdk`).
4. Este proyecto completo (la carpeta `movil/` necesita a su hermana `web/`).

## Construir el APK
```bash
cd frontend/movil
./construir_apk.sh          # Windows: construir_apk.bat
```
Resultado: `frontend/movil/android/app/build/outputs/apk/debug/app-debug.apk`.

Instalarlo en el teléfono:
* Copia el `.apk` al teléfono, ábrelo y acepta «instalar apps de origen desconocido» para ese archivo, **o**
* Activa «Depuración USB» en el teléfono, conéctalo y ejecuta `adb install -r android/app/build/outputs/apk/debug/app-debug.apk`.

Es un APK de **depuración** (sirve para la feria y para pruebas). Para publicarlo en Google Play habría que firmarlo con tu propia clave (release).

### Sin instalar nada: compilar en GitHub
El archivo `.github/workflows/android-apk.yml` construye el APK en los servidores de GitHub. Súbelo a tu repositorio, ve a **Actions → Compilar APK de Android → Run workflow**
y descarga el artefacto `AlertaSilente-android-debug`. (Tampoco se ejecutó aquí; GitHub Actions no estaba disponible.)

### Sin Android Studio: actualizar solo la interfaz (edición 5)
Cuando solo cambia `web/` (como en las ediciones 3, 4 y 5), no hace falta recompilar. Desde la raíz del proyecto:
```bash
python scripts/reempaquetar_apk.py --base frontend/movil/AlertaSilente-base.apk --out frontend/movil/AlertaSilente.apk --version-code 6
```
Usa como base el APK que ya tienes (por ejemplo `entregables/AlertaSilente-edicion5.apk` copiado a `frontend/movil/AlertaSilente-base.apk`). El script toma ese APK compilado (aporta el código nativo: servicio de escucha, plugin MonitorAmbiental y permisos),
sustituye `assets/public/` por la web actual, alinea el ZIP y lo firma con el esquema APK v2. La clave de depuración
está en `frontend/movil/firma/` (es la que firmó la edición 5; si falta, se crea una nueva); consérvala para que las siguientes versiones se instalen encima. Requiere
`pip install repro-apk cryptography`. Si cambias código Kotlin, compila con Gradle.

## Cómo funciona
* `scripts/prepare-web.mjs` copia `../web` a `www/` (sin el service worker ni el manifiesto, que no hacen falta dentro de una app).
* `capacitor.config.json`: `appId` = `com.alertasilente.app`, esquema `https` interno (para que el micrófono, la cámara y WebAssembly funcionen como en un sitio seguro).
* `scripts/patch-android.mjs` añade al `AndroidManifest.xml` los permisos de cámara, micrófono y vibración, desactiva las copias de seguridad automáticas y el tráfico sin cifrar.
* Las cuentas (con administrador, rostro y registro) viven en IndexedDB del teléfono; las contraseñas con PBKDF2-SHA256 (150 000 vueltas).
* Cada vez que cambies algo en `web/`, vuelve a ejecutar `./construir_apk.sh`.

## Alternativa nativa
La carpeta `android/` (en `frontend/`) es una app **Kotlin nativa** con el motor de alertas y YAMNet que sí puede escuchar en segundo plano, pero **no incluye** cuentas ni rostro y tampoco se compiló.
