# AlertaSilente AI · Módulo Android (Kotlin)

Servicio en primer plano que escucha el micrófono, clasifica con **YAMNet (TFLite)** y avisa con
**notificación (visible en pantalla bloqueada) + vibración + destello de linterna**. La pantalla muestra siempre
si el micrófono está activo, la última alerta con su prioridad **escrita** y permite ajustar sensibilidad,
vibración y destello.

## Qué contiene (estado verificado)

| Parte | Archivos | Estado |
|---|---|---|
| Lógica de alertas (A4–A7) en Kotlin puro | `AlertLogic.kt` | **Compilada y probada** con `kotlinc`: 855 pasos idénticos a Python (`golden/engine_golden.txt`) |
| Prueba de equivalencia Python↔Kotlin | `app/src/test/kotlin/.../GoldenTest.kt`, `GoldenJUnitTest.kt` | El ejecutable `main` se probó; la clase JUnit se ejecuta con `./gradlew testDebugUnitTest` |
| Interfaz, servicio, notificaciones, preferencias | `MainActivity.kt`, `SoundMonitorService.kt`, `AlertNotifier.kt`, `SettingsStore.kt`, `AlertBus.kt` | **Escritas, NO compiladas** (aquí no hay Android SDK ni acceso a Maven/Google) |
| Proyecto Gradle | `settings.gradle.kts`, `build.gradle.kts`, `app/build.gradle.kts`, `gradlew` | **Sin ejecutar**; versiones: AGP 8.5.2, Kotlin 2.0.21, compileSdk 34, minSdk 26 |
| APK de depuración | — | **PENDIENTE**: no se generó. Hay que compilarlo en una máquina con Android Studio/SDK |

> No debe tomarse este código como "una app Android compilada": solo la lógica de alertas fue compilada y verificada.

## Cómo compilar el APK de depuración (en tu computador con Android Studio)
1. Abre la carpeta `android/` con **Android Studio** (Giraffe o superior; instala el SDK 34 si lo pide).
2. Espera a que Gradle sincronice (necesita internet la primera vez).
3. Menú *Build > Build Bundle(s)/APK(s) > Build APK(s)*, o por consola: `./gradlew assembleDebug`
   (APK en `app/build/outputs/apk/debug/app-debug.apk`).
4. Instala en un celular real (`adb install app-debug.apk`) y concede el permiso de micrófono y notificaciones.
5. Pruebas JVM (sin celular): `./gradlew testDebugUnitTest`.

## Probar solo la lógica sin Android (lo que sí se verificó aquí)
```bash
python ../../scripts/make_golden_vectors.py          # regenera los vectores con el motor de Python
kotlinc app/src/main/java/com/alertasilente/app/AlertLogic.kt \
        app/src/test/kotlin/com/alertasilente/app/GoldenTest.kt -include-runtime -d golden.jar
java -jar golden.jar golden/engine_golden.txt     # debe imprimir: OK: 855 pasos idénticos entre Python y Kotlin
```

## Limitaciones conocidas del módulo Android
* No implementa subtítulos ni sonidos personalizados (solo la alerta de sonidos incluida).
* El modelo `yamnet.tflite` debe incluir metadatos (el incluido los tiene) para `AudioClassifier`.
* Con ahorro de batería agresivo algunos fabricantes detienen servicios en segundo plano: desactiva la optimización de batería para la app.
* La confianza llega de TFLite como `Float`; la lógica usa `Double`. Una puntuación exactamente igual al umbral (p. ej. 0.35f) puede quedar un 1e-8 por debajo; no tiene efecto práctico.
* Herramienta complementaria de accesibilidad: **no sustituye** alarmas certificadas de incendio o seguridad.
