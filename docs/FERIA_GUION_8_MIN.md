# Presentación de feria · 8 minutos · AlertaSilente AI

## 1. Distribución del tiempo
| Min | Bloque | Diapositiva |
|---|---|---|
| 0:00–0:45 | Problema y propósito | 1–2 |
| 0:45–1:45 | Qué desarrollamos nosotros y qué es biblioteca | 3 |
| 1:45–3:15 | Algoritmos A4–A7: de un número a una alerta (el corazón) | 4–5 |
| 3:15–5:15 | **Demo en vivo** | 6 |
| 5:15–6:30 | Resultados reales y debilidades | 7 |
| 6:30–7:15 | Accesibilidad, privacidad y lo que NO está verificado | 8 |
| 7:15–8:00 | Cierre y trabajo futuro | 9 |

## 2. Estructura de diapositivas (9)
1. **Título + advertencia:** «Herramienta complementaria, no reemplaza alarmas certificadas».
2. **Problema:** 430 millones de personas necesitan rehabilitación por pérdida auditiva incapacitante (OMS, 2026). Un timbre o un llanto pueden pasar inadvertidos.
3. **Arquitectura** (`docs/img/fig_arquitectura.png`): resaltar en colores qué es biblioteca (YAMNet, Whisper) y qué es propio (A1–A10).
4. **De la confianza a la alerta:** diagrama de A4→A5→A7→A6 (`docs/img/flujo_A6.png`) con el ejemplo del timbre (`demo-algoritmos --algoritmo A6`).
5. **Por qué cada paso:** umbral con sensibilidad (A4), consenso 2-de-3 (A5), enfriamiento de 8 s: 3 avisos en lugar de 40 (A7).
6. **Demo** (ver §3).
7. **Resultados:** 82,1 % de eventos detectados, 8 ms de latencia; gráfico de compromiso sensibilidad/falsas alarmas (`fig_sensibilidad.png`). **Mostrar la debilidad:** 31–38 falsas alarmas por hora.
8. **Accesibilidad y privacidad:** icono + texto + prioridad, tamaños, vibración, micrófono visible, sin audio guardado. **Estado de verificación:** lo no probado.
9. **Cierre:** próximos pasos (falsas alarmas, pruebas con usuarios, Android/Windows reales).

## 3. Demo en vivo (2 min) — ningún paso requiere micrófono
Preparación (antes de la feria): `python backend/main.py doctor` debe decir «Todo lo obligatorio está listo».

1. `python backend/main.py demo-algoritmos --algoritmo A7` → «3 avisos en lugar de 40 detecciones» (explica el enfriamiento).
2. `python backend/main.py gui --simulate` → en **Inicio** pulsar **Timbre** y luego **Alarma de incendio**: mostrar icono + texto + prioridad, destello y «Era ese sonido / Falsa alarma». En **Ajustes** elegir el perfil «De noche» y subir la letra y el alto contraste.
   Después, con un segundo equipo: **Salas → Crear sala rápida**, unirse con el código de 4 números, pulsar **Quiero hablar** y responder con **Decirlo en voz alta**.
3. `python backend/main.py monitor --file backend/samples/esc50_mini/audio/4-182034-A-30.wav` → golpes en la puerta detectados con el **modelo real** sobre un clip real.
4. Si hay tiempo: `python backend/main.py wer "hay alguien en la puerta" "hay alguien en la fuerte"` → WER 20 % (S=1).

### Demo de respaldo (si falla la interfaz gráfica o el proyector)
`python backend/main.py demo-algoritmos --algoritmo todos > demo.txt` ya generado antes (guárdalo impreso y en el USB), o mostrar `docs/ALGORITMOS.md`, que incluye la salida real de cada demo. Si Python falla: diapositivas de capturas hechas antes del evento **con tu propia ejecución** (no se incluyen capturas en este paquete porque no se pueden generar aquí).

## 4. Guion (≈ 1 050 palabras habladas)
**[Problema, 45 s]** «Si no oyes, un timbre, la sirena de una alarma o un bebé llorando pueden pasar sin que lo notes. Construimos AlertaSilente AI: escucha el ambiente en el computador y avisa con pantalla, luz y vibración en el celular. Es una herramienta complementaria, no un dispositivo de seguridad.»

**[Propio vs biblioteca, 1 min]** «Usamos YAMNet, una red neuronal de Google, como biblioteca: nos da 521 puntajes de sonidos cada vez. Eso no lo hicimos nosotros. Lo que desarrollamos son diez algoritmos alrededor: validar el audio, extraer características, agregar la clasificación, decidir con umbrales, confirmar en el tiempo, priorizar, evitar duplicados, aprender sonidos propios, segmentar frases y medir errores de transcripción, y registrar el historial. Cada uno tiene su prueba y su demostración.»

**[Algoritmos, 1,5 min]** «Un puntaje no es una alerta. Primero el umbral: la confianza mínima cambia con la sensibilidad que elige la persona. Segundo, el consenso: exigimos dos aciertos en las últimas tres ventanas, para que un ruido aislado no avise. Tercero, el enfriamiento: un timbre largo genera 40 detecciones en 20 segundos pero solo 3 avisos. Y la prioridad: un incendio avisa con una sola detección y siempre sale primero. Todo eso es Python con listas, diccionarios, condicionales y bucles del curso; el motor está en `alert_engine.py` y lo reescribimos en Kotlin con las mismas decisiones verificadas.»

**[Demo, 2 min]** Seguir §3. Decir en voz alta qué se ve: «Fíjense que no depende del color: tiene icono, texto y prioridad escrita».

**[Resultados, 1,25 min]** «Evaluamos con ESC-50, 2 000 clips, dejando folds separados: calibramos con unos y probamos con otros, sin mezclar grabaciones. Detecta 82 de cada 100 eventos, en 8 milisegundos por ventana. Pero somos honestos: en flujo continuo da entre 31 y 38 falsas alarmas por hora, con ruido fuerte casi no detecta y con dos sonidos a la vez detecta ambos solo en uno de cada diez casos. Por eso la sensibilidad la controla la persona: subirla detecta más pero molesta más.»

**[Accesibilidad y honestidad, 45 s]** «No guardamos audio. Los sonidos propios guardan solo números y piden consentimiento. Lo que NO hemos verificado: el ejecutable de Windows, el APK de Android, el micrófono real, el reconocimiento de voz real y pruebas con personas sordas; tenemos el protocolo listo.»

**[Cierre, 45 s]** «Próximo: reducir falsas alarmas con el ruido de cada casa y probar con usuarios reales. Gracias.»

## 5. Preguntas difíciles del jurado (con respuestas técnicamente fundadas)

**1. ¿Qué algoritmos desarrollaron ustedes?**
Diez, documentados en `docs/ALGORITMOS.md` con pseudocódigo, complejidad y prueba: validación de audio (A1), características con FFT (A2), agregación de sub-fragmentos (A3), umbral con sensibilidad (A4), consenso k-de-n con una cola circular (A5), priorización (A6), enfriamiento con diccionarios (A7), clasificador softmax de sonidos propios con descenso del gradiente (A8), segmentación por energía y WER con programación dinámica (A9), búsqueda y estadísticas SQL (A10).

**2. ¿Qué aporta Python?**
Estructuras de datos listas para usar (`deque`, `dict`), NumPy para FFT y álgebra, SQLite integrado, hilos/colas para tiempo real, PySide6 para la interfaz, y pytest para 220 pruebas. Permite prototipar y probar rápido; el costo es que el rendimiento depende de NumPy/TFLite (medimos 8 ms por ventana).

**3. ¿Qué es YAMNet y qué es lo suyo?**
YAMNet (MobileNetV1, AudioSet) es una biblioteca preentrenada; no lo entrenamos ni lo modificamos. Lo nuestro es todo el procesamiento antes y después (A1–A10) y la evaluación. Para sonidos que YAMNet no conoce (tu timbre), nuestro A8 entrena un clasificador softmax con 3–10 ejemplos sobre los puntajes de YAMNet.

**4. ¿Cómo reducen las falsas alarmas?**
Con consenso 2-de-3 (bajó la falsa alarma por clip de 4,8 % a 3,9 % perdiendo 1,8 puntos de detección), enfriamiento y sensibilidad ajustable. **Pero siguen siendo altas en flujo continuo (31–38/hora)**; es la principal limitación y lo decimos.

**5. ¿Cómo calcularon la precisión?**
Con la matriz de confusión de la partición de prueba (folds 4–5, 800 clips, no usada para calibrar): precisión por clase = VP/(VP+FP); macro = promedio simple → 78,9 %; sensibilidad macro 84,8 %; F1 macro 79,8 %. Los intervalos de confianza son de Wilson. Verificamos que la regla de evaluación coincide con el motor real (120/120 clips).

**6. ¿Funciona sin internet?**
La detección sí: el modelo viene incluido. Necesitan internet solo la vibración al celular por ntfy y la descarga inicial de Whisper. El módulo Android está pensado para funcionar sin internet pero no está compilado.

**7. ¿Y si suenan dos sonidos a la vez?**
El motor puede emitir varias alertas en la misma ventana y las ordena por prioridad (probado con puntajes sintéticos), pero el modelo enmascara el sonido más débil: con mezclas reales de pares detectó ambos solo en 6 de 63 (9,5 %) y al menos uno en 51 de 63. Es una limitación medida.

**8. ¿Y la privacidad?**
No se guarda audio; el historial guarda metadatos con retención de 30 días por defecto, borrables; los sonidos propios guardan solo vectores numéricos, con consentimiento; todo es local salvo el aviso al celular/foco hacia una dirección que la propia persona configura (ojo: ntfy público recibe el título del aviso).

**9. ¿Qué aporta frente a los reconocimientos de sonido de Android/iOS?**
No competimos en calidad (no medimos esos sistemas). Aportamos: control del usuario sobre umbrales y prioridades, sonidos propios, código abierto y explicable, evaluación publicada con sus debilidades, y un proyecto educativo. No afirmamos ser mejores.

**10. ¿Escala?**
La inferencia toma 8 ms por ventana de 2 s con un avance de 0,5 s: la CPU usa ~1–2 % de un núcleo para el modelo (8 ms/500 ms ≈ 1,6 %; sin contar captura ni interfaz). Para más categorías se agregan reglas (datos, no código). Lo que no escala sin trabajo es la calidad: más categorías → más falsas alarmas, y la base SQLite es de un solo equipo.

**11. ¿Probaron con personas sordas?**
No. Tenemos el protocolo (`docs/PROTOCOLO_USABILIDAD.md`) y las pruebas automáticas de accesibilidad, pero no datos con usuarios.

**12. ¿Compilaron el .exe y el APK?**
No. Verificamos el motor Kotlin con las mismas decisiones que Python (855 pasos) y una versión de humo de PyInstaller en Linux; los scripts y el flujo de GitHub para Windows están listos.

## 6. Consejos
Ensaya con cronómetro; abre antes dos terminales y la GUI; lleva la salida de la demo impresa; no prometas más de lo que midió la evaluación; si preguntan algo que no sabes, di «eso no lo medimos» y señala el documento.
