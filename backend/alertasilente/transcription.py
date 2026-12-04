"""Motor 2: voz a texto (subtítulos) con faster-whisper, ejecutable sin internet.

A9 · Segmentación de frases (`UtteranceSegmenter`, algoritmo propio por energía) y transcripción (Whisper).
Módulos del curso: clases, máquina de estados simple, listas, deque, bucles, condicionales, hilos, excepciones.
"""
from __future__ import annotations

import queue
import threading
from collections import deque
from typing import Callable, Optional

import numpy as np

from .audio_io import rms_dbfs
from .config import SAMPLE_RATE


class UtteranceSegmenter:
    """Detecta frases por energía: acumula audio mientras alguien habla y entrega la
    frase completa tras una pausa. Lógica pura (se prueba sin micrófono)."""

    def __init__(self, sample_rate: int = SAMPLE_RATE, speech_dbfs: float = -42.0,
                 silence_s: float = 0.8, max_s: float = 10.0, min_speech_s: float = 0.4,
                 preroll_s: float = 0.3, block_s: float = 0.1):
        self.sr, self.thr = sample_rate, speech_dbfs
        self.silence_s, self.max_s, self.min_speech_s = silence_s, max_s, min_speech_s
        self._preroll = deque(maxlen=max(1, int(preroll_s / block_s)))
        self._reset()

    def _reset(self):
        self._buf, self._active = [], False
        self._silence = self._speech = self._total = 0.0

    def _finish(self):
        audio, speech = np.concatenate(self._buf), self._speech
        self._reset()
        self._preroll.clear()
        return audio if speech >= self.min_speech_s else None

    def flush(self) -> Optional[np.ndarray]:
        """Entrega la frase pendiente (si la hay) al terminar el flujo de audio."""
        return self._finish() if self._active and self._buf else None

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


class SpeechTranscriber:
    def __init__(self, model_size: str = "base", language: str = "es",
                 device: str = "cpu", compute_type: str = "int8"):
        from faster_whisper import WhisperModel
        self.language = language
        self._model = WhisperModel(model_size, device=device, compute_type=compute_type)

    def transcribe(self, waveform: np.ndarray) -> str:
        segments, _info = self._model.transcribe(
            waveform.astype(np.float32), language=self.language,
            vad_filter=True, beam_size=1, condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segments).strip()


class LiveCaptioner:
    """Lee bloques del micrófono, segmenta frases y entrega texto por callback."""

    def __init__(self, transcriber_loader: Callable, q: queue.Queue,
                 on_text: Callable[[str], None], on_error: Optional[Callable] = None,
                 segmenter: Optional[UtteranceSegmenter] = None):
        self._loader, self._q = transcriber_loader, q
        self.on_text, self.on_error = on_text, on_error
        self.segmenter = segmenter or UtteranceSegmenter()

    def run(self, stop_event: threading.Event) -> None:
        try:
            transcriber = self._loader()
            while not stop_event.is_set():
                try:
                    block = self._q.get(timeout=0.5)
                except queue.Empty:
                    continue
                utterance = self.segmenter.feed(block)
                if utterance is not None:
                    text = transcriber.transcribe(utterance)
                    if text:
                        self.on_text(text)
        except Exception as exc:
            if self.on_error:
                self.on_error(exc)
            else:
                raise
