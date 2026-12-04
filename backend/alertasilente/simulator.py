"""Modelo simulado: permite demostrar y probar el sistema sin TensorFlow ni micrófono."""
from __future__ import annotations

import zlib
from typing import Optional

import numpy as np

from .classifier import AudioModel
from .config import DEFAULT_RULES
from .models import AnalysisResult


class SimulatedModel(AudioModel):
    EMBED_DIM = 1024

    def __init__(self, seed: int = 0):
        names = ["Silence"]
        for rule in DEFAULT_RULES.values():
            names.extend(rule.patterns)
        names.append("Speech")
        self.class_names = list(dict.fromkeys(names))
        self.scene: Optional[str] = None
        self._rng = np.random.default_rng(seed)

    def set_scene(self, key: Optional[str]) -> None:
        self.scene = key

    def scene_result(self, key: Optional[str], confidence: float = 0.85) -> AnalysisResult:
        scores = self._rng.uniform(0.0, 0.05, size=len(self.class_names))
        if key in DEFAULT_RULES:
            target = DEFAULT_RULES[key].patterns[0]
            scores[self.class_names.index(target)] = confidence
        # embedding determinista por escena (útil para probar sonidos personalizados)
        seed = zlib.crc32((key or "silencio").encode())
        base = np.random.default_rng(seed).normal(size=self.EMBED_DIM)
        frames = base + self._rng.normal(0, 0.15, size=(3, self.EMBED_DIM))
        return AnalysisResult(self.class_names, scores.astype(np.float32),
                              frames.mean(axis=0), frames)

    def analyze(self, waveform: np.ndarray) -> AnalysisResult:
        return self.scene_result(self.scene)
