"""A9 · Segmentación de frases (por energía) y WER propio."""
import queue
import sys
import threading
import time
import types

import numpy as np
import pytest

from alertasilente.transcription import LiveCaptioner, SpeechTranscriber, UtteranceSegmenter, segment_stream
from alertasilente.wer import corpus_wer, edit_operations, normalize_text, wer

SR = 16000


def block(amp, n=1600):
    return (amp * np.sin(2 * np.pi * 220 * np.arange(n) / SR)).astype(np.float32)


def test_segmenter_emits_utterance_after_pause():
    seg, out = UtteranceSegmenter(silence_s=0.5), []
    for _ in range(3): out.append(seg.feed(block(0.0)))
    for _ in range(10): out.append(seg.feed(block(0.3)))
    for _ in range(6): out.append(seg.feed(block(0.0)))
    got = [o for o in out if o is not None]
    assert len(got) == 1 and len(got[0]) >= 10 * 1600


def test_segmenter_discards_short_noise_and_caps_length():
    seg = UtteranceSegmenter(silence_s=0.3, min_speech_s=0.4)
    outs = [seg.feed(block(0.3)) for _ in range(2)] + [seg.feed(block(0.0)) for _ in range(5)]
    assert all(o is None for o in outs)
    seg = UtteranceSegmenter(max_s=1.0)
    assert any(o is not None for o in [seg.feed(block(0.3)) for _ in range(12)])


def test_flush_returns_pending_speech():
    seg = UtteranceSegmenter()
    for _ in range(10):
        seg.feed(block(0.3))
    assert seg.flush() is not None and seg.flush() is None


def test_segment_stream_timestamps():
    audio = np.concatenate([np.zeros(SR), np.tile(block(0.3), 15), np.zeros(SR * 2)]).astype(np.float32)
    segs = segment_stream(audio)
    assert len(segs) == 1
    assert 0.6 <= segs[0]["start_s"] <= 1.0 and 2.2 <= segs[0]["end_s"] <= 3.6
    assert segs[0]["duration_s"] == pytest.approx(len(segs[0]["audio"]) / SR)


def test_segment_stream_tail_is_flushed():
    audio = np.concatenate([np.zeros(SR), np.tile(block(0.3), 15)]).astype(np.float32)
    assert len(segment_stream(audio)) == 1


def test_normalize_text():
    assert normalize_text("¡Hola, ÁNGEL! ¿Qué tal?") == ["hola", "angel", "que", "tal"]
    assert normalize_text("Año") == ["año"]


def test_edit_operations_manual_example():
    ops = edit_operations(["a", "b", "c"], ["a", "x", "c", "d"])
    assert (ops["substitutions"], ops["deletions"], ops["insertions"], ops["distance"]) == (1, 0, 1, 2)
    assert edit_operations([], ["x"])["insertions"] == 1 and edit_operations(["x"], [])["deletions"] == 1


@pytest.mark.parametrize("ref,hyp,expected", [
    ("hola mundo", "hola mundo", 0.0),
    ("hola mundo", "hola", 0.5),
    ("a b c d", "a x c d", 0.25),
    ("Hola, ¿cómo estás hoy?", "hola como estas", 0.25),
    ("uno", "uno dos tres", 2.0),
])
def test_wer_values(ref, hyp, expected):
    assert wer(ref, hyp) == pytest.approx(expected)


def test_wer_rejects_empty_reference_and_corpus():
    with pytest.raises(ValueError):
        wer("¿?", "algo")
    rep = corpus_wer([("a b", "a b"), ("c d e f", "c x e")])
    assert rep["errors"] == 2 and rep["words"] == 6 and rep["wer"] == pytest.approx(1 / 3)
    with pytest.raises(ValueError):
        corpus_wer([])


def test_whisper_adapter_and_live_captioner(monkeypatch):
    class Seg:
        def __init__(self, t): self.text = t

    class FakeWhisper:
        def __init__(self, size, device, compute_type): self.args = (size, device, compute_type)
        def transcribe(self, audio, **kw):
            assert audio.dtype == np.float32 and kw["language"] == "es"
            return [Seg(" hola "), Seg("mundo")], None

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeWhisper))
    tr = SpeechTranscriber("base", "es")
    assert tr.transcribe(np.zeros(16000)) == "hola mundo"
    q, got, stop = queue.Queue(), [], threading.Event()
    cap = LiveCaptioner(lambda: tr, q, got.append)
    th = threading.Thread(target=cap.run, args=(stop,)); th.start()
    for _ in range(10): q.put(block(0.3))
    for _ in range(10): q.put(np.zeros(1600, np.float32))
    deadline = time.time() + 3
    while not got and time.time() < deadline: time.sleep(0.05)
    stop.set(); th.join(2)
    assert got == ["hola mundo"]


def test_captioner_reports_loader_errors():
    errors = []
    cap = LiveCaptioner(lambda: (_ for _ in ()).throw(RuntimeError("sin modelo")), queue.Queue(), print, errors.append)
    cap.run(threading.Event())
    assert "sin modelo" in str(errors[0])
