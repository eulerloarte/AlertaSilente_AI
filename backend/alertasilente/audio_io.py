"""A1 (captura) y A2 (preprocesamiento) · Captura de audio y utilidades de señal.

Módulos del curso: funciones, generadores, hilos, colas (concurrencia), NumPy.
La validación de la señal está en `audio_validation.py`; las características, en `features.py`.
"""
from __future__ import annotations

import queue
import threading
from math import gcd
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

from .audio_validation import AudioValidationError, sanitize_waveform
from .config import SAMPLE_RATE


# ----------------------------- utilidades de señal -----------------------------
def to_mono(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x)
    if x.ndim > 1:
        x = x.mean(axis=1)
    return x.astype(np.float32)


def resample(x: np.ndarray, sr_in: int, sr_out: int = SAMPLE_RATE) -> np.ndarray:
    if sr_in == sr_out:
        return x.astype(np.float32)
    g = gcd(sr_in, sr_out)
    return resample_poly(x, sr_out // g, sr_in // g).astype(np.float32)


def load_audio(path, sr: int = SAMPLE_RATE) -> np.ndarray:
    """Carga un .wav/.flac/.ogg, lo convierte a mono y lo remuestrea a 16 kHz."""
    import soundfile as sf
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"No existe el archivo de audio: {path}")
    try:
        data, file_sr = sf.read(str(path), dtype="float32", always_2d=False)
    except Exception as exc:  # formato no soportado o archivo dañado
        raise AudioValidationError(f"No se pudo leer el audio {path.name}: {exc}") from exc
    if len(data) == 0:
        raise AudioValidationError(f"El archivo {path.name} no contiene muestras.")
    return sanitize_waveform(resample(to_mono(data), file_sr, sr))


def rms_dbfs(x: np.ndarray) -> float:
    if len(x) == 0:
        return -120.0
    rms = float(np.sqrt(np.mean(np.square(x, dtype=np.float64))))
    return 20.0 * np.log10(max(rms, 1e-10))


def normalize_peak(x: np.ndarray, peak: float = 0.95) -> np.ndarray:
    m = float(np.max(np.abs(x))) if len(x) else 0.0
    return x if m < 1e-9 else (x / m * peak).astype(np.float32)


def sliding_windows(x: np.ndarray, window: int, hop: int):
    """Generador de ventanas de longitud fija sobre una señal (complejidad O(N) en total)."""
    if window <= 0 or hop <= 0:
        raise ValueError("window y hop deben ser enteros positivos.")
    if len(x) < window:
        x = np.pad(x, (0, window - len(x)))
    for start in range(0, len(x) - window + 1, hop):
        yield x[start:start + window]


def augment(x: np.ndarray, rng: np.random.Generator, use_librosa: bool = False) -> np.ndarray:
    """Aumento de datos para pocos ejemplos: ganancia, desplazamiento, ruido (y tono)."""
    y = x * rng.uniform(0.6, 1.2)
    y = np.roll(y, int(rng.integers(-len(y) // 10, len(y) // 10 + 1)))
    snr_db = rng.uniform(15, 35)
    noise_power = np.mean(y ** 2) / (10 ** (snr_db / 10)) + 1e-12
    y = y + rng.normal(0, np.sqrt(noise_power), size=len(y))
    if use_librosa:
        try:
            import librosa
            y = librosa.effects.pitch_shift(y.astype(np.float32), sr=SAMPLE_RATE,
                                            n_steps=float(rng.uniform(-1, 1)))
        except Exception:
            pass
    return np.clip(y, -1, 1).astype(np.float32)


# ----------------------------- micrófono -----------------------------
class MicrophoneSource:
    """Un solo stream de micrófono que reparte bloques a varios suscriptores
    (monitoreo de sonidos y subtítulos comparten el mismo micrófono)."""

    def __init__(self, sample_rate: int = SAMPLE_RATE, block_seconds: float = 0.1, device=None):
        self.sample_rate = sample_rate
        self.block = int(sample_rate * block_seconds)
        self.device = device
        self._stream = None
        self._subs: list = []
        self._lock = threading.Lock()
        self.overflows = 0

    def subscribe(self, maxsize: int = 300) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=maxsize)
        with self._lock:
            self._subs.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)

    def _callback(self, indata, frames, time_info, status):
        block = indata[:, 0].copy()
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            put_latest(q, block)
        if status:                       # desbordes del propio controlador de audio (se informan en el diagnóstico)
            self.overflows += 1

    def start(self) -> None:
        import sounddevice as sd
        self._stream = sd.InputStream(samplerate=self.sample_rate, channels=1, dtype="float32",
                                      blocksize=self.block, device=self.device,
                                      callback=self._callback)
        self._stream.start()

    def stop(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None


def put_latest(q: queue.Queue, item) -> bool:
    """Mete `item` en una cola acotada; si está llena descarta el bloque MÁS VIEJO (no el nuevo).

    Así, ante una ráfaga de sonidos o un equipo lento, el sistema analiza siempre lo que está sonando AHORA y la
    latencia no crece. Devuelve False si hubo que descartar algo."""
    try:
        q.put_nowait(item)
        return True
    except queue.Full:
        try:
            q.get_nowait()
        except queue.Empty:
            pass
        try:
            q.put_nowait(item)
        except queue.Full:
            pass
        return False


class BacklogStats:
    """Cuánto audio se descartó por atraso (se muestra en el diagnóstico)."""
    def __init__(self):
        self.dropped_blocks = 0
        self.catchups = 0


def windows_from_queue(q: queue.Queue, window: int, hop: int, stop_event: threading.Event,
                       max_backlog_s: float = 1.0, stats: "BacklogStats | None" = None, block: int = 1600):
    """Convierte bloques de 100 ms en ventanas deslizantes (generador).

    Control de atraso (edición 4): si el análisis se retrasa más de `max_backlog_s` (p. ej. muchos sonidos a la vez en
    un equipo lento), se saltan los bloques viejos y se sigue con el audio actual. Nunca se bloquea ni acumula retraso:
    la latencia queda por debajo de ventana (2 s) + `max_backlog_s`."""
    if window <= 0 or hop <= 0 or hop > window:
        raise ValueError("Se requiere 0 < hop <= window.")
    buf = np.zeros(0, dtype=np.float32)
    new = 0
    keep = max(1, -(-window // block))                   # bloques de una ventana completa (2 s)
    max_blocks = keep + max(1, int(round(max_backlog_s * SAMPLE_RATE / block)))
    while not stop_event.is_set():
        try:
            item = q.get(timeout=0.5)
        except queue.Empty:
            continue
        if q.qsize() > max_blocks:                       # atraso: quedarse solo con la última ventana de audio
            skipped = 0
            while q.qsize() > keep - 1:
                try:
                    item = q.get_nowait()
                    skipped += 1
                except queue.Empty:
                    break
            if stats is not None:
                stats.dropped_blocks += skipped
                stats.catchups += 1
            buf = np.zeros(0, dtype=np.float32)          # la ventana se rehace con audio contiguo
            new = 0
        buf = np.concatenate([buf, item])[-window:]
        new += len(item)
        if len(buf) >= window and new >= hop:
            new = 0
            yield buf.copy()


def list_input_devices() -> list:
    """Lista los dispositivos de entrada disponibles ([] si no hay biblioteca de audio o micrófono)."""
    try:
        import sounddevice as sd
        return [{"index": i, "name": d["name"], "channels": d["max_input_channels"]}
                for i, d in enumerate(sd.query_devices()) if d.get("max_input_channels", 0) > 0]
    except Exception:
        return []


def record_seconds(seconds: float, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Graba un clip corto (bloqueante). Se usa para entrenar sonidos propios.

    El audio NO se guarda en disco: el llamador extrae sus características y lo descarta."""
    if not 0.5 <= seconds <= 30:
        raise ValueError("La duración de la grabación debe estar entre 0.5 y 30 s.")
    import sounddevice as sd
    data = sd.rec(int(seconds * sample_rate), samplerate=sample_rate, channels=1, dtype="float32")
    sd.wait()
    return data[:, 0].copy()
