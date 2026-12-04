"""Evaluación: precisión, sensibilidad (recall), F1, latencia, falsas alarmas por hora y usabilidad (SUS).

Incluye algoritmos propios:
* matriz de confusión y métricas por clase,
* intervalo de confianza de Wilson para proporciones,
* puntaje de consenso k-de-n a nivel de clip (equivale al motor de alertas sin enfriamiento),
* calibración de umbrales por búsqueda sobre el conjunto de DESARROLLO (nunca el de prueba),
* tasa de falsas alarmas por hora sobre un flujo continuo simulado (reloj virtual).

Módulos del curso: algoritmos, listas/diccionarios, estadística básica, archivos CSV/JSON, ordenamiento.
"""
from __future__ import annotations

import csv
import math
import time
from pathlib import Path
from typing import Iterable, Optional

import numpy as np

from .alert_engine import AlertEngine, required_hits, rival_blocks, rule_evidence
from .audio_io import load_audio, sliding_windows
from .config import DEFAULT_RULES, HOP_SECONDS, SAMPLE_RATE, WINDOW_SECONDS, Settings

NONE_LABEL = "ninguno"

# ESC-50 no contiene timbres, alarmas de humo, teléfonos, gritos, hervores ni pitidos de electrodomésticos:
# esas categorías se evalúan con grabaciones propias (protocolo en docs/PROTOCOLO_USABILIDAD.md).
ESC50_TO_KEY = {
    "door_wood_knock": "knock", "siren": "siren", "crying_baby": "baby_cry",
    "clock_alarm": "alarm", "dog": "dog_bark", "glass_breaking": "glass_break",
    "car_horn": "car_horn",
    # edición 3: categorías nuevas que ESC-50 sí permite medir (agua: «pouring_water» es la aproximación más cercana)
    "fireworks": "explosion", "thunderstorm": "thunder", "cat": "cat", "pouring_water": "water",
    "crackling_fire": "fire",
}
ESC50_NEGATIVES = ["rain", "keyboard_typing", "clock_tick", "wind", "footsteps", "water_drops"]
DEV_FOLDS = {1, 2, 3}      # calibración y ajustes
TEST_FOLDS = {4, 5}        # evaluación final: no se usa para calibrar


# ------------------------------ métricas ------------------------------
def confusion_matrix(y_true, y_pred, labels) -> np.ndarray:
    idx = {l: i for i, l in enumerate(labels)}
    m = np.zeros((len(labels), len(labels)), dtype=int)
    for t, p in zip(y_true, y_pred):
        if t in idx and p in idx:
            m[idx[t], idx[p]] += 1
    return m


def classification_report(y_true, y_pred, labels) -> dict:
    """Precisión = TP/(TP+FP); sensibilidad = TP/(TP+FN); F1 = media armónica."""
    cm = confusion_matrix(y_true, y_pred, labels)
    report = {}
    for i, label in enumerate(labels):
        tp = int(cm[i, i])
        fp = int(cm[:, i].sum() - tp)
        fn = int(cm[i, :].sum() - tp)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        report[label] = {"precision": precision, "recall": recall, "f1": f1,
                         "support": tp + fn, "tp": tp, "fp": fp, "fn": fn}
    total = int(cm.sum())
    report["_accuracy"] = float(np.trace(cm) / total) if total else 0.0
    return report


def binary_counts(truth, predicted) -> dict:
    """Conteos y métricas de una detección binaria (verdadero/falso por clip)."""
    tp = sum(1 for t, p in zip(truth, predicted) if t and p)
    fp = sum(1 for t, p in zip(truth, predicted) if not t and p)
    fn = sum(1 for t, p in zip(truth, predicted) if t and not p)
    tn = sum(1 for t, p in zip(truth, predicted) if not t and not p)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": precision, "recall": recall, "f1": f1}


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple:
    """Intervalo de confianza de Wilson (95 % por defecto) para una proporción. Útil con muestras pequeñas."""
    if n <= 0:
        return (0.0, 0.0)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def latency_stats(latencies_ms) -> dict:
    a = np.asarray(list(latencies_ms), dtype=float)
    if a.size == 0:
        return {"mean_ms": 0.0, "p50_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0}
    return {"mean_ms": float(a.mean()), "p50_ms": float(np.percentile(a, 50)),
            "p95_ms": float(np.percentile(a, 95)), "max_ms": float(a.max())}


def sus_score(answers) -> float:
    """System Usability Scale: 10 respuestas (1-5). Impares suman (r-1), pares (5-r); x2.5."""
    if len(answers) != 10 or any(not 1 <= a <= 5 for a in answers):
        raise ValueError("SUS requiere 10 respuestas entre 1 y 5.")
    total = sum((a - 1) if i % 2 == 0 else (5 - a) for i, a in enumerate(answers))
    return total * 2.5


# ------------------------------ consenso a nivel de clip y calibración ------------------------------
def consensus_score(window_scores, k: int, n: int) -> float:
    """Mayor valor v tal que existe un tramo de n ventanas consecutivas con al menos k puntajes >= v.

    Equivale a: máx sobre los tramos de n ventanas del k-ésimo mayor puntaje del tramo. Un clip dispara
    la regla con umbral t exactamente cuando `consensus_score >= t` (ignorando el enfriamiento).
    Complejidad: O(W · n log n) para W ventanas."""
    scores = [float(s) for s in window_scores]
    if not scores or k < 1:
        return 0.0
    n = max(n, k)
    best = 0.0
    last_start = max(1, len(scores) - n + 1)
    for i in range(last_start):
        segment = sorted(scores[i:i + n], reverse=True)
        if len(segment) >= k:
            best = max(best, segment[k - 1])
    return best


def calibrate_threshold(pos_scores, neg_scores, beta: float = 1.0, min_threshold: float = 0.05,
                        max_threshold: float = 0.95) -> dict:
    """Elige el umbral que maximiza F-beta en el conjunto de desarrollo.

    Recorre como candidatos los puntos medios entre puntajes consecutivos ordenados (O(M log M)).
    En empates prefiere el umbral MÁS ALTO (menos falsas alarmas). Devuelve umbral y métricas."""
    pos = np.sort(np.asarray(list(pos_scores), dtype=float))
    neg = np.sort(np.asarray(list(neg_scores), dtype=float))
    if pos.size == 0:
        return {"threshold": max_threshold, "f": 0.0, "precision": 0.0, "recall": 0.0, "n_pos": 0, "n_neg": int(neg.size)}
    values = np.unique(np.concatenate([pos, neg, [min_threshold, max_threshold]]))
    candidates = sorted(set([min_threshold, max_threshold] + [float((a + b) / 2) for a, b in zip(values[:-1], values[1:])]))
    best = None
    for t in candidates:
        if not min_threshold <= t <= max_threshold:
            continue
        tp = int((pos >= t).sum())
        fp = int((neg >= t).sum())
        fn = int(pos.size - tp)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        b2 = beta * beta
        f = (1 + b2) * precision * recall / (b2 * precision + recall) if precision + recall else 0.0
        key = (round(f, 12), t)                      # mayor F, y a igualdad mayor umbral
        if best is None or key > best[0]:
            best = (key, {"threshold": float(t), "f": float(f), "precision": precision, "recall": recall,
                          "n_pos": int(pos.size), "n_neg": int(neg.size)})
    return best[1]


# ------------------------------ puntuación por ventanas ------------------------------
def window_confidences(model, waveform: np.ndarray, rules: Optional[dict] = None):
    """Devuelve (matriz [n_ventanas x n_reglas], claves, latencias_ms) con la confianza de cada regla."""
    rules = rules or DEFAULT_RULES
    keys = tuple(rules)
    win, hop = int(WINDOW_SECONDS * SAMPLE_RATE), int(HOP_SECONDS * SAMPLE_RATE)
    rows, lat = [], []
    for w in sliding_windows(waveform, win, hop):
        t0 = time.perf_counter()
        result = model.analyze(w)
        lat.append((time.perf_counter() - t0) * 1000.0)
        row = []
        for k in keys:                                   # A11: una ventana dominada por un rival puntúa 0 para la regla
            conf, rival = rule_evidence(result, rules[k])
            row.append(0.0 if rival_blocks(conf, rival) else conf)
        rows.append(row)
    return np.asarray(rows, dtype=np.float32), keys, lat


def clip_decisions(conf: np.ndarray, keys, settings: Settings, rules: Optional[dict] = None,
                   k_default: Optional[int] = None, n: Optional[int] = None,
                   thresholds: Optional[dict] = None) -> dict:
    """Decide, para un clip ya puntuado, qué reglas dispararían: clave -> (dispara, puntaje de consenso).

    `thresholds` permite sustituir el umbral efectivo de algunas reglas (calibración)."""
    rules = rules or DEFAULT_RULES
    k_default = settings.confirm_k if k_default is None else k_default
    n = settings.confirm_n if n is None else n
    out = {}
    for j, key in enumerate(keys):
        rule = rules[key]
        if not settings.is_enabled(key):
            out[key] = (False, 0.0)
            continue
        k = required_hits(settings.priority_for(rule), rule.confirm_windows, k_default)
        score = consensus_score(conf[:, j], k, max(n, k))
        thr = thresholds[key] if thresholds and key in thresholds else settings.threshold_for(rule.min_confidence)
        out[key] = (score >= thr, score)
    return out


# ------------------------------ clasificación con el motor real ------------------------------
def classify_waveform(model, engine: AlertEngine, waveform: np.ndarray, confirm: bool = True):
    """Devuelve (clave_predicha | 'ninguno', latencias por ventana en ms).

    confirm=True reproduce el uso real (consenso k-de-n) usando el TIEMPO DEL AUDIO como reloj;
    confirm=False solo compara contra el umbral de cada regla."""
    win, hop = int(WINDOW_SECONDS * SAMPLE_RATE), int(HOP_SECONDS * SAMPLE_RATE)
    best_key, best_conf, latencies = NONE_LABEL, 0.0, []
    fresh = AlertEngine(engine.settings, engine.rules, confirm_windows=engine._k_override,
                        history_len=engine._n_override) if confirm else None
    for i, w in enumerate(sliding_windows(waveform, win, hop)):
        t0 = time.perf_counter()
        result = model.analyze(w)
        latencies.append((time.perf_counter() - t0) * 1000.0)
        if confirm:
            for alert in fresh.process(result, now=i * HOP_SECONDS):
                if alert.confidence > best_conf:
                    best_key, best_conf = alert.key, alert.confidence
        else:
            for key, (conf, thr) in engine.score_rules(result).items():
                if conf >= thr and conf > best_conf:
                    best_key, best_conf = key, conf
    return best_key, latencies


def evaluate_samples(model, engine, samples, confirm: bool = True) -> dict:
    """samples: iterable de (waveform, etiqueta_real). Devuelve métricas completas."""
    y_true, y_pred, lat = [], [], []
    for wav, truth in samples:
        pred, l = classify_waveform(model, engine, wav, confirm)
        y_true.append(truth)
        y_pred.append(pred)
        lat.extend(l)
    labels = sorted(set(y_true) | set(y_pred) | {NONE_LABEL})
    report = classification_report(y_true, y_pred, labels)
    positives = [(t, p) for t, p in zip(y_true, y_pred) if t != NONE_LABEL]
    pos_ok = sum(1 for t, p in positives if t == p)
    return {"labels": labels, "y_true": y_true, "y_pred": y_pred, "report": report,
            "confusion": confusion_matrix(y_true, y_pred, labels).tolist(),
            "latency": latency_stats(lat),
            "positives": {"n": len(positives), "correct": pos_ok,
                          "accuracy": pos_ok / len(positives) if positives else 0.0,
                          "ci95": wilson_interval(pos_ok, len(positives))}}


# ------------------------------ falsas alarmas por hora ------------------------------
def stream_false_alarms(model, engine_factory, waveforms: Iterable[np.ndarray]) -> dict:
    """Simula monitoreo continuo: concatena los clips (que NO contienen eventos objetivo) y cuenta las
    alertas emitidas, con tiempo virtual. Devuelve conteos, horas y alertas/hora por categoría."""
    stream = np.concatenate([np.asarray(w, dtype=np.float32) for w in waveforms])
    engine = engine_factory()
    win, hop = int(WINDOW_SECONDS * SAMPLE_RATE), int(HOP_SECONDS * SAMPLE_RATE)
    alerts = []
    for i, w in enumerate(sliding_windows(stream, win, hop)):
        alerts.extend(engine.process(model.analyze(w), now=i * HOP_SECONDS))
    hours = len(stream) / SAMPLE_RATE / 3600.0
    per_key: dict = {}
    for a in alerts:
        per_key[a.key] = per_key.get(a.key, 0) + 1
    return {"hours": hours, "alerts": len(alerts), "per_hour": len(alerts) / hours if hours else 0.0,
            "per_key": per_key, "per_key_per_hour": {k: v / hours for k, v in per_key.items()}}


# ------------------------------ lectura de ESC-50 ------------------------------
def esc50_rows(root, folds: Optional[set] = None, categories: Optional[Iterable[str]] = None) -> list:
    """Filas del CSV de ESC-50 (diccionarios con filename, fold, category, src_file) filtradas."""
    root = Path(root)
    wanted = set(categories) if categories is not None else None
    rows = []
    with open(root / "meta" / "esc50.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if folds is not None and int(row["fold"]) not in folds:
                continue
            if wanted is not None and row["category"] not in wanted:
                continue
            if not (root / "audio" / row["filename"]).is_file():
                continue
            rows.append({"filename": row["filename"], "fold": int(row["fold"]), "category": row["category"],
                         "src_file": row.get("src_file", "")})
    return rows


def esc50_samples(root, max_per_class: Optional[int] = None, folds: Optional[set] = None):
    """Recorre ESC-50 y produce (audio 16 kHz, etiqueta) para las clases de interés."""
    root = Path(root)
    counts: dict = {}
    for row in esc50_rows(root, folds):
        cat = row["category"]
        if cat in ESC50_TO_KEY:
            truth = ESC50_TO_KEY[cat]
        elif cat in ESC50_NEGATIVES:
            truth = NONE_LABEL
        else:
            continue
        if max_per_class and counts.get(cat, 0) >= max_per_class:
            continue
        counts[cat] = counts.get(cat, 0) + 1
        yield load_audio(root / "audio" / row["filename"]), truth


def report_to_markdown(result: dict) -> str:
    pos = result.get("positives")
    lines = ["# Informe de evaluación AlertaSilente AI", "",
             f"Exactitud global: **{result['report']['_accuracy']:.1%}** "
             f"({len(result['y_true'])} clips)"]
    if pos:
        lo, hi = pos["ci95"]
        lines.append(f"Exactitud solo en clips con evento ({pos['n']}): **{pos['accuracy']:.1%}** "
                     f"(IC 95 % de Wilson: {lo:.1%}–{hi:.1%})")
    lines += ["", "| Clase | Precisión | Sensibilidad | F1 | Muestras |", "|---|---|---|---|---|"]
    for label in result["labels"]:
        r = result["report"][label]
        lines.append(f"| {label} | {r['precision']:.2f} | {r['recall']:.2f} | {r['f1']:.2f} | {r['support']} |")
    labels = result["labels"]
    lines += ["", "## Matriz de confusión (filas = real, columnas = predicho)", "",
              "| real \\ predicho | " + " | ".join(labels) + " |", "|---|" + "---|" * len(labels)]
    for label, row in zip(labels, result["confusion"]):
        lines.append(f"| **{label}** | " + " | ".join(str(v) for v in row) + " |")
    lat = result["latency"]
    lines += ["", "## Latencia por ventana de análisis",
              f"- Media: {lat['mean_ms']:.1f} ms · p95: {lat['p95_ms']:.1f} ms · máx: {lat['max_ms']:.1f} ms",
              "", "> Los resultados son válidos solo para el conjunto y equipo con que se midieron."]
    return "\n".join(lines)
