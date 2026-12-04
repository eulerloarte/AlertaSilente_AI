"""Configuración común de las pruebas: aísla los datos y fuerza Qt sin pantalla."""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))
# Antes de importar el paquete: los datos del usuario van a una carpeta temporal, nunca a data/ del proyecto.
os.environ.setdefault("ALERTASILENTE_DATA_DIR", tempfile.mkdtemp(prefix="alertasilente_tests_"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
import pytest  # noqa: E402

SR = 16000


@pytest.fixture
def tone():
    def make(freq=440.0, seconds=2.0, amp=0.5):
        t = np.arange(int(seconds * SR)) / SR
        return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    return make


@pytest.fixture
def sim():
    from alertasilente.simulator import SimulatedModel
    return SimulatedModel(seed=0)
