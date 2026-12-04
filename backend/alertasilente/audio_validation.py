"""A1 · Validación de audio.

Antes de analizar una señal (de micrófono o de archivo) se comprueba que sea utilizable:
tipo numérico, longitud, valores NaN/Inf, rango [-1, 1], saturación y silencio digital.

Módulos del curso: funciones, condicionales anidados, bucles, listas/tuplas, excepciones,
dataclasses. Es código propio (no depende de ninguna biblioteca de IA).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .config import SAMPLE_RATE

CLIP_LEVEL = 0.999   # una muestra con |x| >= este valor se considera saturada


class AudioValidationError(ValueError):
    """La señal no puede analizarse (la causa va en el mensaje, en español)."""


@dataclass(frozen=True)
class AudioReport:
    """Resultado de validar una señal."""
    errors: tuple         # problemas que impiden analizar la señal
    warnings: tuple       # problemas que no impiden analizar, pero conviene avisar
    n_samples: int
    duration_s: float
    peak: float
    rms_dbfs: float
    clipping_ratio: float
    nan_count: int

    @property
    def ok(self) -> bool:
        return not self.errors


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


def sanitize_waveform(x) -> np.ndarray:
    """Devuelve una copia float32 mono con NaN/Inf reemplazados por 0 y valores en [-1, 1]."""
    arr = np.asarray(x, dtype=np.float64)
    if arr.ndim > 1:
        arr = arr.mean(axis=1) if arr.shape[-1] <= 8 else arr.reshape(-1)
    arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
    return np.clip(arr, -1.0, 1.0).astype(np.float32)


def require_valid(x, **kwargs) -> np.ndarray:
    """Valida `x`; si hay errores lanza AudioValidationError, si no devuelve la señal saneada."""
    report = validate_waveform(x, **kwargs)
    if not report.ok:
        raise AudioValidationError(" ".join(report.errors))
    return sanitize_waveform(x)
