# Matriz curricular · vínculo con los módulos del curso «Lenguaje de Programación»

> **Aviso:** no se dispone del sílabo oficial; los nueve módulos siguen el temario habitual de un primer curso (E/S, variables y operadores, condicionales, bucles, funciones,
> listas y tuplas, diccionarios, cadenas y excepciones, programación modular). Si tu sílabo difiere, la columna «Dónde» permite reubicar cada ejemplo.
> Solo se listan conceptos **realmente presentes** en el código; lo que no se usa está en la sección final.

| # | Módulo | Concepto | Dónde (archivo · función) | Algoritmo |
|---|---|---|---|---|
| 1 | Entrada/salida y validación | `input()` con validación en bucle y reintento; `print()` con formato | `alertasilente/cli_config.py` · `ask_float`, `ask_int`, `ask_yes_no`, `ask_choice`, `configure_settings` (menú interactivo: `python backend/main.py config`) | A4 |
| 1 | E/S | Entrada desde argumentos y salida formateada | `main.py` · `build_parser`, `cmd_wer`, `cmd_history` | A9, A10 |
| 2 | Variables y operadores | Aritméticos y de comparación: `m + (0.5 - s) * 0.4`, `20*log10(rms)`, `n / sample_rate`, `>=` | `config.py` · `Settings.threshold_for`; `audio_io.py` · `rms_dbfs`; `audio_validation.py` | A1, A4 |
| 2 | Operadores | Lógicos `and/or/not`, `min`/`max` para recortar | `alert_engine.py` · `is_hit`, `required_hits`; `config.py` | A4, A6 |
| 3 | Condicionales | Cascada `if/elif/else` de validación | `audio_validation.py` · `validate_waveform` | A1 |
| 3 | Condicionales | Decisión umbral → consenso → enfriamiento (varias condiciones anidadas) | `alert_engine.py` · `AlertEngine._process` | A4–A7 |
| 4 | Bucles | `for` con `range` y paso (ventanas deslizantes); `while` con condición de parada | `audio_io.py` · `sliding_windows`, `windows_from_queue`; `wer.py` (`while i > 0 or j > 0` en el retroceso); `demo_algorithms.py` (`while t < 20.0`) | A1, A7, A9 |
| 4 | Bucles | Bucles anidados (tabla de programación dinámica) | `wer.py` · `edit_operations` | A9 |
| 5 | Funciones | Funciones puras con parámetros por defecto y valor de retorno; funciones como argumento (`key=lambda`, `input_fn`) | `features.py`; `alert_engine.py` · `sort_alerts`; `cli_config.py` | A2, A6 |
| 5 | Funciones | Generadores (`yield`) | `audio_io.py` · `sliding_windows` | A1 |
| 6 | Listas y tuplas | Listas de alertas, tuplas inmutables (`errors`, `warnings`, `DEFAULT_BANDS`), `deque` de historial | `audio_validation.py`; `features.py`; `alert_engine.py` · `TemporalConsensus` | A1, A2, A5 |
| 7 | Diccionarios | `dict` de reglas, de última alerta (`_last`) y de contadores de suprimidos | `config.py` · `DEFAULT_RULES`; `alert_engine.py` · `CooldownGate` | A6, A7 |
| 8 | Cadenas | Normalización: minúsculas, quitar tildes (Unicode NFD), expresiones regulares | `wer.py` · `normalize_text` | A9 |
| 8 | Cadenas | `f-strings` con formato numérico en mensajes | `demo_algorithms.py`, `main.py` | todos |
| 8 | Excepciones | Excepciones propias (`AudioValidationError`, `ConsentRequired`), `try/except` con degradación segura | `audio_validation.py`; `privacy.py`; `pipeline.py`; `main.py` · `main` | A1, A8 |
| 9 | Programación modular | Paquete `alertasilente/` con módulos de una sola responsabilidad (24 módulos más la interfaz); importaciones perezosas; punto de entrada `main.py` | todo el proyecto | — |
| + | POO | Clases abstractas (`AudioModel`, `Notifier`), herencia, polimorfismo, `dataclass`, `IntEnum` | `classifier.py`; `notifiers.py`; `models.py` | A3, A6 |
| + | Archivos | JSON (ajustes), CSV/JSON (exportación), WAV, `.npz` para el modelo propio | `config.py`; `database.py`; `custom_sounds.py` | A8, A10 |
| + | Bases de datos | SQLite, consultas parametrizadas, índices, `GROUP BY` | `database.py` | A10 |
| + | Bibliotecas externas | NumPy (arreglos, FFT, álgebra), TFLite, SoundFile | `features.py`, `classifier.py` | A2, A3 |
| + | Concurrencia | Hilos, `queue.Queue`, `threading.Event`, `RLock` | `audio_io.py`, `app.py`, `alert_engine.py` | A1, A6 |
| + | GUI | PySide6: señales/slots, temporizador, bucle de eventos | `gui/main_window.py` | — |
| + | Aprendizaje automático | Regresión logística propia (descenso del gradiente), validación cruzada agrupada | `custom_sounds.py` | A8 |
| + | Pruebas | pytest, dobles de prueba, reloj inyectado | `tests/` (218 pruebas) | todos |
| + | Otro lenguaje | Kotlin: reimplementación del motor de alertas con paridad verificada | `android/` | A4–A7 |

## Cómo se explica en el examen oral (ejemplos de preguntas del módulo)

- *Módulo 1:* «¿Qué pasa si escribo `abc` donde se pide un número?» → `ask_float` captura `ValueError`, muestra el rango válido y vuelve a preguntar (probado en `tests/test_config_privacy_cli.py`).
- *Módulo 3:* «Muéstrame los condicionales de A1» → `validate_waveform` encadena unas diez condiciones `if`.
- *Módulo 4:* «¿Dónde hay un `while`?» → retroceso del WER y la simulación de 20 s de A7.
- *Módulo 7:* «¿Por qué un diccionario en el enfriamiento?» → búsqueda y actualización O(1) por categoría.

## Lo que NO está en el proyecto (no se inventa)

Recursión explícita (se usan bucles), programación lógica o funcional pura, herencia múltiple, expresiones lambda avanzadas (solo `key=lambda`), sockets / red, ni asincronía `async/await`.
