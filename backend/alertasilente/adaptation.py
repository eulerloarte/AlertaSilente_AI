"""A14 · Adaptación al hogar: aprende de las correcciones de la persona para avisar menos en falso.

Idea (sencilla y explicable ante un jurado):
* cada «Falsa alarma» de un sonido sube un poco su umbral (+0,03);
* cada «Era ese sonido» lo devuelve hacia su valor original (-0,015);
* las correcciones viejas pesan menos (la mitad cada 14 días) y solo cuentan los últimos 60 días;
* un sonido que avisa muchísimo (más de 25 veces al día en la última semana) y nunca se confirma se considera
  «habitual de la casa» (p. ej. el agua de una pecera) y sube un poco más (+0,02);
* el ajuste va de 0 a +0,15: nunca hace al sistema MÁS sensible que lo configurado, solo menos molesto;
* los sonidos CRÍTICOS (alarma de humo/incendio y los que la persona marcó como críticos) NUNCA se ajustan.

La misma fórmula está en web/js/adaptation.js (teléfono sin PC). El motor de alertas solo recibe el resultado
(`Settings.threshold_offsets`), así que Python, JavaScript y Kotlin siguen decidiendo igual (vectores dorados).

Módulos del curso: funciones puras, diccionarios, decaimiento exponencial, validación de entradas.
"""
from __future__ import annotations

from typing import Iterable, Optional

from .config import DEFAULT_RULES, MAX_THRESHOLD_OFFSET, Priority, Settings

STEP_FALSE = 0.03
STEP_OK = 0.015
HALF_LIFE_DAYS = 14.0
WINDOW_DAYS = 60.0
HABIT_PER_DAY = 25.0
HABIT_DAYS = 7.0
HABIT_STEP = 0.02
VERDICTS = ("falsa", "ok")


def is_protected(key: str, settings: Optional[Settings] = None) -> bool:
    """Las alertas críticas no se ajustan nunca: perder una alarma de humo es peor que cualquier molestia."""
    rule = DEFAULT_RULES.get(key)
    if rule is None:
        return False
    prio = settings.priority_for(rule) if settings is not None else rule.priority
    return rule.priority >= Priority.CRITICAL or prio >= Priority.CRITICAL


def compute_offsets(feedback: Iterable[dict], now: float, events: Iterable[dict] = (),
                    settings: Optional[Settings] = None) -> dict:
    """clave -> ajuste del umbral (0 .. 0,15). `feedback`: dicts con ts, key, verdict ('falsa' | 'ok').
    `events`: dicts con ts, key, source (para detectar sonidos habituales)."""
    score: dict = {}
    for f in feedback:
        try:
            age_days = (now - float(f["ts"])) / 86400.0
            key, verdict = str(f["key"]), f["verdict"]
        except (KeyError, TypeError, ValueError):
            continue
        if verdict not in VERDICTS or age_days < 0 or age_days > WINDOW_DAYS:
            continue
        weight = 0.5 ** (age_days / HALF_LIFE_DAYS)
        score.setdefault(key, {"falsa": 0.0, "ok": 0.0})[verdict] += weight
    counts: dict = {}
    for e in events:
        try:
            if e.get("source") in ("simulated", "simulado") or (now - float(e["ts"])) / 86400.0 > HABIT_DAYS:
                continue
            counts[str(e["key"])] = counts.get(str(e["key"]), 0) + 1
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    out = {}
    for key in set(score) | set(counts):
        if is_protected(key, settings):
            continue
        s = score.get(key, {"falsa": 0.0, "ok": 0.0})
        off = STEP_FALSE * s["falsa"] - STEP_OK * s["ok"]
        if counts.get(key, 0) / HABIT_DAYS > HABIT_PER_DAY and s["ok"] == 0:
            off += HABIT_STEP
        off = round(min(MAX_THRESHOLD_OFFSET, max(0.0, off)), 4)
        if off > 0:
            out[key] = off
    return out


def explain(offsets: dict) -> list:
    """Texto para la interfaz: qué sonidos avisan menos y cuánto."""
    lines = []
    for key, off in sorted(offsets.items(), key=lambda kv: -kv[1]):
        rule = DEFAULT_RULES.get(key)
        name = rule.label_es if rule else key.replace("custom:", "")
        lines.append({"key": key, "label": name, "offset": off, "points": round(off * 100)})
    return lines
