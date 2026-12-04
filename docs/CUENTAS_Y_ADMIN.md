# Cuentas, registro, inicio de sesión y administrador

Funciona igual en la **aplicación de escritorio**, en la **web del celular** (servida por la PC) y en la **app Android** (`movil/`).
Lo que cambia es dónde se guardan las cuentas.

| Versión | Dónde se guardan las cuentas | ¿Sobreviven al cerrar y volver a abrir? |
|---|---|---|
| Escritorio | Base de datos SQLite de la PC (carpeta de datos de AlertaSilente) | Sí |
| Celular abierto desde la PC (`main.py web`) | La misma base de la PC (el celular solo pide y muestra) | Sí |
| App Android (`movil/`) / web sin PC | IndexedDB del propio teléfono; independiente de la PC | Sí, mientras no se borren los datos de la app |

## Primer uso: el administrador
* **La primera cuenta que se crea es la del administrador.** No hay usuario ni contraseña predeterminados (por seguridad).
  En el escritorio aparece «Crear cuenta de administrador»; por consola: `python backend/main.py cuenta crear`.
  **Si el celular usa la base de la PC (red local), la cuenta de administrador solo se puede crear desde la PC**: así nadie conectado a tu Wi-Fi puede adueñarse del administrador antes que tú.
  En la app Android independiente (`movil/`) la primera cuenta se crea en el propio teléfono y es la de administrador de ese teléfono.
* Después, cualquier persona puede **Registrarse** (si el administrador lo permite) y luego **Entrar**.
* Usuario y contraseña se pueden **escribir o dictar por voz** (botón de micrófono; se avisa antes de dictar una contraseña).
* Las contraseñas se guardan solo como *hash* (scrypt en la PC, PBKDF2-SHA256 150 000 vueltas en el teléfono). Tras 5 intentos fallidos la cuenta
  se bloquea un tiempo creciente (30 s, 60 s… hasta 15 min).

## Panel de administrador (pestaña «Admin» / página «Admin» del escritorio)
Solo lo ven las cuentas con rol administrador. Permite:

| Acción | Detalle |
|---|---|
| Crear usuarios | Con rol usuario o administrador. Se puede marcar «cambiar la contraseña al entrar» (contraseña temporal). |
| Hacer / quitar administrador | Nunca se puede dejar el sistema sin un administrador activo. |
| Desactivar / activar | Una cuenta desactivada no puede entrar y sus sesiones se cierran al instante. |
| Restablecer contraseña | Pone una temporal; la persona debe cambiarla al entrar (mientras tanto no puede usar la API ni el rostro). |
| Desbloquear | Quita el bloqueo por intentos fallidos. |
| Eliminar usuario | Borra la cuenta y su rostro registrado. |
| Quitar el rostro de alguien | Elimina su plantilla facial. |
| Políticas | *Permitir registro de cuentas nuevas*, *Permitir inicio con rostro*, *Permitir rostro a administradores* (apagada de fábrica). |
| Registro de auditoría | Quién hizo qué y cuándo (altas, bajas, cambios de rol, restablecimientos, bloqueos); se puede exportar. |

Las acciones sensibles (eliminar, restablecer, cambiar rol, borrar todo) **piden de nuevo la contraseña del administrador**.
No puedes eliminarte ni quitarte el rol a ti mismo si eres el último administrador.

## Si olvidas la contraseña del único administrador
* Escritorio: `python backend/main.py cuenta borrar --usuario NOMBRE` desde la PC (acceso físico al equipo), y se crea otra cuenta; o «Borrar todos mis datos».
* App Android: borrar los datos de la app (Ajustes de Android → Aplicaciones → AlertaSilente → Almacenamiento) deja el teléfono listo para crear otra cuenta de administrador.
  Se pierden las cuentas locales y el historial de ese teléfono.

## Seguridad de la versión de la PC
Cookie de sesión `HttpOnly` + `SameSite=Strict`, encabezado anti-CSRF, política CSP, sesiones de 12 h cerradas al desactivar, eliminar, cambiar rol o restablecer,
mismo mensaje para «usuario inexistente» y «contraseña incorrecta», límite de registros por minuto. **Sigue siendo una red local con certificado autofirmado:** no la expongas a internet.

## Capturas (reales, de Chromium sin pantalla y de Qt en modo `offscreen`; no son de un teléfono físico)
| Escritorio: entrar | Escritorio: administración | Celular: primer uso (administrador) |
|---|---|---|
| ![](img/capturas/desk_login_entrar.png) | ![](img/capturas/desk_admin.png) | ![](img/capturas/m_cuenta_admin_crear.png) |

| Celular: panel Admin | Celular: registrar rostro | Celular: entrar con el rostro |
|---|---|---|
| ![](img/capturas/m_admin_panel.png) | ![](img/capturas/m_rostro_registro.png) | ![](img/capturas/m_login_con_rostro.png) |
