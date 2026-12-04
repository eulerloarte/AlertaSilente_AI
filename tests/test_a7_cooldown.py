"""A7 · Supresión de notificaciones duplicadas (enfriamiento)."""

from alertasilente.alert_engine import AlertEngine, CooldownGate
from alertasilente.config import DEFAULT_RULES, Settings


def make(settings=None, clock=None):
    return AlertEngine(settings or Settings(), clock=clock or (lambda: 0.0))


def test_a7_cooldown_gate_unit():
    g = CooldownGate()
    assert g.ready("k", 0, 8)
    assert g.mark("k", 0) == 0
    assert not g.ready("k", 7.9, 8) and g.ready("k", 8.0, 8)
    g.suppress("k"); g.suppress("k")
    assert g.mark("k", 8.0) == 2 and g.suppressed == {}


def test_a7_twenty_seconds_manual_example():
    g, emitted, t = CooldownGate(), [], 0.0
    while t < 20.0:
        if g.ready("x", t, 8.0):
            emitted.append((t, 1 + g.mark("x", t)))
        else:
            g.suppress("x")
        t += 0.5
    assert [e[0] for e in emitted] == [0.0, 8.0, 16.0] and emitted[1][1] == 16


def test_a7_engine_suppresses_then_reports_repeats(sim):
    eng, fired = make(), []
    for i in range(40):                                   # 20 s de timbre continuo, ventanas cada 0,5 s
        fired += eng.process(sim.scene_result("doorbell"), now=i * 0.5)
    assert len(fired) == 3 and fired[1].repeats > 1
    assert DEFAULT_RULES["doorbell"].cooldown_s == 8


def test_a7_engine_real_clock_cooldown(sim):
    t = {"v": 0.0}
    eng = AlertEngine(Settings(), clock=lambda: t["v"])
    assert not eng.process(sim.scene_result("knock")) and eng.process(sim.scene_result("knock"))
    t["v"] += 1
    assert eng.process(sim.scene_result("knock")) == [] and eng.process(sim.scene_result("knock")) == []
    t["v"] += 20
    assert eng.process(sim.scene_result("knock")) + eng.process(sim.scene_result("knock"))
