# Plan de pruebas y evidencia

Resultados reales de la última ejecución en `docs/evidencia/` (los genera `python scripts/collect_evidence.py`; ahí constan fecha, Python, SO, dependencias, comando y salida sin editar).

## 1. Niveles de prueba (218 aprobadas + 2 omitidas con el entorno estándar; 220 pruebas en total)

| Nivel | Qué verifica | Archivos | Nº |
|---|---|---|---|
| Unitarias por algoritmo | Cada algoritmo A1–A10 aislado, con casos límite y entradas inválidas | `tests/test_a1_…` a `test_a10_…` | 101 |
| Unitarias de soporte | Configuración/validación, privacidad, CLI interactiva (módulo 1), motor, adaptadores, evaluación, registros | `test_config_privacy_cli`, `test_alert_engine`, `test_adapters`, `test_evaluation`, `test_logging_setup` | 60 |
| Integración | Tubería audio→modelo→motor→notificadores→SQLite, comandos de `main.py`, demos de A1–A10 | `test_pipeline_integration`, `test_main_cli`, `test_demo_algorithms` | 31 |
| Funcional **simulado** | GUI PySide6 en modo `offscreen` con modelo simulado (señales entre hilos, accesibilidad, ajustes, historial, sonidos propios, cierre limpio) | `test_gui` | 18 |
| Funcional con **modelo real** | YAMNet TFLite real sobre clips reales de ESC-50 (golpe, sirena, bebé…) y sonido propio con validación | `test_real_model` | 7 |
| Paridad multiplataforma | El motor de Kotlin compilado con `kotlinc` da las mismas 855 decisiones que Python | `test_golden_vectors` | 3 |

### Qué es real y qué es simulado (declarado)
- **Real:** modelo YAMNet, archivos WAV de ESC-50, SQLite, hilos, la interfaz (renderizada sin pantalla), el compilador de Kotlin.
- **Simulado / doble de prueba:** micrófono (`sounddevice` no disponible), altavoz/TTS, Whisper, vibración ntfy (se prueba la petición con un servidor falso), reloj (virtual).
- **Nunca probado en este entorno:** micrófono físico, Android, Windows, personas.

### Pruebas omitidas (2) y por qué
- `test_a3_classifier.py:88` — prueba del adaptador alternativo TensorFlow Hub; requiere TensorFlow (no instalado, el flujo normal usa TFLite).
- `test_golden_vectors.py::test_kotlin_engine_matches_python` se omite si no hay `kotlinc` en el PATH; **sí se ejecutó** con `kotlinc 2.0.21` (3 de 3 aprobadas, `docs/evidencia/08_paridad_kotlin.log`).

### Verificación desde cero (ZIP final)
El ZIP se descomprimió en una carpeta vacía y se creó un entorno virtual nuevo con `pip install -r requirements-core.txt PySide6` (22 de octubre de 2026, Python 3.13.16, Linux): `compileall` sin errores, `python backend/main.py doctor` → «Todo lo obligatorio está listo», `python -m pytest` → **217 aprobadas, 3 omitidas** (TensorFlow, scikit-learn y kotlinc, todas opcionales), `demo-algoritmos` correcto.

## 2. Cobertura
`python -m pytest --cov=alertasilente --cov-report=term-missing` → **94 %** del código propio (2 704 líneas; objetivo ≥ 85 %), núcleo (motor, validación, características, base de datos, WER, sonidos propios) ≥ 95 %. Líneas sin cubrir: ramas que dependen de hardware (micrófono, TTS del sistema). Ver `docs/evidencia/04_cobertura.log`.

## 3. Pruebas de mutación manual del motor
Se verificó que las pruebas de paridad Python↔Kotlin detectan cambios deliberados en el umbral, el consenso y el enfriamiento (si se altera una constante, falla `test_kotlin_engine_matches_python`).

## 4. Evaluación del modelo
Ver `docs/EVALUACION.md` (matriz de confusión, precisión, recall, F1, falsos positivos/negativos, latencia, falsas alarmas por hora, particiones sin fuga).

## 5. Comandos
```bash
python -m compileall -q .
python -m pytest -v
python -m pytest --cov=alertasilente --cov-report=term-missing
python -m pytest tests/test_a5_consensus.py -v          # un algoritmo
python backend/main.py demo-algoritmos --algoritmo todos         # demo sin hardware
python scripts/collect_evidence.py                       # todo + guarda logs
```

## 6. Subtítulos (WER)
- Implementado y verificado: la **función WER** (`tests/test_a9_segmentation_wer.py`).
- **Pendiente:** WER real de Whisper con 10+ frases grabadas por personas, con `tiny/base/small`. Ver `python backend/main.py wer "referencia" "reconocida"`.

## 7. Usabilidad
Ver `docs/PROTOCOLO_USABILIDAD.md` (pendiente de ejecutar; no hay datos con personas).

## 8. Limitaciones a declarar
Modelo preentrenado genérico; rendimiento variable según micrófono y ruido; no es un dispositivo de seguridad certificado; ntfy requiere internet; Whisper `base` puede fallar con ruido o acentos.
