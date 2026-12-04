import pytest
from alertasilente.alert_engine import AlertEngine
from alertasilente.config import Settings
from alertasilente.evaluation import (NONE_LABEL, classification_report, confusion_matrix,
                                      latency_stats, sus_score)
from alertasilente.simulator import SimulatedModel
import numpy as np


def test_metrics_known_values():
    y_true = ["a", "a", "a", "b", "b", NONE_LABEL]
    y_pred = ["a", "a", "b", "b", "a", NONE_LABEL]
    labels = ["a", "b", NONE_LABEL]
    rep = classification_report(y_true, y_pred, labels)
    assert rep["a"]["precision"] == pytest.approx(2 / 3)
    assert rep["a"]["recall"] == pytest.approx(2 / 3)
    assert rep["b"]["recall"] == pytest.approx(0.5)
    assert rep["_accuracy"] == pytest.approx(4 / 6)
    assert confusion_matrix(y_true, y_pred, labels).tolist() == [[2, 1, 0], [1, 1, 0], [0, 0, 1]]


def test_latency_stats():
    s = latency_stats([10, 20, 30, 40, 100])
    assert s["mean_ms"] == 40 and s["max_ms"] == 100 and s["p50_ms"] == 30
    assert latency_stats([])["mean_ms"] == 0.0


def test_sus_score():
    assert sus_score([5, 1, 5, 1, 5, 1, 5, 1, 5, 1]) == 100.0
    assert sus_score([3] * 10) == 50.0
    with pytest.raises(ValueError):
        sus_score([1, 2, 3])


def test_evaluate_samples_with_simulated_model():
    model = SimulatedModel()
    engine = AlertEngine(Settings())
    wav = np.zeros(16000 * 3, dtype=np.float32)
    samples = []
    for key in ["doorbell", "siren", "baby_cry"]:
        samples.append((wav, key))
    # El modelo simulado devuelve siempre la escena activa; evaluamos una por una.
    y_true, y_pred = [], []
    from alertasilente.evaluation import classify_waveform
    for wav, truth in samples:
        model.set_scene(truth)
        pred, lat = classify_waveform(model, engine, wav)
        y_true.append(truth); y_pred.append(pred)
        assert len(lat) > 0
    assert y_pred == y_true
    model.set_scene(None)
    assert classify_waveform(model, engine, wav)[0] == NONE_LABEL


# ------------------------------------------------------------------ algoritmos de evaluación propios
from alertasilente.evaluation import (binary_counts, calibrate_threshold, clip_decisions, consensus_score,  # noqa: E402
                                      esc50_rows, esc50_samples, report_to_markdown, stream_false_alarms,
                                      window_confidences, wilson_interval, evaluate_samples)


def test_binary_counts_manual():
    c = binary_counts([1, 1, 0, 0, 1], [1, 0, 1, 0, 1])
    assert (c["tp"], c["fp"], c["fn"], c["tn"]) == (2, 1, 1, 1)
    assert c["precision"] == pytest.approx(2 / 3) and c["recall"] == pytest.approx(2 / 3)
    assert binary_counts([], [])["f1"] == 0.0


def test_wilson_interval_properties():
    lo, hi = wilson_interval(8, 10)
    assert 0 < lo < 0.8 < hi < 1 and wilson_interval(0, 0) == (0.0, 0.0)
    assert wilson_interval(10, 10)[1] == 1.0
    assert wilson_interval(80, 100)[1] - wilson_interval(80, 100)[0] < hi - lo       # más datos, intervalo menor


@pytest.mark.parametrize("scores,k,n,expected", [
    ([0.1, 0.9, 0.2, 0.8, 0.1], 2, 3, 0.8),      # ventana [0.9,0.2,0.8]: 2.º mayor = 0.8
    ([0.9, 0.0, 0.0, 0.0, 0.9], 2, 3, 0.0),      # los dos picos están lejos (más de 3 ventanas)
    ([0.9, 0.0, 0.9], 2, 3, 0.9),
    ([0.5], 1, 3, 0.5),
    ([], 2, 3, 0.0),
])
def test_consensus_score_manual_cases(scores, k, n, expected):
    assert consensus_score(scores, k, n) == pytest.approx(expected)


def test_consensus_score_equals_engine_decision(sim):
    """El puntaje de consenso por clip coincide con lo que haría el motor (sin enfriamiento)."""
    import random
    from alertasilente.config import DEFAULT_RULES
    rng, thr, agreements = random.Random(0), Settings().threshold_for(DEFAULT_RULES["doorbell"].min_confidence), 0
    assert thr == pytest.approx(0.35)
    for _ in range(60):
        confs = [rng.choice([0.0, 0.2, 0.45, 0.8]) for _ in range(rng.randint(1, 9))]
        predicted = consensus_score(confs, 2, 3) >= thr
        eng = AlertEngine(Settings(), rules={"doorbell": DEFAULT_RULES["doorbell"]})
        fired = False
        for i, c in enumerate(confs):
            r = sim.scene_result("doorbell", confidence=c) if c > 0 else sim.scene_result(None)
            fired |= bool(eng.process(r, now=i * 100.0))      # enfriamiento enorme: sin interferencia
        assert fired == predicted, confs
        agreements += 1
    assert agreements == 60


def test_calibrate_threshold_separable_and_ties():
    r = calibrate_threshold([0.8, 0.9, 0.7], [0.1, 0.2, 0.3])
    assert 0.3 < r["threshold"] <= 0.7 and r["f"] == 1.0 and r["recall"] == 1.0
    assert r["threshold"] == pytest.approx(0.5)               # empate de F=1 en (0.3, 0.7]: se elige el MÁS alto de los candidatos que lo logran
    assert calibrate_threshold([], [0.5])["threshold"] == 0.95
    overlap = calibrate_threshold([0.4, 0.6, 0.9], [0.5, 0.55, 0.2])
    assert 0.05 <= overlap["threshold"] <= 0.95 and 0 < overlap["f"] < 1


def test_calibrate_threshold_beta_prefers_recall():
    pos, neg = [0.4, 0.5, 0.9], [0.45, 0.46, 0.47]
    assert calibrate_threshold(pos, neg, beta=2.0)["recall"] >= calibrate_threshold(pos, neg, beta=0.5)["recall"]


def test_window_confidences_and_clip_decisions(sim):
    sim.set_scene("siren")
    from alertasilente.config import DEFAULT_RULES
    conf, keys, lat = window_confidences(sim, np.zeros(16000 * 4, dtype=np.float32))
    assert conf.shape == (5, len(DEFAULT_RULES)) and len(lat) == 5 and "siren" in keys
    dec = clip_decisions(conf, keys, Settings())
    assert dec["siren"][0] and not dec["doorbell"][0]
    dec2 = clip_decisions(conf, keys, Settings(disabled=["siren"]))
    assert dec2["siren"] == (False, 0.0)
    dec3 = clip_decisions(conf, keys, Settings(), thresholds={"siren": 0.99})
    assert not dec3["siren"][0]


def test_stream_false_alarms_counts_per_hour(sim):
    sim.set_scene(None)
    quiet = [np.full(16000 * 10, 0.01, dtype=np.float32)] * 3
    res = stream_false_alarms(sim, lambda: AlertEngine(Settings()), quiet)
    assert res["alerts"] == 0 and res["hours"] == pytest.approx(30 / 3600)
    sim.set_scene("doorbell")
    res = stream_false_alarms(sim, lambda: AlertEngine(Settings()), quiet)
    assert res["per_key"]["doorbell"] == 4 and res["per_hour"] == pytest.approx(4 / res["hours"])


def test_esc50_loading_and_markdown(tmp_path):
    import csv as csvmod
    sf = pytest.importorskip("soundfile")
    (tmp_path / "audio").mkdir(); (tmp_path / "meta").mkdir()
    rows = [("a.wav", 1, "siren"), ("b.wav", 4, "rain"), ("c.wav", 5, "cat")]
    with open(tmp_path / "meta" / "esc50.csv", "w", newline="") as f:
        w = csvmod.writer(f); w.writerow(["filename", "fold", "target", "category", "esc10", "src_file", "take"])
        for fn, fold, cat in rows:
            w.writerow([fn, fold, 0, cat, False, 1, "A"])
            sf.write(tmp_path / "audio" / fn, np.zeros(16000, dtype=np.float32), 16000)
    assert [r["filename"] for r in esc50_rows(tmp_path, {4, 5})] == ["b.wav", "c.wav"]
    samples = list(esc50_samples(tmp_path))
    assert [lab for _, lab in samples] == ["siren", NONE_LABEL, "cat"]     # edición 3: «cat» ya tiene regla
    model = SimulatedModel()
    res = evaluate_samples(model, AlertEngine(Settings()), samples)
    md = report_to_markdown(res)
    assert "Matriz de confusión" in md and "| **siren** |" in md
    assert res["positives"]["n"] == 2                                   # siren y cat
