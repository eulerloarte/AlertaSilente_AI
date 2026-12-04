# Checklist de aceptación

Estados: **V** = verificado con evidencia · **P** = parcialmente verificado · **X** = pendiente / no cumplido (con causa).

| # | Criterio | Estado | Evidencia / causa |
|---|---|---|---|
| 1 | El código compila (`python -m compileall .`) | V | `docs/evidencia/01_compileall.log` |
| 2 | Análisis estático sin avisos | V | `02_pyflakes.log` |
| 3 | Todas las pruebas pasan (`python -m pytest -v`) | V | 218 aprobadas, 2 omitidas (dependencias opcionales) — `03_pytest_verbose.log`; la de Kotlin se ejecutó aparte: `08_paridad_kotlin.log` |
| 4 | Cobertura ≥ 85 % del código propio | V | 94 % — `04_cobertura.log` |
| 5 | 10 algoritmos × 20 puntos documentados | V | `docs/ALGORITMOS.md` (generado ejecutando el código) |
| 6 | Prueba individual por algoritmo | V | `tests/test_a1_…` a `test_a10_…`; logs `prueba_Ax.log` |
| 7 | Demostración reproducible sin hardware | V | `python backend/main.py demo-algoritmos`; logs `algoritmo_Ax.log` |
| 8 | Vínculo con módulos del curso | P | `docs/MATRIZ_CURRICULAR.md`; no hay sílabo oficial |
| 9 | Evaluación con métricas y particiones sin fuga | V | `docs/EVALUACION.md`, `docs/evaluacion/*.json` |
| 10 | WER sobre frases de referencia | P | Función WER verificada; WER real de Whisper **X** (modelo no descargable aquí) |
| 11 | Interfaz gráfica verificada | P | Modo `offscreen` con modelo simulado; no se inspeccionó en pantalla real |
| 12 | Accesibilidad implementada | V | Pruebas en `test_gui.py`; `docs/ACCESIBILIDAD.md` |
| 13 | Pruebas de accesibilidad con personas sordas | X | No realizadas; protocolo en `docs/PROTOCOLO_USABILIDAD.md` |
| 14 | Privacidad: sin audio guardado, consentimiento, borrado | V | `test_a10`, `test_a8`, `test_config_privacy_cli`, `test_gui` |
| 15 | Ejecutable de Windows | X | No se puede compilar para Windows desde Linux; scripts y workflow listos. Humo en Linux: V |
| 16 | App Android compilada / APK | X | Sin Android SDK. Estructura Gradle, manifiesto, servicio y notificaciones escritos; no compilados. Paridad del motor Kotlin: V |
| 17 | Micrófono real | X | Sin hardware de audio |
| 18 | Informe académico Capítulos I–VI con bibliografía | P | `docs/INFORME_ACADEMICO.md/.docx/.pdf`; 3 referencias parcialmente verificadas (ver nota del informe) |
| 19 | Guion de feria de 8 minutos con preguntas del jurado | V | `docs/FERIA_GUION_8_MIN.md` (cada comando de la demo se ejecutó) |
| 20 | Autoevaluación con rúbrica | V | `docs/RUBRICA_AUTOEVALUACION.md` (estimación 17,1/20, sin declarar 20/20) |
| 21 | ZIP sin temporales ni credenciales; funciona desde cero | V | Sin `__pycache__`, `data/`, `.git`, `build/`, `dist/`; búsqueda de credenciales sin hallazgos; descomprimido en entorno limpio: 217 pruebas aprobadas, 3 omitidas opcionales (`PLAN_DE_PRUEBAS.md`) |
| 22 | Rendimiento: falsas alarmas aceptables | X | 31–38 por hora en flujo continuo de ESC-50 |
| 23 | Robustez con ruido y sonidos simultáneos | X | 13 % a 0 dB; ambos sonidos en 9,5 % |
| 24 | Reglas timbre / incendio / teléfono evaluadas con datos | X | Sin clases equivalentes en ESC-50 |
