---
title: "AlertaSilente AI: sistema de percepción sonora y alertas accesibles para personas con discapacidad auditiva"
subtitle: "Informe técnico · Curso Lenguaje de Programación · Feria universitaria"
lang: es
---

> **Nota de honestidad académica.** Todas las cifras de este informe proceden de ejecuciones reales registradas en `docs/evaluacion/` y `docs/evidencia/`. Lo que no se pudo verificar (Windows, Android compilado, micrófono real, Whisper real, pruebas con personas) se declara en cada capítulo y en la sección V.6.

# Capítulo I · Planteamiento

## I.1 Problema
Una persona con discapacidad auditiva puede no percibir sonidos cotidianos que requieren atención: un timbre, golpes en la puerta, la sirena de una alarma o el llanto de un bebé. La Organización Mundial de la Salud estima que unos 430 millones de personas necesitan rehabilitación por una pérdida auditiva incapacitante y proyecta que casi 2 500 millones tendrán algún grado de pérdida auditiva en 2050 (OMS, 2026). Los teléfonos modernos incluyen funciones de reconocimiento de sonidos, pero su comportamiento no es inspeccionable ni modificable; este proyecto construye un sistema **abierto y explicable**, pensado también para aprender programación.

## I.2 Objetivo general
Desarrollar y evaluar con rigor un prototipo en Python (y un módulo en Kotlin) que detecte sonidos relevantes del entorno y los comunique mediante alertas visuales, luminosas y de vibración, con control del usuario y sin enviar audio a terceros.

## I.3 Objetivos específicos
1. Diseñar e implementar algoritmos propios (A1–A10) para validar audio, decidir, confirmar, priorizar y registrar alertas.
2. Integrar un modelo de clasificación preentrenado (YAMNet) como biblioteca y distinguir con claridad qué es propio y qué es externo.
3. Permitir sonidos personalizados con pocos ejemplos, con consentimiento y sin guardar audio.
4. Evaluar con métricas estándar y particiones sin fuga de datos, declarando las debilidades.
5. Aplicar criterios de accesibilidad y privacidad verificables.
6. Vincular el proyecto con los contenidos del curso (`docs/MATRIZ_CURRICULAR.md`).

## I.4 Justificación y alcance
Es un proyecto académico que integra conceptos del curso (entrada/salida, condicionales, bucles, funciones, listas, diccionarios, cadenas, excepciones, modularidad) en una aplicación con propósito social. **Alcance:** detección de diez categorías de sonido, notificación en pantalla/luz/celular, historial, sonidos propios y subtítulos opcionales. **Fuera de alcance:** certificación como dispositivo de seguridad, localización del sonido, reconocimiento de personas, lengua de señas.

## I.5 Limitaciones
Prototipo sin pruebas con usuarios; modelo preentrenado genérico; evaluación con un conjunto público (ESC-50) y no con una casa real; las reglas de timbre, alarma de incendio y teléfono no tienen clase equivalente en ESC-50 y no se midieron (ver II.5).

# Capítulo II · Marco teórico

## II.1 Accesibilidad
Las pautas WCAG 2.2 establecen que el contenido no debe presentar más de tres destellos por segundo (criterio 2.3.1) para reducir el riesgo de convulsiones fotosensibles (W3C, 2023); el sistema limita el destello a 1 por segundo y permite desactivarlo. Otro principio aplicado es no transmitir información solo con color: cada alerta lleva icono, texto y prioridad escrita.

## II.2 Reconocimiento de sonidos y aprendizaje por transferencia
AudioSet es un conjunto de datos con una ontología de eventos sonoros y etiquetas humanas (Gemmeke et al., 2017). YAMNet es una red preentrenada que predice 521 clases de AudioSet, basada en la arquitectura MobileNetV1 de convoluciones separables en profundidad; recibe audio mono a 16 kHz con valores entre −1 y +1 y también produce una incrustación de 1 024 dimensiones útil para aprendizaje por transferencia (TensorFlow, s. f.). En este proyecto se emplea la versión TFLite incluida en `models/yamnet.tflite` (ventanas de 15 600 muestras ≈ 0,975 s). **YAMNet no es desarrollo del proyecto**; el desarrollo propio es todo lo que lo rodea (II.6).

## II.3 Métricas
Se usan precisión, sensibilidad (recall), F1, matriz de confusión, tasa de falsas alarmas y latencia. Los intervalos de confianza de proporciones se calculan con el método de Wilson (Wilson, 1927), más fiable que la aproximación normal con muestras pequeñas. Para la transcripción se usa la tasa de error de palabras (WER), basada en la distancia de edición de Levenshtein (Levenshtein, 1965), implementada con programación dinámica. Para la usabilidad se usa la escala SUS (Brooke, 1996).

## II.4 Transcripción
Whisper es un modelo de reconocimiento de voz entrenado con supervisión débil a gran escala (Radford et al., 2023); el proyecto lo usa mediante `faster-whisper` (SYSTRAN, s. f.), de forma opcional y local.

## II.5 Conjunto de evaluación
ESC-50 contiene 2 000 clips de 5 s en 50 clases, organizados en 5 particiones (*folds*) que garantizan que los fragmentos de una misma grabación original queden en una sola partición (Piczak, 2015). Su autor advierte que algunas grabaciones ya venían preprocesadas de forma que podría depender de la clase (p. ej. limitación de banda), con posible fuga de información, por lo que los resultados deben leerse como orientativos. Licencia CC BY-NC (uso no comercial).

## II.6 Qué es propio y qué es biblioteca
| Biblioteca externa | Desarrollo propio |
|---|---|
| YAMNet/TFLite, Whisper, NumPy, SQLite, PySide6 | A1 validación · A2 características · A3 agregación de sub-fragmentos · A4 umbral con sensibilidad · A5 consenso k-de-n · A6 prioridad y generación de alertas · A7 enfriamiento · A8 clasificador de sonidos propios · A9 segmentación y WER · A10 registro/búsqueda/estadísticas |

# Capítulo III · Diseño

## III.1 Arquitectura
![Arquitectura del sistema](img/fig_arquitectura.png)

El flujo es: captura (micrófono o archivo) → validación (A1) → ventanas de 2 s cada 0,5 s → YAMNet (A3) → motor de alertas (A4→A5→A7→A6) → notificadores y base de datos. La arquitectura separa la lógica de decisión (`alert_engine.py`, sin dependencias de hardware) de la captura y la interfaz, con inyección de dependencias (modelo, reloj, entrada/salida), lo que permite probar sin micrófono y reutilizar la lógica en Kotlin.

## III.2 Decisiones de diseño justificadas
- **Consenso k-de-n (2 de 3) en lugar de «consecutivas»**: en la ablación (partición de prueba) el F1 macro fue 79,8 % frente a 77,0 % con 2 consecutivas y 74,5 % con 3 de 5; sin consenso fue 78,9 % con más falsas alarmas (4,8 % vs 3,9 %). Las diferencias son pequeñas y no concluyentes.
- **Prioridad crítica = 1 detección**: un posible incendio no debe esperar confirmación.
- **Reloj inyectable**: el enfriamiento usa el tiempo del audio al procesar archivos (el original usaba reloj de pared y colapsaba 30 s de audio en un aviso).
- **Máximo en vez de media** al agregar sub-fragmentos: los sonidos breves no se diluyen.
- **Clasificador propio con NumPy** (softmax y centroides) en lugar de dependencia obligatoria, validación cruzada agrupada y almacenamiento `.npz` sin *pickle*.
- **Umbrales por defecto conservados**: calibrarlos por clase con ESC-50 dio F1 de 81,5 ± 3,1 % frente a 79,2 ± 3,7 % (dejar un fold fuera), diferencia menor que una desviación estándar.

## III.3 Parámetros por defecto
| Categoría | Prioridad | Confianza mínima | Enfriamiento (s) |
|---|---|---|---|
| Alarma de incendio | Crítica | 0,30 | 5 |
| Sirena | Alta | 0,40 | 6 |
| Llanto de bebé | Alta | 0,40 | 10 |
| Vidrio roto | Alta | 0,25 | 10 |
| Alarma / despertador | Alta | 0,40 | 8 |
| Timbre | Normal | 0,35 | 8 |
| Golpes en la puerta | Normal | 0,35 | 8 |
| Teléfono | Normal | 0,40 | 8 |
| Bocina de auto | Normal | 0,40 | 8 |
| Ladrido | Baja | 0,50 | 15 |

Sensibilidad 0,5: umbral = confianza mínima + (0,5 − sensibilidad) × 0,4, limitado a [0,05, 0,95].

## III.4 Privacidad por diseño
No se almacena audio; el historial guarda metadatos con retención configurable; los sonidos propios guardan solo números y exigen consentimiento; los avisos externos van únicamente a la dirección que configure la persona.

# Capítulo IV · Implementación

## IV.1 Estructura
Paquete `alertasilente/` con 24 módulos de una responsabilidad cada uno, interfaz en `gui/main_window.py`, punto de entrada `main.py` con 14 comandos, módulo Android en `android/`, empaquetado en `packaging/`. Los diez algoritmos, con pseudocódigo, diagramas de flujo, complejidad y ejemplos manuales, están en `docs/ALGORITMOS.md`; el vínculo con los módulos del curso en `docs/MATRIZ_CURRICULAR.md`.

## IV.2 Errores del proyecto original corregidos
Se auditó el código recibido y se corrigieron, entre otros: duplicación del fondo al entrenar dos veces los sonidos propios; guardado con `joblib` (*pickle*, ejecuta código al cargar); cooldown con reloj de pared al procesar archivos; confirmación que exigía ventanas estrictamente consecutivas; coincidencia de voz TTS por subcadena; la simulación tocaba el motor en vivo. Detalle en `docs/INFORME_CAMBIOS.md`.

## IV.3 Android
El módulo Kotlin contiene un servicio en primer plano con tipo `microphone`, notificaciones con visibilidad pública en pantalla bloqueada, vibración por prioridad y una réplica del motor de alertas. **No se compiló un APK** (no hay Android SDK en el entorno). Lo verificado es la paridad lógica: 855 pasos de decisión producen resultados idénticos en Python y Kotlin (compilado con `kotlinc` 2.0.21).

## IV.4 Empaquetado
Se entregan `packaging/AlertaSilente.spec`, `packaging/build_windows.bat` y un flujo de GitHub Actions. **No se compiló un .exe de Windows.** Sí se construyó y probó (`doctor`, demo A5) una versión de humo para Linux con PyInstaller.

# Capítulo V · Pruebas y resultados

## V.1 Pruebas automatizadas
220 pruebas (218 aprobadas, 2 omitidas por dependencia opcional; una de ellas, la de paridad Kotlin, se ejecutó aparte con `kotlinc` y aprobó). Cobertura del código propio: 94 % (2 704 líneas). Entorno: Python 3.13.16, Linux, 2 CPU. Evidencia en `docs/evidencia/`.

## V.2 Protocolo de evaluación
Desarrollo = folds 1–3 (1 200 clips); prueba = folds 4–5 (800 clips), nunca usada para calibrar. Positivos: 112 clips de 7 categorías evaluables; negativos: 688. La decisión por clip aplica la misma regla que el motor (umbral + consenso 2-de-3), y se verificó contra el motor real (120/120 coincidencias).

## V.3 Resultados (partición de prueba, umbrales por defecto)
| Indicador | Valor |
|---|---|
| Eventos detectados | 82,1 % (92/112; IC95 % 74,0–88,1 %) |
| Falsas alarmas en clips negativos | 3,9 % (27/688) |
| Precisión / sensibilidad / F1 macro | 78,9 % / 84,8 % / 79,8 % |
| Latencia por ventana (3 inferencias) | media 8,0 ms; p95 10,3 ms |
| Falsas alarmas por hora (flujo continuo) | 37,7 (partición de prueba); 31,0 (todos los folds) |

![Sensibilidad por categoría](img/fig_por_clase.png)

Las categorías con peor desempeño son bocina de auto (50 % de sensibilidad) y golpes en la puerta (75 %). Con ~16 clips por clase los intervalos son amplios y las diferencias entre clases no son concluyentes. La exactitud global de clasificación (94,8 %) **no** se usa como indicador principal porque está dominada por los clips negativos.

![Compromiso sensibilidad / falsas alarmas](img/fig_sensibilidad.png)

![Robustez](img/fig_robustez.png)

## V.4 Discusión
El sistema detecta la mayoría de los eventos de prueba con baja latencia en una CPU modesta, pero **genera demasiadas falsas alarmas en flujo continuo** (31–38 por hora) y es frágil ante ruido (13 % de detección a 0 dB de relación señal/ruido) y ante sonidos simultáneos (ambos detectados solo en el 9,5 % de 63 pares). El mecanismo de consenso reduce las falsas alarmas de 4,8 % a 3,9 % a costa de 1,8 puntos de sensibilidad. Subir la sensibilidad de 0,5 a 1,0 aumenta la detección de 82 % a 88 % pero casi triplica las falsas alarmas (de 37,7 a 101,5 por hora), por lo que se deja el control a la persona. Estos resultados provienen de clips de ESC-50 concatenados; no representan necesariamente una casa real, ni mejor ni peor, y esto **no se midió**.

## V.5 Sonidos propios
Con 8 ejemplos propios + 8 de fondo + 100 clips de fondo genérico, la validación cruzada agrupada dio 89 % de exactitud y 82 % de exactitud balanceada (clasificador softmax) frente a 86 % y 74 % con centroides; 4 de 4 clips nunca vistos fueron correctos con softmax y 3 de 4 con centroides. Es una muestra muy pequeña: sirve como demostración, no como garantía.

## V.6 Lo que no se verificó
Ejecutable de Windows; APK de Android; micrófono, altavoz, vibración y TTS reales; WER real de Whisper (solo se verificó la función WER; las hipótesis de la demostración están escritas a mano y rotuladas); reglas de timbre/incendio/teléfono; pruebas en casa real; pruebas con personas sordas (el protocolo está en `docs/PROTOCOLO_USABILIDAD.md`).

# Capítulo VI · Conclusiones y recomendaciones

## VI.1 Conclusiones
1. Se implementaron y documentaron diez algoritmos propios que integran los contenidos del curso, cada uno con prueba automatizada individual y demostración reproducible sin hardware.
2. El sistema logra 82 % de detección con 8 ms de latencia sobre ESC-50 (partición de prueba), pero con una tasa de falsas alarmas continua alta; no debe presentarse como infalible ni como dispositivo de seguridad.
3. Se corrigieron defectos reales del proyecto original (seguridad de serialización, tiempo, concurrencia, confirmación), elevando la cobertura de pruebas del 62 % al 94 %.
4. La accesibilidad y la privacidad están implementadas y verificadas por pruebas automáticas, pero **no validadas con usuarios**.

## VI.2 Recomendaciones y trabajo futuro
Reducir las falsas alarmas (calibración con ruido de la propia casa, filtros por energía, umbrales adaptativos); evaluar con grabaciones reales de timbre, teléfono y alarma de incendio; ajustar o complementar el modelo con datos locales; medir el WER real de Whisper; ejecutar el protocolo de usabilidad con voluntarios; compilar y probar Android y Windows en equipos reales.

# Bibliografía

Verificada el 22 de octubre de 2026 mediante consulta a las páginas indicadas.

- Brooke, J. (1996). SUS: A "quick and dirty" usability scale. En P. W. Jordan et al. (Eds.), *Usability Evaluation in Industry* (pp. 189–194). Taylor & Francis.
- Gemmeke, J. F., Ellis, D. P. W., Freedman, D., Jansen, A., Lawrence, W., Moore, R. C., Plakal, M., & Ritter, M. (2017). Audio Set: An ontology and human-labeled dataset for audio events. *Proc. IEEE ICASSP 2017*, Nueva Orleans. https://research.google/pubs/audio-set-an-ontology-and-human-labeled-dataset-for-audio-events/
- Levenshtein, V. I. (1965). Binary codes capable of correcting deletions, insertions, and reversals. *Doklady Akademii Nauk SSSR, 163*(4), 845–848. (Traducción al inglés en *Soviet Physics Doklady*, 1966.) https://m.mathnet.ru/eng/dan31411
- Organización Mundial de la Salud. (2026, 3 de marzo). *Deafness and hearing loss* [Hoja informativa]. https://www.who.int/news-room/fact-sheets/detail/deafness-and-hearing-loss
- Piczak, K. J. (2015). ESC: Dataset for Environmental Sound Classification. *Proceedings of the 23rd ACM International Conference on Multimedia*, Brisbane, pp. 1015–1018. https://doi.org/10.1145/2733373.2806390 — repositorio: https://github.com/karolpiczak/ESC-50
- Radford, A., Kim, J. W., Xu, T., Brockman, G., McLeavey, C., & Sutskever, I. (2023). Robust speech recognition via large-scale weak supervision. *Proceedings of the 40th International Conference on Machine Learning (PMLR 202)*. https://proceedings.mlr.press/v202/radford23a.html (arXiv:2212.04356)
- SYSTRAN. (s. f.). *faster-whisper* [Software]. https://github.com/SYSTRAN/faster-whisper
- TensorFlow. (s. f.). *Transfer learning with YAMNet for environmental sound classification* [Tutorial]. https://www.tensorflow.org/tutorials/audio/transfer_learning_audio
- W3C. (2023). *Understanding Success Criterion 2.3.1: Three Flashes or Below Threshold* (WCAG 2.2). https://www.w3.org/WAI/WCAG22/Understanding/three-flashes-or-below-threshold.html
- Wilson, E. B. (1927). Probable inference, the law of succession, and statistical inference. *Journal of the American Statistical Association, 22*(158), 209–212.

*Nota sobre verificación:* los datos bibliográficos de Brooke (1996), Wilson (1927) y la traducción inglesa de Levenshtein se confirmaron parcialmente (existencia de la obra en las fuentes consultadas); páginas y números de volumen de esas tres referencias deben cotejarse con el ejemplar antes de entregar el informe.
