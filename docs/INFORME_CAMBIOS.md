# Informe de auditoría y cambios

Base: `AlertaSilenteAI.zip` (commit `c36b3b5`). Entrega: ver `git log`. Total: 136 archivos cambiados, +11 452 / −830 líneas.

## 1. Hallazgos de la auditoría y correcciones
| # | Hallazgo | Gravedad | Corrección | Prueba |
|---|---|---|---|---|
| 1 | Sonidos propios: entrenar dos veces **duplicaba** los ejemplos de fondo, inflando la exactitud | Alta | `CustomSoundRecognizer` reescrito: ejemplos por nombre, fondo único, validación cruzada **agrupada** por ejemplo | `test_a8_custom_sounds.py` |
| 2 | Modelo propio guardado con `joblib` (*pickle*): cargar un archivo ajeno ejecuta código | Alta | Formato `.npz` con `allow_pickle=False` | `test_a8_custom_sounds.py::test_persistence_npz_without_pickle` |
| 3 | Enfriamiento con reloj de pared: al procesar archivos, 30 s de audio se comprimían en un aviso | Alta | Reloj inyectable (tiempo del audio) | `test_a7_cooldown.py`, `test_pipeline_integration.py` |
| 4 | Confirmación exigía ventanas estrictamente consecutivas (perdía sonidos intermitentes) | Media | Consenso k-de-n con `deque`; críticas con k=1 | `test_a5_consensus.py`, ablación en `EVALUACION.md` |
| 5 | Voz TTS elegida por coincidencia de subcadena (podía elegir la voz equivocada) | Media | Coincidencia exacta por idioma/nombre | `test_config_privacy_cli.py::test_pick_voice_ignores_false_substring_matches` |
| 6 | `simulate_event` modificaba el motor en vivo (estado compartido) | Media | Se ejecuta sobre un motor temporal | `test_demo_algorithms.py`, `test_gui.py` |
| 7 | Ajustes sin validación: valores inválidos en JSON rompían la app | Media | `Settings.validate/sanitized`, avisos en español | `test_config_privacy_cli.py` |
| 8 | Alertas en el hilo de audio tocaban la interfaz directamente | Media | Puente de señales Qt | `test_gui.py::test_alert_from_worker_thread...` |
| 9 | URLs de avisos sin validar (`file://`, etc.) | Media | `is_safe_webhook` (solo http/https) | `test_config_privacy_cli.py` |
| 10 | Sin retención de historial ni borrado; sin consentimiento para grabar | Media | `retention_days`, `wipe_all`, `require_custom_consent` | `test_a10_database.py`, `test_gui.py` |
| 11 | Orden de alertas no determinista (orden de conjuntos de Python) | Baja | Orden de claves determinista + orden estable por prioridad | `test_a6_priority_alerts.py` |
| 12 | README anunciaba «32 pruebas» y métricas con 5 clips por clase; informes de evaluación obsoletos | Media | Evaluación con ESC-50 completo (2 000 clips), documentos regenerados desde JSON | `EVALUACION.md` |

## 2. Funcionalidad nueva
Validación de audio (A1), características con FFT (A2), consenso, prioridad y enfriamiento documentados y probados, clasificador de sonidos propios con NumPy, segmentación de frases y WER, búsqueda/estadísticas/exportación en SQLite, 14 comandos en `main.py` (`doctor`, `config`, `demo-algoritmos`, `wipe`, …), interfaz accesible rediseñada, registros con rotación, módulo Android con proyecto Gradle, motor Kotlin con paridad, empaquetado PyInstaller.

## 3. Métricas de calidad
| | Antes | Después |
|---|---|---|
| Pruebas | 31 aprobadas + 1 omitida | 218 aprobadas + 2 omitidas |
| Cobertura (código propio) | 62 % | 94 % |
| Análisis estático | no aplicado | `pyflakes` sin avisos |
| Evaluación | 130 clips | 2 000 clips, particiones sin fuga |

## 4. No cambiado a propósito
Umbrales por defecto (la calibración no mostró mejora significativa), YAMNet como modelo base (no se entrena otro).

## 5. Segunda ronda: celular, dictado, instalador e interfaz
Pedido: mejorar el código, hacerlo más interactivo, **dictado por voz** de usuario y contraseña, instalación automática de bibliotecas, interfaz más amigable y formal (**iconos en lugar de emojis**) y, sobre todo, que se pueda **usar en celular y en PC**.

| Área | Qué se hizo | Prueba |
|---|---|---|
| Celular | App web instalable (`web/`): escucha con el micrófono del celular, YAMNet en el navegador (LiteRT.js/WebAssembly), motor de alertas portado a JavaScript, vibración, notificaciones, bloqueo de pantalla, subtítulos, historial, ajustes; barra inferior en celular y barra lateral desde 880 px | `tests/web/*.test.mjs` (95), `tests/test_e2e_web.py`, `tests/test_web_assets.py` |
| PC ↔ celular | `alertasilente/webserver.py`: HTTPS local autofirmado, sesión por cookie, CSRF, CSP, SSE; el celular guarda sus alertas en el historial de la PC y recibe las de la PC | `tests/test_webserver.py` (16) |
| Cuentas | `accounts.py` (A11): scrypt, bloqueo tras 5 fallos, mismo mensaje para usuario inexistente o contraseña errónea, validación de contraseñas | `tests/test_a11_accounts.py` |
| Dictado | `dictation.py` (A12): voz → usuario/contraseña con símbolos, números, «letra X», mayúsculas; misma lógica y mismos casos en Python y JavaScript; aviso antes de dictar contraseñas; la contraseña dictada no se muestra ni se registra | `tests/test_a12_dictation.py`, `dictation.test.mjs`, `tests/test_gui.py`, `tests/test_main_cli.py` |
| Instalador | `instalar.py` + `requirements.txt` con grupos obligatorios/opcionales; un grupo opcional que falla no detiene el resto; lanzadores `INSTALAR_Y_EJECUTAR`, `INICIAR`, `INICIAR_CELULAR` (.bat y .sh); `doctor` revisa también la app web | `tests/test_installer.py` (se probó una instalación real en una copia limpia) |
| Interfaz de escritorio | Reescrita: barra lateral, páginas, tema claro/oscuro/automático/alto contraste, tarjeta de alerta con icono + texto + barras de prioridad, pantalla de acceso con micrófonos y barra de fortaleza, pantalla *Celular* con código QR, pantalla *Cuenta* | `tests/test_gui.py` (38) |
| Iconos | `icons.py`: 44 iconos SVG propios compartidos por escritorio y web; ya no hay emojis en el código | `tests/test_web_assets.py::test_no_emojis_in_source_files` |
| Consola | `python backend/main.py web --lan` y `python backend/main.py cuenta crear\|entrar\|listar\|borrar [--dictado]` | `tests/test_main_cli.py` |

**Cambios de comportamiento a tener en cuenta:** «Borrar todos mis datos» ahora borra también las cuentas; las reglas usan nombres de icono (`bell`, `flame`…) en lugar de emojis; los ajustes tienen un campo nuevo `theme`; la interfaz de escritorio usa páginas laterales en lugar de pestañas (se actualizó `tests/test_gui.py`).

**Límites que siguen vigentes:** no se probó en un celular real; con certificado autofirmado (opción de red local) el navegador no instala la app ni la guarda para uso sin conexión (GitHub Pages sí: `.github/workflows/deploy-web.yml`); la app Android nativa sigue sin compilarse; el dictado del navegador puede enviar el audio al servicio de voz del fabricante; la variante *compat* de WebAssembly no se probó.

## 6. Edición 3: detección ampliada, interfaz única y salas en vivo

### 6.1 Detección de sonidos (función principal)
| Cambio | Por qué | Dónde | Prueba |
|---|---|---|---|
| **A11 · clase rival**: una ventana no cuenta si una clase rival llega al 60 % del puntaje de la regla | Muchas falsas alarmas eran confusiones (sirena↔alarma, trueno↔explosión, agua↔vidrio) | `alert_engine.rival_blocks`, `engine.js`, `AlertLogic.kt` | vectores dorados (89 escenarios, 1283 pasos idénticos en Python, JS y Kotlin) |
| De 10 a **20 categorías**: explosión/petardo, grito o pedido de ayuda, agua corriendo, olla hirviendo, pitido de electrodomésticos, vehículo retrocediendo, alarma de auto; y experimentales (trueno, gato, fuego, voz) **apagadas por defecto** | Cubrir peligros reales del hogar y la calle sin aumentar las molestias | `config.DEFAULT_RULES` | `test_config_privacy_cli.py`, `test_evaluation.py` |
| Migración `rules_version = 3` | Quien actualiza no recibe de golpe categorías ruidosas | `Settings.from_json`, `store.js`, `SettingsStore.kt` | `test_config_privacy_cli.py::test_settings_migration_adds_experimental_rules_off_once`, `engine.test.mjs` |
| Umbrales y consenso por categoría revisados (p. ej. agua y olla 3 ventanas; explosión y vidrio 1) | Sonidos largos se confirman más; impulsivos no se pierden | `config.py` | evaluación ESC-50 |
| Evaluación: explosión y agua entran a ESC-50; comparación con la edición 2 | Medir y no suponer | `docs/EVALUACION.md` §10 | — |
| **Perfiles de lugar** (Casa, Casa con bebé, De noche, En la calle, Trabajo) | Menos categorías activas = menos falsas alarmas | `web/js/app.js` | `test_e2e_web.py::test_presets_quest_and_onboarding` |
| «Era ese sonido / Falsa alarma» en cada aviso y sugerencia tras 3 falsas alarmas en una semana | Que la persona ajuste con datos propios | `app.js` | e2e |
| «Lo que oigo ahora»: barras con las 3 clases más probables | Confianza y diagnóstico sin tecnicismos | `app.js`, `/api/host/stream` | e2e |

Resultado: confusiones entre categorías 39 → 7 (desarrollo) y 32 → 7 (prueba); falsas alarmas por hora de las categorías originales 21,3 → 12,6 (desarrollo)
y 34,5 → 28,6 (prueba). Detección en prueba: 82,6 % (119/144) con 9 categorías evaluables. **El fuego por su crepitar no es fiable** (≈1 de cada 5 clips):
queda experimental; la protección contra incendios es la alarma de humo, que es crítica y avisa con una sola ventana.

### 6.2 Una sola interfaz (paridad total)
* `alertasilente/gui/desktop.py`: la ventana de escritorio muestra `web/` en un `QWebEngineView` servido en `127.0.0.1` con **modo anfitrión**.
  Las rutas `/api/host/*` (micrófono de la PC, subtítulos Whisper, voz del sistema, sonidos propios, acceso LAN, QR) solo responden a la propia PC.
* El acceso de los teléfonos es un **segundo servidor HTTPS** que comparte salas, sesiones y eventos con el local; se enciende con un interruptor.
* Las pantallas Qt anteriores quedan como respaldo (`gui --clasica`) y ya no reciben funciones nuevas.

### 6.3 Salas en vivo (tipo Discord, pensadas para personas sordas)
* Crear sala rápida → **código de 4 números** con caducidad de 12 h y límite de 5 intentos fallidos por minuto; QR que abre la sala directamente.
* Canal en vivo por sala (SSE): presencia, mensajes, «está hablando…» con texto parcial, **«Quiero hablar»** (cola de manos, aviso con sonido,
  vibración y voz en los demás equipos, avatar resaltado), **ceder la palabra** (90 s), cerrar la puerta, cambiar el código, expulsar, cerrar la sala.
* Responder **al chat** o **en voz alta** (en este equipo, en la PC o en todos), con burbujas por persona, avatar y color.

### 6.4 Turnos, dispositivos y gamificación
* Turnos: «Espero mi turno» / «Atiendo un lugar», número automático (A-01…), llamado con vibración y ventanilla en grande, «Ya voy» y «Repetir llamado».
* Dispositivos: tarjetas de 3 pasos con colores de estado; sin campos de IP.
* Bienvenida de 4 pasos y misiones «Prepara AlertaSilente» (5 pasos con progreso y trofeo).
* Estados: verde (listo), amarillo (te toca / piden la palabra), azul (en curso), rojo (peligro); siempre con icono y texto.

### 6.5 Pruebas
* Nuevas: `test_rooms_live.py` (13), `test_desktop.py` (5, incluida la ventana QtWebEngine real sin pantalla), e2e reescritas (`test_e2e_web.py`: navegación sin desbordes a 390 px, perfiles,
  misiones, bienvenida, modo anfitrión con QR; `test_e2e_rooms.py`: dos navegadores con código, mano, ceder palabra, voz alta, turnos).

## 7. Edición 4: indicaciones del asesor (1 dic 2026) y las 7 tareas del metaprompt

Sin cambiar el stack (Python, interfaz web única, Kotlin, YAMNet, Whisper, YuNet + SFace, SQLite). Explicación para el
jurado en **`docs/DEFENSA_TECNICA.md`**.

| # | Tarea | Qué se hizo | Archivos | Pruebas |
|---|---|---|---|---|
| 1 | Dictado sin bloqueos | Un dictado a la vez (segundo toque cancela), `abort()` libera el micrófono, estados visibles, pausa la escucha durante el dictado; en la ventana de la PC dicta con Whisper (`/api/host/dictate`, solo 127.0.0.1, sin sesión, uno a la vez) | `dictation.js`, `app.js`, `webserver.py` | `test_host_dictation_is_loopback_only_and_single`, `dictation.test.mjs` |
| 2 | Rostro: 200 muestras guiadas y login | Guía de 5 posturas × 40 muestras con control de nitidez, luz y encuadre; postura relativa a la cara de frente de la persona; plantilla = medoide + promedios por postura (6 vectores). **Bug corregido:** el botón de rostro aparecía aunque solo hubiera un administrador con rostro (la regla lo impide) y bloqueaba tras 5 intentos; la misma cara en dos cuentas siempre fallaba. Ahora: motivo claro sin bloqueo, opción de permitir el rostro al administrador al registrarlo, y se pide el usuario si coincide con dos cuentas | `face.py`, `face_match.py`, `accounts.py`, `webserver.py`, `face.js`, `facematch.js`, `accounts.js`, `accounts_ui.js` | `test_edicion4_face.py` (10), `test_webserver.py`, `accounts.test.mjs`, e2e con cámara falsa |
| 3 | Exportar historial y adaptación (A14) | CSV y respaldo JSON (sin audio) en PC y teléfono; importar sin duplicados; tabla `feedback`; «Falsa alarma» sube el umbral de ese sonido (+0,03, máx. +0,15, decae a la mitad en 14 días); los críticos nunca se ajustan; tarjeta «Aprendizaje de tu casa» con opción de olvidar | `adaptation.py`, `adaptation.js`, `database.py`, `config.py`, `alert_engine.py`, `engine.js`, `AlertLogic.kt`, `SettingsStore.kt` | `test_edicion4_learning.py` (8), `adaptation.test.mjs`, 15 escenarios dorados nuevos (104 en total) |
| 4 | Modo oscuro | Botón sol/luna en la barra, el menú y la pantalla de acceso; prueba automática de contraste WCAG que encontró y corrigió 4 colores | `app.js`, `accounts_ui.js`, `app.css` | `test_contrast.py`, e2e |
| 5 | Ruido y concurrencia | A15 perfil del ruido de fondo por lugar (piso lento por clase, críticos excluidos); cola acotada que descarta lo más viejo; salto de atraso para analizar siempre el audio actual | `ambient.py`, `ambient.js`, `audio_io.py`, `pipeline.py`, `monitor.js`, `app.py` | `test_edicion4_audio_red.py` |
| 6 | Conectividad | IP elegida por puntaje (penaliza adaptadores virtuales), certificado con todas las IP y renovación en caliente al cambiar de red, mDNS opcional (`alertasilente-<equipo>.local`), latido `ping` visible y reconexión con resincronización | `webserver.py`, `kit.js`, `devices.js`, `rooms.js` | `test_edicion4_audio_red.py` |
| 7 | Auditoría del micrófono | Liberación garantizada al detener (hilo + cola), al salir de «Conversar» y ante errores; mensajes por tipo de error; `doctor --mic` con prueba real; `doctor` detecta certificado de otra PC/red, IP virtual y puertos | `app.py`, `audio.js`, `doctor.py`, `main.py` | `test_mic_test_explains_each_problem`, `test_stop_monitoring_releases_microphone`, `test_copied_data_folder_is_detected` |

**Pruebas automáticas:** se ejecutan en dos ciclos completos (Python, JavaScript y Kotlin para la paridad del motor). Ver el
reporte en `docs/evidencia/edicion4_pruebas.txt`.

## 8. Edición 5 (2 dic 2026): rostro tipo banca, conexión desde otras redes y APK actualizado

| # | Pedido | Qué se hizo | Archivos | Pruebas |
|---|---|---|---|---|
| 1 | Rostro: 100 fotos, recuadro que sigue la cara, pasos uno por uno | 5 posturas × 20 muestras. Pantalla tipo banca: video espejado, sombra fuera de un óvalo, anillo de progreso, recuadro con esquinas que sigue la cara detectada (verde si está bien, ámbar si no), avisos de distancia y centrado. Solo se ve el paso actual («Paso 2 de 5») y los puntos de los pasos ya alcanzados; al completar uno aparece el siguiente con su flecha animada, un check y vibración. Los lados se aceptan en el orden en que la persona gire primero. El inicio de sesión con rostro usa la misma pantalla | `accounts_ui.js`, `facematch.js`, `face_match.py`, `face.py`, `app.css` | `test_e2e_accounts.py` (pasos uno a uno con cámara falsa), `test_edicion4_face.py`, `accounts.test.mjs` |
| 2 | Conectar desde otras redes | `remote.py`: túnel rápido de Cloudflare (descarga `cloudflared` oficial la primera vez a `data/bin/`), estados y errores claros; detección de Tailscale/ZeroTier. `webserver.py`: `/api/host/remote`, QR del enlace o de la IP 100.x, el QR de las salas usa el enlace público. Las rutas `/api/host/*` rechazan cualquier petición con cabeceras de proxy aunque llegue desde 127.0.0.1. Por el túnel la app usa sondeo cada 2,5 s (los túneles rápidos no admiten eventos SSE) | `remote.py`, `webserver.py`, `kit.js`, `devices.js`, `rooms.js`, `app.js` | `test_edicion5_remoto_apk.py` (12) |
| 3 | APK con todas las funciones nuevas | `scripts/reempaquetar_apk.py`: sustituye `assets/public/` del APK compilado por la web actual, sube `versionCode`, alinea (zipalign) y firma con el esquema APK v2; verificación propia y con `apksigtool` | `scripts/reempaquetar_apk.py`, `movil/README.md` | `test_edicion5_remoto_apk.py` (firma, alineación, manipulación detectada, versionCode) |
| 4 | Mejoras extra | Atributo `hidden` siempre respetado (antes un botón «oculto» podía verse); en la app instalada, el QR de la PC avisa que se abrirá el navegador; caché del service worker v8 | `app.css`, `app.js`, `sw.js` | e2e |

**Límites conocidos:** el APK se reempaquetó (no se recompiló con Gradle), así que el código nativo es el del APK base:
el servicio de pantalla bloqueada no aplica aún el ajuste aprendido A14 ni el filtro A15 (la app abierta sí). El APK
está firmado con una clave de depuración nueva: hay que desinstalar la versión anterior antes de instalarlo. El enlace
de Cloudflare cambia cada vez que se activa. No se probó en un teléfono ni con una cámara física.

Reporte de pruebas: `docs/evidencia/edicion5_pruebas.txt`.
