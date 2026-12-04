"""A1 · Captura y validación de audio."""
import numpy as np
import pytest

from alertasilente.audio_io import (list_input_devices, load_audio, normalize_peak, record_seconds, resample,
                                    rms_dbfs, sliding_windows, to_mono)
from alertasilente.audio_validation import (AudioValidationError, require_valid, sanitize_waveform,
                                            validate_waveform)


def test_valid_tone_is_accepted(tone):
    rep = validate_waveform(tone())
    assert rep.ok and rep.warnings == () and rep.n_samples == 32000
    assert rep.duration_s == pytest.approx(2.0)


@pytest.mark.parametrize("signal,fragment", [
    (np.zeros(0), "vacía"),
    (np.zeros(100), "corta"),
    (np.array([0.1, np.nan] * 2000), "NaN"),
    (np.ones(16000) * 3.0, "fuera de"),
    (np.zeros((16000, 2)), "mono"),
])
def test_invalid_signals_are_rejected_with_spanish_message(signal, fragment):
    rep = validate_waveform(signal)
    assert not rep.ok and any(fragment in e for e in rep.errors)


def test_non_numeric_input_does_not_crash():
    assert not validate_waveform(["a", "b"]).ok


def test_warnings_do_not_block():
    assert validate_waveform(np.zeros(32000)).warnings            # silencio digital
    clipped = np.clip(np.sin(np.arange(32000) / 5) * 5, -1, 1)
    rep = validate_waveform(clipped)
    assert rep.ok and any("Saturación" in w for w in rep.warnings)


def test_max_duration():
    assert not validate_waveform(np.zeros(16000 * 5) + 0.1, max_seconds=2).ok


def test_sanitize_replaces_nan_and_clips():
    out = sanitize_waveform(np.array([np.nan, np.inf, -np.inf, 2.0, -2.0, 0.5]))
    assert out.dtype == np.float32 and out.tolist() == [0.0, 0.0, 0.0, 1.0, -1.0, 0.5]


def test_require_valid_raises_or_returns(tone):
    assert require_valid(tone()).dtype == np.float32
    with pytest.raises(AudioValidationError):
        require_valid(np.zeros(0))


def test_audio_helpers(tone):
    assert rms_dbfs(np.zeros(100, dtype=np.float32)) <= -100
    assert -10 < rms_dbfs(np.ones(100, dtype=np.float32)) < 0.1
    assert rms_dbfs(np.zeros(0, dtype=np.float32)) == -120.0
    x = np.random.default_rng(0).normal(size=44100).astype(np.float32)
    assert len(resample(x, 44100, 16000)) == 16000
    assert abs(float(np.max(np.abs(normalize_peak(x)))) - 0.95) < 1e-4
    assert to_mono(np.ones((10, 2), dtype=np.float32)).shape == (10,)


def test_sliding_windows_counts():
    wins = list(sliding_windows(np.zeros(16000 * 3, dtype=np.float32), 32000, 8000))
    assert len(wins) == 3 and all(len(w) == 32000 for w in wins)
    assert len(list(sliding_windows(np.zeros(100, dtype=np.float32), 1000, 500))) == 1   # se rellena
    with pytest.raises(ValueError):
        list(sliding_windows(np.zeros(10), 0, 1))


def test_load_audio_errors(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_audio(tmp_path / "no_existe.wav")
    bad = tmp_path / "malo.wav"
    bad.write_bytes(b"esto no es audio")
    with pytest.raises(AudioValidationError):
        load_audio(bad)


def test_load_audio_resamples(tmp_path):
    sf = pytest.importorskip("soundfile")
    sr = 44100
    t = np.arange(sr * 4) / sr
    sf.write(tmp_path / "t.wav", (0.4 * np.sin(2 * np.pi * 880 * t)).astype(np.float32), sr)
    wav = load_audio(tmp_path / "t.wav")
    assert wav.dtype == np.float32 and len(wav) == 16000 * 4


def test_record_seconds_range_checked():
    with pytest.raises(ValueError):
        record_seconds(0.1)
    with pytest.raises(ValueError):
        record_seconds(99)


def test_list_input_devices_never_raises():
    assert isinstance(list_input_devices(), list)
