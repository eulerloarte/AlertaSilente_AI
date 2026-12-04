"""Tubería de monitoreo: audio -> validación -> modelo -> motor de alertas -> salidas.

Módulos del curso: composición de objetos, callbacks, hilos, manejo de excepciones, generadores.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Optional

import numpy as np

from .alert_engine import AlertEngine
from .audio_io import rms_dbfs, sliding_windows
from .audio_validation import sanitize_waveform
from .config import HOP_SECONDS, SAMPLE_RATE, SILENCE_DBFS, WINDOW_SECONDS
from .models import Alert

log = logging.getLogger("alertasilente.pipeline")


class MonitorPipeline:
    def __init__(self, model_loader: Callable, engine: AlertEngine,
                 sink: Callable[[Alert, float], None], recognizer=None,
                 on_status: Optional[Callable] = None, on_error: Optional[Callable] = None,
                 skip_silence: bool = True, ambient=None):
        self._loader = model_loader
        self._model = None
        self.engine = engine
        self.sink = sink
        self.recognizer = recognizer
        self.on_status = on_status
        self.on_error = on_error
        self.skip_silence = skip_silence
        self.ambient = ambient          # A15 · perfil del ruido de fondo (opcional)
        self.windows = 0

    @property
    def model(self):
        if self._model is None:
            self._model = self._loader()
        return self._model

    def process_window(self, window: np.ndarray, now: Optional[float] = None) -> list:
        """Analiza una ventana. `now` (s) es el tiempo del audio; si es None se usa el reloj del motor."""
        t0 = time.perf_counter()
        window = sanitize_waveform(window)          # NaN/Inf/valores fuera de rango no llegan al modelo
        result = None
        if not (self.skip_silence and rms_dbfs(window) < SILENCE_DBFS):
            result = self.model.analyze(window)
        custom = None
        if result is not None and self.recognizer is not None:
            custom = self.recognizer.predict(result)        # los sonidos propios usan la huella sin filtrar
        ambient = self.ambient() if callable(self.ambient) else self.ambient
        if result is not None and ambient is not None:
            result = ambient.apply(result)                  # A15: lo constante del lugar no llega al motor
        self.windows += 1
        alerts = self.engine.process(result, custom, now=now)
        latency_ms = (time.perf_counter() - t0) * 1000.0
        for alert in alerts:
            self.sink(alert, latency_ms)
        if self.on_status:
            self.on_status(result, latency_ms, alerts, window)
        return alerts

    def run(self, windows, stop_event: Optional[threading.Event] = None) -> None:
        try:
            for window in windows:
                if stop_event is not None and stop_event.is_set():
                    break
                self.process_window(window)
        except Exception as exc:
            log.exception("Fallo en la tubería de monitoreo")
            if self.on_error:
                self.on_error(exc)
            else:
                raise

    def run_waveform(self, waveform: np.ndarray) -> list:
        """Procesa un archivo de audio completo (modo offline) usando el TIEMPO DEL AUDIO como reloj,
        de modo que el enfriamiento se comporta igual que en vivo y el resultado es reproducible."""
        win, hop = int(WINDOW_SECONDS * SAMPLE_RATE), int(HOP_SECONDS * SAMPLE_RATE)
        found = []
        for i, w in enumerate(sliding_windows(waveform, win, hop)):
            found.extend(self.process_window(w, now=i * HOP_SECONDS))
        return found
