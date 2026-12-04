# Migración SQLite a Neon: estado y pendientes

Se copió el SQLite local al esquema `alertasilente` de Neon mediante una transacción. La copia comprueba integridad, número y contenido de las filas de las 17 tablas de origen. El SQLite original no se modifica; los respaldos consistentes están en `backend/data/respaldos/`, carpeta excluida de Git. Los hashes de contraseñas se conservan para las cuentas provenientes de SQLite. Las cuentas del modo local del navegador (IndexedDB) son otra fuente y no se copiaron.

El servidor cloud usa `DATABASE_URL` con el endpoint agrupado. Los scripts de migración usan el endpoint directo. `scripts/migrate_sqlite_neon.py` ensaya y revierte por defecto; `--apply` aplica la copia solo cuando el esquema aún no existe, sin mezclar ni sobrescribir datos. `scripts/apply_neon_migrations.py` aplica migraciones posteriores versionadas. No vuelva a ejecutar la migración inicial para sincronizar cambios: es una copia puntual, no una sincronización continua.

## Funciones de la API cloud

- Cuentas con contraseña existente, registro (si lo permite la política), bloqueo por intentos, cambio de contraseña, sesiones en PostgreSQL y cierre de sesión.
- Listado de cuentas compartidas, disponible para administradores autenticados.
- `GET /api/events` consulta el historial de la cuenta autenticada en las entregas de avisos. Los administradores también ven los avisos históricos de la PC con la etiqueta «Archivo anterior». Las filas móviles antiguas sin una entrega atribuible se conservan en la base. Esta consulta requiere PostgreSQL 16 o posterior.
- **Dispositivos** comprueba la sincronización del equipo y permite reintentar la cola local de la cuenta. Los avisos sincronizados conservan la hora de detección y un identificador para evitar duplicados. Los ajustes de perfil visual se guardan por cuenta.
- Lógica de salas, mensajes, amistades, manos, códigos y turnos reutilizada del backend, con transacciones y estado compartido en PostgreSQL. Los miembros pueden generar el QR vigente de una sala abierta. Los eventos de sala usan SSE finito con cursor y vuelven a comprobar sesión y pertenencia.
- La aplicación de escritorio conserva su servidor y SQLite independiente; cambios posteriores en SQLite no aparecen en Neon automáticamente.

## Pendiente antes de producción

- Migrar cambios administrativos de usuarios, políticas y auditoría, eliminación de cuentas y limpieza equivalente a los triggers SQLite, rostro y biometría, feedback y adaptación compartidos, importación y exportación de historial, vinculación con la PC, presencia, push y micrófono compartido de salas.
- La cola SSE de salas consulta la base periódicamente; medir concurrencia, costos, latencia y limpieza de eventos antiguos. Los avisos push de turnos no están migrados; la pantalla de turnos usa sondeo mientras está abierta.
- Someter la autenticación, las sesiones y el volumen de datos del historial por cuenta a revisión antes de exponerlas públicamente.
- Probar el empaquetado Python y SSE en Vercel real; `vercel dev` no pudo iniciarse en este equipo por el permiso de enlaces simbólicos. El proyecto no se ha desplegado.
- Revisar recuperación, respaldo, restauración y cambios concurrentes con dos instancias independientes antes de producción. El usuario debe configurar `DATABASE_URL` de forma privada en Vercel.

## Referencias

- [Conexiones agrupadas en Neon](https://neon.com/docs/connect/connection-pooling).
- [Streaming de Vercel Functions](https://vercel.com/docs/functions/streaming-functions).
