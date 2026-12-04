"""A3 · Clasificación de eventos sonoros con YAMNet (modelo preentrenado) + agregación propia.

El modelo (YAMNet, Google, 521 clases de AudioSet) es un componente externo. El aporte del
proyecto en este módulo es: la interfaz común `AudioModel` (modelos intercambiables), el
troceado de cada ventana en sub-fragmentos de 0,975 s, la agregación de puntajes (máximo
por clase), la búsqueda de puntajes por nombre de clase y el ranking top-k.

Módulos del curso: clases abstractas, herencia, polimorfismo, inyección de dependencias,
importación perezosa, validación y excepciones.
"""
from __future__ import annotations

import csv
from abc import ABC, abstractmethod

import numpy as np

from .audio_validation import sanitize_waveform
from .config import YAMNET_HANDLE
from .models import AnalysisResult


def subframe_starts(n_samples: int, frame: int, hop: int) -> range:
    """Índices de inicio de los sub-fragmentos de `frame` muestras con avance `hop`.

    Ejemplo: 32 000 muestras, frame 15 600, hop 7 680 -> 0, 7 680, 15 360 (3 sub-fragmentos)."""
    if frame <= 0 or hop <= 0:
        raise ValueError("frame y hop deben ser positivos.")
    return range(0, max(n_samples - frame, 0) + 1, hop)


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


class AudioModel(ABC):
    """Interfaz común: cualquier modelo (real o simulado) debe implementar analyze()."""

    @abstractmethod
    def analyze(self, waveform: np.ndarray) -> AnalysisResult:
        """waveform: mono, float32 en [-1, 1], 16 kHz."""


class YamnetModel(AudioModel):
    """YAMNet preentrenado (521 clases de AudioSet) + embeddings de 1024 dimensiones."""

    def __init__(self, handle: str = YAMNET_HANDLE):
        import tensorflow_hub as hub  # importación perezosa: TF es pesado
        self._model = hub.load(handle)
        class_map_path = self._model.class_map_path().numpy().decode("utf-8")
        with open(class_map_path, newline="", encoding="utf-8") as f:
            self.class_names = [row["display_name"] for row in csv.DictReader(f)]

    def analyze(self, waveform: np.ndarray) -> AnalysisResult:
        wav = np.asarray(waveform, dtype=np.float32)
        scores, embeddings, _spectrogram = self._model(wav)
        scores, embeddings = scores.numpy(), embeddings.numpy()
        # Para sonidos breves (golpes) el máximo por clase es mejor que el promedio.
        return AnalysisResult(
            class_names=self.class_names,
            scores=scores.max(axis=0),
            embedding=embeddings.mean(axis=0),
            frame_embeddings=embeddings,
        )


class YamnetTFLiteModel(AudioModel):
    """YAMNet oficial en TFLite (models/yamnet.tflite, Apache 2.0). Funciona 100 % sin internet.

    El modelo analiza 0,975 s (15 600 muestras). Para una ventana de 2 s se evalúan varios
    sub-fragmentos y se toma el máximo por clase. Como esta versión no expone embeddings,
    los 521 puntajes de cada fragmento se usan como vector de características para los
    sonidos personalizados (técnica válida para pocos ejemplos)."""

    FRAME = 15_600
    HOP = 7_680  # 0,48 s

    def __init__(self, model_path=None, class_map_path=None, interpreter=None):
        from pathlib import Path
        from .config import MODELS_DIR
        model_path = Path(model_path or MODELS_DIR / "yamnet.tflite")
        class_map_path = Path(class_map_path or MODELS_DIR / "yamnet_class_map.csv")
        if not class_map_path.is_file():
            raise FileNotFoundError(f"Falta el mapa de clases: {class_map_path}")
        if interpreter is None:                     # inyección de dependencias: las pruebas pasan un doble
            if not model_path.is_file():
                raise FileNotFoundError(f"Falta el modelo TFLite: {model_path}")
            interpreter = self._make_interpreter(str(model_path))
        self._interp = interpreter
        self._interp.allocate_tensors()
        self._in = self._interp.get_input_details()[0]
        self._out = self._interp.get_output_details()[0]
        with open(class_map_path, newline="", encoding="utf-8") as f:
            self.class_names = [row["display_name"] for row in csv.DictReader(f)]
        if self._out["shape"][-1] != len(self.class_names):
            raise ValueError("El mapa de clases no coincide con el modelo TFLite.")

    @staticmethod
    def _make_interpreter(path: str):
        """Usa el intérprete más ligero disponible: LiteRT > tflite_runtime > TensorFlow."""
        for mod, attr in (("ai_edge_litert.interpreter", "Interpreter"),
                          ("tflite_runtime.interpreter", "Interpreter")):
            try:
                return getattr(__import__(mod, fromlist=[attr]), attr)(model_path=path)
            except ImportError:
                continue
        import tensorflow as tf
        return tf.lite.Interpreter(model_path=path)

    def _scores(self, frame: np.ndarray) -> np.ndarray:
        data = frame.astype(np.float32)
        if len(self._in["shape"]) == 2:
            data = data[np.newaxis, :]
        self._interp.set_tensor(self._in["index"], data)
        self._interp.invoke()
        return self._interp.get_tensor(self._out["index"]).reshape(-1).copy()

    def analyze(self, waveform: np.ndarray) -> AnalysisResult:
        wav = sanitize_waveform(waveform)
        if len(wav) < self.FRAME:
            wav = np.pad(wav, (0, self.FRAME - len(wav)))
        frames = np.stack([self._scores(wav[s:s + self.FRAME])
                           for s in subframe_starts(len(wav), self.FRAME, self.HOP)])
        return AnalysisResult(self.class_names, aggregate_scores(frames, "max"),
                              frames.mean(axis=0), frames)


def load_default_model():
    """Prefiere el modelo TFLite incluido (offline); si falta, usa TensorFlow Hub."""
    from .config import MODELS_DIR
    if (MODELS_DIR / "yamnet.tflite").exists() and (MODELS_DIR / "yamnet_class_map.csv").exists():
        return YamnetTFLiteModel()
    return YamnetModel()
