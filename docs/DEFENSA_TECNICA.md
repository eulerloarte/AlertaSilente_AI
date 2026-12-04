# Guía de defensa técnica: las 7 mejoras de la edición 4 y la edición 5

Esta guía es para explicar ante el jurado, sin leer el código, qué se cambió, cómo funciona y dónde están sus límites.
Cada sección tiene la misma estructura:

- **el problema** que había;
- **cómo funciona** ahora, en palabras simples;
- **dónde está** el código;
- **cómo se prueba**;
- **preguntas probables** del jurado.

El stack no cambió: Python con servidor propio, una sola interfaz web (PC, navegador y APK), servicio Kotlin, YAMNet,
Whisper, YuNet + SFace y SQLite. Es la decisión que pidió el asesor: ordenar y mejorar sin reconstruir.

---

## 1. Dictado de usuario y contraseña

**El problema.** Ocurrían tres cosas:

- Si se pulsaba el micrófono dos veces, el navegador abría dos reconocedores de voz. El primero quedaba colgado y retenía el micrófono.
- En la ventana de la PC (QtWebEngine), el reconocimiento de voz del navegador no tiene servicio, así que el dictado nunca respondía.
- No había forma de saber si estaba escuchando o procesando.

**Cómo funciona ahora.**

- Hay **un solo dictado a la vez**. Un segundo toque **cancela** el dictado en curso.
- Al terminar, siempre se llama a `abort()`, que **libera el micrófono al instante**.
- Junto al campo se ve el estado: *Escuchando… → Procesando… → listo* o un error claro. Por ejemplo: «Otra aplicación está usando el micrófono» o «Permiso denegado: actívalo en el candado».
- Si la escucha de sonidos estaba activa, se pausa durante el dictado y se reanuda después. El navegador del teléfono no comparte bien el micrófono entre dos usos.
- **En la ventana de la PC**, el dictado usa el micrófono de la PC y **Whisper**, sin internet, mediante `/api/host/dictate`. Esa ruta solo responde a la propia PC (127.0.0.1), admite un dictado a la vez y el texto nunca se escribe en los registros.

**Dónde está.**

- `web/js/dictation.js`: `listenOnce`, `cancelDictation`.
- `web/js/app.js`: `dictateInto`.
- `alertasilente/webserver.py`: `_host_dictate`.

**Cómo se prueba.**

- `tests/test_edicion4_audio_red.py::test_host_dictation_is_loopback_only_and_single`.
- Las pruebas de `tests/web/dictation.test.mjs`.

**Preguntas probables.**

- *¿La contraseña dictada se envía a internet?*
  - En la PC, no: la procesa Whisper en el equipo.
  - En el navegador del teléfono puede procesarla Google, y por eso la app pide confirmación antes.
- *¿Se guarda el audio?* No. Vive en memoria durante la frase y se descarta.

---

## 2. Rostro: registro guiado de 200 muestras (100 desde la edición 5, ver §8) y arreglo del inicio de sesión

**El problema.** Había dos fallos en el inicio de sesión y un registro poco robusto.

1. **Administrador con rostro registrado.** La primera cuenta de una PC es la de administrador. Por seguridad, la regla `face_admin` venía apagada, pero la app igual mostraba el botón «Entrar con el rostro». La persona miraba la cámara, el sistema respondía «no se reconoció», contaba un intento fallido y a los 5 intentos **bloqueaba**. Ese es el error que veía el equipo.
2. **La misma cara en dos cuentas.** Si alguien registraba su cara en dos cuentas (por ejemplo «jorge» y «jorge_pruebas»), el sistema no sabía cuál elegir y siempre fallaba.
3. **El registro usaba 5 vectores de una captura de 7 segundos,** sin controlar si las fotos eran nítidas o tenían buena luz.

**Cómo funciona ahora.**

- **Registro guiado de 200 muestras.** La pantalla muestra una flecha grande y un texto («Mira de frente», «Gira hacia TU derecha»…) y se toman 40 muestras en cada una de 5 posturas: frente, derecha, izquierda, arriba y abajo.
  - Cada cuadro se acepta solo si:
    - la cara está **completa** dentro de la imagen;
    - es **nítida** (varianza del laplaciano ≥ 10);
    - tiene **buena luz** (brillo entre 40 y 225).
  - La postura se calcula comparando con la postura de frente **de la misma persona**: los primeros 8 cuadros sirven de referencia. Así funciona igual con caras distintas.
- **Plantilla robusta.**
  1. Se busca la muestra más parecida a todas las demás (el *medoide*).
  2. Se descartan las que no se le parecen.
  3. Se guarda un **promedio por postura más un promedio general**: 6 vectores de 128 números, **nunca fotos**.
  - Promediar muchas muestras reduce el efecto de la luz y del ruido de la cámara.
  - Si más del 15 % de las muestras no se parecen al resto, había otra persona y el registro se rechaza.
- **Inicio de sesión corregido.**
  - El botón solo aparece si **alguien puede entrar de verdad**.
  - Un administrador sin permiso recibe el motivo («los administradores entran con contraseña»), sin bloqueo.
  - Al registrar su rostro, el administrador puede marcar «permitir que los administradores entren con el rostro».
  - Si la cara coincide con dos cuentas, se pide el usuario en lugar de fallar.
  - Se mantiene el bloqueo tras 5 intentos fallidos para caras **desconocidas**.
- **Probé una corrección de luz (gamma) y la descarté.** Con las imágenes de prueba no mejoraba de forma consistente: en un caso subió de 0,82 a 0,87 y en otro bajó de 0,93 a 0,91. Por eso se pide más luz en vez de «arreglar» la imagen.

**Dónde está.**

- `alertasilente/face_match.py`: `pose_of`, `robust_mean`, `consolidate`.
- `alertasilente/face.py`: `guided_enrollment`, `crop_quality`, `quality_problem`.
- `alertasilente/accounts.py`: `face_login_available`, `_face_refusal`, `verify_face`.
- Versión de JS: `web/js/facematch.js`, `web/js/face.js` y `web/js/accounts_ui.js` (`captureGuided`).

**Cómo se prueba.** `tests/test_edicion4_face.py` usa el motor real con dos caras públicas.

- Las plantillas separan a las dos personas: más de 0,75 frente a menos de 0,4.
- Se rechaza una captura mezclada con otra persona.
- Se rechaza una captura sin giro de cabeza.
- 200 muestras viajan por HTTP y luego se inicia sesión con el rostro.
- La versión de JavaScript se prueba igual.

**Preguntas probables.**

- *¿Es doble factor?* No: el rostro es **otra forma** de entrar, no un segundo paso. Para los administradores viene apagado por defecto.
- *¿Lo puede engañar una foto?* Una foto fija, no, porque se exige girar la cabeza. Un video o una máscara, sí: lo decimos en `docs/RECONOCIMIENTO_FACIAL.md`.
- *¿Qué se guarda?* 6 vectores de 128 números por persona en SQLite. Ninguna imagen.

---

## 3. Exportar el historial y aprender de las correcciones (A14)

**El problema.**

- En la PC no se podía exportar el historial.
- Los botones «Era ese sonido / Falsa alarma» solo se guardaban, sin efecto en la detección.

**Exportar e importar.**

- En Historial hay tres botones: **Exportar CSV** (para Excel), **Respaldo completo (JSON)** e **Importar respaldo**.
- El respaldo es el mismo formato en la PC y en el teléfono.
- **Nunca incluye audio**: solo hora, sonido, prioridad, confianza y correcciones.
- Al importar se ignoran los duplicados y los datos inválidos. En la PC, importar requiere ser administrador.

**Adaptación (A14).** Es una regla simple y explicable:

- Cada «Falsa alarma» sube **+0,03** el umbral de **ese** sonido.
- Cada «Era ese sonido» lo baja **0,015**.
- Las correcciones viejas pesan la mitad cada 14 días y solo cuentan los últimos 60 días.
- Un sonido que avisa más de 25 veces al día sin confirmarse se considera «habitual de la casa» y sube +0,02.
- El ajuste va de 0 a **+0,15**: nunca hace la detección **más** sensible de lo que eligió la persona.
- **Los sonidos críticos nunca se ajustan**: es preferible una falsa alarma de humo a perder una real.
- En Ajustes → «Aprendizaje de tu casa» se ve qué cambió y se puede **olvidar todo**.

**Dónde está.**

- `alertasilente/adaptation.py` y `web/js/adaptation.js` (la misma fórmula).
- `Settings.threshold_offsets` en `config.py`.
- El motor lo aplica en `threshold_for(min, clave)` en Python, JS y Kotlin.
- Tabla `feedback` en `database.py`.
- Endpoints `/api/feedback`, `/api/events/export`, `/api/events/import` y `/api/adaptation`.

**Cómo se prueba.**

- `tests/test_edicion4_learning.py` y `tests/web/adaptation.test.mjs`, con las mismas cifras.
- 15 escenarios dorados nuevos, de `ajuste_aprendido_*` y `aleatorio_ajuste_*`. En total son **104 escenarios y 1 424 pasos** idénticos en los tres lenguajes.

**Preguntas probables.**

- *¿Es aprendizaje automático?* Es adaptación por **reglas** con decaimiento exponencial. No reentrena YAMNet, porque haría falta guardar audio y no lo hacemos.
- *¿Puede «aprender» a ignorar una alarma de incendio?* No: está bloqueado por código y lo comprueba una prueba.

---

## 4. Modo oscuro visible y contraste comprobado

**El problema.** El tema oscuro existía, pero estaba escondido en Ajustes. Además, algunos colores no cumplían el contraste mínimo de WCAG (verde, ámbar y azul sobre sus fondos claros).

**Cómo funciona ahora.**

- Hay un **botón sol/luna** en la barra superior, en el menú lateral y en la **pantalla de inicio de sesión**.
- El tema elegido se recuerda en el dispositivo y en la cuenta.
- En Ajustes sigue la opción «Auto», que copia el modo del sistema.

**Prueba automática de contraste.** `tests/test_contrast.py` lee los colores de `web/css/app.css` y comprueba los temas claro, oscuro y alto contraste:

- texto ≥ 4,5:1;
- elementos grandes ≥ 3:1;
- el modo «auto» en oscuro es idéntico al oscuro elegido a mano.

La prueba **encontró 4 fallos reales** y se corrigieron:

| Color | Antes | Contraste antes | Ahora |
|---|---|---|---|
| Verde | #1B7F4B | 4,25 | #176B40 |
| Ámbar | #B26A00 | 3,8 | #8A5100 |
| Azul | #1F6FB2 | 4,48 | #1A5E97 |

El cuarto fallo eran las barras de progreso amarillas sobre gris, con un contraste de 1,55. Ahora usan el tono ámbar.

---

## 5. Filtro del ruido de fondo y sonidos simultáneos (A15)

**El problema.**

- Los sonidos constantes de una casa (refrigeradora, ventilador, tráfico) generaban avisos repetidos o tapaban lo importante.
- Ante una ráfaga de sonidos en un equipo lento, la cola de audio crecía y la respuesta se atrasaba.

**El perfil del ruido de fondo (A15).**

- Por cada una de las 521 clases de YAMNet se guarda un «piso»: el promedio lento, de 5 minutos, de su puntaje.
- Al motor llega **puntaje − piso**. Lo constante se anula y lo **nuevo pasa entero**.
- Un sonido nuevo se avisa en 0,5–1,5 s, mucho antes de que el piso lo alcance.
- Las clases de alertas **críticas nunca se restan**: una alarma de humo larga sigue avisando.
- Durante el primer minuto no se resta nada.
- Se guarda un perfil **por lugar** (casa, calle, trabajo…) en SQLite: solo números.

**Por qué no se filtra el audio.** YAMNet aprendió con audio real. «Limpiar» la señal (restar espectros) cambia lo que el modelo reconoce. Es más seguro restar en los puntajes.

**Nunca se bloquea.**

- La cola del micrófono es **acotada** y descarta el bloque **más viejo**, no el nuevo.
- Si el análisis se atrasa más de 1 s, se saltan los bloques viejos y se analiza la última ventana completa: siempre lo que suena **ahora**.
- En la ventana de la PC, Ajustes → «Ruido de fondo» muestra cuántas veces pasó.

**Dónde está.**

- `alertasilente/ambient.py` y `web/js/ambient.js`.
- `alertasilente/audio_io.py`: `put_latest`, `windows_from_queue` y `BacklogStats`.
- `alertasilente/pipeline.py`.

**Cómo se prueba.** `tests/test_edicion4_audio_red.py` comprueba:

- el zumbido constante se anula y un timbre encima pasa completo;
- una alarma de humo de 200 s nunca se filtra;
- el agua corriendo se avisa en 1,5 s o menos;
- con 15 s de atraso, el primer análisis es del audio actual en menos de 1 s;
- una ráfaga de las 20 categorías a la vez se procesa en menos de 50 ms por ventana, ordenada por prioridad.

**Límite honesto.** Dos sonidos **exactamente a la vez** siguen siendo difíciles para YAMNet: en la evaluación de la edición 3 se detectaron ambos solo en el 10 % de los pares. El filtro ayuda con el ruido **constante**, no con dos eventos que se solapan.

---

## 6. Conectividad: IP correcta, nombre .local, latido y reconexión

**El problema.** El certificado copiado de la PC de Dylan decía 172.23.40.135.

- O la red de la universidad usa ese rango, o era un **adaptador virtual de Windows** (WSL, Hyper-V, VPN). Si era un adaptador virtual, el teléfono no podía llegar a esa dirección.
- Además, si la conexión en vivo se cortaba, la página no lo notaba.

**Cómo funciona ahora.**

- **Elección de la IP.** Se puntúa cada dirección:
  - +3 si es la de la ruta por defecto;
  - +1 si es privada;
  - −5 si el adaptador se llama vEthernet, WSL, VirtualBox, VPN…

  Bajo el QR aparecen otras direcciones por si la primera no abre.
- **Certificado.** Incluye **todas** las IP del equipo y el nombre `.local`. Se regenera solo si cambia la red, y una revisión cada 20 s lo renueva **sin reiniciar**. La ventana avisa: «La red cambió: el QR se renovó».
- **mDNS (opcional, con `zeroconf`).** La PC se anuncia como `alertasilente-<equipo>.local`, una dirección que no cambia aunque cambie la IP.
- **Latido visible.** Cada 15 s el servidor envía un evento `ping`. Si pasan 40 s sin noticias, o el canal se cierra (PC reiniciada, Wi-Fi caído, teléfono en ahorro de energía), el teléfono se **reconecta solo** con espera creciente de 1, 2, 4… hasta 30 s.
- **Resincronización.** Al volver, pide lo que se perdió: los avisos pendientes y los mensajes de la sala desde el último recibido. En la sala aparece la franja ámbar «Reconectando con la PC…».

**Dónde está.**

- `alertasilente/webserver.py`: `candidate_ips`, `ensure_certificate`, `MdnsAnnouncer`, `refresh_network` y `_watch_ip`.
- `web/js/kit.js`: `liveStream`.
- `web/js/devices.js` y `web/js/rooms.js`.

**Cómo se prueba.**

- Un adaptador WSL falso queda por debajo del Wi-Fi.
- El certificado se reutiliza en la misma red y se rehace en otra.
- Una carpeta `data/` copiada se detecta.
- Un cambio de IP con el servidor encendido renueva el certificado y avisa a la ventana.
- El primer evento del canal es `retry` + `ping`.

---

## 7. Auditoría del micrófono y del certificado

Revisé los 4 lugares que usan el micrófono:

| Apartado | Qué se corrigió |
|---|---|
| Escucha de sonidos (PC) | `stop_monitoring` espera a que termine el hilo y **cierra** el micrófono si nadie más lo usa. Prueba: `test_stop_monitoring_releases_microphone` |
| Escucha de sonidos (teléfono) | Si algo falla después de abrir el micrófono, se cierra antes de mostrar el error. Nunca hay dos capturas a la vez. Cada error tiene un mensaje claro (permiso, sin micrófono, ocupado por otra app, conexión no segura con la dirección exacta) |
| Dictado | Un solo dictado y `abort()` al terminar (ver 1) |
| Subtítulos | Se **detienen al salir** de «Conversar», en el navegador y con Whisper en la PC. La escucha de sonidos sigue a propósito: es la función principal |
| Diagnóstico | `python backend/main.py doctor --mic` graba 2 s en memoria y distingue cinco casos (ver abajo) |

Los cinco casos que distingue `doctor --mic`:

- falta la biblioteca;
- no hay micrófono predeterminado;
- Windows bloquea el micrófono o está ocupado (indica dónde activarlo en Privacidad);
- silencio total (micrófono silenciado o equivocado);
- satura.

Además, `doctor` ahora revisa:

- la IP que verán los teléfonos (avisa si es un adaptador virtual);
- si el certificado es de **otra red u otra PC** (carpeta `data/` copiada);
- los modelos de rostro;
- mDNS;
- los puertos 8767 y 8443.

---

## 8. Edición 5: rostro tipo banca, otras redes y APK actualizado

### 8.1 Rostro con 100 fotos, recuadro y pasos uno por uno

**El problema.** Con 200 muestras el registro era largo, y la pantalla mostraba las 5 posturas a la vez, lo que
confundía.

**Cómo funciona ahora.**
- Es como la verificación de una app de banco: un óvalo con el resto de la imagen oscurecido.
- Un **recuadro con esquinas** sigue la cara detectada por YuNet: verde si está bien encuadrada, ámbar si no. Avisos:
  «Acércate un poco», «Aléjate un poco», «Centra tu cara».
- Solo se ve **un paso a la vez** («Paso 2 de 5»), con una flecha animada. Al completar 20 fotos buenas aparecen un check
  y una vibración y aparece el siguiente paso. Un anillo alrededor del óvalo muestra el avance.
- El total es 5 × 20 = **100 fotos**. Cada foto pasa el control de nitidez, luz y encuadre. La plantilla sigue siendo el
  medoide más el promedio por postura, que resiste fotos malas.
- La postura se mide respecto a la cara de frente de la misma persona (los primeros 6 cuadros). Si alguien gira
  primero a la izquierda, se acepta y luego se le pide el otro lado.

**Dónde está.** `web/js/accounts_ui.js` (`faceStage`, `captureGuided`), `web/js/facematch.js`, `web/css/app.css` (bloque `.fc-*`),
`alertasilente/face_match.py`.

**Cómo se prueba.** Prueba e2e con cámara falsa: comprueba el recuadro, que al inicio solo se ve el paso 1, que luego
aparece el paso 2 y que se registran 100 muestras. También pruebas unitarias en Python y JS.

**Preguntas probables.**
- *¿Por qué 100 y no 200?* Más allá de unas 20 buenas por postura el vector promedio casi no cambia, porque las fotos
  consecutivas son muy parecidas. 100 fotos toman unos 20 segundos y siguen cubriendo las 5 posturas.
- *¿El recuadro es solo decorativo?* No: es la caja que devuelve el detector, convertida a la imagen espejada. Si la
  cara se sale, el recuadro se pone ámbar y esa foto no se guarda.

### 8.2 Conectar desde otras redes

**El problema.** Los teléfonos solo podían conectarse estando en el mismo Wi-Fi que la PC.

**Cómo funciona ahora.**
- **Enlace seguro por internet.** La PC ejecuta `cloudflared` (programa oficial de Cloudflare, se descarga solo la
  primera vez). Este abre una conexión **saliente** y recibe una dirección `https://….trycloudflare.com`. El teléfono la
  abre desde cualquier red. No hay que abrir puertos en el router y el certificado es real, así que no aparece el aviso.
  El enlace se muestra en un QR.
- **Tailscale (opcional).** Si la PC y el teléfono tienen Tailscale con la misma cuenta, la PC detecta su IP 100.x y
  muestra un QR. Es una red privada cifrada, sin enlace público y en tiempo real.

**Seguridad (lo más importante para el jurado).**
- El túnel apunta al servidor de teléfonos, no al de la ventana de la PC.
- Además, las funciones de la ventana (`/api/host/*`) rechazan cualquier petición con cabeceras de proxy
  (`Cf-Connecting-Ip`, `X-Forwarded-For`…), aunque llegue desde 127.0.0.1.
- Cada persona entra con su cuenta: contraseña con PBKDF2, bloqueo tras intentos fallidos y cookie segura.
- El enlace es aleatorio, cambia en cada activación y se apaga al desactivarlo.
- El audio nunca sale de la PC: solo viajan los avisos.

**Limitación honesta.** Los túneles rápidos de Cloudflare no admiten eventos en vivo (SSE). Por ese camino la app
consulta cada 2,5 s, así que un aviso puede tardar hasta unos 3 s. Por Wi-Fi o Tailscale sigue siendo inmediato.

**Dónde está.** `alertasilente/remote.py`, `webserver.py` (`start_remote`, `/api/host/remote`, `_is_host`), `web/js/kit.js` (`pollMs`),
`web/js/app.js` (`remoteCard`).

**Cómo se prueba.** `tests/test_edicion5_remoto_apk.py` usa un `cloudflared` falso que imprime un enlace para probar
el enlace, el cierre, el tiempo agotado, la caída y los QR. También prueba las 4 cabeceras de proxy rechazadas y la
descarga incompleta.

### 8.3 APK con todas las funciones nuevas

**Cómo se hizo.** La app Android es Capacitor: el código nativo está compilado y la interfaz vive en `assets/public/`.
`scripts/reempaquetar_apk.py` hace lo siguiente:
1. Cambia esa carpeta por la web actual.
2. Sube el número de versión.
3. Alinea el archivo como `zipalign`.
4. Lo firma con el **esquema de firma APK v2**: resumen SHA-256 por bloques de 1 MiB y firma RSA-2048.

La firma se verifica dos veces: con nuestro verificador y con `apksigtool`. Una prueba cambia un solo bit del APK y
comprueba que la firma lo detecta.

**Limitaciones.**
- El código nativo (servicio con pantalla bloqueada) es el del APK base. Las funciones nuevas están en la app abierta.
- Para instalarlo hay que desinstalar la versión anterior, porque la clave es distinta.

## Resumen para decir en 30 segundos

> «En esta versión no cambiamos de tecnología: la hicimos más confiable.
>
> - El dictado ya no se cuelga y en la PC funciona sin internet.
> - El rostro se registra como en la app del banco: 100 fotos, un paso a la vez, con un recuadro que sigue la cara.
> - Los teléfonos se conectan desde cualquier red con un enlace seguro (o Tailscale), sin exponer la PC.
> - La app aprende de las falsas alarmas sin tocar nunca las alarmas críticas.
> - Descuenta el ruido constante de cada lugar.
> - No se atrasa ante ráfagas de sonido.
> - Se reconecta sola y elige la IP correcta.
>
> Todo está cubierto por pruebas automáticas. El motor de alertas se comprueba con 104 escenarios idénticos en Python, JavaScript y Kotlin.»

## Lo que todavía NO hace (dilo si lo preguntan)

- No sustituye una alarma de humo certificada. El detector del patrón T3 de las alarmas está propuesto en `ANALISIS_APP_FUNCIONAL.md`, pero no implementado.
- El APK no descubre la PC por sí solo: se usa el QR (y abre la conexión en el navegador). El APK de la edición 5 se reempaquetó, no se recompiló. El servicio Kotlin no tiene todavía el filtro de ruido de fondo (A15). El código fuente Kotlin sí aplica el ajuste aprendido (A14), pero el APK entregado lleva el código nativo del APK base: para tenerlo con la pantalla bloqueada hay que compilar con Gradle.
- No se probó con personas sordas ni con muchos rostros reales. Las cifras del rostro son con 2 caras públicas.
