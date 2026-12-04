"""Pruebas con el modelo YAMNet TFLite REAL y audio real (ESC-50) incluidos en el proyecto."""
import csv
import glob
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytest.importorskip("soundfile")
if not (ROOT / "backend" / "models" / "yamnet.tflite").exists():
    pytest.skip("falta models/yamnet.tflite", allow_module_level=True)
try:
    from alertasilente.classifier import load_default_model
    MODEL = load_default_model()
except Exception as exc:  # sin TensorFlow/LiteRT instalado
    pytest.skip(f"sin intérprete TFLite: {exc}", allow_module_level=True)

from alertasilente.alert_engine import AlertEngine
from alertasilente.audio_io import load_audio
from alertasilente.config import Settings
from alertasilente.evaluation import classify_waveform

META = ROOT / "backend" / "samples" / "esc50_mini" / "meta" / "esc50.csv"


def clips(category, fold_min=1):
    with open(META, newline="", encoding="utf-8") as f:
        return [ROOT / "backend/samples/esc50_mini/audio" / r["filename"] for r in csv.DictReader(f)
                if r["category"] == category and int(r["fold"]) >= fold_min]


def test_real_model_has_521_classes():
    assert len(MODEL.class_names) == 521 and "Doorbell" in MODEL.class_names


@pytest.mark.parametrize("category,expected", [("door_wood_knock", "knock"), ("dog", "dog_bark"),
                                               ("crying_baby", "baby_cry")])
def test_real_audio_is_recognized(category, expected):
    engine, hits = AlertEngine(Settings()), 0
    for path in clips(category):
        key, _ = classify_waveform(MODEL, engine, load_audio(path))
        hits += key == expected
    assert hits >= 3, f"{category}: solo {hits}/5 detectados"          # >=60 % en muestras reales


def test_quiet_sounds_do_not_trigger_alerts():
    engine, false_alarms, total = AlertEngine(Settings()), 0, 0
    for cat in ("rain", "keyboard_typing", "wind", "footsteps"):
        for path in clips(cat):
            key, _ = classify_waveform(MODEL, engine, load_audio(path))
            false_alarms += key != "ninguno"; total += 1
    assert false_alarms / total <= 0.2


def test_custom_sound_learns_from_few_real_examples(tmp_path):
    from alertasilente.app import Services
    sv = Services(db_path=":memory:", console=False, custom_path=tmp_path / "c.npz")
    sv.settings.consent_custom_recording = True                  # sin consentimiento no se registra nada
    mine = sorted(glob.glob(str(ROOT / "backend/samples/custom_demo/mi_sonido/*.wav")))
    bg = sorted(glob.glob(str(ROOT / "backend/samples/custom_demo/fondo/*.wav")))
    for f in mine[:8]: sv.add_custom_example("mi_lata", load_audio(f))
    for f in bg[:8]: sv.add_custom_example("__fondo__", load_audio(f))
    sv.train_custom(3)                                   # incluye el fondo genérico del proyecto
    prob = lambda f: (sv.recognizer.predict(sv._embed(load_audio(f))) or (0, 0))[1]
    held_mine, held_bg = mine[8:], bg[8:]
    ok = sum(prob(f) >= 0.55 for f in held_mine) + sum(prob(f) < 0.55 for f in held_bg)
    assert ok >= 3, f"solo {ok}/4 clips no vistos bien clasificados"      # muestra pequeña: umbral prudente
    assert (tmp_path / "c.npz").exists()
    sv.close()


def test_real_pipeline_run_waveform_detects_knock_and_records_history(tmp_path):
    from alertasilente.app import Services
    from alertasilente.pipeline import MonitorPipeline
    sv = Services(db_path=tmp_path / "a.db", console=False, custom_path=tmp_path / "c.npz")
    pipe = MonitorPipeline(sv.get_model, sv.engine, sv._emit, sv.recognizer)
    alerts = pipe.run_waveform(load_audio(clips("door_wood_knock")[0]))
    assert any(a.key == "knock" for a in alerts)
    assert sv.db.recent_events()[0]["latency_ms"] > 0
    sv.close()
