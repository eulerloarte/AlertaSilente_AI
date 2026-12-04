# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

**Usuario principal:** persona sorda o con hipoacusia en su casa, que necesita enterarse a tiempo de sonidos que no percibe: timbre, golpes en la puerta, alarma de humo, llanto de bebé, vidrio roto.

**Usos secundarios:** conversar (subtítulos y respuestas), salas en vivo, turnos de atención y uso en la calle. No deben competir con los avisos.

**Audiencia de la etapa actual:** el jurado de una feria universitaria, que ve una demostración de unos 8 minutos y hace preguntas técnicas.

## Product Purpose

Detecta sonidos importantes y los convierte en avisos que se entienden sin oír: icono, palabra, color, vibración y destello. Es un prototipo académico (curso Lenguaje de Programación) y una herramienta complementaria de accesibilidad.

**Éxito en la próxima etapa:** ganar en la feria con una demostración clara, sin fallos y convincente.

## Positioning

Un sistema abierto y explicable: la detección corre en el propio dispositivo, sin guardar ni enviar audio, y las reglas de decisión (validación, consenso temporal, prioridad, supresión de duplicados, sonidos propios, aprendizaje de las falsas alarmas, ruido de fondo) son algoritmos propios que se pueden inspeccionar y defender. YAMNet y las demás bibliotecas no son desarrollo del proyecto.

## Operating Context

- Una sola interfaz (`web/`) en la ventana de escritorio (PySide6/QtWebEngine), en el navegador del celular y en el APK de Android (Capacitor, `movil/`).
- En la PC (modo anfitrión) se usan micrófono, Whisper, voz del sistema, sonidos propios y la conexión de teléfonos por QR (red local, enlace de Cloudflare o Tailscale).
- Navegación: Inicio, Conversar, Salas, Turnos, Más; barra lateral en pantallas anchas.
- Guion de la feria: `docs/FERIA_GUION_8_MIN.md`; defensa: `docs/DEFENSA_TECNICA.md`.

## Capabilities and Constraints

- Detección con YAMNet incluido; no necesita internet. El dictado del navegador y la descarga inicial de Whisper pueden necesitar red; ntfy y la conexión desde otras redes son opcionales.
- Cuentas locales (con administrador), acceso opcional por rostro, historial solo de metadatos.
- Interfaz en español.
- No cambiar de tecnología ni reconstruir desde cero.
- ESC-50 es CC BY-NC: uso no comercial (`LICENCIAS_Y_ATRIBUCIONES.md`).
- Lo crítico interrumpe; lo leve no.

## Brand Commitments

- Nombre: «AlertaSilente» (el proyecto: AlertaSilente AI).
- Icono actual (`web/img/`).
- Color de marca: verde azulado `#0B5563`.
- Voz honesta y en lenguaje sencillo, sin jerga de redes o certificados.

## Evidence on Hand

- Evaluación real con ESC-50: `docs/EVALUACION.md`, `docs/evaluacion/`.
- Pruebas automáticas y registros: `docs/evidencia/`; estado de verificación en `README.md`.
- Muestras de audio en `samples/`.

**Ausencias que no se deben inventar:**
- No hay pruebas con personas sordas ni testimonios.
- No se ha probado en un teléfono real (micrófono, vibración, instalación del APK).
- No hay medición de WER de subtítulos ni de falsa aceptación/rechazo del rostro.
- La principal debilidad medida son las falsas alarmas (35,5 por hora en flujo continuo de negativos de prueba).

## Product Principles

1. Primero, que el aviso importante llegue y se entienda en un segundo.
2. Cada falso aviso resta confianza: controlar el ruido es parte de la función principal.
3. No depender de saber informática.
4. Decir qué no puede hacer; nunca presentarse como sustituto de alarmas certificadas ni afirmar más de lo medido.
5. Privacidad y funcionamiento local por defecto.

## Accessibility & Inclusion

- Nunca información solo por color ni solo por sonido.
- Iconos SVG con texto; sin emojis.
- Objetivos táctiles de al menos 48 px.
- Destello seguro (WCAG 2.3.1) y desactivable.
- Tema claro, oscuro y automático, alto contraste, letra de 0,8× a 2,0×, movimiento reducido.
- Contraste WCAG comprobado por pruebas.
- Sin validación con personas todavía (`docs/PROTOCOLO_USABILIDAD.md`).
