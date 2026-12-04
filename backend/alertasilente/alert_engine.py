"""Motor de alertas: convierte puntajes del modelo en alertas útiles y no repetitivas.

Algoritmos propios del proyecto (cada uno es una pieza pequeña y probada por separado):

* A4  Selección por umbral      -> `is_hit`, `Settings.threshold_for`, `score_rules`
* A5  Consenso temporal k-de-n  -> `TemporalConsensus`
* A6  Priorización y generación -> `required_hits`, `sort_alerts`, `AlertEngine.process`
* A7  Supresión de duplicados   -> `CooldownGate`
* A14 Ajuste aprendido por regla -> `Settings.threshold_for(min, clave)` (ver `adaptation.py`)
* A11 Exclusión por clase rival -> `rival_blocks`, `rule_evidence` (edición 3: reduce confusiones como
      «alarma» en una sirena, «teléfono» en un despertador o «vidrio roto» al servir agua)

Módulos del curso: clases, diccionarios, listas, `deque`, condicionales, bucles, funciones,
parámetros con valores por defecto, inyección del reloj (para pruebas deterministas) y
sincronización con `threading.RLock`.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import Callable, Optional

from .config import DEFAULT_RULES, RIVAL_RATIO, AlertRule, Priority, Settings
from .models import Alert, AnalysisResult

CUSTOM_MIN_CONFIDENCE = 0.55   # probabilidad MEDIA por ventana (más estricta que el máximo)
CUSTOM_PREFIX = "custom:"
CUSTOM_COOLDOWN_S = 8.0


# --------------------------------------------------------------------------- A4
def is_hit(confidence: float, threshold: float) -> bool:
    """A4 · Una ventana "acierta" si la confianza alcanza el umbral (comparación >=)."""
    return confidence >= threshold


# --------------------------------------------------------------------------- A11
def rival_blocks(confidence: float, rival: float, ratio: float = RIVAL_RATIO) -> bool:
    """A11 · La ventana NO cuenta para la regla si una clase rival suena al menos `ratio` veces lo que la regla.

    Ejemplo: «Alarma» 0,50 y «Sirena» 0,45 -> 0,45 >= 0,6 x 0,50 -> no es una alarma doméstica, es la sirena."""
    return confidence > 0.0 and rival > 0.0 and rival >= ratio * confidence


def rule_evidence(result: AnalysisResult, rule: AlertRule) -> tuple:
    """(confianza de la regla, puntaje del rival más fuerte) para una ventana."""
    conf = result.score_of(rule.patterns)
    rival = result.score_of(rule.rivals) if rule.rivals else 0.0
    return conf, rival


# --------------------------------------------------------------------------- A5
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


# --------------------------------------------------------------------------- A7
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


# --------------------------------------------------------------------------- A6
def required_hits(priority: Priority, rule_k: Optional[int], default_k: int) -> int:
    """A6 · Cuántos aciertos exige una categoría: las críticas avisan de inmediato (1)."""
    if priority >= Priority.CRITICAL:
        return 1
    return rule_k if rule_k is not None else default_k


def sort_alerts(alerts: list) -> list:
    """A6 · Ordena alertas simultáneas: primero la de mayor prioridad y, a igualdad, la de mayor confianza."""
    return sorted(alerts, key=lambda a: (int(a.priority), a.confidence), reverse=True)


class AlertEngine:
    def __init__(self, settings: Settings, rules: Optional[dict] = None,
                 clock: Callable[[], float] = time.monotonic,
                 confirm_windows: Optional[int] = None, history_len: Optional[int] = None):
        self.settings = settings
        self.rules = dict(rules or DEFAULT_RULES)
        self._clock = clock
        self._k_override, self._n_override = confirm_windows, history_len
        self._consensus: dict = {}
        self._gate = CooldownGate()
        self._lock = threading.RLock()          # la GUI y el hilo de audio comparten el motor
        self.last_trace: list = []              # explicación de la última ventana (para demo y depuración)
        self.emitted = 0

    # ---------- parámetros de consenso (de los ajustes salvo que se fuercen al construir) ----------
    @property
    def confirm_windows(self) -> int:
        return self._k_override if self._k_override is not None else self.settings.confirm_k

    @property
    def history_len(self) -> int:
        n = self._n_override if self._n_override is not None else self.settings.confirm_n
        return max(n, self.confirm_windows)

    @property
    def suppressed_counts(self) -> dict:
        return dict(self._gate.suppressed)

    def mutate(self, fn: Callable[[], None]) -> None:
        """Ejecuta `fn` (que cambia ajustes compartidos) sin que el hilo de audio esté procesando una ventana."""
        with self._lock:
            fn()

    def reset(self) -> None:
        with self._lock:
            self._consensus.clear()
            self._gate.reset()
            self.last_trace = []

    # ---------- puntuación sin estado (también la usa la evaluación) ----------
    def score_rules(self, result: AnalysisResult) -> dict:
        """clave -> (confianza, umbral) para cada regla activa."""
        out = {}
        for rule in self.rules.values():
            if self.settings.is_enabled(rule.key):
                conf, rival = rule_evidence(result, rule)
                thr = self.settings.threshold_for(rule.min_confidence, rule.key)
                out[rule.key] = (0.0 if rival_blocks(conf, rival) else conf, thr)
        return out

    def _custom_rule(self, name: str) -> AlertRule:
        prio = Priority.coerce(self.settings.custom_sounds.get(name), default=Priority.NORMAL)
        return AlertRule(CUSTOM_PREFIX + name, name, f"Se detectó tu sonido personalizado: {name}",
                         (), prio, CUSTOM_MIN_CONFIDENCE, CUSTOM_COOLDOWN_S, "#27AE60", "star")

    # ---------- procesamiento con estado ----------
    def process(self, result: Optional[AnalysisResult], custom: Optional[tuple] = None,
                now: Optional[float] = None) -> list:
        """Procesa una ventana. `result=None` indica silencio (avanza el historial).

        `now` permite usar el tiempo del audio (reloj virtual) en lugar del reloj de pared."""
        with self._lock:
            return self._process(result, custom, self._clock() if now is None else now)

    def _process(self, result, custom, now: float) -> list:
        observed = {}   # clave -> (regla, confianza, ¿supera umbral?)
        if result is not None:
            for rule in self.rules.values():
                if self.settings.is_enabled(rule.key):
                    conf, rival = rule_evidence(result, rule)
                    hit = is_hit(conf, self.settings.threshold_for(rule.min_confidence, rule.key)) and not rival_blocks(conf, rival)
                    observed[rule.key] = (rule, conf, hit)
        for name in self.settings.custom_sounds:
            rule = self._custom_rule(name)
            conf = custom[1] if (custom and custom[0] == name) else 0.0
            observed[rule.key] = (rule, conf, is_hit(conf, self.settings.threshold_for(rule.min_confidence, rule.key)))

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
