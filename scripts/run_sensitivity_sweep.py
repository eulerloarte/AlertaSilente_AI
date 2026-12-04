"""Barrido de sensibilidad: sensibilidad -> sensibilidad de detección (recall) y falsas alarmas por hora.

Usa los folds de PRUEBA (4-5) de ESC-50. Requiere el caché de puntajes creado por run_evaluation.py
(--cache) para el recall; las falsas alarmas/hora se miden con el motor real sobre un flujo continuo.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from alertasilente.alert_engine import AlertEngine  # noqa: E402
from alertasilente.audio_io import load_audio  # noqa: E402
from alertasilente.classifier import load_default_model  # noqa: E402
from alertasilente.config import DEFAULT_RULES, Settings  # noqa: E402
from alertasilente.evaluation import (ESC50_TO_KEY, NONE_LABEL, TEST_FOLDS, clip_decisions, esc50_rows,  # noqa: E402
                                      stream_false_alarms, wilson_interval)

ap = argparse.ArgumentParser()
ap.add_argument("--esc50", required=True)
ap.add_argument("--cache", required=True)
ap.add_argument("--out", default=str(ROOT / "docs" / "evaluacion" / "sensibilidad.json"))
args = ap.parse_args()

root = Path(args.esc50)
rows = [r for r in esc50_rows(root) if r["fold"] in TEST_FOLDS]
z = np.load(args.cache)
keys = tuple(DEFAULT_RULES)
model = load_default_model()
neg = [r for r in rows if ESC50_TO_KEY.get(r["category"], NONE_LABEL) == NONE_LABEL]
neg_wavs = [load_audio(root / "audio" / r["filename"]) for r in neg]
out = []
for sens in (0.0, 0.25, 0.5, 0.75, 1.0):
    s = Settings(sensitivity=sens)
    ok = n = 0
    for r in rows:
        truth = ESC50_TO_KEY.get(r["category"])
        if truth is None:
            continue
        dec = clip_decisions(z[r["filename"]], keys, s)
        fired = {k: sc for k, (h, sc) in dec.items() if h}
        pred = max(fired, key=fired.get) if fired else NONE_LABEL
        ok += pred == truth
        n += 1
    t0 = time.time()
    fa = stream_false_alarms(model, lambda: AlertEngine(s), neg_wavs)
    out.append({"sensibilidad": sens, "recall": ok / n, "recall_ci95": wilson_interval(ok, n), "eventos": n,
                "falsas_alarmas_por_hora": fa["per_hour"], "alertas": fa["alerts"], "horas": fa["hours"],
                "seg": time.time() - t0})
    print(out[-1], flush=True)
Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2, default=float), encoding="utf-8")
