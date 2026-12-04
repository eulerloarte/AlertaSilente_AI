"""A8 · Sonidos personalizados: clasificador propio (NumPy), validación agrupada y persistencia sin pickle."""
import numpy as np
import pytest

from alertasilente.custom_sounds import (BACKGROUND, MIN_EXAMPLES, CustomSoundRecognizer, NearestCentroid,
                                         SoftmaxRegression, Standardizer, group_k_fold, make_classifier,
                                         sigmoid_logit, softmax)


def trained(method="softmax", path=None, sim=None):
    from alertasilente.simulator import SimulatedModel
    sim = sim or SimulatedModel(seed=1)
    rec = CustomSoundRecognizer(path, method=method)
    for _ in range(4):
        rec.add_example("timbre_casa", sim.scene_result("timbre_casa").frame_embeddings)
        rec.add_example(BACKGROUND, sim.scene_result("ruido_fondo").frame_embeddings)
    rec.train()
    return rec, sim


def test_softmax_rows_sum_to_one_and_is_stable():
    p = softmax(np.array([[1000.0, 1001.0, 999.0], [0, 0, 0]]))
    assert p.sum(axis=1) == pytest.approx([1, 1]) and np.all(np.isfinite(p))


def test_logit_and_standardizer():
    assert sigmoid_logit(np.array([0.5]))[0] == pytest.approx(0.0)
    assert np.all(np.isfinite(sigmoid_logit(np.array([0.0, 1.0]))))
    X = np.array([[1.0, 5.0], [3.0, 5.0]])
    Z = Standardizer().fit(X).transform(X)
    assert Z[:, 0].tolist() == pytest.approx([-1, 1]) and Z[:, 1].tolist() == [0, 0]     # columna constante


def test_softmax_regression_learns_linearly_separable_data():
    rng = np.random.default_rng(0)
    X = np.vstack([rng.normal(-2, 0.5, (30, 2)), rng.normal(2, 0.5, (30, 2))])
    y = np.array([0] * 30 + [1] * 30)
    m = SoftmaxRegression().fit(X, y, 2)
    assert (m.predict_proba(X).argmax(axis=1) == y).mean() == 1.0
    assert m.loss_history[-1] < m.loss_history[0]                  # la pérdida baja


def test_nearest_centroid_and_factory():
    X = np.array([[0, 0], [0, 1], [10, 10], [10, 11.0]])
    y = np.array([0, 0, 1, 1])
    m = NearestCentroid().fit(X, y, 2)
    assert m.predict_proba(np.array([[0.2, 0.2], [9.0, 10.0]])).argmax(axis=1).tolist() == [0, 1]
    assert isinstance(make_classifier("softmax"), SoftmaxRegression)
    with pytest.raises(ValueError):
        make_classifier("inventado")


def test_group_k_fold_never_splits_a_group():
    groups = np.array([0, 0, 0, 1, 1, 2, 2, 2, 2, 3])
    folds = group_k_fold(groups, 3)
    seen = set()
    for f in folds:
        gs = set(groups[f])
        assert not (gs & seen)                       # un grupo vive en un solo pliegue
        seen |= gs
    assert sorted(np.concatenate(folds).tolist()) == list(range(10))


@pytest.mark.parametrize("method", ["softmax", "centroid"])
def test_learns_and_rejects_background(method):
    rec, sim = trained(method)
    name, p = rec.predict(sim.scene_result("timbre_casa"))
    assert name == "timbre_casa" and p > 0.8
    assert rec.predict(sim.scene_result("ruido_fondo"))[1] < 0.5


def test_train_requires_background_and_min_examples():
    rec = CustomSoundRecognizer()
    for _ in range(3):
        rec.add_example("x", np.zeros((3, 8)))
    with pytest.raises(ValueError, match="fondo"):
        rec.train()
    rec.add_example(BACKGROUND, np.ones((3, 8)))
    with pytest.raises(ValueError, match=str(MIN_EXAMPLES)):
        rec.train()


def test_add_example_validates():
    rec = CustomSoundRecognizer()
    with pytest.raises(ValueError):
        rec.add_example("x", np.full((2, 4), np.nan))
    with pytest.raises(ValueError):
        rec.add_example("x", np.zeros((0, 4)))
    with pytest.raises(ValueError):
        CustomSoundRecognizer(method="inventado")


def test_no_duplicates_when_training_twice(tmp_path):
    rec, sim = trained(path=tmp_path / "c.npz")
    before = rec.example_count(BACKGROUND)
    rec.train()
    assert rec.example_count(BACKGROUND) == before            # error del original: duplicaba el fondo


def test_persistence_npz_without_pickle(tmp_path):
    path = tmp_path / "c.npz"
    rec, sim = trained(path=path)
    with np.load(path, allow_pickle=False) as z:              # si hubiera objetos pickle, esto fallaría
        assert "names" in z.files and "W" in z.files
    loaded = CustomSoundRecognizer(path)
    assert loaded.is_trained and loaded.predict(sim.scene_result("timbre_casa"))[0] == "timbre_casa"
    assert loaded.example_count("timbre_casa") == 4
    a, b = rec.predict(sim.scene_result("timbre_casa"))[1], loaded.predict(sim.scene_result("timbre_casa"))[1]
    assert a == pytest.approx(b, abs=1e-6) or abs(a - b) < 0.2   # mismas ponderaciones (los ruidos de la escena difieren)


def test_centroid_persistence(tmp_path):
    rec, sim = trained("centroid", tmp_path / "c.npz")
    assert CustomSoundRecognizer(tmp_path / "c.npz").predict(sim.scene_result("timbre_casa"))[0] == "timbre_casa"


def test_remove_and_clear(tmp_path):
    rec, sim = trained(path=tmp_path / "c.npz")
    rec.remove("timbre_casa")
    assert not rec.is_trained and rec.names == [] and rec.predict(sim.scene_result("timbre_casa")) is None
    rec.clear()
    assert rec.example_count(BACKGROUND) == 0


def test_cv_metrics_reported():
    from alertasilente.simulator import SimulatedModel
    sim = SimulatedModel(seed=2)
    rec = CustomSoundRecognizer()
    for _ in range(6):
        rec.add_example("a", sim.scene_result("timbre_casa").frame_embeddings)
        rec.add_example(BACKGROUND, sim.scene_result("ruido_fondo").frame_embeddings)
    stats = rec.train()
    assert stats["cv_accuracy"] >= 0.9 and stats["cv_balanced_accuracy"] >= 0.9 and stats["samples"] == 36


def test_probability_inputs_use_logit_embeddings_do_not():
    rec = CustomSoundRecognizer()
    rec.add_example("a", np.full((2, 4), 0.2)); rec.add_example(BACKGROUND, np.full((2, 4), 0.8))
    assert rec.transform_name == "auto"
    for _ in range(2):
        rec.add_example("a", np.full((2, 4), 0.25)); rec.add_example(BACKGROUND, np.full((2, 4), 0.75))
    rec.train(cv=False)
    assert rec.transform_name == "logit"
    rec2, _ = trained()
    assert rec2.transform_name == "identity"


def test_sklearn_method_optional():
    pytest.importorskip("sklearn")
    rec, sim = trained("sklearn")
    assert rec.predict(sim.scene_result("timbre_casa"))[0] == "timbre_casa"


def test_corrupt_file_raises_cleanly(tmp_path):
    bad = tmp_path / "c.npz"
    bad.write_bytes(b"basura")
    with pytest.raises(Exception):
        CustomSoundRecognizer(bad)
