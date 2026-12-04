# Autoevaluación con la rúbrica de 20 puntos (antes y después)

> **No es una nota oficial ni una promesa de 20/20.** Es una estimación del autor del proyecto, justificada con evidencia verificable. La calificación real depende del docente y de su rúbrica. «Antes» = proyecto recibido (commit `c36b3b5`, medido); «Después» = esta entrega.

Mediciones comparables (reproducibles): línea base 31 pruebas aprobadas y 1 omitida, cobertura 62 % (1 223 líneas); entrega: 218 aprobadas y 2 omitidas, cobertura 94 % (2 704 líneas).

| Criterio | Máx. | Antes | Después | Evidencia del cambio | Qué falta para el máximo |
|---|---|---|---|---|---|
| Relevancia del problema | 2 | 1,5 | 1,8 | Cifra OMS verificada, objetivo y alcance explícitos (`INFORME_ACADEMICO`) | Entrevista o validación con personas sordas |
| Arquitectura y calidad de código | 3 | 1,8 | 2,6 | 24 módulos, inyección de dependencias, reloj inyectable, `RLock`, análisis estático limpio (`pyflakes`), configuración validada | Distribución real (.exe/.apk) probada |
| Algoritmos y lenguaje de programación | 4 | 2,0 | 3,5 | 10 algoritmos propios con 20 puntos cada uno (`ALGORITMOS.md`), matriz curricular, clasificador propio con NumPy, WER propio | Sílabo oficial para alinear la matriz; WER real de Whisper |
| Funcionalidad | 4 | 2,8 | 3,2 | GUI accesible, CLI de 14 comandos, demo sin hardware, motor Kotlin con paridad. Restan: falsas alarmas 31–38/h, ruido, sonidos simultáneos | Micrófono real, Android y Windows probados; menos falsas alarmas |
| Pruebas | 3 | 1,5 | 2,6 | 220 pruebas, una por algoritmo, integración, GUI, paridad, evaluación con partición sin fuga, cobertura 94 % | Pruebas en hardware real y en casa real |
| Accesibilidad, seguridad y privacidad | 2 | 1,0 | 1,6 | Icono + texto + prioridad, tamaños, contraste, destello seguro, micrófono visible, consentimiento, sin audio guardado, `.npz` sin pickle, URLs validadas | Pruebas con usuarios (protocolo listo, no ejecutado) |
| Documentación | 2 | 1,0 | 1,8 | README real, ALGORITMOS, EVALUACION, informe I–VI, plan de pruebas con logs, guion de feria, bibliografía verificada | Completar referencias parcialmente verificadas (ver informe) |
| **Total** | **20** | **11,6** | **17,1** | | |

## Por qué no se declara 20/20
1. No se compiló el .exe de Windows ni el APK de Android (entorno Linux sin SDK).
2. Sin pruebas con micrófono real, con Whisper real ni con personas sordas.
3. Rendimiento del modelo con limitaciones medidas (82 % de detección, 31–38 falsas alarmas/hora, mala robustez al ruido).
4. La matriz curricular se basa en un temario típico, no en el sílabo oficial.

Cada punto de esta lista está en `docs/CHECKLIST_ACEPTACION.md` con su estado.
