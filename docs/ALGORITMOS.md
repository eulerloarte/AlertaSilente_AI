# Algoritmos desarrollados · AlertaSilente AI

Cada algoritmo se documenta con los 20 puntos pedidos. El **código fuente**, la **salida de la demostración** y el **resultado de las pruebas** de este documento los genera `scripts/build_algorithm_docs.py` ejecutando el proyecto real (no están escritos a mano).

Para reproducir todo:

```bash
python backend/main.py demo-algoritmos --algoritmo todos      # demostración sin hardware
python -m pytest tests/test_a1_audio_validation.py -v   # (A1..A10, uno por algoritmo)
```

## Índice

- [A1 · Captura y validación de audio](#a1)
- [A2 · Preprocesamiento y extracción de características](#a2)
- [A3 · Clasificación de sonidos (YAMNet + agregación propia)](#a3)
- [A4 · Selección por umbral con sensibilidad](#a4)
- [A5 · Consenso temporal k-de-n](#a5)
- [A6 · Priorización y generación de alertas](#a6)
- [A7 · Supresión de notificaciones duplicadas (enfriamiento)](#a7)
- [A8 · Sonidos personalizados (aprendizaje con pocos ejemplos)](#a8)
- [A9 · Segmentación de frases y transcripción (con WER propio)](#a9)
- [A10 · Registro, búsqueda y estadísticas de eventos](#a10)

**Qué es propio y qué es una biblioteca:** son bibliotecas externas YAMNet (red neuronal preentrenada), TFLite, Whisper, SQLite, NumPy, PySide6. Es desarrollo propio todo lo descrito en A1–A10 (validación, características, agregación, umbral, consenso, prioridad, enfriamiento, clasificador de sonidos propios, segmentación, WER, búsqueda/estadísticas).


---

## A1 · Captura y validación de audio {#a1}

**1. Nombre.** A1 · Captura y validación de audio

**2. Finalidad.** Garantizar que SOLO señales de audio sanas lleguen al modelo: mono, finitas, en [-1, 1], con duración útil. Protege contra micrófonos defectuosos, archivos dañados y enteros sin normalizar.

**3. Problema que resuelve.** Un NaN, un valor de 32768 o un archivo vacío puede hacer que el modelo falle o que dé una alerta falsa sin que la persona sepa por qué. La captura continua del micrófono además debe convertirse en ventanas de 2 s que avanzan cada 0,5 s.

**4. Entradas.** Un arreglo `x` (muestras), la frecuencia de muestreo (16 000 Hz), duración mínima/máxima y fracción máxima de saturación tolerada. Para la captura: bloques de 100 ms del micrófono (`sounddevice`) o un archivo (`soundfile`).

**5. Salidas.** `AudioReport` (errores bloqueantes, advertencias, duración, pico, RMS en dBFS, fracción saturada, conteo de NaN), o la señal saneada `float32` en [-1, 1]; o `AudioValidationError` con mensaje en español.

**6. Variables principales.** `arr` (señal como float64), `nan_count`, `duration`, `peak`, `rms_dbfs`, `clipping`, listas `errors` y `warnings`.

**7. Estructuras de datos.** Arreglos NumPy, tuplas inmutables (`errors`, `warnings`), `dataclass(frozen=True)` (`AudioReport`), cola `queue.Queue` para repartir bloques del micrófono, generador de ventanas.

**8. Operadores y condicionales.** Comparaciones (`<`, `>`, `!=`), `and/or/not`, condicionales `if/elif` en cascada, operadores aritméticos (`n / sample_rate`, `20·log10(rms)`), `np.isfinite` y máscaras booleanas.

**9. Bucles y funciones.** Función `sliding_windows` (generador con `for start in range(0, len(x) - window + 1, hop)`); `windows_from_queue` (`while not stop_event.is_set()`); funciones puras con parámetros por defecto.

**10. Pseudocódigo**

```text
FUNCIÓN validar(x, fs, min_s, max_s, max_clip):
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
    DEVOLVER informe
```

**11. Diagrama de flujo**

![Diagrama de flujo de A1](img/flujo_A1.png)

**12. Implementación en Python** (extraída automáticamente del código fuente)

`alertasilente/audio_validation.py` · `validate_waveform` (líneas 41–82)

```python
def validate_waveform(x, sample_rate: int = SAMPLE_RATE, min_seconds: float = 0.1,
                      max_seconds: float | None = None, max_clipping: float = 0.01) -> AudioReport:
    """Inspecciona `x` y devuelve un AudioReport (no lanza excepciones por datos malos).

    Entradas: x (secuencia/array), frecuencia de muestreo, duración mínima/máxima y fracción
    máxima tolerada de muestras saturadas.
    Salida: AudioReport con `errors` (bloqueantes) y `warnings` (informativos)."""
    errors, warnings = [], []
    try:
        arr = np.asarray(x, dtype=np.float64)
    except (TypeError, ValueError):
        return AudioReport(("La señal no es numérica.",), (), 0, 0.0, 0.0, -120.0, 0.0, 0)
    if arr.ndim != 1:
        errors.append(f"La señal debe ser mono (1 dimensión); tiene {arr.ndim}.")
        arr = arr.reshape(-1) if arr.ndim > 1 else arr.reshape(1)
    n = int(arr.size)
    if n == 0:
        return AudioReport(("La señal está vacía.",), (), 0, 0.0, 0.0, -120.0, 0.0, 0)

    finite = np.isfinite(arr)
    nan_count = int(n - finite.sum())
    if nan_count:
        errors.append(f"La señal contiene {nan_count} valores NaN/Inf.")
    data = arr[finite] if nan_count else arr
    duration = n / float(sample_rate)
    if duration < min_seconds:
        errors.append(f"Señal demasiado corta ({duration:.2f} s; mínimo {min_seconds} s).")
    if max_seconds is not None and duration > max_seconds:
        errors.append(f"Señal demasiado larga ({duration:.1f} s; máximo {max_seconds} s).")

    peak = float(np.max(np.abs(data))) if data.size else 0.0
    rms = float(np.sqrt(np.mean(data * data))) if data.size else 0.0
    rms_dbfs = 20.0 * np.log10(max(rms, 1e-10))
    clipping = float(np.mean(np.abs(data) >= CLIP_LEVEL)) if data.size else 0.0

    if peak > 1.0 + 1e-6:
        errors.append(f"Valores fuera de [-1, 1] (pico {peak:.2f}): ¿faltó normalizar enteros a float?")
    if peak == 0.0 and not nan_count:
        warnings.append("Silencio digital: todas las muestras son cero.")
    if clipping > max_clipping:
        warnings.append(f"Saturación: {clipping:.1%} de las muestras están recortadas.")
    return AudioReport(tuple(errors), tuple(warnings), n, duration, peak, rms_dbfs, clipping, nan_count)
```

`alertasilente/audio_validation.py` · `sanitize_waveform` (líneas 85–91)

```python
def sanitize_waveform(x) -> np.ndarray:
    """Devuelve una copia float32 mono con NaN/Inf reemplazados por 0 y valores en [-1, 1]."""
    arr = np.asarray(x, dtype=np.float64)
    if arr.ndim > 1:
        arr = arr.mean(axis=1) if arr.shape[-1] <= 8 else arr.reshape(-1)
    arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
    return np.clip(arr, -1.0, 1.0).astype(np.float32)
```

`alertasilente/audio_validation.py` · `require_valid` (líneas 94–99)

```python
def require_valid(x, **kwargs) -> np.ndarray:
    """Valida `x`; si hay errores lanza AudioValidationError, si no devuelve la señal saneada."""
    report = validate_waveform(x, **kwargs)
    if not report.ok:
        raise AudioValidationError(" ".join(report.errors))
    return sanitize_waveform(x)
```

`alertasilente/audio_io.py` · `sliding_windows` (líneas 62–69)

```python
def sliding_windows(x: np.ndarray, window: int, hop: int):
    """Generador de ventanas de longitud fija sobre una señal (complejidad O(N) en total)."""
    if window <= 0 or hop <= 0:
        raise ValueError("window y hop deben ser enteros positivos.")
    if len(x) < window:
        x = np.pad(x, (0, window - len(x)))
    for start in range(0, len(x) - window + 1, hop):
        yield x[start:start + window]
```

**13. Ruta / archivo exacto.** `alertasilente/audio_validation.py` líneas 41–82 (`validate_waveform`); `alertasilente/audio_validation.py` líneas 85–91 (`sanitize_waveform`); `alertasilente/audio_validation.py` líneas 94–99 (`require_valid`); `alertasilente/audio_io.py` líneas 62–69 (`sliding_windows`).

**14. Explicación.** `validate_waveform` nunca lanza excepciones por datos malos: acumula problemas en dos listas. Los **errores** impiden analizar; las **advertencias** (silencio digital, saturación) solo informan. `sanitize_waveform` reemplaza NaN/Inf por 0 y recorta a [-1, 1], y es lo que usa la tubería antes del modelo. `sliding_windows` produce ventanas de longitud fija con relleno de ceros si la señal es corta.

**15. Complejidad.** Tiempo O(N) (una pasada con NumPy por cada comprobación), memoria O(N) por las copias. `sliding_windows`: O(N) en total, O(W) por ventana.

**16. Ejemplo manual.** Señal de 1 s con pico 3.0: duración 16 000/16 000 = 1.0 s (válida); pico 3.0 > 1 → error «Valores fuera de [-1, 1]». Señal de 3 muestras: 3/16 000 = 0.0002 s < 0.1 s → error «Señal demasiado corta». Archivo de 3 s (48 000 muestras), ventana 32 000, avance 8 000: inicios 0, 8 000, 16 000 → 3 ventanas.

**17. Prueba automatizada.** `tests/test_a1_audio_validation.py` — ejecutable de forma individual:

```bash
python -m pytest tests/test_a1_audio_validation.py -v
python backend/main.py demo-algoritmos --algoritmo A1
```

**18. Resultado esperado.** El tono de 2 s se acepta sin observaciones; vacía, demasiado corta, con NaN, con enteros sin normalizar y estéreo se rechazan con mensaje claro; silencio digital y saturación se aceptan con advertencia.

**19. Resultado obtenido al ejecutar** (ejecutado al generar este documento)

Demostración:

```text
==============================================================================
A1 · Captura y validación de audio
  tono 440 Hz de 2 s (válido)                      -> ACEPTADA  sin observaciones
  señal vacía                                      -> RECHAZADA La señal está vacía.
  0,05 s (demasiado corta)                         -> RECHAZADA Señal demasiado corta (0.05 s; mínimo 0.1 s).
  contiene NaN                                     -> RECHAZADA La señal contiene 306 valores NaN/Inf.
  valores en +-32768 (enteros sin normalizar)      -> RECHAZADA Valores fuera de [-1, 1] (pico 16384.00): ¿faltó normalizar enteros a float?; Saturación: 99.5% de las muestras están recortadas.
  estéreo (2 dimensiones)                          -> RECHAZADA La señal debe ser mono (1 dimensión); tiene 2.
  silencio digital                                 -> ACEPTADA  Silencio digital: todas las muestras son cero.
  saturada (recortada)                             -> ACEPTADA  Saturación: 78.5% de las muestras están recortadas.
==============================================================================
```

Pruebas: `17 passed in 0.89s`

**20. Limitaciones y mejoras.** No detecta ruido de fondo constante ni micrófonos silenciados por el sistema operativo (solo silencio digital). Mejora posible: estimar la relación señal/ruido y avisar a la persona.


---

## A2 · Preprocesamiento y extracción de características {#a2}

**1. Nombre.** A2 · Preprocesamiento y extracción de características

**2. Finalidad.** Describir una ventana de audio con números interpretables (nivel, frecuencia dominante, brillo, energía por bandas) para el medidor de nivel, la puerta de silencio y las demostraciones.

**3. Problema que resuelve.** Analizar con el modelo cada ventana silenciosa desperdicia CPU, y la persona necesita ver si el micrófono 'oye' algo. Además, el curso exige mostrar procesamiento propio y no solo llamar a un modelo.

**4. Entradas.** Ventana `x` (float32, 16 kHz), longitud de tramo y avance (por defecto 1024/512), bandas de frecuencia.

**5. Salidas.** Matriz de tramos, RMS en dBFS, tasa de cruces por cero, centroide espectral (Hz), frecuencia dominante (Hz), proporciones de energía por banda, valor 0..1 del medidor de nivel y un diccionario resumen (`describe_window`).

**6. Variables principales.** `frame_len`, `hop`, `n_frames`, `spec` (espectro de potencia), `freqs`, `total`, `ratios`.

**7. Estructuras de datos.** Arreglos NumPy 1-D y 2-D, tupla de bandas `DEFAULT_BANDS`, diccionario resumen.

**8. Operadores y condicionales.** Aritméticos (`+ - * / **`), módulo de la FFT, comparaciones para máscaras (`freqs >= lo`), `np.where` como condicional vectorizado.

**9. Bucles y funciones.** `frame_signal` usa un `for i in range(n_frames)` explícito; `band_energy_ratios` recorre las bandas con `for j, (lo, hi) in enumerate(bands)`; el resto son funciones puras que se componen.

**10. Pseudocódigo**

```text
FUNCIÓN tramos(x, L, H): n <- 1 + (len(x) - L) // H
    PARA i DESDE 0 HASTA n-1: tramo[i] <- x[i·H : i·H + L]
FUNCIÓN frecuencia_dominante(tramo): w <- hann(L); E <- |FFT(tramo·w)|²; f <- k·fs/L
    SI máx(E) ≈ 0 DEVOLVER 0 SINO DEVOLVER f[argmáx(E)]
FUNCIÓN medidor(x): dB <- 20·log10(RMS(x)); DEVOLVER recortar((dB + 60) / 60, 0, 1)
```

**11. Diagrama de flujo**

![Diagrama de flujo de A2](img/flujo_A2.png)

**12. Implementación en Python** (extraída automáticamente del código fuente)

`alertasilente/features.py` · `frame_signal` (líneas 28–42)

```python
def frame_signal(x: np.ndarray, frame_len: int, hop: int) -> np.ndarray:
    """Corta `x` en tramos de `frame_len` muestras avanzando `hop`. Rellena con ceros si es corta.

    Complejidad: O(N) en tiempo y O(N·frame_len/hop) en memoria."""
    if frame_len <= 0 or hop <= 0:
        raise ValueError("frame_len y hop deben ser positivos.")
    x = np.asarray(x, dtype=np.float32)
    if len(x) < frame_len:
        x = np.pad(x, (0, frame_len - len(x)))
    n_frames = 1 + (len(x) - frame_len) // hop
    out = np.empty((n_frames, frame_len), dtype=np.float32)
    for i in range(n_frames):                      # bucle for explícito (Módulo: estructuras repetitivas)
        start = i * hop
        out[i] = x[start:start + frame_len]
    return out
```

`alertasilente/features.py` · `dominant_frequency` (líneas 71–76)

```python
def dominant_frequency(frames: np.ndarray, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Frecuencia (Hz) del pico del espectro en cada tramo; 0 si el tramo es silencio."""
    spec = power_spectrum(frames)
    freqs = np.fft.rfftfreq(frames.shape[1], d=1.0 / sample_rate)
    peaks = freqs[np.argmax(spec, axis=1)]
    return np.where(spec.max(axis=1) > 1e-12, peaks, 0.0)
```

`alertasilente/features.py` · `band_energy_ratios` (líneas 79–88)

```python
def band_energy_ratios(frames: np.ndarray, sample_rate: int = SAMPLE_RATE, bands=DEFAULT_BANDS) -> np.ndarray:
    """Proporción de la energía en cada banda de frecuencia. Forma: (n_tramos, n_bandas)."""
    spec = power_spectrum(frames)
    freqs = np.fft.rfftfreq(frames.shape[1], d=1.0 / sample_rate)
    total = np.maximum(spec.sum(axis=1), 1e-12)
    ratios = np.empty((frames.shape[0], len(bands)))
    for j, (lo, hi) in enumerate(bands):
        mask = (freqs >= lo) & (freqs < hi)
        ratios[:, j] = spec[:, mask].sum(axis=1) / total
    return ratios
```

`alertasilente/features.py` · `level_meter` (líneas 91–97)

```python
def level_meter(window: np.ndarray) -> float:
    """Convierte el nivel RMS de una ventana a un valor 0..1 para una barra (de -60 a 0 dBFS)."""
    if len(window) == 0:
        return 0.0
    rms = float(np.sqrt(np.mean(np.square(window, dtype=np.float64))))
    db = 20.0 * np.log10(max(rms, 1e-10))
    return float(min(1.0, max(0.0, (db - FLOOR_DBFS) / -FLOOR_DBFS)))
```

**13. Ruta / archivo exacto.** `alertasilente/features.py` líneas 28–42 (`frame_signal`); `alertasilente/features.py` líneas 71–76 (`dominant_frequency`); `alertasilente/features.py` líneas 79–88 (`band_energy_ratios`); `alertasilente/features.py` líneas 91–97 (`level_meter`).

**14. Explicación.** Se corta la señal en tramos cortos y estacionarios, se aplica una ventana de Hann para suavizar los bordes y se calcula la FFT. De la potencia por frecuencia salen el pico (frecuencia dominante), el promedio ponderado (centroide) y la proporción por banda. El medidor convierte el nivel RMS a una escala lineal 0..1 entre -60 y 0 dBFS.

**15. Complejidad.** `frame_signal` O(N); FFT por tramo O(L log L) → total O(F·L log L) con F ≈ N/H tramos. Memoria O(F·L).

**16. Ejemplo manual.** x = [0,1,2,…,9], L=4, H=2 → n = 1 + (10-4)//2 = 4 tramos: [0,1,2,3], [2,3,4,5], [4,5,6,7], [6,7,8,9]. Cruces por cero de [1,-1,1,-1,1,-1] = 5 cambios de 5 pares = 1.0.

**17. Prueba automatizada.** `tests/test_a2_features.py` — ejecutable de forma individual:

```bash
python -m pytest tests/test_a2_features.py -v
python backend/main.py demo-algoritmos --algoritmo A2
```

**18. Resultado esperado.** Un tono de 440 Hz da frecuencia dominante ≈ 440 Hz (±16 Hz de resolución), 61 tramos para 2 s, 100 % de energía en la banda grave y un medidor mayor para la señal fuerte que para la 40 dB más baja.

**19. Resultado obtenido al ejecutar** (ejecutado al generar este documento)

Demostración:

```text
==============================================================================
A2 · Preprocesamiento y características (NumPy propio)
  Tono de 440 Hz + ruido: 32000 muestras -> 61 tramos de 1024 (avance 512)
  Nivel RMS = -11.0 dBFS | frecuencia dominante = 438 Hz | centroide = 444 Hz | cruces por cero = 0.055
  Energía por banda: 0-500Hz: 100%, 500-2000Hz: 0%, 2000-8000Hz: 0%
  Medidor de nivel (0..1): fuerte = 0.82, 40 dB más bajo = 0.15
==============================================================================
```

Pruebas: `9 passed in 0.07s`

**20. Limitaciones y mejoras.** La resolución en frecuencia es fs/L = 15,6 Hz. No se usan MFCC porque YAMNet calcula su propio espectrograma log-mel interno. Mejora posible: añadir un detector de actividad de voz propio para subtítulos.


---

## A3 · Clasificación de sonidos (YAMNet + agregación propia) {#a3}

**1. Nombre.** A3 · Clasificación de sonidos (YAMNet + agregación propia)

**2. Finalidad.** Convertir una ventana de 2 s en 521 puntajes de sonidos (AudioSet) y quedarse con el máximo por clase de varios sub-fragmentos.

**3. Problema que resuelve.** YAMNet analiza 0,975 s por vez (15 600 muestras); un sonido breve como un golpe puede ocupar solo una parte de la ventana de 2 s.

**4. Entradas.** Ventana saneada de 32 000 muestras float32, modelo `yamnet.tflite` y su mapa de 521 clases.

**5. Salidas.** `AnalysisResult`: nombres de clase, puntajes máximos (521), puntajes por sub-fragmento (usados como características para A8).

**6. Variables principales.** `FRAME=15 600`, `HOP=7 680`, `frames` (matriz sub-fragmentos × 521), `scores`.

**7. Estructuras de datos.** Arreglos NumPy (n_sub × 521), lista de nombres, dataclass `AnalysisResult`, interfaz abstracta `AudioModel` (varios modelos intercambiables).

**8. Operadores y condicionales.** Comparaciones, `max`/`mean` por columna, condicionales para elegir 'max' o 'mean', división entera.

**9. Bucles y funciones.** Comprensión de lista sobre `subframe_starts(...)`: un `for` por sub-fragmento que invoca al intérprete TFLite; funciones `aggregate_scores` y `subframe_starts` puras.

**10. Pseudocódigo**

```text
FUNCIÓN analizar(ventana):
    SI len(ventana) < 15600: rellenar con ceros
    PARA cada inicio s EN {0, 7680, 15360, ...} (mientras s + 15600 <= len):
        puntajes[s] <- TFLite(ventana[s : s+15600])      # 521 valores
    máximos <- máx por columna de puntajes              # aggregate_scores("max")
    DEVOLVER (nombres, máximos, puntajes)
```

**11. Diagrama de flujo**

![Diagrama de flujo de A3](img/flujo_A3.png)

**12. Implementación en Python** (extraída automáticamente del código fuente)

`alertasilente/classifier.py` · `subframe_starts` (líneas 23–29)

```python
def subframe_starts(n_samples: int, frame: int, hop: int) -> range:
    """Índices de inicio de los sub-fragmentos de `frame` muestras con avance `hop`.

    Ejemplo: 32 000 muestras, frame 15 600, hop 7 680 -> 0, 7 680, 15 360 (3 sub-fragmentos)."""
    if frame <= 0 or hop <= 0:
        raise ValueError("frame y hop deben ser positivos.")
    return range(0, max(n_samples - frame, 0) + 1, hop)
```

`alertasilente/classifier.py` · `aggregate_scores` (líneas 32–42)

```python
def aggregate_scores(frames: np.ndarray, mode: str = "max") -> np.ndarray:
    """Combina los puntajes de varios sub-fragmentos (filas) en un vector por clase.

    'max'  : el mejor puntaje de cada clase (bueno para sonidos breves como golpes);
    'mean' : el promedio (más estable ante picos aislados)."""
    frames = np.atleast_2d(np.asarray(frames, dtype=np.float32))
    if mode == "max":
        return frames.max(axis=0)
    if mode == "mean":
        return frames.mean(axis=0)
    raise ValueError("mode debe ser 'max' o 'mean'.")
```

`alertasilente/classifier.py` · `YamnetTFLiteModel.analyze` (líneas 127–134)

```python
    def analyze(self, waveform: np.ndarray) -> AnalysisResult:
        wav = sanitize_waveform(waveform)
        if len(wav) < self.FRAME:
            wav = np.pad(wav, (0, self.FRAME - len(wav)))
        frames = np.stack([self._scores(wav[s:s + self.FRAME])
                           for s in subframe_starts(len(wav), self.FRAME, self.HOP)])
        return AnalysisResult(self.class_names, aggregate_scores(frames, "max"),
                              frames.mean(axis=0), frames)
```

**13. Ruta / archivo exacto.** `alertasilente/classifier.py` líneas 23–29 (`subframe_starts`); `alertasilente/classifier.py` líneas 32–42 (`aggregate_scores`); `alertasilente/classifier.py` líneas 127–134 (`YamnetTFLiteModel.analyze`).

**14. Explicación.** **Qué es nuestro y qué no:** la red neuronal YAMNet (Google, Apache 2.0) es un modelo preentrenado que usamos como biblioteca. Lo desarrollado por el proyecto es: el recorte en sub-fragmentos (`subframe_starts`), la agregación (`aggregate_scores`), la inyección de dependencias para probarlo sin el modelo real, la validación del mapa de clases y todo lo que viene después (A4–A7). El máximo se prefiere a la media porque los sonidos breves (golpes, vidrios) quedarían diluidos.

**15. Complejidad.** Agregación O(S·C) con S sub-fragmentos y C=521 clases. La inferencia TFLite es una constante por sub-fragmento: medido ≈ 8 ms por ventana (3 sub-fragmentos) en CPU.

**16. Ejemplo manual.** Ventana 32 000, FRAME 15 600, HOP 7 680 → inicios 0, 7 680, 15 360 (15 360 + 15 600 = 30 960 ≤ 32 000; el siguiente 23 040 + 15 600 > 32 000). Puntajes de 3 sub-fragmentos para 2 clases [[.1,.9],[.8,.1],[.3,.2]] → máximo [.8,.9]; media [.4,.4].

**17. Prueba automatizada.** `tests/test_a3_classifier.py` — ejecutable de forma individual:

```bash
python -m pytest tests/test_a3_classifier.py -v
python backend/main.py demo-algoritmos --algoritmo A3
```

**18. Resultado esperado.** Inicios [0, 7680, 15360]; máximo [0.8, 0.9, 0.7] y media [0.4, 0.4, 0.37]; el adaptador con intérprete falso invoca 3 veces el modelo y devuelve el máximo; con el modelo real un golpe de puerta supera el umbral de la regla «knock».

**19. Resultado obtenido al ejecutar** (ejecutado al generar este documento)

Demostración:

```text
==============================================================================
A3 · Clasificación de sonidos (YAMNet + agregación propia de sub-fragmentos)
  Ventana de 2 s = 32000 muestras -> sub-fragmentos de 15600 que empiezan en [0, 7680, 15360]
  Agregación de ejemplo (3 sub-fragmentos x 3 clases): max = [0.8, 0.9, 0.7], media = [0.4, 0.4, 0.37]
  1-31482-A-42.wav (ESC-50: siren) 8.2 ms | top-3: Opera 0.26, Siren 0.20, Speech 0.20
    regla «Sirena»: confianza 0.20 vs umbral 0.40 -> no supera el umbral
  1-101336-A-30.wav (ESC-50: door_wood_knock) 9.1 ms | top-3: Door 0.67, Knock 0.67, Tap 0.20
    regla «Golpes en la puerta»: confianza 0.67 vs umbral 0.35 -> ACIERTO
  1-187207-A-20.wav (ESC-50: crying_baby) 6.7 ms | top-3: Speech 0.59, Child speech, kid speaking 0.15, Slap, smack 0.08
    regla «Llanto de bebé»: confianza 0.02 vs umbral 0.40 -> no supera el umbral
==============================================================================
INFO: Created TensorFlow Lite XNNPACK delegate for CPU.
```

Pruebas: `6 passed, 1 skipped in 0.04s`

**20. Limitaciones y mejoras.** Dependemos de las 521 clases de AudioSet: no existen «timbre de casa» ni «alarma de humo» específicos (por eso A8). No hay ajuste fino del modelo. Mejora posible: calibrar los puntajes por regla con datos locales.


---

## A4 · Selección por umbral con sensibilidad {#a4}

**1. Nombre.** A4 · Selección por umbral con sensibilidad

**2. Finalidad.** Decidir si una confianza es suficiente para considerarla un «acierto» de una categoría, con una sensibilidad que la persona controla.

**3. Problema que resuelve.** Cada categoría tiene un costo de error distinto: perder una sirena es peor que avisar un ladrido de más. Un umbral fijo no sirve para todas las personas.

**4. Entradas.** Confianza `c` ∈ [0,1], confianza mínima base de la regla `m`, sensibilidad `s` ∈ [0,1].

**5. Salidas.** Umbral efectivo `t` y decisión booleana `acierto`.

**6. Variables principales.** `min_confidence`, `sensitivity`, `thr`, `confidence`.

**7. Estructuras de datos.** Dataclass `Settings` y `AlertRule`, diccionario de reglas.

**8. Operadores y condicionales.** Aritmética `m + (0.5 - s)·0.4`, comparación `>=`, `min`/`max` para recortar a [0.05, 0.95].

**9. Bucles y funciones.** Se aplica dentro del `for rule in rules` del motor (A6); `threshold_for` e `is_hit` son funciones de una línea.

**10. Pseudocódigo**

```text
FUNCIÓN umbral(m, s): t <- m + (0.5 - s) * 0.4; DEVOLVER recortar(t, 0.05, 0.95)
FUNCIÓN acierto(c, t): DEVOLVER c >= t
```

**11. Diagrama de flujo**

![Diagrama de flujo de A4](img/flujo_A4.png)

**12. Implementación en Python** (extraída automáticamente del código fuente)

`alertasilente/alert_engine.py` · `is_hit` (líneas 30–32)

```python
def is_hit(confidence: float, threshold: float) -> bool:
    """A4 · Una ventana "acierta" si la confianza alcanza el umbral (comparación >=)."""
    return confidence >= threshold
```

`alertasilente/config.py` · `Settings.threshold_for` (líneas 240–245)

```python
    def threshold_for(self, min_confidence: float) -> float:
        """A4 · Umbral efectivo. Sensibilidad alta baja el umbral; sensibilidad baja lo sube.

        umbral = min_confianza + (0.5 - sensibilidad) * 0.4, recortado a [0.05, 0.95]."""
        thr = min_confidence + (0.5 - self.sensitivity) * 0.4
        return min(0.95, max(0.05, thr))
```

**13. Ruta / archivo exacto.** `alertasilente/alert_engine.py` líneas 30–32 (`is_hit`); `alertasilente/config.py` líneas 240–245 (`Settings.threshold_for`).

**14. Explicación.** Con sensibilidad 0,5 el umbral es la confianza base. Subir la sensibilidad a 1 resta 0,2 (más avisos); bajarla a 0 suma 0,2 (menos avisos). La comparación es `>=`: una confianza exactamente igual al umbral SÍ cuenta.

**15. Complejidad.** O(1) por categoría y ventana; O(R) por ventana con R=10 reglas.

**16. Ejemplo manual.** Regla timbre, m=0.35. s=0.0 → t = 0.35 + 0.5·0.4 = 0.55; s=0.5 → 0.35; s=1.0 → 0.35 − 0.2 = 0.15. Con c=0.20: acierto solo si s=1.0.

**17. Prueba automatizada.** `tests/test_a4_threshold.py` — ejecutable de forma individual:

```bash
python -m pytest tests/test_a4_threshold.py -v
python backend/main.py demo-algoritmos --algoritmo A4
```

**18. Resultado esperado.** Umbrales 0.55 / 0.35 / 0.15; confianza 0.35 con umbral 0.35 → acierto; 0.3499 → no; el umbral nunca sale de [0.05, 0.95]; más sensibilidad nunca sube el umbral.

**19. Resultado obtenido al ejecutar** (ejecutado al generar este documento)

Demostración:

```text
==============================================================================
A4 · Umbrales con sensibilidad
  Regla «Timbre»: confianza mínima base = 0.35
  sensibilidad 0.0 -> umbral 0.55 | conf 0.20: no, conf 0.35: no, conf 0.50: no
  sensibilidad 0.5 -> umbral 0.35 | conf 0.20: no, conf 0.35: ACIERTO, conf 0.50: ACIERTO
  sensibilidad 1.0 -> umbral 0.15 | conf 0.20: ACIERTO, conf 0.35: ACIERTO, conf 0.50: ACIERTO
==============================================================================
```

Pruebas: `6 passed in 0.02s`

**20. Limitaciones y mejoras.** La relación lineal es una decisión de diseño, no un resultado estadístico. La calibración por clase con ESC-50 no mejoró de forma significativa en la prueba (ver evaluación), por eso se conservan los umbrales originales.


---

## A5 · Consenso temporal k-de-n {#a5}

**1. Nombre.** A5 · Consenso temporal k-de-n

**2. Finalidad.** Evitar falsas alarmas por picos aislados: una categoría se confirma solo si acierta en al menos k de las últimas n ventanas.

**3. Problema que resuelve.** Un ruido breve puede superar el umbral una sola vez. Exigir ventanas consecutivas (versión original) hacía perder sonidos reales intermitentes.

**4. Entradas.** Resultado booleano de cada ventana (acierto/no), parámetros k y n.

**5. Salidas.** Número de aciertos en la memoria y si se alcanza k.

**6. Variables principales.** `_hist` (cola de booleanos), `n` (capacidad), `k`.

**7. Estructuras de datos.** `collections.deque(maxlen=n)`: cola circular que descarta sola el elemento más antiguo; diccionario `clave → TemporalConsensus`.

**8. Operadores y condicionales.** `sum` de booleanos, comparación `>=`, `append`.

**9. Bucles y funciones.** La memoria se actualiza una vez por ventana; el cálculo de aciertos recorre la cola (n ≤ 10).

**10. Pseudocódigo**

```text
CLASE Consenso(n): cola <- vacía con capacidad n
MÉTODO actualizar(acierto): añadir acierto al final (si excede n se descarta el más antiguo); DEVOLVER cantidad de VERDADEROS
MÉTODO confirmado(k): DEVOLVER cantidad de VERDADEROS >= k
```

**11. Diagrama de flujo**

![Diagrama de flujo de A5](img/flujo_A5.png)

**12. Implementación en Python** (extraída automáticamente del código fuente)

`alertasilente/alert_engine.py` · `TemporalConsensus` (líneas 36–68)

```python
class TemporalConsensus:
    """A5 · Consenso temporal k-de-n: se confirma si hubo al menos k aciertos en las últimas n ventanas.

    Estructura de datos: `deque` de tamaño máximo n (cola circular). Cada actualización cuesta
    O(1) amortizado (`append`) y la consulta O(n) con n pequeño (<= 10). Memoria O(n)."""

    def __init__(self, n: int = 3):
        if n < 1:
            raise ValueError("n debe ser >= 1.")
        self._hist: deque = deque(maxlen=n)

    @property
    def n(self) -> int:
        return self._hist.maxlen

    def resize(self, n: int) -> None:
        """Cambia n conservando los resultados más recientes."""
        if n != self._hist.maxlen:
            self._hist = deque(self._hist, maxlen=max(1, n))

    def update(self, hit: bool) -> int:
        """Registra el resultado de la ventana actual y devuelve cuántos aciertos hay en la memoria."""
        self._hist.append(bool(hit))
        return sum(self._hist)

    def satisfied(self, k: int) -> bool:
        return sum(self._hist) >= k

    def hits(self) -> int:
        return sum(self._hist)

    def reset(self) -> None:
        self._hist.clear()
```

**13. Ruta / archivo exacto.** `alertasilente/alert_engine.py` líneas 36–68 (`TemporalConsensus`).

**14. Explicación.** Cada categoría tiene su propia cola. Con k=2 y n=3, dos aciertos dentro de tres ventanas consecutivas (aunque no seguidas) confirman la alarma. Tras emitir la alerta la cola se vacía para no confirmar dos veces con los mismos aciertos.

**15. Complejidad.** `update` O(1) amortizado; consulta O(n) con n ≤ 10; memoria O(n) por categoría.

**16. Ejemplo manual.** Aciertos [0,1,0,1,1,0,0,1,0,0], k=2, n=3: ventana 3 → memoria [1,0,1] → 2 aciertos → confirma; ventana 4 → [0,1,1] → confirma; ventana 5 → [1,1,0] → confirma; ventana 6 → [1,0,0] → 1 → no.

**17. Prueba automatizada.** `tests/test_a5_consensus.py` — ejecutable de forma individual:

```bash
python -m pytest tests/test_a5_consensus.py -v
python backend/main.py demo-algoritmos --algoritmo A5
```

**18. Resultado esperado.** Confirmaciones en las ventanas 3, 4 y 5 (de 0 a 9); la memoria nunca excede n; `resize` conserva lo más reciente.

**19. Resultado obtenido al ejecutar** (ejecutado al generar este documento)

Demostración:

```text
==============================================================================
A5 · Consenso temporal k-de-n (k=2, n=3)
  ventana:  0  1  2  3  4  5  6  7  8  9
  acierto:  0  1  0  1  1  0  0  1  0  0
  confirma:  .  .  . SI SI SI  .  .  .  .
==============================================================================
```

Pruebas: `2 passed in 0.02s`

**20. Limitaciones y mejoras.** k y n son fijos para todas las categorías salvo la excepción por regla (vidrio roto k=1) y las críticas (k=1). En la prueba, 2-de-3 dio mejor F1 (0,798) que sin consenso (0,789), 2 consecutivas (0,770) y 3-de-5 (0,745).


---

## A6 · Priorización y generación de alertas {#a6}

**1. Nombre.** A6 · Priorización y generación de alertas

**2. Finalidad.** Combinar umbral + consenso + prioridad para producir, ventana a ventana, la lista ordenada de alertas que la persona debe ver primero.

**3. Problema que resuelve.** Pueden sonar varios eventos a la vez; las emergencias (alarma de incendio) deben avisar de inmediato y mostrarse antes que un ladrido.

**4. Entradas.** `AnalysisResult` (o `None` si hubo silencio), predicción de sonido propio opcional, reloj `now`, ajustes y reglas.

**5. Salidas.** Lista de `Alert` ordenada (prioridad descendente, luego confianza) y una traza `last_trace` que explica cada decisión.

**6. Variables principales.** `observed`, `hits_now`, `needed`, `priority`, `repeats`, `trace`, `emitted`.

**7. Estructuras de datos.** Diccionarios (`observed`, `_consensus`), listas, dataclass `Alert`, `IntEnum` `Priority`, `RLock` para hilos.

**8. Operadores y condicionales.** `>=` entre prioridades, `and/or`, `continue` para saltar categorías, ordenamiento con clave compuesta `(prioridad, confianza)`.

**9. Bucles y funciones.** Doble: `for rule in reglas` (puntúa) y `for key in claves` (confirma, enfría y emite); `sorted(..., reverse=True)`.

**10. Pseudocódigo**

```text
FUNCIÓN procesar(resultado, ahora):
    PARA cada regla activa: conf <- mejor puntaje de sus etiquetas; acierto <- conf >= umbral(regla)
    PARA cada clave (en orden determinista):
        aciertos <- consenso[clave].actualizar(acierto)
        SI NO acierto: siguiente
        k <- 1 SI prioridad >= CRÍTICA SINO (k de la regla O k global)
        SI aciertos < k: siguiente
        SI NO enfriamiento.listo(clave, ahora): enfriamiento.suprimir(clave); siguiente
        repeticiones <- 1 + enfriamiento.marcar(clave, ahora); consenso[clave].reiniciar(); emitir alerta
    DEVOLVER alertas ordenadas por (prioridad, confianza) descendente
```

**11. Diagrama de flujo**

![Diagrama de flujo de A6](img/flujo_A6.png)

**12. Implementación en Python** (extraída automáticamente del código fuente)

`alertasilente/alert_engine.py` · `required_hits` (líneas 99–103)

```python
def required_hits(priority: Priority, rule_k: Optional[int], default_k: int) -> int:
    """A6 · Cuántos aciertos exige una categoría: las críticas avisan de inmediato (1)."""
    if priority >= Priority.CRITICAL:
        return 1
    return rule_k if rule_k is not None else default_k
```

`alertasilente/alert_engine.py` · `sort_alerts` (líneas 106–108)

```python
def sort_alerts(alerts: list) -> list:
    """A6 · Ordena alertas simultáneas: primero la de mayor prioridad y, a igualdad, la de mayor confianza."""
    return sorted(alerts, key=lambda a: (int(a.priority), a.confidence), reverse=True)
```

`alertasilente/alert_engine.py` · `AlertEngine._process` (líneas 174–217)

```python
    def _process(self, result, custom, now: float) -> list:
        observed = {}   # clave -> (regla, confianza, ¿supera umbral?)
        if result is not None:
            for rule in self.rules.values():
                if self.settings.is_enabled(rule.key):
                    conf = result.score_of(rule.patterns)
                    observed[rule.key] = (rule, conf, is_hit(conf, self.settings.threshold_for(rule.min_confidence)))
        for name in self.settings.custom_sounds:
            rule = self._custom_rule(name)
            conf = custom[1] if (custom and custom[0] == name) else 0.0
            observed[rule.key] = (rule, conf, is_hit(conf, self.settings.threshold_for(rule.min_confidence)))

        alerts, trace = [], []
        n = self.history_len
        # Orden determinista (reglas en su orden y luego las claves antiguas): evita depender del hash de `set`
        # y asegura que Python y Kotlin ordenen igual las alertas empatadas.
        for key in list(observed) + sorted(k for k in self._consensus if k not in observed):
            rule, conf, hit = observed.get(key, (None, 0.0, False))
            cons = self._consensus.setdefault(key, TemporalConsensus(n))
            cons.resize(n)
            hits_now = cons.update(hit)
            if rule is None or not hit:
                continue
            is_custom = key.startswith(CUSTOM_PREFIX)
            priority = rule.priority if is_custom else self.settings.priority_for(rule)
            needed = required_hits(priority, rule.confirm_windows, self.confirm_windows)
            step = {"key": key, "confidence": round(float(conf), 3), "hits": hits_now, "needed": needed,
                    "cooldown_blocked": False, "fired": False}
            trace.append(step)
            if hits_now < needed:
                continue
            if not self._gate.ready(key, now, rule.cooldown_s):
                self._gate.suppress(key)
                step["cooldown_blocked"] = True
                continue
            repeats = 1 + self._gate.mark(key, now)
            cons.reset()
            step["fired"] = True
            alerts.append(Alert(key=key, title=rule.label_es, message=rule.message_es, priority=priority,
                                confidence=float(conf), icon=rule.icon, color=rule.color,
                                source="custom" if is_custom else "builtin", repeats=repeats))
        self.last_trace = trace
        self.emitted += len(alerts)
        return sort_alerts(alerts)
```

**13. Ruta / archivo exacto.** `alertasilente/alert_engine.py` líneas 99–103 (`required_hits`); `alertasilente/alert_engine.py` líneas 106–108 (`sort_alerts`); `alertasilente/alert_engine.py` líneas 174–217 (`AlertEngine._process`).

**14. Explicación.** Las alertas **críticas** necesitan un solo acierto (reacción inmediata). Las demás usan k de n global o el k propio de la regla (vidrio roto: 1). Cuando dos alertas salen en la misma ventana, la de mayor prioridad va primero. `last_trace` registra por qué se emitió o se esperó, útil en la demo.

**15. Complejidad.** O(R) por ventana (R=10 reglas + sonidos propios) más O(A log A) para ordenar A ≤ R alertas; memoria O(R·n).

**16. Ejemplo manual.** Puntajes Fire alarm .6, Dog .9, Doorbell .7. Ventana 0: fire_alarm (crítica, umbral .30, k=1) → alerta; dog (baja .5 → acierto 1 de 2) y doorbell (.35 → 1 de 2) esperan. Ventana 1: doorbell (Normal) y dog_bark (Baja) alcanzan 2 aciertos → orden: Timbre, Ladrido.

**17. Prueba automatizada.** `tests/test_a6_priority_alerts.py` — ejecutable de forma individual:

```bash
python -m pytest tests/test_a6_priority_alerts.py -v
python backend/main.py demo-algoritmos --algoritmo A6
```

**18. Resultado esperado.** Ventana 0 → [fire_alarm]; ventana 1 → [doorbell, dog_bark]; ventana 2 → sin alertas por enfriamiento; orden Incendio > Timbre > Ladrido; categoría desactivada no avisa; cambio de prioridad se respeta; el motor soporta 4 hilos a la vez sin errores.

**19. Resultado obtenido al ejecutar** (ejecutado al generar este documento)

Demostración:

```text
==============================================================================
A6 · Priorización y generación de alertas simultáneas
  ventana 0: Alarma de incendio [Crítica, 0.60]
  ventana 1: Timbre [Normal, 0.70], Ladrido [Baja, 0.90]
  ventana 2: sin alertas (esperando confirmación)
  Aciertos exigidos: crítica = 1, normal = 2, vidrio roto (regla k=1) = 1
  Orden de entrega de [Ladrido(baja .95), Incendio(crítica .30), Timbre(normal .80)]: Incendio > Timbre > Ladrido
==============================================================================
```

Pruebas: `12 passed in 0.34s`

**20. Limitaciones y mejoras.** No distingue una sirena lejana de una cercana (no hay estimación de distancia ni dirección). Los sonidos propios usan un umbral fijo de 0,55. Con dos sonidos simultáneos la detección conjunta es baja (ver evaluación).


---

## A7 · Supresión de notificaciones duplicadas (enfriamiento) {#a7}

**1. Nombre.** A7 · Supresión de notificaciones duplicadas (enfriamiento)

**2. Finalidad.** Evitar que un mismo timbre continuo genere decenas de avisos: tras avisar, la categoría queda en silencio un tiempo y se cuenta cuántos duplicados se suprimieron.

**3. Problema que resuelve.** Con ventanas cada 0,5 s, un timbre de 10 s produciría 20 notificaciones y la persona dejaría de confiar en la aplicación.

**4. Entradas.** Clave de categoría, instante `now` (s) y duración de enfriamiento por regla (5–15 s).

**5. Salidas.** Decisión `listo` (booleano), conteo de suprimidos que se informa como `repeats` en la siguiente alerta.

**6. Variables principales.** `_last` (último aviso por clave), `suppressed` (duplicados por clave), `now`, `cooldown_s`.

**7. Estructuras de datos.** Dos diccionarios (`dict[str, float]` y `dict[str, int]`): búsqueda y actualización O(1).

**8. Operadores y condicionales.** Resta `now - last`, comparación `>=`, `dict.get`/`dict.pop` con valor por defecto, `or`.

**9. Bucles y funciones.** Se consulta una vez por categoría y ventana desde el motor; la demostración recorre 40 ventanas con `while`.

**10. Pseudocódigo**

```text
FUNCIÓN listo(clave, ahora, enfriamiento): DEVOLVER (no hubo aviso previo) O (ahora - último[clave] >= enfriamiento)
FUNCIÓN marcar(clave, ahora): último[clave] <- ahora; DEVOLVER y borrar suprimidos[clave] (o 0)
FUNCIÓN suprimir(clave): suprimidos[clave] <- suprimidos[clave] + 1
```

**11. Diagrama de flujo**

![Diagrama de flujo de A7](img/flujo_A7.png)

**12. Implementación en Python** (extraída automáticamente del código fuente)

`alertasilente/alert_engine.py` · `CooldownGate` (líneas 72–95)

```python
class CooldownGate:
    """A7 · Supresión de notificaciones duplicadas: tras avisar, la categoría se silencia `cooldown_s`.

    Estructuras: dos diccionarios (último aviso y conteo de avisos suprimidos). Cada consulta es O(1)."""

    def __init__(self):
        self._last: dict = {}
        self.suppressed: dict = {}

    def ready(self, key: str, now: float, cooldown_s: float) -> bool:
        last = self._last.get(key)
        return last is None or (now - last) >= cooldown_s

    def mark(self, key: str, now: float) -> int:
        """Registra un aviso emitido; devuelve cuántos duplicados se suprimieron desde el anterior."""
        self._last[key] = now
        return self.suppressed.pop(key, 0)

    def suppress(self, key: str) -> None:
        self.suppressed[key] = self.suppressed.get(key, 0) + 1

    def reset(self) -> None:
        self._last.clear()
        self.suppressed.clear()
```

**13. Ruta / archivo exacto.** `alertasilente/alert_engine.py` líneas 72–95 (`CooldownGate`).

**14. Explicación.** El reloj es **inyectable**: en vivo usa `time.monotonic`; al procesar un archivo se usa el tiempo del audio. Así el modo sin conexión se comporta como el real (la versión original usaba el reloj de pared y colapsaba 30 s de audio en un único aviso) y las pruebas son deterministas.

**15. Complejidad.** O(1) por consulta; memoria O(R) (una entrada por categoría).

**16. Ejemplo manual.** Timbre continuo cada 0,5 s con enfriamiento 8 s: avisa en t=0 (resume 1), suprime las ventanas de 0,5 a 7,5 s (15 duplicados), avisa en t=8 (resume 16: 15 suprimidos + 1), suprime y avisa en t=16 (16). En 20 s: 3 avisos en lugar de 40 detecciones.

**17. Prueba automatizada.** `tests/test_a7_cooldown.py` — ejecutable de forma individual:

```bash
python -m pytest tests/test_a7_cooldown.py -v
python backend/main.py demo-algoritmos --algoritmo A7
```

**18. Resultado esperado.** Avisos en t = 0.0, 8.0 y 16.0 con resúmenes 1, 16 y 16; 3 avisos en lugar de 40; la frontera exacta (8,0 s) ya permite avisar (`>=`).

**19. Resultado obtenido al ejecutar** (ejecutado al generar este documento)

Demostración:

```text
==============================================================================
A7 · Supresión de duplicados (enfriamiento de 8 s)
  Detección continua cada 0,5 s durante 20 s:
   t= 0.0s AVISO (resume 1 detección/es)
   t= 8.0s AVISO (resume 16 detección/es)
   t=16.0s AVISO (resume 16 detección/es)
  3 avisos en lugar de 40 detecciones.
==============================================================================
```

Pruebas: `4 passed in 0.05s`

**20. Limitaciones y mejoras.** El enfriamiento es fijo por categoría (no depende de la intensidad). Una sirena que se acerca sin interrupción solo avisa cada 6 s. Mejora posible: re-avisar si la confianza sube mucho.


---

## A8 · Sonidos personalizados (aprendizaje con pocos ejemplos) {#a8}

**1. Nombre.** A8 · Sonidos personalizados (aprendizaje con pocos ejemplos)

**2. Finalidad.** Que la persona registre SU timbre, microondas o alarma con 3 a 10 ejemplos y que el sistema lo reconozca, sin enviar audio a ningún servidor.

**3. Problema que resuelve.** AudioSet no contiene el timbre específico de una casa. Entrenar una red desde cero con 5 ejemplos es imposible; en cambio se puede entrenar un clasificador pequeño sobre las características de YAMNet.

**4. Entradas.** Características por fragmento (521 puntajes por fragmento de 0,975 s) de ejemplos del sonido y de fondo ambiental; método (`softmax` o `centroid`).

**5. Salidas.** Reporte de entrenamiento (muestras, exactitud y exactitud balanceada por validación cruzada agrupada) y, al predecir, `(nombre, probabilidad media)`.

**6. Variables principales.** `_frames` (ejemplos por nombre), `W`, `b` (pesos), `mean`/`std` (estandarización), `lr`, `epochs`, `l2`, `loss_history`.

**7. Estructuras de datos.** Diccionario nombre → lista de matrices, matrices NumPy, archivo `.npz` (sin pickle), lista de pliegues de validación.

**8. Operadores y condicionales.** Álgebra lineal (`X @ W + b`), `softmax`, `log`, comparaciones, condicionales de validación (mínimo de ejemplos, fondo obligatorio, consentimiento).

**9. Bucles y funciones.** Descenso del gradiente: `for _ in range(epochs)`; validación cruzada: `for test_idx in group_k_fold(...)`; carga/guardado de ejemplos con `for`.

**10. Pseudocódigo**

```text
ENTRENAR: exigir >= 3 ejemplos por clase y la clase «fondo»
    X, y, grupo <- apilar fragmentos (grupo = ejemplo de origen); si todo X ∈ [0,1]: X <- logit(X)
    estandarizar X (media 0, desv. 1); W, b <- ceros
    REPETIR epochs veces: P <- softmax(X·W + b); grad <- Xᵀ(P − Y)·peso/n + l2·W; W <- W − lr·grad
    VALIDACIÓN: dividir por ejemplo de origen (group_k_fold), reentrenar y medir exactitud en cada pliegue
PREDECIR(ventana): P <- softmax(estandarizar(frames)·W + b); DEVOLVER mejor clase propia con su probabilidad MEDIA
```

**11. Diagrama de flujo**

![Diagrama de flujo de A8](img/flujo_A8.png)

**12. Implementación en Python** (extraída automáticamente del código fuente)

`alertasilente/custom_sounds.py` · `Standardizer` (líneas 38–52)

```python
class Standardizer:
    """z = (x - media) / desviación, con un piso en la desviación para no amplificar ruido."""

    def __init__(self, std_floor: float = 1e-3):
        self.std_floor = std_floor
        self.mean = None
        self.std = None

    def fit(self, X: np.ndarray) -> "Standardizer":
        self.mean = X.mean(axis=0)
        self.std = np.maximum(X.std(axis=0), self.std_floor)
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        return (X - self.mean) / self.std
```

`alertasilente/custom_sounds.py` · `SoftmaxRegression` (líneas 61–98)

```python
class SoftmaxRegression:
    """Regresión logística multiclase entrenada con descenso del gradiente por lotes.

    Pérdida: entropía cruzada ponderada + (l2/2)·||W||². Gradiente: Xᵀ(P - Y)/n + l2·W.
    Complejidad por época: O(n·d·K) (n filas, d dimensiones, K clases)."""

    def __init__(self, lr: float = 0.3, epochs: int = 400, l2: float = 1e-2, balanced: bool = True,
                 tol: float = 1e-6):
        self.lr, self.epochs, self.l2, self.balanced, self.tol = lr, epochs, l2, balanced, tol
        self.W = None
        self.b = None
        self.loss_history: list = []

    def fit(self, X: np.ndarray, y: np.ndarray, n_classes: int) -> "SoftmaxRegression":
        n, d = X.shape
        self.W, self.b = np.zeros((d, n_classes)), np.zeros(n_classes)
        Y = np.eye(n_classes)[y]
        weights = np.ones(n)
        if self.balanced:
            counts = np.bincount(y, minlength=n_classes).astype(float)
            per_class = np.where(counts > 0, n / (n_classes * np.maximum(counts, 1)), 0.0)
            weights = per_class[y]
            weights = weights / weights.mean()
        self.loss_history = []
        for _ in range(self.epochs):
            P = softmax(X @ self.W + self.b)
            loss = -np.mean(weights * np.log(np.maximum(P[np.arange(n), y], 1e-12))) + 0.5 * self.l2 * np.sum(self.W ** 2)
            self.loss_history.append(float(loss))
            G = (P - Y) * weights[:, None] / n
            grad_W = X.T @ G + self.l2 * self.W
            self.W -= self.lr * grad_W
            self.b -= self.lr * G.sum(axis=0)
            if np.max(np.abs(grad_W)) < self.tol:
                break
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        return softmax(X @ self.W + self.b)
```

`alertasilente/custom_sounds.py` · `group_k_fold` (líneas 150–162)

```python
def group_k_fold(groups, n_splits: int) -> list:
    """Divide los índices en `n_splits` pliegues sin separar elementos del mismo grupo.

    Asigna los grupos, de mayor a menor tamaño, al pliegue con menos elementos (algoritmo voraz)."""
    groups = np.asarray(groups)
    unique, counts = np.unique(groups, return_counts=True)
    folds = [[] for _ in range(n_splits)]
    sizes = [0] * n_splits
    for g, c in sorted(zip(unique, counts), key=lambda t: (-t[1], t[0])):
        target = int(np.argmin(sizes))
        folds[target].extend(np.where(groups == g)[0].tolist())
        sizes[target] += int(c)
    return [np.array(sorted(f)) for f in folds if f]
```

`alertasilente/custom_sounds.py` · `CustomSoundRecognizer.train` (líneas 236–274)

```python
    def train(self, cv: bool = True) -> dict:
        if BACKGROUND not in self._frames or not self.names:
            raise ValueError("Se necesita al menos un sonido propio y ejemplos de fondo ambiental.")
        for name, ex in self._frames.items():
            if len(ex) < MIN_EXAMPLES:
                label = "el fondo ambiental" if name == BACKGROUND else f"«{name}»"
                raise ValueError(f"Faltan ejemplos de {label}: hay {len(ex)} y se necesitan al menos {MIN_EXAMPLES}.")
        self._resolve_transform()
        classes, X, y, groups, n_groups = self._dataset()
        scaler = Standardizer().fit(X)
        model = make_classifier(self.method).fit(scaler.transform(X), y, len(classes))
        self._scaler, self._model, self._classes = scaler, model, classes

        cv_acc = cv_bal = None
        n_splits = min(5, n_groups)
        if cv and n_splits >= 2:
            accs, per_class_hits = [], {c: [0, 0] for c in range(len(classes))}
            for test_idx in group_k_fold(groups, n_splits):
                train_mask = np.ones(len(y), dtype=bool)
                train_mask[test_idx] = False
                if len(set(y[train_mask])) < len(classes):
                    continue               # el pliegue dejaría una clase sin entrenamiento
                sc = Standardizer().fit(X[train_mask])
                m = make_classifier(self.method).fit(sc.transform(X[train_mask]), y[train_mask], len(classes))
                pred = m.predict_proba(sc.transform(X[test_idx])).argmax(axis=1)
                accs.append(float(np.mean(pred == y[test_idx])))
                for c in range(len(classes)):
                    sel = y[test_idx] == c
                    per_class_hits[c][0] += int(np.sum(pred[sel] == c))
                    per_class_hits[c][1] += int(sel.sum())
            if accs:
                cv_acc = float(np.mean(accs))
                recalls = [h / t for h, t in per_class_hits.values() if t]
                cv_bal = float(np.mean(recalls)) if recalls else None
        if self.path:
            self.save()
        return {"classes": {n: len(e) for n, e in self._frames.items()},
                "samples": int(len(y)), "cv_accuracy": cv_acc, "cv_balanced_accuracy": cv_bal,
                "method": self.method}
```

`alertasilente/custom_sounds.py` · `CustomSoundRecognizer.predict` (líneas 277–294)

```python
    def predict(self, result) -> Optional[tuple]:
        """Devuelve (nombre, probabilidad) del mejor sonido propio, o None.

        La probabilidad es el PROMEDIO sobre los fragmentos de la ventana (evita falsas alarmas por un solo fragmento)."""
        if not self.is_trained or result is None:
            return None
        frames = result.frame_embeddings
        if frames is None:
            frames = np.atleast_2d(result.embedding)
        proba = self._model.predict_proba(self._scaler.transform(self._features(frames)))
        best_name, best_p = None, 0.0
        for i, c in enumerate(self._classes):
            if c == BACKGROUND:
                continue
            p = float(proba[:, i].mean())
            if p > best_p:
                best_name, best_p = c, p
        return (best_name, best_p) if best_name else None
```

**13. Ruta / archivo exacto.** `alertasilente/custom_sounds.py` líneas 38–52 (`Standardizer`); `alertasilente/custom_sounds.py` líneas 61–98 (`SoftmaxRegression`); `alertasilente/custom_sounds.py` líneas 150–162 (`group_k_fold`); `alertasilente/custom_sounds.py` líneas 236–274 (`CustomSoundRecognizer.train`); `alertasilente/custom_sounds.py` líneas 277–294 (`CustomSoundRecognizer.predict`).

**14. Explicación.** **Algoritmo propio:** regresión logística multiclase con descenso del gradiente (con L2 y pesos de clase para no favorecer al fondo) y un clasificador de centroides como línea base; ambos implementados con NumPy (scikit-learn queda solo como comparación opcional). La validación cruzada es **agrupada por ejemplo** para que los fragmentos de una misma grabación nunca estén a la vez en entrenamiento y prueba (evita inflar la exactitud). La probabilidad de una ventana es el **promedio** de sus fragmentos. El guardado usa `.npz` sin pickle (no ejecuta código al cargar). Errores corregidos del original: duplicaba el fondo al entrenar dos veces y guardaba con joblib/pickle.

**15. Complejidad.** Entrenamiento O(E·n·d·K) (E épocas, n filas, d=521, K clases); predicción O(f·d·K) por ventana (f≈3 fragmentos) ≈ microsegundos. Memoria O(n·d).

**16. Ejemplo manual.** Dos clases en 1-D: X=[−2,−1,1,2], y=[0,0,1,1]. Con W=0 las probabilidades son 0.5/0.5; el gradiente empuja W[clase 1] hacia valores positivos, de modo que X=2 → P(clase 1) crece con cada época (la pérdida baja).

**17. Prueba automatizada.** `tests/test_a8_custom_sounds.py` — ejecutable de forma individual:

```bash
python -m pytest tests/test_a8_custom_sounds.py -v
python backend/main.py demo-algoritmos --algoritmo A8
```

**18. Resultado esperado.** Con datos separables la exactitud es 100 % y la pérdida disminuye; el modelo guardado se recarga con `allow_pickle=False`; no hay duplicados al entrenar dos veces; sin consentimiento no se registra nada; con audio real (8+8 ejemplos + fondo genérico) la validación cruzada balanceada supera 70 %.

**19. Resultado obtenido al ejecutar** (ejecutado al generar este documento)

Demostración:

```text
==============================================================================
A8 · Sonidos personalizados (clasificador propio: softmax / centroides)
  Entrenamiento: 8 ejemplos propios + 8 de fondo + 100 de fondo genérico (ESC-50 mini)
  [softmax] 2-130245-A-34.wav        esperado=mi_sonido P(mi_sonido)=0.66 -> bien
  [softmax] 2-144031-A-34.wav        esperado=mi_sonido P(mi_sonido)=0.65 -> bien
  [softmax] 4-218199-A-35.wav        esperado=otro      P(mi_sonido)=0.02 -> bien
  [softmax] 4-218199-B-35.wav        esperado=otro      P(mi_sonido)=0.03 -> bien
  [softmax] validación cruzada agrupada: exactitud 89%, exactitud balanceada 82%; aciertos en 4 clips NUNCA vistos = 4/4 (muestra muy pequeña)
  [centroid] 2-130245-A-34.wav        esperado=mi_sonido P(mi_sonido)=0.81 -> bien
  [centroid] 2-144031-A-34.wav        esperado=mi_sonido P(mi_sonido)=0.23 -> MAL
  [centroid] 4-218199-A-35.wav        esperado=otro      P(mi_sonido)=0.01 -> bien
  [centroid] 4-218199-B-35.wav        esperado=otro      P(mi_sonido)=0.03 -> bien
  [centroid] validación cruzada agrupada: exactitud 86%, exactitud balanceada 74%; aciertos en 4 clips NUNCA vistos = 3/4 (muestra muy pequeña)
  Mínimo de ejemplos por clase para entrenar: 3
==============================================================================
INFO: Created TensorFlow Lite XNNPACK delegate for CPU.
```

Pruebas: `17 passed in 2.76s`

**20. Limitaciones y mejoras.** Con pocos ejemplos la validación cruzada es ruidosa (intervalos amplios). No sustituye pruebas con grabaciones nuevas en la casa real. Si el sonido propio se parece mucho a una categoría estándar puede haber dos alertas. Mejora posible: aumento de datos (hay `augment`) y reentrenamiento con falsos positivos reportados.


---

## A9 · Segmentación de frases y transcripción (con WER propio) {#a9}

**1. Nombre.** A9 · Segmentación de frases y transcripción (con WER propio)

**2. Finalidad.** Dividir la conversación en frases completas (por energía y pausas) para transcribirlas con Whisper sin internet, y medir la calidad con la tasa de error de palabras.

**3. Problema que resuelve.** Whisper necesita frases completas, no el flujo continuo; y 'se entiende bien' no es una medida: hace falta WER.

**4. Entradas.** Bloques de 100 ms (o un archivo completo), umbral de voz (−42 dBFS), pausa final (0,8 s), duración máxima (10 s), mínimo de voz (0,4 s); frases de referencia y reconocidas.

**5. Salidas.** Lista de frases `{inicio, fin, duración, audio}` y WER con sustituciones/eliminaciones/inserciones.

**6. Variables principales.** `_buf`, `_active`, `_silence`, `_speech`, `_total`, `_preroll`; matriz de distancias `d`.

**7. Estructuras de datos.** `deque` de pre-rollo (mantiene 0,3 s previos), lista de bloques, máquina de estados simple (activo/inactivo), matriz (lista de listas) de programación dinámica.

**8. Operadores y condicionales.** Comparaciones de nivel (`rms_dbfs(block) >= thr`), acumuladores aritméticos, `min` de tres opciones en la DP, `==` de palabras.

**9. Bucles y funciones.** `for start in range(0, len(audio), block)` para segmentar; doble `for i, for j` para llenar la tabla de Levenshtein; `while i > 0 or j > 0` para el retroceso.

**10. Pseudocódigo**

```text
SEGMENTAR: PARA cada bloque: SI fuerte: (SI no activo: iniciar con pre-rollo); agregar; silencio <- 0
        SINO SI activo: agregar; silencio += dur; SI silencio >= 0.8 s: entregar frase (si voz >= 0.4 s)
        SI activo Y total >= 10 s: entregar frase
WER(ref, hip): normalizar a palabras; d[i][j] <- mín(d[i-1][j]+1, d[i][j-1]+1, d[i-1][j-1] + (ref[i]≠hip[j]))
    retroceder para contar S, D, I; DEVOLVER (S+D+I)/N
```

**11. Diagrama de flujo**

![Diagrama de flujo de A9](img/flujo_A9.png)

**12. Implementación en Python** (extraída automáticamente del código fuente)

`alertasilente/transcription.py` · `UtteranceSegmenter.feed` (líneas 45–64)

```python
    def feed(self, block: np.ndarray) -> Optional[np.ndarray]:
        dur = len(block) / self.sr
        loud = rms_dbfs(block) >= self.thr
        if loud:
            if not self._active:
                self._active = True
                self._buf = list(self._preroll)
            self._buf.append(block)
            self._silence, self._speech, self._total = 0.0, self._speech + dur, self._total + dur
        elif self._active:
            self._buf.append(block)
            self._silence += dur
            self._total += dur
            if self._silence >= self.silence_s:
                return self._finish()
        else:
            self._preroll.append(block)
        if self._active and self._total >= self.max_s:
            return self._finish()
        return None
```

`alertasilente/transcription.py` · `segment_stream` (líneas 67–89)

```python
def segment_stream(audio: np.ndarray, segmenter: Optional[UtteranceSegmenter] = None,
                   sample_rate: int = SAMPLE_RATE, block_s: float = 0.1) -> list:
    """Segmenta una grabación completa en frases (modo offline, reproducible).

    Devuelve una lista de diccionarios {start_s, end_s, duration_s, audio}. Complejidad O(N)."""
    seg = segmenter or UtteranceSegmenter(sample_rate=sample_rate, block_s=block_s)
    block = max(1, int(sample_rate * block_s))
    found = []

    def register(utt, end_sample):
        dur = len(utt) / sample_rate
        end = end_sample / sample_rate
        found.append({"start_s": max(0.0, end - dur), "end_s": end, "duration_s": dur, "audio": utt})

    for start in range(0, len(audio), block):
        chunk = audio[start:start + block]
        utt = seg.feed(chunk)
        if utt is not None:
            register(utt, start + len(chunk))
    tail = seg.flush()
    if tail is not None:
        register(tail, len(audio))
    return found
```

`alertasilente/wer.py` · `edit_operations` (líneas 24–53)

```python
def edit_operations(ref: list, hyp: list) -> dict:
    """Distancia de edición entre dos listas de palabras, con el desglose S/D/I.

    Tabla d[i][j] = coste mínimo de convertir ref[:i] en hyp[:j]. Complejidad O(len(ref)·len(hyp))
    en tiempo y memoria."""
    n, m = len(ref), len(hyp)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost = 0 if ref[i - 1] == hyp[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1,          # eliminación
                          d[i][j - 1] + 1,          # inserción
                          d[i - 1][j - 1] + cost)   # coincidencia o sustitución
    # retroceso para contar cada tipo de error
    i, j, s, dele, ins = n, m, 0, 0, 0
    while i > 0 or j > 0:
        if i > 0 and j > 0 and d[i][j] == d[i - 1][j - 1] + (0 if ref[i - 1] == hyp[j - 1] else 1):
            s += 0 if ref[i - 1] == hyp[j - 1] else 1
            i, j = i - 1, j - 1
        elif i > 0 and d[i][j] == d[i - 1][j] + 1:
            dele += 1
            i -= 1
        else:
            ins += 1
            j -= 1
    return {"distance": d[n][m], "substitutions": s, "deletions": dele, "insertions": ins, "ref_words": n}
```

`alertasilente/wer.py` · `wer` (líneas 56–61)

```python
def wer(reference: str, hypothesis: str) -> float:
    """WER entre dos frases (0.0 = perfecto; puede superar 1.0 si hay muchas inserciones)."""
    ref, hyp = normalize_text(reference), normalize_text(hypothesis)
    if not ref:
        raise ValueError("La frase de referencia no tiene palabras.")
    return edit_operations(ref, hyp)["distance"] / len(ref)
```

**13. Ruta / archivo exacto.** `alertasilente/transcription.py` líneas 45–64 (`UtteranceSegmenter.feed`); `alertasilente/transcription.py` líneas 67–89 (`segment_stream`); `alertasilente/wer.py` líneas 24–53 (`edit_operations`); `alertasilente/wer.py` líneas 56–61 (`wer`).

**14. Explicación.** La segmentación es un detector de actividad de voz por energía **propio**: pre-rollo para no cortar la primera sílaba, pausa de cierre, tope de duración y descarte de ruidos breves. La transcripción (`faster-whisper`) es una biblioteca externa; lo propio es todo lo que la rodea y el cálculo del WER con programación dinámica (Levenshtein) y retroceso para el desglose.

**15. Complejidad.** Segmentación O(N) en el número de muestras. WER O(|ref|·|hip|) en tiempo y memoria (frases cortas).

**16. Ejemplo manual.** ref = «a b c», hip = «a x c d»: distancia 2 (1 sustitución b→x + 1 inserción d) → WER = 2/3 = 66,7 %. «hola mundo feliz» vs «hola mundo»: 1 eliminación → 1/3 = 33,3 %.

**17. Prueba automatizada.** `tests/test_a9_segmentation_wer.py` — ejecutable de forma individual:

```bash
python -m pytest tests/test_a9_segmentation_wer.py -v
python backend/main.py demo-algoritmos --algoritmo A9
```

**18. Resultado esperado.** El audio sintético de 7,5 s produce 2 frases (el clic de 0,15 s se descarta); WER de ejemplo 0 %, 20 %, 50 % y global 20,0 %; (S, D, I) = (1, 0, 1) en el ejemplo manual.

**19. Resultado obtenido al ejecutar** (ejecutado al generar este documento)

Demostración:

```text
==============================================================================
A9 · Segmentación de frases y WER
  Audio sintético: 1,0 s silencio | 1,5 s voz | 1,5 s silencio | 2,0 s voz | 1,0 s silencio | 0,15 s clic | 1,5 s silencio
  frase 1: 0.8 s -> 3.4 s (2.6 s)
  frase 2: 3.8 s -> 6.9 s (3.1 s)
  (El clic de 0,15 s se descarta: dura menos de 0,4 s de voz.)
  WER «Voy a abrir la puerta ahora» vs «voy a abrir la puerta ahora»: 0% (S=0 D=0 I=0)
  WER «Hay alguien en la puerta» vs «hay alguien en la fuerte»: 20% (S=1 D=0 I=0)
  WER «Necesito ayuda por favor» vs «necesito ayuda»: 50% (S=0 D=2 I=0)
  WER global de las 3 frases de ejemplo (hipótesis escritas a mano, NO salida de Whisper): 20.0%
  Normalización: ['hola', 'angel']; operaciones: 2
==============================================================================
```

Pruebas: `15 passed in 1.46s`

**20. Limitaciones y mejoras.** **No se midió el WER real de Whisper:** el modelo no se pudo descargar en el entorno de desarrollo; las frases «reconocidas» de la demo están escritas a mano y están rotuladas como tales. La segmentación por energía falla con ruido de fondo constante alto. Mejora posible: VAD entrenado (Silero) y medir WER con grabaciones propias.


---

## A10 · Registro, búsqueda y estadísticas de eventos {#a10}

**1. Nombre.** A10 · Registro, búsqueda y estadísticas de eventos

**2. Finalidad.** Guardar el historial de alertas (solo metadatos), permitir buscarlo, resumirlo, exportarlo y borrarlo (retención y privacidad).

**3. Problema que resuelve.** La persona necesita ver qué sonó mientras no miraba la pantalla, sin que la app acumule información sensible indefinidamente.

**4. Entradas.** `Alert` + latencia; criterios de búsqueda (texto, prioridad mínima, rango de fechas, origen, límite); días de retención.

**5. Salidas.** Filas de eventos, estadísticas por categoría (total, detecciones agrupadas, confianza y latencia medias), histograma por hora, CSV/JSON.

**6. Variables principales.** `conds`, `params`, `where`, `cutoff`, `rows`.

**7. Estructuras de datos.** Tabla SQLite `events` con índices, listas de condiciones y parámetros, diccionarios por fila.

**8. Operadores y condicionales.** `LIKE`, `>=`, `<=`, `GROUP BY`, `AVG/SUM/COUNT`, comparaciones en Python, `if` para construir el filtro.

**9. Bucles y funciones.** Construcción dinámica del `WHERE` (lista de condiciones unidas por AND), recorrido de filas para el histograma y exportación con `csv.DictWriter`.

**10. Pseudocódigo**

```text
BUSCAR(texto, prio_min, desde, hasta, origen, límite, desplazamiento):
    condiciones <- []; parámetros <- []
    SI texto: añadir «LOWER(título) LIKE ? O LOWER(clave) LIKE ?»; SI prio_min: añadir «prioridad >= ?» ...
    SQL <- «SELECT * FROM events [WHERE c1 AND c2 ...] ORDER BY ts DESC LIMIT ? OFFSET ?»  # siempre con parámetros enlazados
    DEVOLVER filas
PURGAR(días): borrar eventos con ts < ahora − días·86400
```

**11. Diagrama de flujo**

![Diagrama de flujo de A10](img/flujo_A10.png)

**12. Implementación en Python** (extraída automáticamente del código fuente)

`alertasilente/database.py` · `Database.add_event` (líneas 72–79)

```python
    def add_event(self, alert: Alert, latency_ms: Optional[float] = None) -> int:
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO events(ts, key, title, priority, confidence, source, latency_ms, repeats) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (alert.timestamp, alert.key, alert.title, int(alert.priority),
                 alert.confidence, alert.source, latency_ms, int(alert.repeats)))
        return int(cur.lastrowid)
```

`alertasilente/database.py` · `Database.search_events` (líneas 84–112)

```python
    def search_events(self, text: str = "", min_priority: int = 0, since: Optional[float] = None,
                      until: Optional[float] = None, source: Optional[str] = None,
                      limit: int = 100, offset: int = 0) -> list:
        """Búsqueda con filtros combinables. Construye el WHERE con una lista de condiciones y
        parámetros enlazados (`?`): nunca concatena texto del usuario dentro del SQL."""
        if limit < 1 or limit > 10_000 or offset < 0:
            raise ValueError("limit debe estar entre 1 y 10000 y offset no puede ser negativo.")
        conds, params = [], []
        if text.strip():
            like = f"%{text.strip().lower()}%"
            conds.append("(LOWER(title) LIKE ? OR LOWER(key) LIKE ?)")
            params += [like, like]
        if min_priority:
            conds.append("priority >= ?")
            params.append(int(min_priority))
        if since is not None:
            conds.append("ts >= ?")
            params.append(float(since))
        if until is not None:
            conds.append("ts <= ?")
            params.append(float(until))
        if source:
            conds.append("source = ?")
            params.append(source)
        where = ("WHERE " + " AND ".join(conds)) if conds else ""
        sql = f"SELECT * FROM events {where} ORDER BY ts DESC, id DESC LIMIT ? OFFSET ?"
        with self._lock:
            rows = self._conn.execute(sql, (*params, int(limit), int(offset))).fetchall()
        return [dict(r) for r in rows]
```

`alertasilente/database.py` · `Database.event_stats` (líneas 118–126)

```python
    def event_stats(self, since: Optional[float] = None) -> list:
        """Por categoría: total de avisos, detecciones agrupadas (suma de `repeats`), confianza y latencia medias."""
        where, params = ("WHERE ts >= ?", (float(since),)) if since is not None else ("", ())
        with self._lock:
            rows = self._conn.execute(
                f"SELECT title, COUNT(*) AS total, SUM(repeats) AS detections, AVG(confidence) AS avg_conf, "
                f"AVG(latency_ms) AS avg_latency FROM events {where} GROUP BY title ORDER BY total DESC, title",
                params).fetchall()
        return [dict(r) for r in rows]
```

`alertasilente/database.py` · `Database.purge_older_than` (líneas 137–143)

```python
    def purge_older_than(self, days: int, now: Optional[float] = None) -> int:
        """Borra eventos más antiguos que `days` días (0 = no borrar). Devuelve cuántos borró."""
        if days <= 0:
            return 0
        cutoff = (time.time() if now is None else now) - days * 86400.0
        with self._lock, self._conn:
            return self._conn.execute("DELETE FROM events WHERE ts < ?", (cutoff,)).rowcount
```

**13. Ruta / archivo exacto.** `alertasilente/database.py` líneas 72–79 (`Database.add_event`); `alertasilente/database.py` líneas 84–112 (`Database.search_events`); `alertasilente/database.py` líneas 118–126 (`Database.event_stats`); `alertasilente/database.py` líneas 137–143 (`Database.purge_older_than`).

**14. Explicación.** Todas las consultas usan parámetros enlazados `?`, nunca texto del usuario dentro del SQL (prueba de inyección incluida). Al iniciar la aplicación se borran los eventos que superan los días de retención configurados (0 = no guardar historial). La tabla se migra sola si viene de la versión anterior (columna `repeats`). No existe ninguna columna de audio.

**15. Complejidad.** Inserción O(log N) (índice); búsqueda O(log N + R) con índice por fecha; estadísticas O(N) sobre el rango; purga O(N).

**16. Ejemplo manual.** Eventos: Timbre (×2), Sirena, Incendio, Ladrido. Búsqueda «tim» → 2 filas; prioridad ≥ Alta → Sirena e Incendio; estadística Timbre: 2 avisos y 6 detecciones si uno resumió 5 repeticiones.

**17. Prueba automatizada.** `tests/test_a10_database.py` — ejecutable de forma individual:

```bash
python -m pytest tests/test_a10_database.py -v
python backend/main.py demo-algoritmos --algoritmo A10
```

**18. Resultado esperado.** 5 eventos guardados; «tim» → 2 resultados; prioridad ≥ 3 → 2; con retención de 1 día se borran 3 y quedan 2; CSV con 2 filas; el texto `'; DROP TABLE events; --` no daña nada.

**19. Resultado obtenido al ejecutar** (ejecutado al generar este documento)

Demostración:

```text
==============================================================================
A10 · Registro, búsqueda y estadísticas (SQLite en memoria)
  5 eventos guardados (solo metadatos; nunca audio)
  Búsqueda 'tim' -> ['Timbre', 'Timbre']
  Prioridad >= Alta -> ['Alarma de incendio', 'Sirena']
  Estadísticas por categoría: Timbre=2; Alarma de incendio=1; Ladrido=1; Sirena=1
  Retención de 1 día: se borraron 3 eventos antiguos; quedan 2
  Exportación CSV: 2 filas + encabezado
==============================================================================
```

Pruebas: `12 passed in 0.06s`

**20. Limitaciones y mejoras.** SQLite sin cifrado (la protección es la del equipo). Una sola máquina: no hay sincronización con el celular. Mejora posible: cifrado del archivo y gráficos en la interfaz.


---

## Resumen de pruebas por algoritmo

| Algoritmo | Archivo de pruebas | Resultado |
|---|---|---|
| A1 | `tests/test_a1_audio_validation.py` | 17 passed in 0.89s |
| A2 | `tests/test_a2_features.py` | 9 passed in 0.07s |
| A3 | `tests/test_a3_classifier.py` | 6 passed, 1 skipped in 0.04s |
| A4 | `tests/test_a4_threshold.py` | 6 passed in 0.02s |
| A5 | `tests/test_a5_consensus.py` | 2 passed in 0.02s |
| A6 | `tests/test_a6_priority_alerts.py` | 12 passed in 0.34s |
| A7 | `tests/test_a7_cooldown.py` | 4 passed in 0.05s |
| A8 | `tests/test_a8_custom_sounds.py` | 17 passed in 2.76s |
| A9 | `tests/test_a9_segmentation_wer.py` | 15 passed in 1.46s |
| A10 | `tests/test_a10_database.py` | 12 passed in 0.06s |
