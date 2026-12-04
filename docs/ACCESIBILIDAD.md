# Accesibilidad · AlertaSilente AI

Este documento separa lo que **está implementado y probado automáticamente** de lo que **requiere validación con personas** (que NO se ha hecho).

## 1. Qué está implementado (y la prueba que lo verifica)

| Criterio | Implementación | Prueba automatizada |
|---|---|---|
| Nunca solo color | Cada alerta muestra ICONO + TÍTULO + prioridad escrita («Crítica», «Alta»…) + mensaje + confianza en texto | `tests/test_gui.py::test_simulated_alert_shows_icon_text_and_priority_not_only_color` (icono SVG + texto + barras) |
| Estado del micrófono siempre visible | Tarjeta fija en la barra lateral «Micrófono activo / apagado» con icono y texto; refresco periódico | `test_mic_state_always_visible_and_off_button` |
| Apagado fácil | Botón grande «Apagar micrófono» y atajo **Ctrl+Mayús+M**; iniciar/detener con **Ctrl+M** | misma prueba |
| Tamaño de letra ajustable | Deslizador 0,8× – 2,0× que escala la tarjeta de alerta | `test_high_contrast_and_font_scale_applied` |
| Alto contraste | Casilla en Preferencias (fondo negro, texto amarillo, bordes blancos gruesos); además tema claro, oscuro o automático | misma prueba |
| Luz en pantalla sin riesgo | Destello controlable; ≤ 1 destello/s, limitado a 3–5 ciclos (WCAG 2.3.1: < 3 destellos por segundo) | `test_flash_respects_setting_and_rate` |
| Vibración controlable | Casilla; la vibración se envía al celular mediante un tema ntfy (requiere app ntfy + internet); la pantalla dice si está activa, desactivada o sin configurar | `test_simulated_alert...`, `tests/test_adapters.py` |
| Errores comprensibles | Banner en español, sin cuadros modales que bloqueen; los botones se desmarcan | `test_errors_show_banner_without_blocking_and_uncheck_buttons` |
| Lectores de pantalla | Todos los controles tienen `accessibleName` (monitoreo, historial, sensibilidad, etc.) | `test_pages_navigation_and_accessible_names` |
| Teclado | Navegación por barra lateral (Ctrl+1 a Ctrl+7); atajos arriba; las 10 simulaciones son botones | `test_all_ten_simulation_buttons_work` |
| Subtítulos + respuesta rápida | Página «Subtítulos» con frases rápidas y voz sintética | `test_speak_button_sends_text_to_tts` |
| Dictado de usuario y contraseña | Botón de micrófono en cada campo (escritorio, celular y consola); símbolos y números por voz; aviso antes de dictar contraseñas; la contraseña dictada no se muestra | `tests/test_a12_dictation.py`, `test_login_dictation_fills_user_and_password_after_warning` |
| Sin emojis | Todos los símbolos son iconos SVG con texto asociado; ninguna información depende de un símbolo | `tests/test_web_assets.py::test_no_emojis_in_source_files`, `test_no_emojis_in_visible_text` |
| Móvil | Objetivos táctiles grandes, barra inferior, sin desbordes a 390 px, `prefers-color-scheme`, `prefers-reduced-motion`, vibración con patrones por prioridad | `tests/test_e2e_web.py` |
| Criticidad | Las alertas críticas (incendio) avisan con 1 sola detección; las demás con confirmación | `tests/test_a6_priority_alerts.py` |

## 2. Privacidad por diseño

- **No se guarda audio.** El historial guarda solo metadatos (categoría, hora, confianza, prioridad, repeticiones); no existe columna de audio (`tests/test_a10_database.py`).
- **Sonidos propios:** se guardan solo 521 números por fragmento (características), nunca la grabación; requiere **consentimiento explícito** (casilla / `--consent`) y se puede borrar por sonido o todo (`tests/test_a8_custom_sounds.py`, `test_wipe_data_button`).
- **Sin internet para detectar:** YAMNet y el motor corren en el equipo. Funciones opcionales que sí usan red: aviso al celular (ntfy) y foco por HTTP, solo hacia las direcciones que la persona escribe (`is_safe_webhook` acepta solo http/https); y la descarga inicial del modelo Whisper. **Aviso:** al usar un servidor ntfy público, el título y mensaje de la alerta («Timbre») viajan a ese servidor; para evitarlo se puede alojar uno propio o no configurarlo.
- **Retención configurable** (por defecto 30 días; 0 = no guardar historial); botón «Borrar todos mis datos» (`wipe_all`).
- Modelos propios guardados en `.npz` sin pickle (cargar un archivo no ejecuta código).

## 3. Lo que NO garantiza (honestidad)

- **No es infalible ni un dispositivo de seguridad certificado.** No debe ser el único medio para avisar de incendios, humo o monóxido de carbono. Evaluación: detecta ≈ 82 % de los eventos de prueba y emite 31–38 falsas alarmas por hora en flujo continuo (ver `docs/EVALUACION.md`).
- Con ruido fuerte (0 dB de relación señal/ruido) detecta ≈ 13 %; con dos sonidos simultáneos detecta ambos solo en ≈ 10 % de los casos.
- No estima dirección ni distancia del sonido.
- La vibración en el celular depende de la app ntfy, de internet y del permiso de notificaciones; no es instantánea garantizada.
- Los subtítulos de Whisper no se pudieron medir (WER real pendiente).

## 4. Pruebas con personas: estado

**No se realizaron pruebas con personas sordas o con hipoacusia** (ni con ningún voluntario). Lo anterior se verificó con pruebas automáticas y revisión de código.
El procedimiento para hacerlo con consentimiento y ética está en `docs/PROTOCOLO_USABILIDAD.md`; hasta que se ejecute, cualquier afirmación sobre «validado por usuarios sordos» sería falsa y no debe hacerse en la feria.

## 5. Android

El módulo `android/` define: servicio en primer plano con notificación persistente y estado del micrófono, dos canales de notificación (alertas y servicio), notificaciones con visibilidad pública en la pantalla bloqueada, vibración con patrón distinto por prioridad (`Priority.vibration`), permisos `RECORD_AUDIO`, `POST_NOTIFICATIONS`, `FOREGROUND_SERVICE_MICROPHONE`. **No se pudo compilar ni instalar un APK** (el entorno no tiene Android SDK); solo se verificó que la lógica de alertas en Kotlin produce los mismos resultados que Python (vectores dorados, 3 pruebas con `kotlinc`). Ver `android/README.md`.

## 6. Mejoras futuras recomendadas

Pruebas de usabilidad con voluntarios (protocolo), TalkBack en Android, perfiles de vibración por categoría con patrones distintos, calibración de ambiente (medir el ruido de fondo y avisar si es excesivo), alerta de «micrófono sin señal» más proactiva.
