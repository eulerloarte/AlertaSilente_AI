from alertasilente.alert_engine import AlertEngine
from alertasilente.config import Priority, Settings
from alertasilente.simulator import SimulatedModel


class Clock:
    def __init__(self): self.t = 0.0
    def __call__(self): return self.t


def make():
    clock = Clock()
    return AlertEngine(Settings(), clock=clock), SimulatedModel(), clock


def test_normal_alert_needs_two_windows():
    eng, sim, _ = make()
    assert eng.process(sim.scene_result("doorbell")) == []
    alerts = eng.process(sim.scene_result("doorbell"))
    assert [a.key for a in alerts] == ["doorbell"]


def test_critical_alert_is_immediate():
    eng, sim, _ = make()
    alerts = eng.process(sim.scene_result("fire_alarm"))
    assert alerts and alerts[0].priority == Priority.CRITICAL


def test_cooldown_blocks_repeats_then_allows():
    eng, sim, clock = make()
    for _ in range(2):
        first = eng.process(sim.scene_result("knock"))
    assert first
    clock.t += 1
    assert eng.process(sim.scene_result("knock")) == [] and eng.process(sim.scene_result("knock")) == []
    clock.t += 20
    out = eng.process(sim.scene_result("knock")) + eng.process(sim.scene_result("knock"))
    assert out


def test_silence_and_noise_produce_no_alerts():
    eng, sim, _ = make()
    for _ in range(5):
        assert eng.process(sim.scene_result(None)) == []
        assert eng.process(None) == []


def test_disabled_category_is_ignored():
    s = Settings(disabled=["baby_cry"])
    eng, sim = AlertEngine(s), SimulatedModel()
    for _ in range(3):
        assert eng.process(sim.scene_result("baby_cry")) == []


def test_priority_override_and_sorting():
    s = Settings(priority_overrides={"doorbell": int(Priority.CRITICAL)})
    eng, sim = AlertEngine(s), SimulatedModel()
    alerts = eng.process(sim.scene_result("doorbell"))
    assert alerts and alerts[0].priority == Priority.CRITICAL


def test_sensitivity_changes_threshold():
    low, high = Settings(sensitivity=0.0), Settings(sensitivity=1.0)
    assert low.threshold_for(0.4) > high.threshold_for(0.4)
    eng = AlertEngine(low)
    sim = SimulatedModel()
    weak = sim.scene_result("dog_bark", confidence=0.55)   # umbral ladrido con sens=0 -> 0.7
    assert eng.process(weak) == [] and eng.process(weak) == []


def test_settings_json_roundtrip_and_unknown_keys():
    s = Settings(sensitivity=0.8, disabled=["alarm"])
    s2 = Settings.from_json(s.to_json())
    assert s2.sensitivity == 0.8 and s2.disabled == ["alarm"]
    assert Settings.from_json('{"sensitivity": 0.1, "campo_viejo": 1}').sensitivity == 0.1
    assert Settings.from_json("no es json").sensitivity == 0.5
