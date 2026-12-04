"""Estructuras de datos compartidas (dataclasses)."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional, Sequence

import numpy as np

from .config import Priority


@dataclass
class AnalysisResult:
    """Salida de un modelo de audio para una ventana."""
    class_names: list
    scores: np.ndarray                       # (n_clases,) puntaje máximo por clase
    embedding: Optional[np.ndarray] = None   # (1024,) promedio
    frame_embeddings: Optional[np.ndarray] = None  # (n_frames, 1024)

    def score_of(self, names: Sequence[str]) -> float:
        wanted = {n.lower() for n in names}
        best = 0.0
        for name, score in zip(self.class_names, self.scores):
            if name.lower() in wanted and score > best:
                best = float(score)
        return best

    def top(self, k: int = 5) -> list:
        idx = np.argsort(self.scores)[::-1][:k]
        return [(self.class_names[i], float(self.scores[i])) for i in idx]


@dataclass(frozen=True)
class Alert:
    key: str
    title: str
    message: str
    priority: Priority
    confidence: float
    icon: str = "bell"       # nombre de icono (ver icons.py)
    color: str = "#2E86DE"
    source: str = "builtin"          # builtin | custom | simulated
    timestamp: float = field(default_factory=time.time)
    repeats: int = 1                 # detecciones que resume (1 + duplicados suprimidos por el enfriamiento)
