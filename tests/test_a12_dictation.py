"""A12 · dictado de usuario y contraseña (normalizador + integración sin micrófono)."""
import json
from pathlib import Path

import numpy as np
import pytest

from alertasilente.app import Services
from alertasilente.dictation import (DictationResult, describe_password, normalize_credential)

CASES = json.loads((Path(__file__).parent / "data" / "dictation_cases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=[f"{c['kind']}:{c['text'][:28]}" for c in CASES])
def test_shared_cases(case):
    assert normalize_credential(case["text"], case["kind"]).value == case["expected"]


def test_unknown_kind_rejected():
    with pytest.raises(ValueError):
        normalize_credential("hola", "otro")


def test_notes_explain_symbols_without_leaking_words():
    r = normalize_credential("clave arroba punto", "password")
    assert r.notes == ["arroba → @", "punto → ."]


def test_repr_hides_password():
    r = normalize_credential("hola mundo", "password")
    assert "holamundo" not in repr(r) and "*" in repr(r)
    assert "holamundo" in repr(normalize_credential("hola mundo", "username"))


def test_describe_password_does_not_reveal_it():
    d = describe_password("Hola_2026!")
    assert d == "10 caracteres: minúsculas, mayúsculas, números, símbolos" and "Hola" not in d
    assert describe_password("") == "No se escuchó nada."


class FakeTranscriber:
    def __init__(self, text):
        self.text = text
        self.calls = 0

    def transcribe(self, wav):
        self.calls += 1
        return self.text


def test_services_dictate_with_injected_audio(tmp_path):
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    sv._transcriber = FakeTranscriber("mayúscula ana guion bajo cuatro dos")
    res = sv.dictate("username", waveform=np.zeros(16000, dtype=np.float32))
    assert isinstance(res, DictationResult) and res.value == "ana_42"
    sv._transcriber = FakeTranscriber("hola guion bajo mundo uno dos")
    assert sv.dictate("password", waveform=np.zeros(16000, dtype=np.float32)).value == "hola_mundo12"
    sv.close()


def test_dictate_reports_unavailable_engine(tmp_path, monkeypatch):
    from alertasilente.dictation import DictationUnavailable
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")

    def boom():
        raise ImportError("no faster_whisper")
    monkeypatch.setattr(sv, "get_transcriber", boom)
    with pytest.raises(DictationUnavailable, match="faster-whisper"):
        sv.dictate("username", waveform=np.zeros(16000, dtype=np.float32))
    sv.close()
