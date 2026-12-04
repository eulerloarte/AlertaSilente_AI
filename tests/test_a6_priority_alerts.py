"""A6 · Priorización y generación de alertas."""
import threading

import numpy as np

from alertasilente.alert_engine import AlertEngine, required_hits, sort_alerts
from alertasilente.config import Priority, Settings
from alertasilente.models import Alert, AnalysisResult


def make(settings=None, clock=None):
    return AlertEngine(settings or Settings(), clock=clock or (lambda: 0.0))


def test_a6_required_hits():
    assert required_hits(Priority.CRITICAL, None, 2) == 1
    assert required_hits(Priority.NORMAL, None, 2) == 2
    assert required_hits(Priority.HIGH, 1, 2) == 1 and required_hits(Priority.LOW, 3, 2) == 3


def test_a6_sort_alerts_priority_then_confidence():
    a = [Alert("a", "Ladrido", "", Priority.LOW, 0.95), Alert("b", "Incendio", "", Priority.CRITICAL, 0.30),
         Alert("c", "Timbre", "", Priority.NORMAL, 0.80), Alert("d", "Puerta", "", Priority.NORMAL, 0.90)]
    assert [x.title for x in sort_alerts(a)] == ["Incendio", "Puerta", "Timbre", "Ladrido"]


def test_a6_normal_needs_two_windows_critical_one(sim):
    eng = make()
    assert eng.process(sim.scene_result("doorbell"), now=0) == []
    assert [a.key for a in eng.process(sim.scene_result("doorbell"), now=0.5)] == ["doorbell"]
    eng2 = make()
    out = eng2.process(sim.scene_result("fire_alarm"), now=0)
    assert out and out[0].priority == Priority.CRITICAL


def test_a6_non_consecutive_hits_inside_window_confirm(sim):
    eng = make()
    seq = ["doorbell", None, "doorbell"]
    out = [eng.process(sim.scene_result(k), now=i * 0.5) for i, k in enumerate(seq)]
    assert out[0] == [] and out[1] == [] and [a.key for a in out[2]] == ["doorbell"]


def test_a6_simultaneous_sounds_are_ordered():
    names = ["Fire alarm", "Dog", "Doorbell"]
    res = AnalysisResult(names, np.array([0.6, 0.9, 0.7], dtype=np.float32))
    eng = make()
    first = eng.process(res, now=0)
    assert [a.key for a in first] == ["fire_alarm"]                 # la crítica avisa de inmediato
    second = eng.process(res, now=0.5)
    assert [a.key for a in second] == ["doorbell", "dog_bark"]     # normal antes que baja


def test_a6_disabled_category_and_priority_override(sim):
    eng = make(Settings(disabled=["baby_cry"]))
    for i in range(3):
        assert eng.process(sim.scene_result("baby_cry"), now=i) == []
    eng = make(Settings(priority_overrides={"doorbell": int(Priority.CRITICAL)}))
    out = eng.process(sim.scene_result("doorbell"), now=0)
    assert out and out[0].priority == Priority.CRITICAL


def test_a6_silence_and_noise_produce_nothing(sim):
    eng = make()
    for i in range(6):
        assert eng.process(sim.scene_result(None), now=i) == [] and eng.process(None, now=i + 0.5) == []


def test_a6_sensitivity_changes_decision(sim):
    weak = sim.scene_result("dog_bark", confidence=0.55)
    eng = make(Settings(sensitivity=0.0))
    assert eng.process(weak, now=0) == [] and eng.process(weak, now=0.5) == []
    eng = make(Settings(sensitivity=1.0))
    eng.process(weak, now=0)
    assert eng.process(weak, now=0.5)


def test_a6_trace_explains_decision(sim):
    eng = make()
    eng.process(sim.scene_result("doorbell"), now=0)
    step = eng.last_trace[0]
    assert step["key"] == "doorbell" and step["hits"] == 1 and step["needed"] == 2 and not step["fired"]


def test_a6_custom_sound_alert():
    eng = make(Settings(custom_sounds={"timbre_casa": int(Priority.HIGH)}))
    res = AnalysisResult(["x"], np.zeros(1, dtype=np.float32))
    eng.process(res, custom=("timbre_casa", 0.9), now=0)
    out = eng.process(res, custom=("timbre_casa", 0.9), now=0.5)
    assert out and out[0].key == "custom:timbre_casa" and out[0].source == "custom" and out[0].priority == Priority.HIGH


def test_a6_engine_is_thread_safe(sim):
    eng, errors = make(), []

    def work(off):
        try:
            for i in range(200):
                eng.process(sim.scene_result("doorbell" if i % 2 else None), now=off + i * 0.5)
        except Exception as exc:        # pragma: no cover
            errors.append(exc)
    threads = [threading.Thread(target=work, args=(k * 1000,)) for k in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors


def test_a6_mutate_and_reset(sim):
    eng = make()
    eng.mutate(lambda: eng.settings.disabled.append("doorbell"))
    for i in range(3):
        assert eng.process(sim.scene_result("doorbell"), now=i) == []
    eng.reset()
    assert eng.last_trace == [] and eng.suppressed_counts == {}
