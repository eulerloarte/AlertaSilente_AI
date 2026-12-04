"""Ayudas para probar el rostro sin cámara: imágenes reales, cámara falsa y giro de cabeza fijado.

Limitación honesta: sin una persona real girando frente a la cámara, el giro (yaw) se fija a mano; los vectores del rostro
sí los calcula el motor real (YuNet + SFace)."""
from pathlib import Path

import cv2
from PySide6.QtWidgets import QDialog

from alertasilente.face import FaceEngine, FaceError, Observation

DATA = Path(__file__).parent / "data" / "faces"
TURN = [-0.15, -0.05, 0.0, 0.08, 0.18]
_ENGINE = None


def real_engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = FaceEngine()
    return _ENGINE


def face_frames(name="eileen"):
    base = cv2.imread(str(DATA / f"{name}.jpg"))
    return [base, cv2.convertScaleAbs(base, alpha=0.7), cv2.GaussianBlur(base, (5, 5), 0), cv2.flip(base, 1),
            cv2.convertScaleAbs(base, alpha=1.1, beta=15)]


class TurningEngine:
    def __init__(self, engine, yaws=TURN):
        self.e, self.yaws, self.i = engine, list(yaws), 0

    def observe_many(self, frames):
        out = []
        for f in frames:
            o = self.e.observe(f)
            out.append(Observation(o.vector, self.yaws[self.i % len(self.yaws)], o.score, o.width))
            self.i += 1
        return out, ""


class FakeCamera:
    def __init__(self, frames):
        self._frames = frames

    def frames(self, seconds=4.0, fps=8.0, on_frame=None, stop=None):
        for f in self._frames:
            if on_frame:
                on_frame(f)
            yield f


def install(sv):
    """Pone el motor real con giro fijado en los servicios."""
    sv._face_engine = TurningEngine(real_engine())


def auto_exec(self):
    """Sustituye CameraDialog.exec: empieza la captura sola y espera sin bloquear la prueba."""
    import time
    from PySide6.QtWidgets import QApplication
    self.start()
    end = time.time() + 15
    while time.time() < end and self.frames is None and self.btn_start.isEnabled() is False:
        QApplication.processEvents()
        time.sleep(0.01)
    return QDialog.Accepted if self.frames else QDialog.Rejected
