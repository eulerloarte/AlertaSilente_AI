"""A15 · Perfil del ruido de fondo de cada lugar (filtro de ruido estacionario sobre los puntajes del modelo).

Problema: en una casa hay sonidos que suenan TODO el tiempo (refrigeradora, ventilador, una pecera, el tráfico de la
calle). YAMNet los oye siempre con el mismo puntaje y, si se parecen a una categoría, provocan avisos repetidos o
«tapan» lo importante.

Solución (sin tocar el audio, que dañaría lo que el modelo reconoce):
* por cada una de las 521 clases se guarda un «piso» = promedio lento (constante de tiempo de 5 minutos) de su puntaje;
* lo que llega al motor de alertas es  puntaje - piso  (nunca negativo): lo constante se anula, lo NUEVO pasa entero;
* un sonido nuevo dura segundos y se avisa en 0,5-1,5 s, mucho antes de que el piso lo alcance (en 60 s el piso solo
  llega al 18 % del sonido);
* las clases de las alertas CRÍTICAS (alarma de humo/incendio) nunca se restan: una alarma que suena largo rato sigue
  avisando;
* durante el primer minuto no se resta nada (el piso todavía no es fiable);
* se guarda un perfil por lugar («casa», «calle», «trabajo»...) en SQLite: solo 521 números, nunca audio.

La misma lógica está en web/js/ambient.js (teléfono) y se prueba con los mismos casos.
Módulos del curso: NumPy (operaciones vectoriales), promedio móvil exponencial, persistencia JSON.
"""
from __future__ import annotations

import json
from typing import Iterable, Optional, Sequence

import numpy as np

from .config import DEFAULT_RULES, HOP_SECONDS, Priority
from .models import AnalysisResult

TAU_S = 300.0          # constante de tiempo del piso (5 minutos)
WARMUP_S = 60.0        # no se resta nada durante el primer minuto de escucha
MIN_SAVED = 0.01       # pisos menores no se guardan (no aportan)


def protected_labels(rules=None, priority_overrides: Optional[dict] = None) -> set:
    """Clases que nunca se filtran: las de las reglas críticas (por defecto o elegidas así por la persona)."""
    rules = rules or DEFAULT_RULES
    over = priority_overrides or {}
    out = set()
    for r in rules.values():
        if r.priority >= Priority.CRITICAL or int(over.get(r.key, 0)) >= Priority.CRITICAL:
            out.update(p.lower() for p in r.patterns)
    return out


class AmbientProfile:
    def __init__(self, class_names: Optional[Sequence[str]] = None, protected: Iterable[str] = (), tau_s: float = TAU_S,
                 hop_s: float = HOP_SECONDS, warmup_s: float = WARMUP_S, floors: Optional[dict] = None):
        """`class_names` puede llegar más tarde (con el primer resultado del modelo)."""
        self.alpha = min(1.0, hop_s / tau_s)
        self.warmup_windows = int(round(warmup_s / hop_s))
        self._protected = {p.lower() for p in protected}
        self._pending = floors
        self.names: list = []
        self.windows = 0
        if class_names is not None:
            self._init(class_names)

    def _init(self, class_names: Sequence[str]) -> None:
        self.names = list(class_names)
        self.floor = np.zeros(len(self.names), dtype=np.float64)
        self.mask = np.array([n.lower() not in self._protected for n in self.names], dtype=bool)  # True = se filtra
        if self._pending:
            self.load(self._pending)
            self._pending = None

    @property
    def ready(self) -> bool:
        return self.windows >= self.warmup_windows

    def apply_scores(self, scores: np.ndarray) -> np.ndarray:
        """Devuelve los puntajes sin el piso del lugar y actualiza el piso con esta ventana."""
        s = np.asarray(scores, dtype=np.float64)
        out = s.copy()
        if self.ready:
            out[self.mask] = np.maximum(0.0, s[self.mask] - self.floor[self.mask])
        self.floor += self.alpha * (s - self.floor)
        self.windows += 1
        return out.astype(np.float32)

    def apply(self, result: Optional[AnalysisResult]) -> Optional[AnalysisResult]:
        if result is None:
            return None
        if not self.names:
            self._init(result.class_names)
        if len(result.class_names) != len(self.names):
            return result
        return AnalysisResult(result.class_names, self.apply_scores(result.scores), result.embedding, result.frame_embeddings)

    # ---------- perfil por lugar ----------
    def snapshot(self) -> dict:
        if not self.names:
            return dict(self._pending or {"floors": {}, "windows": 0})
        return {"floors": {n: round(float(f), 4) for n, f in zip(self.names, self.floor) if f >= MIN_SAVED},
                "windows": int(min(self.windows, 10 ** 9))}

    def load(self, data: dict) -> None:
        """Carga un perfil guardado. Ignora clases desconocidas y valores fuera de [0, 1]."""
        floors = data.get("floors", data) if isinstance(data, dict) else {}
        idx = {n: i for i, n in enumerate(self.names)}
        for name, v in (floors.items() if isinstance(floors, dict) else ()):
            if name in idx and not isinstance(v, bool) and isinstance(v, (int, float)) and 0.0 <= float(v) <= 1.0:
                self.floor[idx[name]] = float(v)
        w = data.get("windows") if isinstance(data, dict) else None
        if isinstance(w, int) and w > 0:
            self.windows = w                                  # un perfil guardado ya pasó el calentamiento

    def to_json(self) -> str:
        return json.dumps(self.snapshot())

    def top_floors(self, k: int = 5) -> list:
        if not self.names:
            return []
        order = np.argsort(self.floor)[::-1][:k]
        return [(self.names[i], round(float(self.floor[i]), 3)) for i in order if self.floor[i] >= MIN_SAVED]
