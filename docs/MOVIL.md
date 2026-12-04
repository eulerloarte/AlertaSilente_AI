# Usar AlertaSilente en el celular y en la PC

La aplicación web (`web/`) es una **aplicación instalable (PWA)**: se abre en el navegador del celular, se puede agregar a
la pantalla de inicio y **analiza el audio en el propio celular** con el mismo modelo YAMNet y los mismos algoritmos de alerta
que la versión de escritorio. El audio nunca sale del dispositivo.

> **¿Quieres una app instalable (APK) y no una página?** Mira `../movil/README.md`: empaqueta esta misma web en una app Android con sus propias cuentas
> (registro, inicio de sesión, administrador y rostro) que no necesita la PC. *El APK no se compiló en el entorno de desarrollo.*

## Dos formas de abrirla

| | A. Desde la PC (red local) | B. GitHub Pages |
|---|---|---|
| Cómo | `herramientas/INICIAR_CELULAR.bat` / `herramientas/iniciar_celular.sh` o, en la ventana de escritorio, *Dispositivos → Permitir que los teléfonos se conecten* | Se publica con `.github/workflows/deploy-web.yml` |
| Conexión | La PC y el celular en la misma red Wi-Fi | Internet (la primera vez; luego funciona sin conexión) |
| Certificado | Autofirmado: el navegador avisa una vez (*Avanzado → Continuar*) | Válido, sin avisos |
| Instalar en pantalla de inicio y modo sin conexión | **No**: los navegadores no permiten *service worker* con certificado autofirmado | **Sí** |
| Historial y avisos de la PC al celular | **Sí** (el celular guarda sus alertas en la PC y recibe las de la PC) | No (no hay PC) |
| Micrófono | Sí (HTTPS) | Sí |

El micrófono del navegador exige un contexto seguro (HTTPS o `localhost`), por eso la PC sirve la app con HTTPS.

## Pasos (opción A)
1. Instala todo con `python herramientas/instalar.py` (o `herramientas/INSTALAR_Y_EJECUTAR.bat`).
2. Abre la ventana de escritorio (`herramientas/INICIAR.bat`) y en **Dispositivos** activa **Permitir que los teléfonos se conecten** (o usa `herramientas/INICIAR_CELULAR.bat`).
3. En el celular, apunta la cámara al **código QR**. No hace falta escribir la dirección (si la cámara no funciona, la dirección aparece debajo del QR).
4. Si el navegador avisa del certificado, elige **Avanzado → Continuar**: es el certificado que la propia PC generó.
5. Permite el micrófono y pulsa el botón grande de escuchar. Para recibir avisos con la pantalla apagada, activa las notificaciones.

## Cuenta, usuario y contraseña (con dictado)
* La cuenta es **opcional**: la primera que se crea es la del **administrador**; luego otras personas pueden registrarse y entrar (`docs/CUENTAS_Y_ADMIN.md`). También se puede entrar con el **rostro** (`docs/RECONOCIMIENTO_FACIAL.md`). El celular pide usuario y contraseña (`Cuenta` en la PC o `python backend/main.py cuenta crear`).
* En cada campo hay un botón de micrófono para **dictar**. Se pueden decir símbolos: «arroba», «punto», «guion bajo», «dólar»,
  números («cuatro dos»), «letra be», y «mayúscula» para la letra siguiente. Ejemplo: «maria punto perez guion bajo dos cinco» → `maria.perez_25`.
* En el celular el dictado usa el reconocimiento de voz del navegador; **en Chrome/Android el audio lo procesa el servicio de voz del
  fabricante y puede salir del dispositivo**. En la PC se usa Whisper, sin internet.
* Antes de dictar una **contraseña** siempre se avisa que otras personas podrían oírla. La contraseña dictada no se muestra
  (solo su longitud y tipos de carácter) hasta que se pulsa el ojo.
* Contraseñas guardadas con *scrypt* (sal aleatoria), bloqueo temporal tras 5 intentos fallidos y el mismo mensaje para «usuario
  inexistente» y «contraseña incorrecta».

## Seguridad de la opción A
Solo escucha en la red local, usa HTTPS, cookie de sesión `HttpOnly` + `SameSite=Strict`, encabezado anti-CSRF, política CSP,
cuerpo de petición limitado a 256 KB. **Sin cuenta, cualquier dispositivo de tu red que conozca la dirección podría abrirla**: crea una cuenta
si la red no es solo tuya.

## Qué se probó y qué no
* **Probado:** el modelo en el navegador da las mismas predicciones que Python; el motor de alertas en JavaScript reproduce 62 casos
  generados por el de Python; navegador sin pantalla (Chromium) con micrófono simulado: sirena detectada, alerta guardada en la PC,
  alerta de la PC mostrada en el celular; ninguna vista se desborda a 390 px de ancho.
* **No probado:** un celular real (cámara frontal para el rostro incluida) (vibración, notificaciones con la pantalla apagada, dictado del navegador, instalación en
  pantalla de inicio de iOS/Android); la variante *compat* de WebAssembly para celulares sin *relaxed SIMD*.
* La **app Android nativa** (`android/`) sigue **sin compilarse** (no hay Android SDK aquí).

## Capturas
| Escritorio (claro) | Escritorio (oscuro) | Conectar el celular |
|---|---|---|
| ![](img/capturas/desk_light_monitor.png) | ![](img/capturas/desk_dark_monitor.png) | ![](img/capturas/desk_light_phone.png) |

| Celular: inicio | Celular: alerta | Celular: ajustes | Acceso con dictado (escritorio) |
|---|---|---|---|
| ![](img/capturas/m_home.png) | ![](img/capturas/m_alert.png) | ![](img/capturas/m_settings.png) | ![](img/capturas/desk_login_create.png) |

Son capturas reales de Chromium sin pantalla (celular de 390 px) y de la ventana de Qt en modo `offscreen`; no son de un celular físico.
