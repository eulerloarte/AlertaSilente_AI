"""Integración: audio -> validación -> modelo -> decisión -> alerta -> notificación -> almacenamiento."""
import numpy as np
import pytest

from alertasilente.alert_engine import AlertEngine
from alertasilente.app import Services
from alertasilente.config import Priority, Settings
from alertasilente.custom_sounds import BACKGROUND, CustomSoundRecognizer
from alertasilente.pipeline import MonitorPipeline
from alertasilente.simulator import SimulatedModel

SR = 16000


def test_pipeline_skips_silence_and_reports_status():
    sim, statuses = SimulatedModel(), []
    pipe = MonitorPipeline(lambda: sim, AlertEngine(Settings()), lambda a, ms: None,
                           on_status=lambda r, ms, al, w: statuses.append((r, w.shape)))
    sim.set_scene("siren")
    assert pipe.process_window(np.zeros(32000, dtype=np.float32), now=0) == []   # silencio digital
    assert statuses == [(None, (32000,))]


def test_pipeline_sanitizes_nan_before_the_model():
    seen = []

    class Spy(SimulatedModel):
        def analyze(self, w):
            seen.append(bool(np.all(np.isfinite(w))))
            return super().analyze(w)
    spy = Spy()
    pipe = MonitorPipeline(lambda: spy, AlertEngine(Settings()), lambda a, ms: None, skip_silence=False)
    pipe.process_window(np.full(32000, np.nan, dtype=np.float32), now=0)
    assert seen == [True]


def test_pipeline_end_to_end_with_custom_sound():
    sim = SimulatedModel(seed=1)
    rec = CustomSoundRecognizer(None)
    for _ in range(4):
        rec.add_example("timbre_casa", sim.scene_result("timbre_casa").frame_embeddings)
        rec.add_example(BACKGROUND, sim.scene_result("ruido_fondo").frame_embeddings)
    rec.train()
    got = []
    pipe = MonitorPipeline(lambda: sim, AlertEngine(Settings(custom_sounds={"timbre_casa": int(Priority.HIGH)})),
                           lambda a, ms: got.append(a), recognizer=rec, skip_silence=False)
    sim.set_scene("timbre_casa")
    wav = np.full(32000, 0.01, dtype=np.float32)
    for i in range(3):
        pipe.process_window(wav, now=i * 0.5)
    assert any(a.key == "custom:timbre_casa" and a.priority == Priority.HIGH for a in got)
    got.clear(); pipe.engine.reset()
    sim.set_scene("siren")
    for i in range(3):
        pipe.process_window(wav, now=10 + i * 0.5)
    assert [a.key for a in got] == ["siren"]


def test_run_waveform_uses_audio_clock_so_cooldown_works_offline():
    sim = SimulatedModel()
    sim.set_scene("doorbell")
    got = []
    pipe = MonitorPipeline(lambda: sim, AlertEngine(Settings()), lambda a, ms: got.append(a), skip_silence=False)
    found = pipe.run_waveform(np.full(SR * 30, 0.05, dtype=np.float32))     # 30 s de timbre continuo
    assert 3 <= len(found) <= 5                  # con el reloj de pared saldría 1; con el del audio, 1 cada 8 s
    assert len(got) == len(found)


def test_pipeline_error_goes_to_callback_not_crash():
    errors = []

    class Broken(SimulatedModel):
        def analyze(self, w): raise RuntimeError("modelo roto")
    b = Broken()
    pipe = MonitorPipeline(lambda: b, AlertEngine(Settings()), lambda a, ms: None, on_error=errors.append,
                           skip_silence=False)
    pipe.run([np.full(32000, 0.1, dtype=np.float32)])
    assert "modelo roto" in str(errors[0])
    with pytest.raises(RuntimeError):
        MonitorPipeline(lambda: b, AlertEngine(Settings()), lambda a, ms: None,
                        skip_silence=False).run([np.full(32000, 0.1, dtype=np.float32)])


def test_pipeline_stop_event_halts():
    import threading
    stop = threading.Event()
    stop.set()
    sim = SimulatedModel()
    got = []
    MonitorPipeline(lambda: sim, AlertEngine(Settings()), lambda a, ms: got.append(a), skip_silence=False).run(
        iter([np.full(32000, 0.1, dtype=np.float32)] * 5), stop)
    assert got == []


def test_full_chain_services_saves_to_database_and_notifies(tmp_path):
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    heard = []
    sv.add_alert_listener(heard.append)
    sv._sim.set_scene("fire_alarm")
    pipe = MonitorPipeline(sv.get_model, sv.engine, sv._emit, sv.recognizer, skip_silence=False)
    pipe.process_window(np.full(32000, 0.2, dtype=np.float32), now=0)
    events = sv.db.recent_events()
    assert len(heard) == 1 and heard[0].key == "fire_alarm"
    assert len(events) == 1 and events[0]["key"] == "fire_alarm" and events[0]["latency_ms"] is not None
    sv.close()


def test_simulate_event_does_not_touch_real_engine_state(tmp_path):
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    sv.engine.process(sv._sim.scene_result("doorbell"), now=0)             # medio confirmado en el motor real
    out = sv.simulate_event("siren")
    assert out and out[0].source == "simulated" and sv.engine.emitted == 0
    assert sv.db.recent_events()[0]["source"] == "simulated"
    assert sv.engine.process(sv._sim.scene_result("doorbell"), now=0.5)    # el estado real sigue intacto
    sv.close()


def test_services_background_is_idempotent_and_requires_consent(tmp_path):
    pytest.importorskip("soundfile")
    from alertasilente.privacy import ConsentRequired
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    with pytest.raises(ConsentRequired):
        sv.add_custom_example("mi_sonido", np.full(32000, 0.1, dtype=np.float32))
    sv.settings.consent_custom_recording = True
    assert sv.add_custom_example("mi_sonido", np.full(32000, 0.1, dtype=np.float32)) == 1
    with pytest.raises(ValueError):
        sv.add_custom_example("   ", np.full(32000, 0.1, dtype=np.float32))
    n1 = sv.add_default_background()
    n2 = sv.add_default_background()
    assert n1 > 0 and n2 == 0 and sv.recognizer.example_count(BACKGROUND) == n1
    sv.close()


def test_services_survives_corrupt_custom_file(tmp_path):
    (tmp_path / "c.npz").write_bytes(b"basura")
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    assert not sv.recognizer.is_trained
    sv.close()


def test_update_settings_validates_and_applies(tmp_path):
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    same_obj = sv.settings
    assert sv.update_settings(Settings(sensitivity=0.9)) == [] and sv.settings is same_obj
    assert sv.engine.settings.sensitivity == 0.9
    assert sv.update_settings(Settings(sensitivity=7)) and sv.settings.sensitivity == 0.9
    sv.close()
    sv2 = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    assert sv2.settings.sensitivity == 0.9               # persistió
    sv2.close()


def test_retention_applies_on_startup(tmp_path):
    from alertasilente.database import Database
    from alertasilente.models import Alert
    db = Database(tmp_path / "a.db")
    db.add_event(Alert("x", "Viejo", "", Priority.LOW, 0.5, timestamp=1.0))
    db.save_settings(Settings(retention_days=1))
    db.close()
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    assert sv.db.count_events() == 0
    sv.close()
