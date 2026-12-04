# AlertaSilente AI

> **Estructura reorganizada:** el código y dependencias del servidor están en `backend/`; la interfaz web, la ventana de escritorio y las aplicaciones móviles están en `frontend/`. Consulta [Arquitectura y ejecución](docs/ARQUITECTURA.md) antes de usar la documentación histórica. Ejecuta los comandos de inicio desde la raíz del proyecto.
    
## Frontend y API para Vercel

El frontend está en `frontend/web/` y la función serverless en `api/index.py`; `vercel.json` configura ambos bajo una sola URL. La API usa PostgreSQL mediante `DATABASE_URL` para cuentas, sesiones, historial, perfil y operaciones principales de salas y turnos. Consulta [el estado de migración](docs/PLAN_MIGRACION_NEON.md) para ver las funciones disponibles. La aplicación de escritorio anterior conserva su SQLite local y no sincroniza automáticamente con Neon.

Para probar el frontend y la API en terminales separadas, desde la raíz:

```powershell
# Terminal 1: API compartida (Neon) en el puerto 8001
.\iniciar_backend.cmd
```

```powershell
# Terminal 2: frontend, con proxy local hacia la API
.\iniciar_frontend.cmd
```

Abre <http://localhost:3000/> e inicia sesión con tu cuenta de Neon. Una cuenta administradora puede consultar las cuentas compartidas en **Administración**. Para `vercel dev`, GitHub y las limitaciones de persistencia consulta [Preparación para Vercel](docs/PREPARACION_DESPLIEGUE.md).

## Aplicación de escritorio y servidor SQLite local en Windows

Desde la raíz del proyecto, instala las dependencias si todavía no están preparadas:

```powershell
py -3 -m venv backend/.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
```

Inicia la API y la interfaz con un solo comando:

```powershell
.\backend\.venv\Scripts\python.exe backend/main.py web --http --port 8000
```

Abre <http://localhost:8000/>. En una instalación nueva, crea primero la cuenta administradora con `.\backend\.venv\Scripts\python.exe backend/main.py cuenta crear` o abre el modo de escritorio con `.\backend\.venv\Scripts\python.exe backend/main.py gui`. El modo de escritorio habilita las funciones propias de la computadora. Para detener el servidor, usa `Ctrl+C`. Consulta [Arquitectura y ejecución](docs/ARQUITECTURA.md) para más detalles.

## Novedades de la edición 5 (2 de diciembre de 2026)

Detalle en `docs/INFORME_CAMBIOS.md` §8 y defensa en `docs/DEFENSA_TECNICA.md` §8.

* **Rostro como en la app del banco:** 100 fotos en 5 pasos que aparecen **uno a la vez** (de frente → derecha →
  izquierda → arriba → abajo), óvalo con sombra alrededor, **recuadro que sigue la cara**, avisos «Acércate / Aléjate /
  Centra tu cara», anillo de progreso y vibración al completar cada paso.
* **Conectar desde otras redes** (datos móviles u otro Wi-Fi): en la PC, *Dispositivos → Enlace seguro por internet*
  crea un enlace `https://…trycloudflare.com` con QR (gratis, sin cuenta, sin tocar el router y sin aviso de certificado).
  Si usas **Tailscale**, la PC muestra también su dirección 100.x con QR. Las funciones de la ventana de la PC nunca se
  alcanzan desde internet.
* **APK actualizado** (`entregables/AlertaSilente-edicion5.apk`) con toda la interfaz nueva; `scripts/reempaquetar_apk.py` lo
  regenera sin Android Studio cuando solo cambia `frontend/web/`.

## Novedades de la edición 4 (1 de diciembre de 2026)

Se aplicaron las indicaciones del asesor sin reconstruir ni cambiar de tecnología. Detalle en `docs/INFORME_CAMBIOS.md` §7 y
explicación para el jurado en **`docs/DEFENSA_TECNICA.md`**.

* **Dictado** sin bloqueos y, en la ventana de la PC, con Whisper sin internet.
* **Rostro:** registro guiado de 200 muestras (100 desde la edición 5) (frente, derecha, izquierda, arriba, abajo) con control de nitidez y luz;
  corregido el error por el que una cuenta de administrador con rostro registrado nunca podía entrar.
* **Historial:** exportar CSV o respaldo JSON (sin audio) e importarlo. **Aprendizaje (A14):** cada «Falsa alarma» hace
  más exigente ese sonido; las alarmas críticas nunca.
* **Modo oscuro** con botón visible (también en el acceso) y contraste WCAG comprobado por pruebas.
* **Ruido de fondo (A15)** descontado por lugar y **sin atrasos** ante ráfagas de sonidos.
* **Red:** IP correcta (evita adaptadores virtuales), certificado que se renueva al cambiar de red, nombre `.local`
  opcional y reconexión automática.
* **Micrófono:** cada apartado lo libera al terminar; `python backend/main.py doctor --mic` hace una prueba real.

## Abrir y presentar esta edición (edición 3)

Extrae **toda** la carpeta `AlertaSilente_AI` del ZIP antes de abrirla. Lo nuevo de esta edición está en **`docs/INFORME_CAMBIOS.md`** (sección «Edición 3»)
y el análisis de producto en **`docs/ANALISIS_APP_FUNCIONAL.md`**.

* **Una sola interfaz en todas partes.** La ventana de escritorio (`python backend/main.py gui`, `herramientas/INICIAR.bat`) muestra *la misma app* que el celular y el APK
  (carpeta `frontend/web/`), servida solo para esta PC en `127.0.0.1`. Ya no hay pantallas Qt distintas que se desincronicen
  (las anteriores siguen disponibles como respaldo con `python backend/main.py gui --clasica`).
* **Conectar teléfonos sin escribir IPs:** en la PC, *Dispositivos → Permitir que los teléfonos se conecten* muestra un **QR**. El teléfono lo escanea,
  confía una vez en el certificado de la PC y entra con su cuenta.
* **Salas en vivo:** *Salas → Crear sala rápida* da un **código de 4 números** (y un QR). Los demás tocan *Unirme con código*. Se ven los avatares,
  quién está en línea y quién habla; **«Quiero hablar»** avisa con sonido, vibración y voz («Atención, Ana quiere hablar») y resalta el avatar;
  cada respuesta se puede **enviar al chat** o **decir en voz alta**.
* **Turnos:** *Turnos → Atiendo un lugar* abre un punto con código; quien espera toca *Espero mi turno*, escribe el código y recibe su número.
  Al llamarlo, su teléfono vibra y muestra la ventanilla en grande.
* **Demostración web estática:** `python scripts/presentar_web.py` (sin la API completa). **Sin micrófono:** `python backend/main.py gui --simulate`.
* **Linux/macOS:** `bash herramientas/instalar_y_ejecutar.sh` y luego `bash herramientas/iniciar.sh`.
* **Android:** el código Capacitor está en `frontend/movil/`. El APK se compila con `frontend/movil/construir_apk.bat` o con el flujo de GitHub Actions
  `android-apk.yml` (ver `frontend/movil/README.md`). El APK de la edición anterior no se incluye porque no contiene esta interfaz.

### Recorrido para el jurado (8 minutos)

1. **Inicio.** La bienvenida pide elegir el lugar (Casa, De noche, En la calle…) y prueba un aviso. «Escuchar» activa el micrófono; «Lo que oigo ahora»
   muestra en barras lo que el modelo está oyendo. Las misiones de «Prepara AlertaSilente» guían los cinco primeros pasos.
2. **Ajustes.** Perfiles de lugar, «¿Cuántos avisos quieres?» en tres tarjetas, cada sonido con su prioridad y un botón para probarlo.
3. **Salas.** Dos equipos con cuentas distintas: crear, unirse con el código, pedir la palabra, ceder la palabra y responder en voz alta.
4. **Turnos.** Una cuenta abre el punto de atención, otra toma número y recibe el llamado.
5. **Dispositivos (en la PC).** Activar el acceso de teléfonos y escanear el QR.

### Dependencias de las funciones opcionales

La detección de sonidos, la comparación facial, el lector de QR y el OCR web traen sus modelos o bibliotecas en la distribución. El dictado depende del
reconocimiento de voz del navegador. Los subtítulos de la PC usan Whisper: prepáralo con `python scripts/precache_models.py`. La ventana de escritorio
necesita `PySide6` con QtWebEngine (incluido en el paquete `PySide6`); si falta, la misma app se abre en el navegador predeterminado.

Sistema de percepción sonora, alertas multisensoriales y comunicación accesible para personas con discapacidad auditiva.
Prototipo académico en **Python** (servidor, detección y base de datos), una **interfaz web única** (`frontend/web/`) que se usa en la ventana de escritorio, en el
navegador del celular y dentro del APK, y un módulo **Kotlin** que repite el motor de alertas para el servicio Android.

> Herramienta complementaria de accesibilidad. **No reemplaza** alarmas de incendio certificadas, dispositivos médicos ni equipos de seguridad.
> No es infalible: ver «Resultados medidos» y «Limitaciones».

## Qué hay de propio y qué es biblioteca
- **Bibliotecas externas:** YAMNet (red neuronal preentrenada de Google), TFLite, Whisper (opcional), NumPy, SQLite, PySide6.
- **Algoritmos desarrollados por el proyecto (A1–A10):** validación de audio, características, agregación de la clasificación, umbral con sensibilidad, consenso temporal k-de-n,
  priorización de alertas, supresión de duplicados, clasificador de sonidos propios (regresión softmax con descenso del gradiente), segmentación de frases + WER (Levenshtein), registro/búsqueda/estadísticas.
  **A14 (edición 4): ajuste aprendido** de cada sonido con las correcciones de la persona y **A15 (edición 4): perfil del ruido de fondo** de cada lugar.
  **A11 (edición 3): clase rival**, que descarta una ventana cuando un sonido parecido (p. ej. sirena frente a alarma) tiene al menos el 60 % del puntaje.
  Documentación completa en **`docs/ALGORITMOS.md`**.

## Inicio rápido
**Instalación automática** (crea el entorno, instala todas las bibliotecas de `backend/requirements.txt`, prepara los modelos y revisa el entorno):
```bash
python herramientas/instalar.py --ejecutar     # Windows: doble clic en herramientas/INSTALAR_Y_EJECUTAR.bat   ·   Linux/macOS: bash herramientas/instalar_y_ejecutar.sh
```
Opciones: `--minimo` (solo el núcleo), `--sin-modelos` (no descarga Whisper), `--dev` (pruebas y empaquetado), `--simular` (muestra los pasos sin instalar).
Cada grupo de bibliotecas se instala por separado: si uno opcional falla (p. ej. sin micrófono) el resto sigue funcionando.
Después: `herramientas/INICIAR.bat` / `bash herramientas/iniciar.sh` abre la aplicación de escritorio e `herramientas/INICIAR_CELULAR.bat` / `bash herramientas/iniciar_celular.sh` la sirve para el celular.

Instalación manual:
```bash
python -m venv backend/.venv && source backend/.venv/bin/activate        # Windows: backend\.venv\Scripts\activate
pip install -r backend/requirements.txt                           # todo (o backend/requirements-core.txt: solo el núcleo)
python backend/main.py doctor                                     # diagnóstico: qué funciona y qué falta
python backend/main.py demo-algoritmos --algoritmo todos          # demo A1–A10 SIN hardware, determinista
python backend/main.py gui --simulate                             # ventana de escritorio con alertas simuladas
```
Con las dependencias instaladas, usa `python backend/main.py gui --simulate` para iniciar sin micrófono.
El modelo YAMNet viene incluido (`backend/models/yamnet.tflite`): **detectar sonidos no necesita internet**. Solo los subtítulos y el dictado descargan Whisper una vez (`python scripts/precache_models.py`).

## Interfaz de escritorio y celular
* **Una sola interfaz** (`frontend/web/`): la ventana de escritorio, el navegador del celular y el APK muestran las mismas pantallas. Abajo hay cinco pestañas grandes
  (Inicio, Conversar, Salas, Turnos, Más); en pantallas anchas, una barra lateral con todo.
* **En la PC** («modo anfitrión», solo en `127.0.0.1`): la página usa el micrófono de la computadora, Whisper, la voz del sistema, los **sonidos propios**
  (asistente de 4 pasos en *Mis sonidos*) y el interruptor que abre el acceso de los teléfonos por la red local con un QR.
* **Estados por color, icono y texto:** verde = listo, amarillo = te toca o alguien pide la palabra, azul = en curso, rojo = peligro. Nunca solo color.
* **Accesibilidad:** tema claro, oscuro o automático, alto contraste, letra de 0,8× a 2,0×, movimientos reducidos si el sistema lo pide, iconos SVG con
  texto, botones de al menos 48 px y avisos con destello, vibración por patrón de prioridad y pantalla completa.
* **Cuentas:** la primera cuenta, creada en la ventana de la PC, es la del administrador: **`docs/CUENTAS_Y_ADMIN.md`**. Acceso opcional con el rostro:
  **`docs/RECONOCIMIENTO_FACIAL.md`**. Dictado de usuario y contraseña con aviso previo.
* **App Android** (`frontend/movil/`, Capacitor): el mismo `frontend/web/` con cuentas propias del teléfono y un servicio que escucha con la pantalla bloqueada: **`frontend/movil/README.md`**.

## Comandos
```bash
python backend/main.py gui [--simulate] [--clasica]              # ventana de escritorio (misma interfaz que el teléfono)
python backend/main.py web [--lan] [--port 8443] [--http]       # servir la app para el celular (dirección + QR)
python backend/main.py cuenta crear|entrar|listar|borrar [--usuario U] [--dictado]   # la primera cuenta es administradora
python backend/main.py monitor [--file audio.wav | --demo]       # sin argumentos: micrófono
python backend/main.py demo-algoritmos --algoritmo A1..A10|todos
python backend/main.py config                                     # configuración interactiva (input/print validados)
python backend/main.py doctor
python backend/main.py train-custom --name timbre_casa --examples carpeta --background carpeta --consent
python backend/main.py evaluate --esc50 RUTA_ESC50 --split test --out informe.md
python backend/main.py transcribe --file backend/samples/frase_demo_es.wav
python backend/main.py wer "frase de referencia" "frase reconocida"
python backend/main.py history --text timbre --min-priority 3 | stats | export --format csv | wipe
python backend/main.py sus 4 2 5 1 4 2 5 1 4 2
python -m pytest -v                                       # 463 pruebas (Python, incluye navegador real) y `node --test tests/web/*.test.mjs` (JavaScript)
```

## Resultados medidos (ESC-50 completo, YAMNet TFLite real, partición de PRUEBA = folds 4–5, nunca usada para calibrar)
| Indicador | Resultado |
|---|---|
| Eventos detectados (9 categorías evaluables) | **82,6 %** (119/144; IC95 % 75,6–88,0 %) |
| Con umbrales calibrados en desarrollo | 88,2 % de eventos, 5,1 % de falsas alarmas |
| Falsas alarmas sobre clips negativos | 4,1 % (25/608) |
| Confusiones entre categorías (edición 2 → 3, comparación en caché) | 32 → 7 en prueba, 39 → 7 en desarrollo (regla A11 «clase rival») |
| F1 macro | 82,3 % |
| Latencia por ventana de 2 s | 3,7 ms de media (p95 4,7 ms), CPU de 2 núcleos |
| **Falsas alarmas por hora (flujo continuo de negativos de prueba)** | **35,5 / hora**: sigue siendo la principal debilidad; los perfiles de lugar la reducen |
| Con ruido blanco a 20 / 10 / 0 dB | 59,7 % / 31,9 % / 9,0 % de detección |
| Dos sonidos a la vez | ambos solo en 10,2 % de los casos |
| Fuego (crepitar) | no fiable: categoría experimental apagada; para incendios cuenta la **alarma de humo** |

Detalle, matriz de confusión y cómo reproducirlo: **`docs/EVALUACION.md`**. Las reglas «timbre», «alarma de incendio» y «teléfono» no tienen equivalente
en ESC-50 y **no se pudieron medir** con este conjunto.

## Estado de verificación
| Parte | Estado |
|---|---|
| Lógica Python (A1–A10, BD, privacidad, CLI, cuentas, dictado, servidor web) | **Probada**: 475 pruebas de Python y 157 de JavaScript pasan (1 omitida) (ver `docs/evidencia/edicion5_pruebas.txt`) (la cobertura de 94 % de `docs/evidencia/` es de la entrega anterior) |
| App web/móvil (motor de alertas, YAMNet en el navegador, login, sincronización) | **Probada** en Chromium sin pantalla con micrófono simulado; 95 pruebas de JavaScript con vectores de Python. **Celular real: no probado** (`docs/MOVIL.md`) |
| YAMNet real + audio real (ESC-50) | **Probado** (evaluación y pruebas) |
| Interfaz PySide6 | Probada en modo `offscreen` con modelo simulado (capturas revisadas en claro, oscuro y alto contraste) |
| Paridad motor Kotlin ↔ Python | **Verificada** (855 pasos, compilado con `kotlinc`) |
| App Android completa (Gradle/APK) | **APK de la edición 5 reempaquetado y firmado** (v2, verificado con `apksigtool`) sobre el APK compilado con Gradle; el código nativo no se recompiló aquí (sin Android SDK). **No instalado en un teléfono real** |
| Conexión desde otras redes (Cloudflare / Tailscale) | **Probada** con un `cloudflared` simulado y peticiones con cabeceras de proxy; **sin túnel real** (el entorno no tenía internet general) |
| Cuentas, administrador y rostro (PC, web, app) | **Probado** con pruebas automáticas y Chromium con cámara simulada; vectores JS = Python (similitud ≈ 0,99). **Sin teléfono real; solo 2 identidades de prueba → sin medir falsa aceptación/rechazo; umbral sin calibrar; un video o máscara podría engañarlo** |
| Ejecutable Windows (.exe) | **NO compilado**; scripts y workflow listos (`docs/EMPAQUETAR_EXE.md`). Sí se compiló y probó una versión Linux de humo |
| Subtítulos con Whisper real y WER real | **No medido** (sin acceso al modelo) |
| Micrófono, altavoz, vibración reales | **No probado** (sin hardware); se probó con dobles |
| Pruebas con personas sordas | **No realizadas**; protocolo en `docs/PROTOCOLO_USABILIDAD.md` |

## Privacidad
No se guarda audio. Las cuentas guardan solo un *hash* de la contraseña (scrypt en la PC, PBKDF2 en el teléfono) y, si activas el rostro, 128 números por muestra (nunca fotos ni video). En el celular el audio se analiza en el propio dispositivo (el dictado del navegador puede usar el servicio de voz del fabricante). El historial guarda solo metadatos (con retención configurable). Los sonidos propios guardan únicamente números (características) y exigen consentimiento. Todo es local; el aviso al celular (ntfy) o al foco por red es opcional y solo va a la dirección que configure la persona. Botón «Borrar todos mis datos». Ver `docs/ACCESIBILIDAD.md`.

## Documentación
| Documento | Contenido |
|---|---|
| **`docs/DEFENSA_TECNICA.md`** | **Las 7 mejoras de la edición 4 explicadas para defenderlas ante el jurado** |
| **`docs/COMO_EJECUTAR_Y_PROBAR.md`** | **Instalar, abrir, conectar el teléfono y recorrido de prueba paso a paso** |
| **`docs/ANALISIS_APP_FUNCIONAL.md`** | **Cómo debe ser una aplicación funcional: requisitos medibles, estado actual, fuego y alarmas de humo, hoja de ruta** |
| `docs/ALGORITMOS.md` | Los 10 algoritmos × 20 puntos, con código real, diagramas y resultados de ejecución |
| `docs/MATRIZ_CURRICULAR.md` | Vínculo con los módulos del curso |
| `docs/EVALUACION.md` | Métricas del modelo, puntos débiles y comparación con la edición anterior (§10) |
| `docs/PLAN_DE_PRUEBAS.md`, `docs/evidencia/` | Qué se probó y logs reales |
| `docs/ACCESIBILIDAD.md`, `docs/PROTOCOLO_USABILIDAD.md` | Accesibilidad, privacidad y protocolo con voluntarios |
| `docs/INFORME_ACADEMICO.md` | Informe Capítulos I–VI con bibliografía |
| `docs/FERIA_GUION_8_MIN.md` | Guion de 8 minutos, demo y preguntas del jurado |
| `docs/RUBRICA_AUTOEVALUACION.md`, `docs/INFORME_CAMBIOS.md`, `docs/CHECKLIST_ACEPTACION.md` | Autoevaluación, cambios y criterios |
| `docs/MOVIL.md`, `frontend/movil/README.md` | Usar la app en el celular (web) y construir el APK de Android; dictado, seguridad, qué se probó |
| `docs/CUENTAS_Y_ADMIN.md`, `docs/RECONOCIMIENTO_FACIAL.md` | Registro e inicio de sesión, panel de administrador, rostro: cómo funciona y límites |
| `docs/EMPAQUETAR_EXE.md`, `frontend/android/README.md` | Empaquetado Windows y módulo Android |

## Vibración en el celular
Instala la app gratuita **ntfy**, suscríbete a un tema secreto y pega `https://ntfy.sh/tu-tema` en *Preferencias*. Requiere internet y envía el título y mensaje de la alerta al servidor de ntfy (puedes alojar el tuyo). Para uso 100 % sin internet usa el módulo Android.

## Limitaciones principales
Modelo genérico (521 clases de AudioSet); 31–38 falsas alarmas por hora en flujo continuo de ESC-50; poca robustez con ruido y con sonidos simultáneos; sin dirección/distancia; subtítulos sin medir; pruebas en casa real y con usuarios pendientes.
Licencias de materiales incluidos (ESC-50 es CC BY-NC, solo uso no comercial): `LICENCIAS_Y_ATRIBUCIONES.md`.
