"""A5 · Consenso temporal k-de-n."""
import pytest

from alertasilente.alert_engine import TemporalConsensus


def test_a5_two_of_three_manual_trace():
    cons, seq, got = TemporalConsensus(3), [0, 1, 0, 1, 1, 0, 0, 1, 0, 0], []
    for v in seq:
        cons.update(bool(v))
        got.append(cons.satisfied(2))
    assert got == [False, False, False, True, True, True, False, False, False, False]


def test_a5_memory_is_bounded_and_resize_keeps_recent():
    cons = TemporalConsensus(3)
    for _ in range(100):
        cons.update(True)
    assert cons.hits() == 3 and cons.n == 3
    cons.resize(2)
    assert cons.n == 2 and cons.hits() == 2
    cons.reset()
    assert cons.hits() == 0
    with pytest.raises(ValueError):
        TemporalConsensus(0)
