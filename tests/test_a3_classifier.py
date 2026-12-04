"""A3 · Clasificación: agregación de sub-fragmentos y adaptadores del modelo (con dobles de prueba)."""
import csv
import sys
import types

import numpy as np
import pytest

from alertasilente.classifier import YamnetTFLiteModel, aggregate_scores, subframe_starts
from alertasilente.models import AnalysisResult


def test_subframe_starts_manual_example():
    assert list(subframe_starts(32000, 15600, 7680)) == [0, 7680, 15360]
    assert list(subframe_starts(100, 15600, 7680)) == [0]
    with pytest.raises(ValueError):
        subframe_starts(10, 0, 1)


def test_aggregate_max_and_mean():
    frames = np.array([[0.1, 0.9], [0.8, 0.1], [0.3, 0.2]])
    assert aggregate_scores(frames).tolist() == pytest.approx([0.8, 0.9])
    assert aggregate_scores(frames, "mean").tolist() == pytest.approx([0.4, 0.4])
    with pytest.raises(ValueError):
        aggregate_scores(frames, "mediana")


def test_analysis_result_score_of_and_top():
    r = AnalysisResult(["A", "B", "C"], np.array([0.2, 0.9, 0.5], dtype=np.float32))
    assert r.score_of(["b", "c"]) == pytest.approx(0.9) and r.score_of(["Z"]) == 0.0
    assert [n for n, _ in r.top(2)] == ["B", "C"]


class FakeInterpreter:
    """Doble del intérprete TFLite: devuelve puntajes fijos y verifica el formato de entrada."""

    def __init__(self, n_classes=5, hot=2):
        self.n, self.hot, self.calls = n_classes, hot, 0

    def allocate_tensors(self): pass
    def get_input_details(self): return [{"index": 0, "shape": np.array([15600])}]
    def get_output_details(self): return [{"index": 1, "shape": np.array([self.n])}]

    def set_tensor(self, idx, data):
        assert data.dtype == np.float32 and data.shape == (15600,)

    def invoke(self): self.calls += 1
    def get_tensor(self, idx):
        out = np.zeros(self.n, np.float32)
        out[self.hot] = 0.25 * self.calls
        return out


def write_map(tmp_path, n=5):
    p = tmp_path / "map.csv"
    with open(p, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["index", "mid", "display_name"])
        for i in range(n):
            w.writerow([i, f"/m/{i}", f"clase{i}"])
    return p


def test_tflite_adapter_with_fake_interpreter(tmp_path):
    fake = FakeInterpreter()
    model = YamnetTFLiteModel(class_map_path=write_map(tmp_path), interpreter=fake)
    res = model.analyze(np.zeros(32000, dtype=np.float64))
    assert fake.calls == 3                                                  # 3 sub-fragmentos
    assert res.scores[2] == pytest.approx(0.75)                              # máximo entre 0.25, 0.5, 0.75
    assert res.frame_embeddings.shape == (3, 5)
    short = model.analyze(np.zeros(100, dtype=np.float32))                  # se rellena a un fragmento
    assert short.frame_embeddings.shape[0] == 1


def test_tflite_adapter_rejects_mismatched_class_map(tmp_path):
    with pytest.raises(ValueError):
        YamnetTFLiteModel(class_map_path=write_map(tmp_path, 3), interpreter=FakeInterpreter(5))


def test_tflite_adapter_reports_missing_files(tmp_path):
    with pytest.raises(FileNotFoundError):
        YamnetTFLiteModel(class_map_path=tmp_path / "no.csv")
    with pytest.raises(FileNotFoundError):
        YamnetTFLiteModel(model_path=tmp_path / "no.tflite", class_map_path=write_map(tmp_path))


def test_yamnet_hub_adapter_with_fake_tensorflow(tmp_path, monkeypatch):
    tf = pytest.importorskip("tensorflow")
    csv_path = write_map(tmp_path, 521)
    scores = np.zeros((3, 521), dtype=np.float32)
    scores[1, 10] = 0.9

    class FakeYamnet:
        def class_map_path(self): return tf.constant(str(csv_path).encode())
        def __call__(self, wav): return tf.constant(scores), tf.constant(np.ones((3, 1024), np.float32)), tf.constant([0.0])

    monkeypatch.setitem(sys.modules, "tensorflow_hub", types.SimpleNamespace(load=lambda h: FakeYamnet()))
    from alertasilente.classifier import YamnetModel
    res = YamnetModel().analyze(np.zeros(32000))
    assert res.score_of(["clase10"]) == pytest.approx(0.9) and res.embedding.shape == (1024,)
