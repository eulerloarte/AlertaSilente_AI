"""A2 · Preprocesamiento y extracción de características (implementación propia con NumPy).

Convierte una ventana de audio en números que describen su energía y su contenido en
frecuencia. YAMNet calcula internamente su propio espectrograma; estas funciones son las del
proyecto y se usan para: (1) el medidor de nivel del micrófono, (2) la puerta de silencio,
(3) las demostraciones y pruebas de los algoritmos.

Módulos del curso: funciones, listas/arreglos, bucles, operadores aritméticos, diccionarios.
"""
from __future__ import annotations

import numpy as np

from .config import SAMPLE_RATE

DEFAULT_BANDS = ((0.0, 500.0), (500.0, 2000.0), (2000.0, 8000.0))   # Hz: graves, medios, agudos
FLOOR_DBFS = -60.0                                                    # 0 % del medidor de nivel


def hann(n: int) -> np.ndarray:
    """Ventana de Hann: w[k] = 0.5 - 0.5·cos(2πk/(n-1))."""
    if n <= 1:
        return np.ones(max(n, 0))
    k = np.arange(n)
    return 0.5 - 0.5 * np.cos(2.0 * np.pi * k / (n - 1))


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


def rms_dbfs_frames(frames: np.ndarray) -> np.ndarray:
    """Nivel RMS de cada tramo en dBFS (0 dBFS = onda cuadrada a plena escala)."""
    rms = np.sqrt(np.mean(np.square(frames, dtype=np.float64), axis=1))
    return 20.0 * np.log10(np.maximum(rms, 1e-10))


def zero_crossing_rate(frames: np.ndarray) -> np.ndarray:
    """Fracción de cambios de signo entre muestras consecutivas de cada tramo (0..1)."""
    signs = np.signbit(frames)
    return np.mean(signs[:, 1:] != signs[:, :-1], axis=1)


def power_spectrum(frames: np.ndarray) -> np.ndarray:
    """Espectro de potencia de cada tramo (con ventana de Hann). Forma: (n_tramos, n//2+1)."""
    windowed = frames * hann(frames.shape[1])
    return np.abs(np.fft.rfft(windowed, axis=1)) ** 2


def spectral_centroid(frames: np.ndarray, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Frecuencia promedio ponderada por potencia (Hz). Tramos en silencio devuelven 0."""
    spec = power_spectrum(frames)
    freqs = np.fft.rfftfreq(frames.shape[1], d=1.0 / sample_rate)
    total = spec.sum(axis=1)
    return np.where(total > 1e-12, (spec * freqs).sum(axis=1) / np.maximum(total, 1e-12), 0.0)


def dominant_frequency(frames: np.ndarray, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Frecuencia (Hz) del pico del espectro en cada tramo; 0 si el tramo es silencio."""
    spec = power_spectrum(frames)
    freqs = np.fft.rfftfreq(frames.shape[1], d=1.0 / sample_rate)
    peaks = freqs[np.argmax(spec, axis=1)]
    return np.where(spec.max(axis=1) > 1e-12, peaks, 0.0)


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


def level_meter(window: np.ndarray) -> float:
    """Convierte el nivel RMS de una ventana a un valor 0..1 para una barra (de -60 a 0 dBFS)."""
    if len(window) == 0:
        return 0.0
    rms = float(np.sqrt(np.mean(np.square(window, dtype=np.float64))))
    db = 20.0 * np.log10(max(rms, 1e-10))
    return float(min(1.0, max(0.0, (db - FLOOR_DBFS) / -FLOOR_DBFS)))


def describe_window(window: np.ndarray, sample_rate: int = SAMPLE_RATE, frame_len: int = 1024,
                    hop: int = 512) -> dict:
    """Resumen de características de una ventana (diccionario con valores simples)."""
    w = np.asarray(window, dtype=np.float32)
    frames = frame_signal(w, frame_len, hop)
    peak = float(np.max(np.abs(w))) if len(w) else 0.0
    rms = float(np.sqrt(np.mean(np.square(w, dtype=np.float64)))) if len(w) else 0.0
    ratios = band_energy_ratios(frames, sample_rate).mean(axis=0)
    return {
        "rms_dbfs": float(20.0 * np.log10(max(rms, 1e-10))),
        "peak": peak,
        "crest_factor": float(peak / rms) if rms > 1e-10 else 0.0,
        "zcr": float(zero_crossing_rate(frames).mean()),
        "centroid_hz": float(spectral_centroid(frames, sample_rate).mean()),
        "dominant_hz": float(np.median(dominant_frequency(frames, sample_rate))),
        "band_ratios": {f"{int(lo)}-{int(hi)}Hz": float(r) for (lo, hi), r in zip(DEFAULT_BANDS, ratios)},
    }
