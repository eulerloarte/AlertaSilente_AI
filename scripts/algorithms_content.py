"""Contenido descriptivo (los 20 puntos) de cada algoritmo A1-A10. Lo usa scripts/build_algorithm_docs.py,
que además ejecuta las demos y pruebas reales para rellenar «resultado obtenido» y extrae el código fuente real."""

ALGORITHMS = {}

ALGORITHMS["A1"] = dict(
    nombre="A1 · Captura y validación de audio",
    finalidad="Garantizar que SOLO señales de audio sanas lleguen al modelo: mono, finitas, en [-1, 1], con duración útil. "
              "Protege contra micrófonos defectuosos, archivos dañados y enteros sin normalizar.",
    problema="Un NaN, un valor de 32768 o un archivo vacío puede hacer que el modelo falle o que dé una alerta falsa sin que la persona sepa por qué. "
             "La captura continua del micrófono además debe convertirse en ventanas de 2 s que avanzan cada 0,5 s.",
    entradas="Un arreglo `x` (muestras), la frecuencia de muestreo (16 000 Hz), duración mínima/máxima y fracción máxima de saturación tolerada. "
             "Para la captura: bloques de 100 ms del micrófono (`sounddevice`) o un archivo (`soundfile`).",
    salidas="`AudioReport` (errores bloqueantes, advertencias, duración, pico, RMS en dBFS, fracción saturada, conteo de NaN), "
            "o la señal saneada `float32` en [-1, 1]; o `AudioValidationError` con mensaje en español.",
    variables="`arr` (señal como float64), `nan_count`, `duration`, `peak`, `rms_dbfs`, `clipping`, listas `errors` y `warnings`.",
    estructuras="Arreglos NumPy, tuplas inmutables (`errors`, `warnings`), `dataclass(frozen=True)` (`AudioReport`), cola `queue.Queue` "
                "para repartir bloques del micrófono, generador de ventanas.",
    operadores="Comparaciones (`<`, `>`, `!=`), `and/or/not`, condicionales `if/elif` en cascada, operadores aritméticos "
               "(`n / sample_rate`, `20·log10(rms)`), `np.isfinite` y máscaras booleanas.",
    bucles="Función `sliding_windows` (generador con `for start in range(0, len(x) - window + 1, hop)`); "
           "`windows_from_queue` (`while not stop_event.is_set()`); funciones puras con parámetros por defecto.",
    pseudo="""FUNCIÓN validar(x, fs, min_s, max_s, max_clip):
    convertir x a arreglo numérico; si no se puede -> error "no es numérica"
    SI x no es 1-D -> error "debe ser mono"
    SI x está vacía -> error "vacía"; terminar
    n_nan <- cantidad de valores no finitos
    SI n_nan > 0 -> error "contiene NaN/Inf"
    duración <- n / fs
    SI duración < min_s -> error "demasiado corta"
    SI max_s existe Y duración > max_s -> error "demasiado larga"
    pico <- máx(|x|); rms <- sqrt(media(x²)); dBFS <- 20·log10(rms)
    SI pico > 1 -> error "fuera de [-1, 1]"
    SI pico = 0 -> advertencia "silencio digital"
    SI fracción(|x| >= 0.999) > max_clip -> advertencia "saturación"
    DEVOLVER informe""",
    dot="""digraph G { rankdir=TB; node [fontname="Helvetica", fontsize=11];
 ini [label="Inicio", shape=oval]; a [label="x numérico?", shape=diamond]; m [label="1-D (mono)?", shape=diamond];
 v [label="vacía?", shape=diamond]; nan [label="¿hay NaN/Inf?", shape=diamond]; d [label="duración < mínima?", shape=diamond];
 p [label="pico > 1?", shape=diamond]; w [label="advertencias:\\nsilencio / saturación", shape=box];
 e [label="error (bloquea)", shape=box, style=filled, fillcolor="#F5B7B1"]; ok [label="Informe: ok=sin errores", shape=oval];
 ini -> a; a -> m [label="sí"]; a -> e [label="no"]; m -> v [label="sí"]; m -> e [label="no"]; v -> e [label="sí"]; v -> nan [label="no"];
 nan -> e [label="sí"]; nan -> d [label="no"]; d -> e [label="sí"]; d -> p [label="no"]; p -> e [label="sí"]; p -> w [label="no"]; w -> ok; e -> ok; }""",
    funcs=[("backend/alertasilente/audio_validation.py", ["validate_waveform", "sanitize_waveform", "require_valid"]),
           ("backend/alertasilente/audio_io.py", ["sliding_windows"])],
    explicacion="`validate_waveform` nunca lanza excepciones por datos malos: acumula problemas en dos listas. Los **errores** impiden analizar; "
                "las **advertencias** (silencio digital, saturación) solo informan. `sanitize_waveform` reemplaza NaN/Inf por 0 y recorta a [-1, 1], "
                "y es lo que usa la tubería antes del modelo. `sliding_windows` produce ventanas de longitud fija con relleno de ceros si la señal es corta.",
    complejidad="Tiempo O(N) (una pasada con NumPy por cada comprobación), memoria O(N) por las copias. `sliding_windows`: O(N) en total, O(W) por ventana.",
    manual="Señal de 1 s con pico 3.0: duración 16 000/16 000 = 1.0 s (válida); pico 3.0 > 1 → error «Valores fuera de [-1, 1]». "
           "Señal de 3 muestras: 3/16 000 = 0.0002 s < 0.1 s → error «Señal demasiado corta». Archivo de 3 s (48 000 muestras), ventana 32 000, avance 8 000: "
           "inicios 0, 8 000, 16 000 → 3 ventanas.",
    prueba_archivo="tests/test_a1_audio_validation.py",
    esperado="El tono de 2 s se acepta sin observaciones; vacía, demasiado corta, con NaN, con enteros sin normalizar y estéreo se rechazan con mensaje claro; "
             "silencio digital y saturación se aceptan con advertencia.",
    limites="No detecta ruido de fondo constante ni micrófonos silenciados por el sistema operativo (solo silencio digital). "
            "Mejora posible: estimar la relación señal/ruido y avisar a la persona.",
)

ALGORITHMS["A2"] = dict(
    nombre="A2 · Preprocesamiento y extracción de características",
    finalidad="Describir una ventana de audio con números interpretables (nivel, frecuencia dominante, brillo, energía por bandas) para el medidor de nivel, "
              "la puerta de silencio y las demostraciones.",
    problema="Analizar con el modelo cada ventana silenciosa desperdicia CPU, y la persona necesita ver si el micrófono 'oye' algo. "
             "Además, el curso exige mostrar procesamiento propio y no solo llamar a un modelo.",
    entradas="Ventana `x` (float32, 16 kHz), longitud de tramo y avance (por defecto 1024/512), bandas de frecuencia.",
    salidas="Matriz de tramos, RMS en dBFS, tasa de cruces por cero, centroide espectral (Hz), frecuencia dominante (Hz), proporciones de energía por banda, "
            "valor 0..1 del medidor de nivel y un diccionario resumen (`describe_window`).",
    variables="`frame_len`, `hop`, `n_frames`, `spec` (espectro de potencia), `freqs`, `total`, `ratios`.",
    estructuras="Arreglos NumPy 1-D y 2-D, tupla de bandas `DEFAULT_BANDS`, diccionario resumen.",
    operadores="Aritméticos (`+ - * / **`), módulo de la FFT, comparaciones para máscaras (`freqs >= lo`), `np.where` como condicional vectorizado.",
    bucles="`frame_signal` usa un `for i in range(n_frames)` explícito; `band_energy_ratios` recorre las bandas con `for j, (lo, hi) in enumerate(bands)`; "
           "el resto son funciones puras que se componen.",
    pseudo="""FUNCIÓN tramos(x, L, H): n <- 1 + (len(x) - L) // H
    PARA i DESDE 0 HASTA n-1: tramo[i] <- x[i·H : i·H + L]
FUNCIÓN frecuencia_dominante(tramo): w <- hann(L); E <- |FFT(tramo·w)|²; f <- k·fs/L
    SI máx(E) ≈ 0 DEVOLVER 0 SINO DEVOLVER f[argmáx(E)]
FUNCIÓN medidor(x): dB <- 20·log10(RMS(x)); DEVOLVER recortar((dB + 60) / 60, 0, 1)""",
    dot="""digraph G { rankdir=LR; node [fontname="Helvetica", fontsize=11, shape=box];
 x [label="ventana x\\n(32 000 muestras)"]; f [label="frame_signal\\n(tramos 1024, avance 512)"]; h [label="ventana de Hann"]; s [label="FFT → espectro\\nde potencia"];
 r [label="RMS / dBFS"]; z [label="cruces por cero"]; c [label="centroide /\\nfrecuencia dominante /\\nbandas"]; m [label="medidor 0..1"]; d [label="describe_window\\n(diccionario)", shape=oval];
 x -> f; f -> h -> s -> c; f -> z; x -> r -> m; c -> d; z -> d; r -> d; }""",
    funcs=[("backend/alertasilente/features.py", ["frame_signal", "dominant_frequency", "band_energy_ratios", "level_meter"])],
    explicacion="Se corta la señal en tramos cortos y estacionarios, se aplica una ventana de Hann para suavizar los bordes y se calcula la FFT. "
                "De la potencia por frecuencia salen el pico (frecuencia dominante), el promedio ponderado (centroide) y la proporción por banda. "
                "El medidor convierte el nivel RMS a una escala lineal 0..1 entre -60 y 0 dBFS.",
    complejidad="`frame_signal` O(N); FFT por tramo O(L log L) → total O(F·L log L) con F ≈ N/H tramos. Memoria O(F·L).",
    manual="x = [0,1,2,…,9], L=4, H=2 → n = 1 + (10-4)//2 = 4 tramos: [0,1,2,3], [2,3,4,5], [4,5,6,7], [6,7,8,9]. "
           "Cruces por cero de [1,-1,1,-1,1,-1] = 5 cambios de 5 pares = 1.0.",
    prueba_archivo="tests/test_a2_features.py",
    esperado="Un tono de 440 Hz da frecuencia dominante ≈ 440 Hz (±16 Hz de resolución), 61 tramos para 2 s, 100 % de energía en la banda grave y un medidor mayor "
             "para la señal fuerte que para la 40 dB más baja.",
    limites="La resolución en frecuencia es fs/L = 15,6 Hz. No se usan MFCC porque YAMNet calcula su propio espectrograma log-mel interno. "
            "Mejora posible: añadir un detector de actividad de voz propio para subtítulos.",
)

ALGORITHMS["A3"] = dict(
    nombre="A3 · Clasificación de sonidos (YAMNet + agregación propia)",
    finalidad="Convertir una ventana de 2 s en 521 puntajes de sonidos (AudioSet) y quedarse con el máximo por clase de varios sub-fragmentos.",
    problema="YAMNet analiza 0,975 s por vez (15 600 muestras); un sonido breve como un golpe puede ocupar solo una parte de la ventana de 2 s.",
    entradas="Ventana saneada de 32 000 muestras float32, modelo `yamnet.tflite` y su mapa de 521 clases.",
    salidas="`AnalysisResult`: nombres de clase, puntajes máximos (521), puntajes por sub-fragmento (usados como características para A8).",
    variables="`FRAME=15 600`, `HOP=7 680`, `frames` (matriz sub-fragmentos × 521), `scores`.",
    estructuras="Arreglos NumPy (n_sub × 521), lista de nombres, dataclass `AnalysisResult`, interfaz abstracta `AudioModel` (varios modelos intercambiables).",
    operadores="Comparaciones, `max`/`mean` por columna, condicionales para elegir 'max' o 'mean', división entera.",
    bucles="Comprensión de lista sobre `subframe_starts(...)`: un `for` por sub-fragmento que invoca al intérprete TFLite; funciones `aggregate_scores` y `subframe_starts` puras.",
    pseudo="""FUNCIÓN analizar(ventana):
    SI len(ventana) < 15600: rellenar con ceros
    PARA cada inicio s EN {0, 7680, 15360, ...} (mientras s + 15600 <= len):
        puntajes[s] <- TFLite(ventana[s : s+15600])      # 521 valores
    máximos <- máx por columna de puntajes              # aggregate_scores("max")
    DEVOLVER (nombres, máximos, puntajes)""",
    dot="""digraph G { rankdir=LR; node [fontname="Helvetica", fontsize=11, shape=box];
 w [label="ventana 2 s\\n32 000 muestras"]; s [label="sub-fragmentos\\n[0, 7680, 15360]\\n(15 600 c/u)"]; m [label="YAMNet TFLite\\n(modelo preentrenado)", style=filled, fillcolor="#D6EAF8"];
 a [label="aggregate_scores\\nmáximo por clase\\n(propio)"]; r [label="AnalysisResult\\n521 puntajes", shape=oval];
 w -> s -> m -> a -> r; }""",
    funcs=[("backend/alertasilente/classifier.py", ["subframe_starts", "aggregate_scores"]),
           ("backend/alertasilente/classifier.py", ["YamnetTFLiteModel.analyze"])],
    explicacion="**Qué es nuestro y qué no:** la red neuronal YAMNet (Google, Apache 2.0) es un modelo preentrenado que usamos como biblioteca. "
                "Lo desarrollado por el proyecto es: el recorte en sub-fragmentos (`subframe_starts`), la agregación (`aggregate_scores`), la inyección de dependencias "
                "para probarlo sin el modelo real, la validación del mapa de clases y todo lo que viene después (A4–A7). El máximo se prefiere a la media porque "
                "los sonidos breves (golpes, vidrios) quedarían diluidos.",
    complejidad="Agregación O(S·C) con S sub-fragmentos y C=521 clases. La inferencia TFLite es una constante por sub-fragmento: medido ≈ 8 ms por ventana (3 sub-fragmentos) en CPU.",
    manual="Ventana 32 000, FRAME 15 600, HOP 7 680 → inicios 0, 7 680, 15 360 (15 360 + 15 600 = 30 960 ≤ 32 000; el siguiente 23 040 + 15 600 > 32 000). "
           "Puntajes de 3 sub-fragmentos para 2 clases [[.1,.9],[.8,.1],[.3,.2]] → máximo [.8,.9]; media [.4,.4].",
    prueba_archivo="tests/test_a3_classifier.py",
    esperado="Inicios [0, 7680, 15360]; máximo [0.8, 0.9, 0.7] y media [0.4, 0.4, 0.37]; el adaptador con intérprete falso invoca 3 veces el modelo y devuelve el máximo; "
             "con el modelo real un golpe de puerta supera el umbral de la regla «knock».",
    limites="Dependemos de las 521 clases de AudioSet: no existen «timbre de casa» ni «alarma de humo» específicos (por eso A8). "
            "No hay ajuste fino del modelo. Mejora posible: calibrar los puntajes por regla con datos locales.",
)

ALGORITHMS["A4"] = dict(
    nombre="A4 · Selección por umbral con sensibilidad",
    finalidad="Decidir si una confianza es suficiente para considerarla un «acierto» de una categoría, con una sensibilidad que la persona controla.",
    problema="Cada categoría tiene un costo de error distinto: perder una sirena es peor que avisar un ladrido de más. Un umbral fijo no sirve para todas las personas.",
    entradas="Confianza `c` ∈ [0,1], confianza mínima base de la regla `m`, sensibilidad `s` ∈ [0,1].",
    salidas="Umbral efectivo `t` y decisión booleana `acierto`.",
    variables="`min_confidence`, `sensitivity`, `thr`, `confidence`.",
    estructuras="Dataclass `Settings` y `AlertRule`, diccionario de reglas.",
    operadores="Aritmética `m + (0.5 - s)·0.4`, comparación `>=`, `min`/`max` para recortar a [0.05, 0.95].",
    bucles="Se aplica dentro del `for rule in rules` del motor (A6); `threshold_for` e `is_hit` son funciones de una línea.",
    pseudo="""FUNCIÓN umbral(m, s): t <- m + (0.5 - s) * 0.4; DEVOLVER recortar(t, 0.05, 0.95)
FUNCIÓN acierto(c, t): DEVOLVER c >= t""",
    dot="""digraph G { node [fontname="Helvetica", fontsize=11];
 a [label="m (base), s (sensibilidad)", shape=parallelogram]; b [label="t = m + (0.5 − s)·0.4", shape=box]; c [label="recortar t a [0.05, 0.95]", shape=box];
 d [label="c ≥ t ?", shape=diamond]; y [label="ACIERTO", shape=oval, style=filled, fillcolor="#ABEBC6"]; n [label="no", shape=oval];
 a -> b -> c -> d; d -> y [label="sí"]; d -> n [label="no"]; }""",
    funcs=[("backend/alertasilente/alert_engine.py", ["is_hit"]), ("backend/alertasilente/config.py", ["Settings.threshold_for"])],
    explicacion="Con sensibilidad 0,5 el umbral es la confianza base. Subir la sensibilidad a 1 resta 0,2 (más avisos); bajarla a 0 suma 0,2 (menos avisos). "
                "La comparación es `>=`: una confianza exactamente igual al umbral SÍ cuenta.",
    complejidad="O(1) por categoría y ventana; O(R) por ventana con R=10 reglas.",
    manual="Regla timbre, m=0.35. s=0.0 → t = 0.35 + 0.5·0.4 = 0.55; s=0.5 → 0.35; s=1.0 → 0.35 − 0.2 = 0.15. Con c=0.20: acierto solo si s=1.0.",
    prueba_archivo="tests/test_a4_threshold.py",
    esperado="Umbrales 0.55 / 0.35 / 0.15; confianza 0.35 con umbral 0.35 → acierto; 0.3499 → no; el umbral nunca sale de [0.05, 0.95]; más sensibilidad nunca sube el umbral.",
    limites="La relación lineal es una decisión de diseño, no un resultado estadístico. La calibración por clase con ESC-50 no mejoró de forma significativa en la prueba (ver evaluación), "
            "por eso se conservan los umbrales originales.",
)

ALGORITHMS["A5"] = dict(
    nombre="A5 · Consenso temporal k-de-n",
    finalidad="Evitar falsas alarmas por picos aislados: una categoría se confirma solo si acierta en al menos k de las últimas n ventanas.",
    problema="Un ruido breve puede superar el umbral una sola vez. Exigir ventanas consecutivas (versión original) hacía perder sonidos reales intermitentes.",
    entradas="Resultado booleano de cada ventana (acierto/no), parámetros k y n.",
    salidas="Número de aciertos en la memoria y si se alcanza k.",
    variables="`_hist` (cola de booleanos), `n` (capacidad), `k`.",
    estructuras="`collections.deque(maxlen=n)`: cola circular que descarta sola el elemento más antiguo; diccionario `clave → TemporalConsensus`.",
    operadores="`sum` de booleanos, comparación `>=`, `append`.",
    bucles="La memoria se actualiza una vez por ventana; el cálculo de aciertos recorre la cola (n ≤ 10).",
    pseudo="""CLASE Consenso(n): cola <- vacía con capacidad n
MÉTODO actualizar(acierto): añadir acierto al final (si excede n se descarta el más antiguo); DEVOLVER cantidad de VERDADEROS
MÉTODO confirmado(k): DEVOLVER cantidad de VERDADEROS >= k""",
    dot="""digraph G { rankdir=LR; node [fontname="Helvetica", fontsize=11];
 w [label="acierto de la ventana", shape=parallelogram]; q [label="deque(maxlen=n)\\n[… F V V]", shape=box3d]; s [label="Σ aciertos", shape=box]; k [label="Σ ≥ k ?", shape=diamond];
 y [label="confirmado", shape=oval, style=filled, fillcolor="#ABEBC6"]; n [label="esperar", shape=oval];
 w -> q -> s -> k; k -> y [label="sí"]; k -> n [label="no"]; }""",
    funcs=[("backend/alertasilente/alert_engine.py", ["TemporalConsensus"])],
    explicacion="Cada categoría tiene su propia cola. Con k=2 y n=3, dos aciertos dentro de tres ventanas consecutivas (aunque no seguidas) confirman la alarma. "
                "Tras emitir la alerta la cola se vacía para no confirmar dos veces con los mismos aciertos.",
    complejidad="`update` O(1) amortizado; consulta O(n) con n ≤ 10; memoria O(n) por categoría.",
    manual="Aciertos [0,1,0,1,1,0,0,1,0,0], k=2, n=3: ventana 3 → memoria [1,0,1] → 2 aciertos → confirma; ventana 4 → [0,1,1] → confirma; ventana 5 → [1,1,0] → confirma; ventana 6 → [1,0,0] → 1 → no.",
    prueba_archivo="tests/test_a5_consensus.py",
    esperado="Confirmaciones en las ventanas 3, 4 y 5 (de 0 a 9); la memoria nunca excede n; `resize` conserva lo más reciente.",
    limites="k y n son fijos para todas las categorías salvo la excepción por regla (vidrio roto k=1) y las críticas (k=1). "
            "En la prueba, 2-de-3 dio mejor F1 (0,798) que sin consenso (0,789), 2 consecutivas (0,770) y 3-de-5 (0,745).",
)

ALGORITHMS["A6"] = dict(
    nombre="A6 · Priorización y generación de alertas",
    finalidad="Combinar umbral + consenso + prioridad para producir, ventana a ventana, la lista ordenada de alertas que la persona debe ver primero.",
    problema="Pueden sonar varios eventos a la vez; las emergencias (alarma de incendio) deben avisar de inmediato y mostrarse antes que un ladrido.",
    entradas="`AnalysisResult` (o `None` si hubo silencio), predicción de sonido propio opcional, reloj `now`, ajustes y reglas.",
    salidas="Lista de `Alert` ordenada (prioridad descendente, luego confianza) y una traza `last_trace` que explica cada decisión.",
    variables="`observed`, `hits_now`, `needed`, `priority`, `repeats`, `trace`, `emitted`.",
    estructuras="Diccionarios (`observed`, `_consensus`), listas, dataclass `Alert`, `IntEnum` `Priority`, `RLock` para hilos.",
    operadores="`>=` entre prioridades, `and/or`, `continue` para saltar categorías, ordenamiento con clave compuesta `(prioridad, confianza)`.",
    bucles="Doble: `for rule in reglas` (puntúa) y `for key in claves` (confirma, enfría y emite); `sorted(..., reverse=True)`.",
    pseudo="""FUNCIÓN procesar(resultado, ahora):
    PARA cada regla activa: conf <- mejor puntaje de sus etiquetas; acierto <- conf >= umbral(regla)
    PARA cada clave (en orden determinista):
        aciertos <- consenso[clave].actualizar(acierto)
        SI NO acierto: siguiente
        k <- 1 SI prioridad >= CRÍTICA SINO (k de la regla O k global)
        SI aciertos < k: siguiente
        SI NO enfriamiento.listo(clave, ahora): enfriamiento.suprimir(clave); siguiente
        repeticiones <- 1 + enfriamiento.marcar(clave, ahora); consenso[clave].reiniciar(); emitir alerta
    DEVOLVER alertas ordenadas por (prioridad, confianza) descendente""",
    dot="""digraph G { node [fontname="Helvetica", fontsize=11];
 a [label="ventana puntuada", shape=parallelogram]; b [label="¿conf ≥ umbral?\\n(A4)", shape=diamond]; c [label="consenso k-de-n\\n(A5)", shape=diamond];
 d [label="¿pasó el enfriamiento?\\n(A7)", shape=diamond]; e [label="crear Alert\\n(repeticiones)", shape=box]; f [label="ordenar por\\n(prioridad, confianza)", shape=box]; g [label="lista de alertas", shape=oval];
 x [label="descartar / esperar", shape=oval];
 a -> b; b -> c [label="sí"]; b -> x [label="no"]; c -> d [label="sí"]; c -> x [label="no"]; d -> e [label="sí"]; d -> x [label="no (suprimir)"]; e -> f -> g; }""",
    funcs=[("backend/alertasilente/alert_engine.py", ["required_hits", "sort_alerts", "AlertEngine._process"])],
    explicacion="Las alertas **críticas** necesitan un solo acierto (reacción inmediata). Las demás usan k de n global o el k propio de la regla (vidrio roto: 1). "
                "Cuando dos alertas salen en la misma ventana, la de mayor prioridad va primero. `last_trace` registra por qué se emitió o se esperó, útil en la demo.",
    complejidad="O(R) por ventana (R=10 reglas + sonidos propios) más O(A log A) para ordenar A ≤ R alertas; memoria O(R·n).",
    manual="Puntajes Fire alarm .6, Dog .9, Doorbell .7. Ventana 0: fire_alarm (crítica, umbral .30, k=1) → alerta; dog (baja .5 → acierto 1 de 2) y doorbell (.35 → 1 de 2) esperan. "
           "Ventana 1: doorbell (Normal) y dog_bark (Baja) alcanzan 2 aciertos → orden: Timbre, Ladrido.",
    prueba_archivo="tests/test_a6_priority_alerts.py",
    esperado="Ventana 0 → [fire_alarm]; ventana 1 → [doorbell, dog_bark]; ventana 2 → sin alertas por enfriamiento; orden Incendio > Timbre > Ladrido; "
             "categoría desactivada no avisa; cambio de prioridad se respeta; el motor soporta 4 hilos a la vez sin errores.",
    limites="No distingue una sirena lejana de una cercana (no hay estimación de distancia ni dirección). Los sonidos propios usan un umbral fijo de 0,55. "
            "Con dos sonidos simultáneos la detección conjunta es baja (ver evaluación).",
)

ALGORITHMS["A7"] = dict(
    nombre="A7 · Supresión de notificaciones duplicadas (enfriamiento)",
    finalidad="Evitar que un mismo timbre continuo genere decenas de avisos: tras avisar, la categoría queda en silencio un tiempo y se cuenta cuántos duplicados se suprimieron.",
    problema="Con ventanas cada 0,5 s, un timbre de 10 s produciría 20 notificaciones y la persona dejaría de confiar en la aplicación.",
    entradas="Clave de categoría, instante `now` (s) y duración de enfriamiento por regla (5–15 s).",
    salidas="Decisión `listo` (booleano), conteo de suprimidos que se informa como `repeats` en la siguiente alerta.",
    variables="`_last` (último aviso por clave), `suppressed` (duplicados por clave), `now`, `cooldown_s`.",
    estructuras="Dos diccionarios (`dict[str, float]` y `dict[str, int]`): búsqueda y actualización O(1).",
    operadores="Resta `now - last`, comparación `>=`, `dict.get`/`dict.pop` con valor por defecto, `or`.",
    bucles="Se consulta una vez por categoría y ventana desde el motor; la demostración recorre 40 ventanas con `while`.",
    pseudo="""FUNCIÓN listo(clave, ahora, enfriamiento): DEVOLVER (no hubo aviso previo) O (ahora - último[clave] >= enfriamiento)
FUNCIÓN marcar(clave, ahora): último[clave] <- ahora; DEVOLVER y borrar suprimidos[clave] (o 0)
FUNCIÓN suprimir(clave): suprimidos[clave] <- suprimidos[clave] + 1""",
    dot="""digraph G { node [fontname="Helvetica", fontsize=11];
 a [label="categoría confirmada", shape=parallelogram]; b [label="ahora − último ≥ enfriamiento?", shape=diamond]; c [label="emitir aviso\\nrepeats = 1 + suprimidos", shape=box];
 d [label="suprimidos += 1", shape=box]; e [label="último ← ahora", shape=box];
 a -> b; b -> c [label="sí"]; c -> e; b -> d [label="no"]; }""",
    funcs=[("backend/alertasilente/alert_engine.py", ["CooldownGate"])],
    explicacion="El reloj es **inyectable**: en vivo usa `time.monotonic`; al procesar un archivo se usa el tiempo del audio. Así el modo sin conexión se comporta como el real "
                "(la versión original usaba el reloj de pared y colapsaba 30 s de audio en un único aviso) y las pruebas son deterministas.",
    complejidad="O(1) por consulta; memoria O(R) (una entrada por categoría).",
    manual="Timbre continuo cada 0,5 s con enfriamiento 8 s: avisa en t=0 (resume 1), suprime las ventanas de 0,5 a 7,5 s (15 duplicados), avisa en t=8 (resume 16: 15 suprimidos + 1), suprime y avisa en t=16 (16). En 20 s: 3 avisos en lugar de 40 detecciones.",
    prueba_archivo="tests/test_a7_cooldown.py",
    esperado="Avisos en t = 0.0, 8.0 y 16.0 con resúmenes 1, 16 y 16; 3 avisos en lugar de 40; la frontera exacta (8,0 s) ya permite avisar (`>=`).",
    limites="El enfriamiento es fijo por categoría (no depende de la intensidad). Una sirena que se acerca sin interrupción solo avisa cada 6 s. Mejora posible: re-avisar si la confianza sube mucho.",
)

ALGORITHMS["A8"] = dict(
    nombre="A8 · Sonidos personalizados (aprendizaje con pocos ejemplos)",
    finalidad="Que la persona registre SU timbre, microondas o alarma con 3 a 10 ejemplos y que el sistema lo reconozca, sin enviar audio a ningún servidor.",
    problema="AudioSet no contiene el timbre específico de una casa. Entrenar una red desde cero con 5 ejemplos es imposible; en cambio se puede entrenar un clasificador pequeño sobre las características de YAMNet.",
    entradas="Características por fragmento (521 puntajes por fragmento de 0,975 s) de ejemplos del sonido y de fondo ambiental; método (`softmax` o `centroid`).",
    salidas="Reporte de entrenamiento (muestras, exactitud y exactitud balanceada por validación cruzada agrupada) y, al predecir, `(nombre, probabilidad media)`.",
    variables="`_frames` (ejemplos por nombre), `W`, `b` (pesos), `mean`/`std` (estandarización), `lr`, `epochs`, `l2`, `loss_history`.",
    estructuras="Diccionario nombre → lista de matrices, matrices NumPy, archivo `.npz` (sin pickle), lista de pliegues de validación.",
    operadores="Álgebra lineal (`X @ W + b`), `softmax`, `log`, comparaciones, condicionales de validación (mínimo de ejemplos, fondo obligatorio, consentimiento).",
    bucles="Descenso del gradiente: `for _ in range(epochs)`; validación cruzada: `for test_idx in group_k_fold(...)`; carga/guardado de ejemplos con `for`.",
    pseudo="""ENTRENAR: exigir >= 3 ejemplos por clase y la clase «fondo»
    X, y, grupo <- apilar fragmentos (grupo = ejemplo de origen); si todo X ∈ [0,1]: X <- logit(X)
    estandarizar X (media 0, desv. 1); W, b <- ceros
    REPETIR epochs veces: P <- softmax(X·W + b); grad <- Xᵀ(P − Y)·peso/n + l2·W; W <- W − lr·grad
    VALIDACIÓN: dividir por ejemplo de origen (group_k_fold), reentrenar y medir exactitud en cada pliegue
PREDECIR(ventana): P <- softmax(estandarizar(frames)·W + b); DEVOLVER mejor clase propia con su probabilidad MEDIA""",
    dot="""digraph G { rankdir=LR; node [fontname="Helvetica", fontsize=11, shape=box];
 e [label="ejemplos grabados\\n(solo se guardan\\ncaracterísticas)"]; c [label="consentimiento\\nexplícito?", shape=diamond]; f [label="YAMNet →\\n521 puntajes/fragmento"]; s [label="estandarizar +\\nlogit"];
 t [label="softmax\\n(descenso del gradiente)\\npropio"]; v [label="validación cruzada\\nagrupada por ejemplo"]; p [label="predecir:\\nprobabilidad media\\nde la ventana"]; a [label="regla `custom:`\\nen el motor (A6)", shape=oval];
 e -> c; c -> f [label="sí"]; f -> s -> t -> v; t -> p -> a; }""",
    funcs=[("backend/alertasilente/custom_sounds.py", ["Standardizer", "SoftmaxRegression", "group_k_fold", "CustomSoundRecognizer.train", "CustomSoundRecognizer.predict"])],
    explicacion="**Algoritmo propio:** regresión logística multiclase con descenso del gradiente (con L2 y pesos de clase para no favorecer al fondo) y un clasificador de centroides como línea base; "
                "ambos implementados con NumPy (scikit-learn queda solo como comparación opcional). La validación cruzada es **agrupada por ejemplo** para que los fragmentos de una misma grabación "
                "nunca estén a la vez en entrenamiento y prueba (evita inflar la exactitud). La probabilidad de una ventana es el **promedio** de sus fragmentos. "
                "El guardado usa `.npz` sin pickle (no ejecuta código al cargar). Errores corregidos del original: duplicaba el fondo al entrenar dos veces y guardaba con joblib/pickle.",
    complejidad="Entrenamiento O(E·n·d·K) (E épocas, n filas, d=521, K clases); predicción O(f·d·K) por ventana (f≈3 fragmentos) ≈ microsegundos. Memoria O(n·d).",
    manual="Dos clases en 1-D: X=[−2,−1,1,2], y=[0,0,1,1]. Con W=0 las probabilidades son 0.5/0.5; el gradiente empuja W[clase 1] hacia valores positivos, de modo que X=2 → P(clase 1) crece con cada época (la pérdida baja).",
    prueba_archivo="tests/test_a8_custom_sounds.py",
    esperado="Con datos separables la exactitud es 100 % y la pérdida disminuye; el modelo guardado se recarga con `allow_pickle=False`; no hay duplicados al entrenar dos veces; "
             "sin consentimiento no se registra nada; con audio real (8+8 ejemplos + fondo genérico) la validación cruzada balanceada supera 70 %.",
    limites="Con pocos ejemplos la validación cruzada es ruidosa (intervalos amplios). No sustituye pruebas con grabaciones nuevas en la casa real. "
            "Si el sonido propio se parece mucho a una categoría estándar puede haber dos alertas. Mejora posible: aumento de datos (hay `augment`) y reentrenamiento con falsos positivos reportados.",
)

ALGORITHMS["A9"] = dict(
    nombre="A9 · Segmentación de frases y transcripción (con WER propio)",
    finalidad="Dividir la conversación en frases completas (por energía y pausas) para transcribirlas con Whisper sin internet, y medir la calidad con la tasa de error de palabras.",
    problema="Whisper necesita frases completas, no el flujo continuo; y 'se entiende bien' no es una medida: hace falta WER.",
    entradas="Bloques de 100 ms (o un archivo completo), umbral de voz (−42 dBFS), pausa final (0,8 s), duración máxima (10 s), mínimo de voz (0,4 s); frases de referencia y reconocidas.",
    salidas="Lista de frases `{inicio, fin, duración, audio}` y WER con sustituciones/eliminaciones/inserciones.",
    variables="`_buf`, `_active`, `_silence`, `_speech`, `_total`, `_preroll`; matriz de distancias `d`.",
    estructuras="`deque` de pre-rollo (mantiene 0,3 s previos), lista de bloques, máquina de estados simple (activo/inactivo), matriz (lista de listas) de programación dinámica.",
    operadores="Comparaciones de nivel (`rms_dbfs(block) >= thr`), acumuladores aritméticos, `min` de tres opciones en la DP, `==` de palabras.",
    bucles="`for start in range(0, len(audio), block)` para segmentar; doble `for i, for j` para llenar la tabla de Levenshtein; `while i > 0 or j > 0` para el retroceso.",
    pseudo="""SEGMENTAR: PARA cada bloque: SI fuerte: (SI no activo: iniciar con pre-rollo); agregar; silencio <- 0
        SINO SI activo: agregar; silencio += dur; SI silencio >= 0.8 s: entregar frase (si voz >= 0.4 s)
        SI activo Y total >= 10 s: entregar frase
WER(ref, hip): normalizar a palabras; d[i][j] <- mín(d[i-1][j]+1, d[i][j-1]+1, d[i-1][j-1] + (ref[i]≠hip[j]))
    retroceder para contar S, D, I; DEVOLVER (S+D+I)/N""",
    dot="""digraph G { node [fontname="Helvetica", fontsize=11];
 b [label="bloque 100 ms", shape=parallelogram]; l [label="nivel ≥ −42 dBFS ?", shape=diamond]; a [label="acumular\\n(con pre-rollo)", shape=box]; p [label="silencio ≥ 0.8 s\\no total ≥ 10 s ?", shape=diamond];
 m [label="voz ≥ 0.4 s ?", shape=diamond]; f [label="entregar frase\\n→ Whisper", shape=box, style=filled, fillcolor="#D6EAF8"]; d [label="descartar", shape=oval]; w [label="WER (Levenshtein propio)", shape=box];
 b -> l; l -> a [label="sí"]; l -> p [label="no (si activo)"]; a -> p; p -> m [label="sí"]; m -> f [label="sí"]; m -> d [label="no"]; f -> w; }""",
    funcs=[("backend/alertasilente/transcription.py", ["UtteranceSegmenter.feed", "segment_stream"]), ("backend/alertasilente/wer.py", ["edit_operations", "wer"])],
    explicacion="La segmentación es un detector de actividad de voz por energía **propio**: pre-rollo para no cortar la primera sílaba, pausa de cierre, tope de duración y descarte de ruidos breves. "
                "La transcripción (`faster-whisper`) es una biblioteca externa; lo propio es todo lo que la rodea y el cálculo del WER con programación dinámica (Levenshtein) y retroceso para el desglose.",
    complejidad="Segmentación O(N) en el número de muestras. WER O(|ref|·|hip|) en tiempo y memoria (frases cortas).",
    manual="ref = «a b c», hip = «a x c d»: distancia 2 (1 sustitución b→x + 1 inserción d) → WER = 2/3 = 66,7 %. «hola mundo feliz» vs «hola mundo»: 1 eliminación → 1/3 = 33,3 %.",
    prueba_archivo="tests/test_a9_segmentation_wer.py",
    esperado="El audio sintético de 7,5 s produce 2 frases (el clic de 0,15 s se descarta); WER de ejemplo 0 %, 20 %, 50 % y global 20,0 %; (S, D, I) = (1, 0, 1) en el ejemplo manual.",
    limites="**No se midió el WER real de Whisper:** el modelo no se pudo descargar en el entorno de desarrollo; las frases «reconocidas» de la demo están escritas a mano y están rotuladas como tales. "
            "La segmentación por energía falla con ruido de fondo constante alto. Mejora posible: VAD entrenado (Silero) y medir WER con grabaciones propias.",
)

ALGORITHMS["A10"] = dict(
    nombre="A10 · Registro, búsqueda y estadísticas de eventos",
    finalidad="Guardar el historial de alertas (solo metadatos), permitir buscarlo, resumirlo, exportarlo y borrarlo (retención y privacidad).",
    problema="La persona necesita ver qué sonó mientras no miraba la pantalla, sin que la app acumule información sensible indefinidamente.",
    entradas="`Alert` + latencia; criterios de búsqueda (texto, prioridad mínima, rango de fechas, origen, límite); días de retención.",
    salidas="Filas de eventos, estadísticas por categoría (total, detecciones agrupadas, confianza y latencia medias), histograma por hora, CSV/JSON.",
    variables="`conds`, `params`, `where`, `cutoff`, `rows`.",
    estructuras="Tabla SQLite `events` con índices, listas de condiciones y parámetros, diccionarios por fila.",
    operadores="`LIKE`, `>=`, `<=`, `GROUP BY`, `AVG/SUM/COUNT`, comparaciones en Python, `if` para construir el filtro.",
    bucles="Construcción dinámica del `WHERE` (lista de condiciones unidas por AND), recorrido de filas para el histograma y exportación con `csv.DictWriter`.",
    pseudo="""BUSCAR(texto, prio_min, desde, hasta, origen, límite, desplazamiento):
    condiciones <- []; parámetros <- []
    SI texto: añadir «LOWER(título) LIKE ? O LOWER(clave) LIKE ?»; SI prio_min: añadir «prioridad >= ?» ...
    SQL <- «SELECT * FROM events [WHERE c1 AND c2 ...] ORDER BY ts DESC LIMIT ? OFFSET ?»  # siempre con parámetros enlazados
    DEVOLVER filas
PURGAR(días): borrar eventos con ts < ahora − días·86400""",
    dot="""digraph G { rankdir=LR; node [fontname="Helvetica", fontsize=11, shape=box];
 a [label="Alert (metadatos)"]; d [label="SQLite events\\n(sin audio)", shape=cylinder]; b [label="search_events\\n(WHERE dinámico\\ncon parámetros ?)"]; s [label="event_stats\\nGROUP BY"]; p [label="purge_older_than\\n(retención)"]; x [label="export CSV/JSON"];
 a -> d; d -> b; d -> s; d -> p; d -> x; }""",
    funcs=[("backend/alertasilente/database.py", ["Database.add_event", "Database.search_events", "Database.event_stats", "Database.purge_older_than"])],
    explicacion="Todas las consultas usan parámetros enlazados `?`, nunca texto del usuario dentro del SQL (prueba de inyección incluida). Al iniciar la aplicación se borran los eventos que superan los días de retención "
                "configurados (0 = no guardar historial). La tabla se migra sola si viene de la versión anterior (columna `repeats`). No existe ninguna columna de audio.",
    complejidad="Inserción O(log N) (índice); búsqueda O(log N + R) con índice por fecha; estadísticas O(N) sobre el rango; purga O(N).",
    manual="Eventos: Timbre (×2), Sirena, Incendio, Ladrido. Búsqueda «tim» → 2 filas; prioridad ≥ Alta → Sirena e Incendio; estadística Timbre: 2 avisos y 6 detecciones si uno resumió 5 repeticiones.",
    prueba_archivo="tests/test_a10_database.py",
    esperado="5 eventos guardados; «tim» → 2 resultados; prioridad ≥ 3 → 2; con retención de 1 día se borran 3 y quedan 2; CSV con 2 filas; el texto `'; DROP TABLE events; --` no daña nada.",
    limites="SQLite sin cifrado (la protección es la del equipo). Una sola máquina: no hay sincronización con el celular. Mejora posible: cifrado del archivo y gráficos en la interfaz.",
)
