"""A2 · Preprocesamiento y características."""
import numpy as np
import pytest

from alertasilente.features import (band_energy_ratios, describe_window, dominant_frequency, frame_signal, hann,
                                    level_meter, power_spectrum, rms_dbfs_frames, spectral_centroid,
                                    zero_crossing_rate)


def test_hann_window_shape_and_edges():
    w = hann(5)
    assert w.tolist() == pytest.approx([0.0, 0.5, 1.0, 0.5, 0.0])
    assert hann(1).tolist() == [1.0] and len(hann(0)) == 0


def test_frame_signal_counts_and_padding():
    frames = frame_signal(np.arange(10, dtype=np.float32), 4, 2)
    assert frames.shape == (4, 4) and frames[1].tolist() == [2, 3, 4, 5]     # ejemplo manual
    assert frame_signal(np.ones(3), 8, 4).shape == (1, 8)                     # rellena con ceros
    with pytest.raises(ValueError):
        frame_signal(np.ones(3), 0, 1)


def test_dominant_frequency_of_pure_tone(tone):
    frames = frame_signal(tone(1000.0, 1.0), 1024, 512)
    assert np.median(dominant_frequency(frames)) == pytest.approx(1000.0, abs=16)
    assert np.median(spectral_centroid(frames)) == pytest.approx(1000.0, abs=40)


def test_band_ratios_sum_to_one_and_locate_energy(tone):
    frames = frame_signal(tone(3000.0, 1.0), 1024, 512)
    r = band_energy_ratios(frames).mean(axis=0)
    assert r.sum() == pytest.approx(1.0, abs=1e-6) and np.argmax(r) == 2      # banda de agudos


def test_zero_crossing_rate_known_values():
    alt = np.array([[1, -1, 1, -1, 1, -1]], dtype=np.float32)
    assert zero_crossing_rate(alt)[0] == pytest.approx(1.0)
    assert zero_crossing_rate(np.ones((1, 6), dtype=np.float32))[0] == 0.0


def test_rms_dbfs_frames():
    frames = np.stack([np.full(100, 0.1, np.float32), np.zeros(100, np.float32)])
    assert rms_dbfs_frames(frames)[0] == pytest.approx(-20.0, abs=0.01)
    assert rms_dbfs_frames(frames)[1] <= -100


def test_silent_frames_give_zero_frequencies():
    z = np.zeros((2, 512), dtype=np.float32)
    assert dominant_frequency(z).tolist() == [0.0, 0.0] and spectral_centroid(z).tolist() == [0.0, 0.0]
    assert power_spectrum(z).shape == (2, 257)


def test_level_meter_range_and_monotonic(tone):
    loud, quiet = level_meter(tone(amp=0.5)), level_meter(tone(amp=0.005))
    assert 0.0 <= quiet < loud <= 1.0 and level_meter(np.zeros(100)) == 0.0 and level_meter(np.zeros(0)) == 0.0


def test_describe_window_keys(tone):
    d = describe_window(tone(440.0))
    assert set(d) >= {"rms_dbfs", "peak", "crest_factor", "zcr", "centroid_hz", "dominant_hz", "band_ratios"}
    assert d["dominant_hz"] == pytest.approx(440.0, abs=16)
    assert describe_window(np.zeros(32000, dtype=np.float32))["crest_factor"] == 0.0
