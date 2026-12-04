"""A4 · Selección por umbral con sensibilidad."""
import pytest

from alertasilente.alert_engine import is_hit
from alertasilente.config import Settings


def test_a4_is_hit_boundary_inclusive():
    assert is_hit(0.35, 0.35) and not is_hit(0.3499, 0.35)


@pytest.mark.parametrize("sens,expected", [(0.0, 0.55), (0.5, 0.35), (1.0, 0.15)])
def test_a4_threshold_manual_examples(sens, expected):
    assert Settings(sensitivity=sens).threshold_for(0.35) == pytest.approx(expected)


def test_a4_threshold_is_clamped():
    assert Settings(sensitivity=0.0).threshold_for(0.9) == 0.95
    assert Settings(sensitivity=1.0).threshold_for(0.05) == 0.05


def test_a4_higher_sensitivity_never_raises_threshold():
    vals = [Settings(sensitivity=s / 10).threshold_for(0.4) for s in range(11)]
    assert vals == sorted(vals, reverse=True)
