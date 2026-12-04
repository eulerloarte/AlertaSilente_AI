# Auditoría arquitectónica y funcional de AlertaSilente

## Alcance y arquitectura

AlertaSilente convierte sonidos importantes en avisos visuales y vibración para personas sordas o con hipoacusia. La web, el escritorio y el contenedor Android comparten la interfaz. Las salas y los turnos complementan la detección, que se ejecuta en el dispositivo.

La web usa módulos JavaScript sin framework. En modo compartido, Node sirve la interfaz local y reenvía `/api` a la misma API Python que usa Vercel. PostgreSQL guarda las cuentas, sesiones y operaciones compartidas. El anfitrión de escritorio usa HTTP, SSE y SQLite. Una instalación sin servidor usa almacenamiento del navegador. Emparejar teléfonos con la PC y emitir Web Push pertenecen al modo anfitrión.

## Línea base y causas

| Criticidad | Hallazgo | Causa y efecto |
| --- | --- | --- |
| Alta | El historial de una cuenta incluía eventos de otras | La lectura cloud consultaba la tabla general sin limitar por usuario, aunque la cola de entrega ya registraba al propietario. |
| Alta | El cierre de sesión mostraba la pantalla de acceso con la sesión aún activa | El cliente enviaba un POST sin JSON. En Chrome, el servidor respondió 400 y `/api/me` siguió devolviendo 200. |
| Alta | La invitación a una sala mostraba una imagen rota | El frontend pedía `/api/room-qr` a una API que devolvía 503. El manejador HTML del error estaba bloqueado por la política de contenido. El enlace abierto antes de identificarse podía dejar al usuario en el vestíbulo después de unirse. |
| Alta | Un visitante podía pedir que repitieran el llamado sin un control equivalente para el operador | La pantalla del operador solo ofrecía «Llamar» para los que seguían en espera. Una colisión con un número de tablero también impedía avanzar la secuencia automática. |
| Media | Conversar y Turnos podían borrar borradores | Las actualizaciones del reconocimiento o de la cola reconstruían el contenido de la pantalla. El efecto se reprodujo en Chrome a 390 px. |
| Media | El estado de sincronización podía indicar conexión sin comprobarla y la lectura de historial se duplicaba | La cola vacía se trataba como éxito. La petición de historial se iniciaba desde el render mientras la carga seguía pendiente. |
| Media | Una sala con conversación cargaba perfiles repetidamente | Una consulta por mensaje y por miembro multiplicaba los viajes a la base de datos. |

## Trazabilidad y decisiones

| Flujo | Recorrido técnico | Decisión |
| --- | --- | --- |
| Aviso ambiental | Micrófono → YAMNet → motor de consenso/prioridad → aviso visual/vibración → historial de metadatos | El análisis de audio sigue en el dispositivo. Los avisos de demostración se distinguen de los eventos reales compartidos. |
| Conversar | Activar subtítulos o escribir → reconocimiento del navegador o servicio del anfitrión → transcripción en pantalla → voz opcional del dispositivo | Mantener el texto mientras se actualiza el estado y comunicar disponibilidad y errores. |
| Salas | Crear → código/QR → ingreso autorizado → membresía y mensajes en PostgreSQL/SQLite → actualización SSE | Usar el mismo código y las mismas reglas de acceso en la cámara, el enlace y la entrada manual. |
| Turnos | Elegir mesa → código o número → `/api/rooms` → ticket persistido → llamado, repetición y confirmación | Conservar entradas y foco durante el sondeo. Permitir que el operador responda a la solicitud de repetir. |
| Dispositivos | Identificar modalidad → conexión real o vinculación local → cola de eventos o recepción de avisos → estado visible | Ofrecer reintentos de sincronización en cloud y mantener la gestión del equipo anfitrión en escritorio. |
| Historial | Registrar → almacenar localmente o enviar a `/api/events` → confirmar destino → cargar, filtrar y exportar | Usar la propiedad ya guardada en PostgreSQL para la vista por cuenta y conservar los registros históricos. |
| Cuentas y ajustes | Formulario/cambio de ajuste → sesión HTTP, perfil o almacenamiento del dispositivo → estado del usuario | Confirmar el cierre con la API y reutilizar el primer diagnóstico válido de arranque. |
| Administración | Sesión con rol válido → listado cloud o controles SQLite → consulta o acción autorizada → feedback | Mantener la consulta en Neon y las operaciones administrativas existentes en escritorio. |
| Sonidos propios | Grabar con consentimiento → servicio del anfitrión → guardar y entrenar en la PC → resultado local | Mantener la interfaz condicionada a la presencia del anfitrión. |
| Herramientas locales | Guardar videos en señas, cargar una imagen del tablero o instalar → APIs del navegador y almacenamiento local → resultado visible | Mantener los datos en el dispositivo y mostrar los permisos o capacidades en el contexto de la acción. |
| Navegación y apariencia | Seleccionar vista o tema → hash y ajustes → render con estado activo → perfil o preferencias locales | Retirar el aviso permanente de funciones de escritorio en cloud. Los estados accionables quedan en su pantalla. |

## Rendimiento medido

| Métrica | Antes | Después |
| --- | ---: | ---: |
| Sentencias SQL por lectura de sala | 135 | 7 |
| Lectura de sala p50 | 21,19 ms | 1,92 ms |
| Lectura de sala p95 | 24,91 ms | 2,37 ms |
| Solicitudes de capacidades al iniciar en Chrome | 2 | 1 |
| Solicitudes de historial al aplicar dos filtros durante una carga | 5 | 1 |

Muestra de 30 lecturas y cinco de calentamiento en PostgreSQL local, con una sala de cuatro personas y 120 mensajes aportados al fixture. El tiempo incluye la operación de dominio y su transacción, con una conexión abierta. Las dos consultas de perfiles ahora se resuelven con uniones y conservan los valores de reserva. El script ejecuta la misma muestra en ambos estados del código.

```powershell
.\backend\.venv\Scripts\python.exe scripts/benchmark_room_read.py postgresql://alertasilente_test@127.0.0.1:55483/postgres
```

La medición de historial repitió tres veces la navegación y dos cambios de texto, con la respuesta retenida y el service worker desactivado. Cada repetición envió cinco solicitudes en la compilación anterior y una en el código corregido.

Estas muestras cubren una lectura y dos interacciones de navegador. Las mutaciones de sala y turnos comparten un bloqueo transaccional. La consulta periódica de SSE y el crecimiento de eventos merecen una prueba de carga antes de dimensionar el servicio.
