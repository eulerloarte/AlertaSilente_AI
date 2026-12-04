"""La demo reproducible produce exactamente los resultados documentados."""
import pytest

from alertasilente import demo_algorithms as demo


def silent(*_a, **_k):
    pass


def test_a1_verdicts():
    r = demo.demo_a1(silent)
    assert r["tono 440 Hz de 2 s (válido)"]["ok"] and not r["señal vacía"]["ok"]
    assert not r["contiene NaN"]["ok"] and r["silencio digital"]["warnings"] == 1


def test_a2_tone_frequency():
    r = demo.demo_a2(silent)
    assert r["frames"] == 61 and r["dominant_hz"] == pytest.approx(440, abs=16) and r["loud_meter"] > r["quiet_meter"]


def test_a3_runs_with_or_without_model():
    r = demo.demo_a3(silent)
    assert r["starts"] == [0, 7680, 15360]
    if "clips" in r:
        assert r["clips"]["door_wood_knock"]["confidence"] >= r["clips"]["door_wood_knock"]["threshold"]


def test_a4_to_a7_documented_numbers():
    assert demo.demo_a4(silent)[0.5]["threshold"] == pytest.approx(0.35)
    assert demo.demo_a5(silent)["confirmed"] == [False, False, False, True, True, True, False, False, False, False]
    r6 = demo.demo_a6(silent)
    assert r6["windows"][0] == ["fire_alarm"] and r6["order"][0] == "Incendio"
    r7 = demo.demo_a7(silent)
    assert [t for t, _ in r7["emitted"]] == [0.0, 8.0, 16.0] and r7["detections"] == 40


def test_a8_runs_when_model_present():
    r = demo.demo_a8(silent)
    if not r.get("skipped"):
        assert r["softmax"]["cv_balanced_accuracy"] > 0.7 and r["softmax"]["heldout_correct"] >= 3


def test_a9_and_a10():
    r9 = demo.demo_a9(silent)
    assert r9["segments"] == 2 and r9["wer"] == pytest.approx(0.2)
    r10 = demo.demo_a10(silent)
    assert r10["purged"] == 3 and r10["remaining"] == 2 and r10["csv_rows"] == 2


def test_run_registry():
    assert list(demo.ALGORITHMS) == [f"A{i}" for i in range(1, 11)]
    lines = []
    demo.run("A5", lines.append)
    assert any("Consenso" in line for line in lines)
    with pytest.raises(ValueError):
        demo.run("A0", silent)
