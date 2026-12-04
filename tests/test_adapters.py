"""Adaptador del micrófono y errores de hardware, con un sounddevice falso (no requiere micrófono)."""
import queue
import sys
import threading
import types

import numpy as np

from alertasilente.audio_io import MicrophoneSource, windows_from_queue


def test_microphone_source_and_windowing_with_fake_sounddevice(monkeypatch):
    holder = {}

    class FakeStream:
        def __init__(self, **kw): holder["cb"] = kw["callback"]; holder["kw"] = kw
        def start(self): holder["started"] = True
        def stop(self): holder["stopped"] = True
        def close(self): pass

    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(InputStream=FakeStream))
    mic = MicrophoneSource()
    q1, q2 = mic.subscribe(), mic.subscribe()
    mic.start()
    assert holder["started"] and holder["kw"]["samplerate"] == 16000 and holder["kw"]["channels"] == 1
    for _ in range(25):  # 2.5 s de audio en bloques de 100 ms
        holder["cb"](np.full((1600, 1), 0.1, np.float32), 1600, None, None)
    assert q1.qsize() == q2.qsize() == 25                      # dos consumidores comparten el micrófono
    stop = threading.Event()
    w = next(windows_from_queue(q1, 32000, 8000, stop))
    assert len(w) == 32000
    stop.set(); mic.unsubscribe(q2); mic.stop()
    assert holder["stopped"]


def test_nan_blocks_from_a_faulty_microphone_do_not_crash_the_pipeline():
    """Un micrófono defectuoso entrega NaN: la tubería lo sanea y no hay alertas ni excepciones."""
    import queue
    from alertasilente.alert_engine import AlertEngine
    from alertasilente.config import Settings
    from alertasilente.pipeline import MonitorPipeline
    from alertasilente.simulator import SimulatedModel
    q, stop, got = queue.Queue(), threading.Event(), []
    for _ in range(25):
        q.put(np.full(1600, np.nan, np.float32))
    pipe = MonitorPipeline(lambda: SimulatedModel(), AlertEngine(Settings()), lambda a, ms: got.append(a))
    gen = windows_from_queue(q, 32000, 8000, stop)
    pipe.process_window(next(gen), now=0)
    stop.set()
    assert got == []


def test_missing_microphone_reports_error_instead_of_crashing(monkeypatch, tmp_path):
    class Broken:
        def __init__(self, **kw): pass
        def start(self): raise OSError("PortAudio no disponible")
    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(InputStream=Broken))
    from alertasilente.app import Services
    sv, errors = Services(db_path=":memory:", console=False, custom_path=tmp_path / "c.npz"), []
    sv.start_monitoring(on_error=errors.append)
    assert not sv.start_captions(lambda t: None, errors.append)
    assert len(errors) == 2 and "micrófono" in str(errors[0])
    assert sv._mic is None and sv._mic_users == 0 and not sv.mic_active
    sv.close()


def test_caption_model_failure_releases_microphone(monkeypatch, tmp_path):
    from alertasilente import app

    released = threading.Event()

    class FakeMic:
        def start(self): pass
        def subscribe(self): return queue.Queue()
        def unsubscribe(self, channel): pass
        def stop(self): released.set()

    def unavailable_model(*_):
        raise RuntimeError('Modelo de prueba indisponible')

    monkeypatch.setattr(app, 'MicrophoneSource', FakeMic)
    monkeypatch.setattr(app, 'SpeechTranscriber', unavailable_model)
    sv = app.Services(db_path=':memory:', console=False, custom_path=tmp_path / 'c.npz')
    errors = []
    try:
        assert sv.start_captions(lambda _: None, errors.append)
        assert released.wait(3), 'El proceso de subtítulos debe liberar el micrófono al fallar'
        with sv._cap_lock:
            assert not sv.captions_active
            assert sv._mic_users == 0
        assert [str(error) for error in errors] == ['Modelo de prueba indisponible']
    finally:
        sv.close()
