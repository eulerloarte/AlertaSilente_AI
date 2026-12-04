"""Evaluación rigurosa de AlertaSilente AI con ESC-50 (2000 clips, 50 clases, 5 folds oficiales).

Protocolo (se documenta en docs/EVALUACION.md):
* Folds 1-3 = DESARROLLO (calibración de umbrales). Folds 4-5 = PRUEBA (nunca se usan para calibrar).
  Los folds oficiales de ESC-50 agrupan los recortes de una misma grabación original: no hay fuga entre ellos.
* Decisión por clip = misma regla que el motor (umbral + consenso k-de-n). Se verifica contra el motor real.
* Métricas: matriz de confusión, precisión, sensibilidad y F1 por clase, IC de Wilson, latencia,
  falsas alarmas por hora (flujo continuo con reloj virtual), ablación del consenso, ruido, dos sonidos a la vez,
  validación cruzada leave-one-fold-out de la calibración.

Uso:  python scripts/run_evaluation.py --esc50 RUTA_ESC50 --out docs/evaluacion
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from alertasilente.alert_engine import AlertEngine  # noqa: E402
from alertasilente.audio_io import load_audio  # noqa: E402
from alertasilente.classifier import load_default_model  # noqa: E402
from alertasilente.config import DEFAULT_RULES, Settings  # noqa: E402
from alertasilente.evaluation import (DEV_FOLDS, ESC50_NEGATIVES, ESC50_TO_KEY, NONE_LABEL, TEST_FOLDS,  # noqa: E402
                                      calibrate_threshold, classification_report, classify_waveform, clip_decisions,
                                      confusion_matrix, consensus_score, esc50_rows, latency_stats,
                                      stream_false_alarms, window_confidences, wilson_interval)

KEYS = tuple(DEFAULT_RULES)
# Reglas que ESC-50 permite evaluar y que vienen ACTIVAS por defecto (las experimentales se miden aparte).
IN_ESC50 = sorted(k for k in set(ESC50_TO_KEY.values()) if DEFAULT_RULES[k].default_on)


def predicted_label(decisions: dict) -> str:
    fired = {k: s for k, (hit, s) in decisions.items() if hit}
    return max(fired, key=fired.get) if fired else NONE_LABEL


def truth_of(category: str) -> str:
    return ESC50_TO_KEY.get(category, NONE_LABEL)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--esc50", required=True)
    ap.add_argument("--out", default=str(ROOT / "docs" / "evaluacion"))
    ap.add_argument("--cache", default=None, help="archivo .npz para reutilizar puntajes ya calculados")
    ap.add_argument("--engine-check", type=int, default=120, help="clips para verificar contra el motor real")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    root = Path(args.esc50)
    t_start = time.time()

    model = load_default_model()
    rows = [r for r in esc50_rows(root) if ESC50_TO_KEY.get(r["category"]) in (None, *IN_ESC50)]
    print(f"{len(rows)} clips en ESC-50 (sin las clases de categorías experimentales apagadas)")

    # ---------------------------------------------------------------- 1) puntajes por ventana (con caché)
    cache_path = Path(args.cache) if args.cache else None
    cache = {}
    if cache_path and cache_path.exists():
        with np.load(cache_path) as z:
            cache = {k: z[k] for k in z.files}
    confs, lats = {}, []
    for i, r in enumerate(rows):
        fn = r["filename"]
        if fn in cache:
            confs[fn] = cache[fn]
            continue
        c, _, lat = window_confidences(model, load_audio(root / "audio" / fn))
        confs[fn] = c
        lats.extend(lat)
        if (i + 1) % 200 == 0:
            print(f"  {i + 1}/{len(rows)} clips puntuados", flush=True)
    if cache_path:
        np.savez_compressed(cache_path, **confs)

    settings = Settings()
    default_thr = {k: settings.threshold_for(DEFAULT_RULES[k].min_confidence) for k in KEYS}

    def split(folds):
        return [r for r in rows if r["fold"] in folds]

    dev, test = split(DEV_FOLDS), split(TEST_FOLDS)

    # ---------------------------------------------------------------- 2) rendimiento con umbrales por defecto
    def evaluate(rs, thresholds=None, k_default=None, n=None):
        y_true, y_pred = [], []
        for r in rs:
            dec = clip_decisions(confs[r["filename"]], KEYS, settings, thresholds=thresholds,
                                 k_default=k_default, n=n)
            y_true.append(truth_of(r["category"]))
            y_pred.append(predicted_label(dec))
        return y_true, y_pred

    def summarize(y_true, y_pred):
        labels = sorted(set(IN_ESC50) | {NONE_LABEL})
        rep = classification_report(y_true, y_pred, labels)
        cm = confusion_matrix(y_true, y_pred, labels).tolist()
        pos = [(t, p) for t, p in zip(y_true, y_pred) if t != NONE_LABEL]
        neg = [(t, p) for t, p in zip(y_true, y_pred) if t == NONE_LABEL]
        pos_ok = sum(t == p for t, p in pos)
        neg_fa = sum(p != NONE_LABEL for _, p in neg)
        per_class = {}
        for lab in labels:
            if lab == NONE_LABEL:
                continue
            sup = rep[lab]["support"]
            per_class[lab] = {**{k: rep[lab][k] for k in ("precision", "recall", "f1", "tp", "fp", "fn", "support")},
                              "recall_ci95": wilson_interval(rep[lab]["tp"], sup)}
        macro = {m: float(np.mean([per_class[c][m] for c in per_class])) for m in ("precision", "recall", "f1")}
        return {"labels": labels, "confusion": cm, "per_class": per_class, "macro": macro,
                "accuracy": rep["_accuracy"],
                "positives": {"n": len(pos), "correct": pos_ok, "accuracy": pos_ok / len(pos),
                              "ci95": wilson_interval(pos_ok, len(pos))},
                "negatives": {"n": len(neg), "false_alarms": neg_fa, "rate": neg_fa / len(neg),
                              "ci95": wilson_interval(neg_fa, len(neg))}}

    res_default_test = summarize(*evaluate(test))
    res_default_dev = summarize(*evaluate(dev))
    print("Prueba (umbrales por defecto): exactitud en eventos "
          f"{res_default_test['positives']['accuracy']:.1%}, falsas alarmas en negativos "
          f"{res_default_test['negatives']['rate']:.1%}")

    # ---------------------------------------------------------------- 3) verificación contra el motor real
    rng = np.random.default_rng(0)
    sample = [test[i] for i in rng.choice(len(test), size=min(args.engine_check, len(test)), replace=False)]
    agree = 0
    for r in sample:
        engine_pred, _ = classify_waveform(model, AlertEngine(settings), load_audio(root / "audio" / r["filename"]))
        fast_pred = predicted_label(clip_decisions(confs[r["filename"]], KEYS, settings))
        agree += engine_pred == fast_pred
    engine_check = {"clips": len(sample), "agree": agree}
    print(f"Verificación contra el motor real: {agree}/{len(sample)} decisiones idénticas")

    # ---------------------------------------------------------------- 4) calibración en desarrollo
    def scores_for(rs, key_idx, consensus_k):
        return np.array([consensus_score(confs[r["filename"]][:, key_idx], consensus_k, 3) for r in rs])

    def calibrate(rs, beta=1.0):
        thr = {}
        for key in IN_ESC50:
            j = KEYS.index(key)
            rule = DEFAULT_RULES[key]
            k = 1 if rule.priority >= 4 else (rule.confirm_windows or settings.confirm_k)
            pos = [consensus_score(confs[r["filename"]][:, j], k, 3) for r in rs if truth_of(r["category"]) == key]
            neg = [consensus_score(confs[r["filename"]][:, j], k, 3) for r in rs if truth_of(r["category"]) != key]
            thr[key] = calibrate_threshold(pos, neg, beta=beta)
        return thr

    cal_dev = calibrate(dev)
    cal_thr = {k: v["threshold"] for k, v in cal_dev.items()}
    thresholds_cal = {**default_thr, **cal_thr}
    res_cal_test = summarize(*evaluate(test, thresholds=thresholds_cal))
    print("Prueba (umbrales calibrados en desarrollo): exactitud en eventos "
          f"{res_cal_test['positives']['accuracy']:.1%}, falsas alarmas {res_cal_test['negatives']['rate']:.1%}")

    # ---------------------------------------------------------------- 5) leave-one-fold-out de la calibración
    loo = []
    for held in sorted(set(r["fold"] for r in rows)):
        train_rs = [r for r in rows if r["fold"] != held]
        test_rs = [r for r in rows if r["fold"] == held]
        thr = {**default_thr, **{k: v["threshold"] for k, v in calibrate(train_rs).items()}}
        d = summarize(*evaluate(test_rs))
        c = summarize(*evaluate(test_rs, thresholds=thr))
        loo.append({"fold": held, "default_f1": d["macro"]["f1"], "calibrated_f1": c["macro"]["f1"],
                    "default_recall": d["positives"]["accuracy"], "calibrated_recall": c["positives"]["accuracy"],
                    "default_fa": d["negatives"]["rate"], "calibrated_fa": c["negatives"]["rate"]})
    loo_summary = {m: (float(np.mean([f[m] for f in loo])), float(np.std([f[m] for f in loo]))) for m in loo[0] if m != "fold"}

    # ---------------------------------------------------------------- 6) ablación del consenso
    ablation = {}
    for name, (k, n) in {"sin consenso (k=1, n=1)": (1, 1), "2 de 3 (por defecto)": (2, 3),
                         "2 consecutivas (k=2, n=2)": (2, 2), "3 de 5": (3, 5)}.items():
        s = Settings(confirm_k=min(k, n), confirm_n=n)
        yt, yp = [], []
        for r in test:
            dec = clip_decisions(confs[r["filename"]], KEYS, s, k_default=k, n=n)
            yt.append(truth_of(r["category"]))
            yp.append(predicted_label(dec))
        sm = summarize(yt, yp)
        ablation[name] = {"recall": sm["positives"]["accuracy"], "false_alarm_rate": sm["negatives"]["rate"],
                          "macro_f1": sm["macro"]["f1"]}

    # ---------------------------------------------------------------- 7) falsas alarmas por hora (flujo continuo)
    def stream_hours(rs):
        wavs = [load_audio(root / "audio" / r["filename"]) for r in rs]
        t0 = time.time()
        res = stream_false_alarms(model, lambda: AlertEngine(settings), wavs)
        res["wall_s"] = time.time() - t0
        return res

    neg_test = [r for r in test if truth_of(r["category"]) == NONE_LABEL]
    ambient_test = [r for r in neg_test if r["category"] in ESC50_NEGATIVES]
    fa_ambient = stream_hours(ambient_test)
    fa_all_test = stream_hours(neg_test)
    neg_all = [r for r in rows if truth_of(r["category"]) == NONE_LABEL]
    fa_all = stream_hours(neg_all)
    print(f"Falsas alarmas/hora: ambiente(prueba) {fa_ambient['per_hour']:.2f}; todos los negativos de prueba "
          f"{fa_all_test['per_hour']:.2f}; todos los negativos {fa_all['per_hour']:.2f}")

    # ---------------------------------------------------------------- 8) ruido añadido y dos sonidos simultáneos
    def with_noise(wav, snr_db, rng_):
        p = float(np.mean(wav ** 2)) + 1e-12
        noise = rng_.normal(0, np.sqrt(p / (10 ** (snr_db / 10))), size=len(wav))
        return np.clip(wav + noise, -1, 1).astype(np.float32)

    noise_res = {}
    pos_test = [r for r in test if truth_of(r["category"]) != NONE_LABEL]
    for snr in (20, 10, 0):
        rng_ = np.random.default_rng(100 + snr)
        ok = 0
        for r in pos_test:
            wav = with_noise(load_audio(root / "audio" / r["filename"]), snr, rng_)
            c, _, _ = window_confidences(model, wav)
            ok += predicted_label(clip_decisions(c, KEYS, settings)) == truth_of(r["category"])
        noise_res[f"SNR {snr} dB"] = {"correct": ok, "n": len(pos_test), "recall": ok / len(pos_test),
                                      "ci95": wilson_interval(ok, len(pos_test))}
    pair_res = {"pairs": 0, "both": 0, "one": 0, "none": 0, "detail": {}}
    by_cat = {}
    for r in pos_test:
        by_cat.setdefault(truth_of(r["category"]), []).append(r)
    rng2 = np.random.default_rng(7)
    cats = sorted(by_cat)
    for i, a in enumerate(cats):
        for b in cats[i + 1:]:
            for _ in range(3):
                ra, rb = by_cat[a][int(rng2.integers(len(by_cat[a])))], by_cat[b][int(rng2.integers(len(by_cat[b])))]
                mix = 0.5 * load_audio(root / "audio" / ra["filename"]) + 0.5 * load_audio(root / "audio" / rb["filename"])
                c, _, _ = window_confidences(model, mix.astype(np.float32))
                dec = clip_decisions(c, KEYS, settings)
                hits = {a: dec[a][0], b: dec[b][0]}
                pair_res["pairs"] += 1
                n_hit = sum(hits.values())
                pair_res["both" if n_hit == 2 else "one" if n_hit == 1 else "none"] += 1
    pair_res["both_rate"] = pair_res["both"] / pair_res["pairs"]

    # ---------------------------------------------------------------- 9) latencia
    if not lats:                                   # puntajes tomados de la caché: medir de nuevo en 40 clips
        for r in test[:40]:
            lats.extend(window_confidences(model, load_audio(root / "audio" / r["filename"]))[2])
    lat = latency_stats(lats)

    result = {
        "fecha": datetime.now().isoformat(timespec="seconds"), "python": sys.version.split()[0],
        "so": platform.platform(), "cpus": __import__("os").cpu_count(),
        "numpy": np.__version__, "n_clips": len(rows), "dev_clips": len(dev), "test_clips": len(test),
        "umbrales_por_defecto": default_thr, "umbrales_calibrados": cal_dev,
        "prueba_defecto": res_default_test, "desarrollo_defecto": res_default_dev,
        "prueba_calibrado": res_cal_test, "verificacion_motor": engine_check,
        "leave_one_fold_out": loo, "leave_one_fold_out_resumen": loo_summary, "ablacion": ablation,
        "falsas_alarmas_ambiente_prueba": fa_ambient, "falsas_alarmas_negativos_prueba": fa_all_test,
        "falsas_alarmas_todos_negativos": fa_all, "ruido": noise_res, "dos_sonidos": pair_res,
        "latencia_ms": lat, "duracion_total_s": time.time() - t_start,
    }
    (out / "resultados.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, default=float),
                                         encoding="utf-8")
    print(f"Resultados guardados en {out / 'resultados.json'} ({result['duracion_total_s']:.0f} s)")


if __name__ == "__main__":
    main()
