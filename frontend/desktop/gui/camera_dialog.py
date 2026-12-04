"""Diálogo de cámara para registrar o comprobar el rostro.

* Muestra la vista previa en espejo y pide girar lentamente la cabeza (prueba de vida sencilla).
* La imagen vive solo en memoria: se entrega la lista de cuadros a quien llamó y se descarta; no se guarda ninguna foto.
* Los cuadros llegan desde un hilo por una señal de Qt; la cámara se puede sustituir (`source`) para probar sin hardware.
"""
from __future__ import annotations

import threading
from typing import Optional

import numpy as np
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

from ..face import CameraSource, FaceError, MIN_FACE_PX
from . import theme

CAPTURE_SECONDS = 5.0
FPS = 8.0


class _Bridge(QObject):
    preview = Signal(object)          # cuadro BGR (numpy)
    finished = Signal(object, str)    # (lista de cuadros | None, mensaje de error)


class CameraDialog(QDialog):
    def __init__(self, services, title: str = "Rostro", instruction: str = "", source=None, parent=None,
                 seconds: float = CAPTURE_SECONDS):
        super().__init__(parent)
        self.sv = services
        self.source = source or CameraSource()
        self.frames: Optional[list] = None
        self.seconds = seconds
        self._stop = threading.Event()
        self._busy = False
        self._bridge = _Bridge()
        self._bridge.preview.connect(self._on_preview)
        self._bridge.finished.connect(self._on_finished)
        self.setWindowTitle("AlertaSilente AI · " + title)
        self.setModal(True)
        self.setMinimumWidth(460)
        self.setStyleSheet(theme.build_stylesheet(services.settings))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(10)
        head = QLabel(title)
        head.setProperty("role", "h2")
        lay.addWidget(head)
        self.instruction = QLabel(instruction or "Mira a la cámara, con buena luz y sin nadie más en la imagen. "
                                  "Al empezar, gira lentamente la cabeza a un lado y al otro.")
        self.instruction.setWordWrap(True)
        self.instruction.setProperty("role", "muted")
        lay.addWidget(self.instruction)
        self.view = QLabel("La vista previa aparecerá aquí")
        self.view.setAlignment(Qt.AlignCenter)
        self.view.setMinimumSize(420, 315)
        self.view.setAccessibleName("Vista previa de la cámara")
        self.view.setStyleSheet("background:#0B1417;color:#C9D6DA;border-radius:12px;")
        lay.addWidget(self.view)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setAccessibleName("Progreso de la captura")
        lay.addWidget(self.progress)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setProperty("role", "muted")
        self.status.setAccessibleName("Mensaje")
        lay.addWidget(self.status)
        row = QHBoxLayout()
        self.btn_start = QPushButton("Empezar")
        self.btn_start.setDefault(True)
        self.btn_start.clicked.connect(self.start)
        self.btn_cancel = QPushButton("Cancelar")
        self.btn_cancel.setProperty("variant", "ghost")
        self.btn_cancel.clicked.connect(self.reject)
        row.addWidget(self.btn_start, 1)
        row.addWidget(self.btn_cancel)
        lay.addLayout(row)

    # ---------------------------------------------------------------- captura
    def start(self) -> bool:
        if self._busy:
            return False
        self._busy = True
        self.frames = None
        self.btn_start.setEnabled(False)
        self.progress.setValue(0)
        self.status.setText("Capturando… gira lentamente la cabeza a un lado y al otro.")
        self._stop.clear()
        self._count = 0
        threading.Thread(target=self._work, daemon=True, name="camara").start()
        return True

    def _work(self) -> None:
        frames = []
        try:
            engine = self.sv.face_engine()
            def preview(frame):
                if not hasattr(engine, "faces"):
                    self._bridge.preview.emit(frame)
                    return
                img, faces = engine.faces(frame)
                faces.sort(key=lambda f: f[2]*f[3], reverse=True)
                usable = bool(faces and faces[0][2] >= MIN_FACE_PX and
                              (len(faces) == 1 or faces[1][2]*faces[1][3] <= .35*faces[0][2]*faces[0][3]))
                canvas = img.copy()
                if usable:
                    x, y, w, h = map(int, faces[0][:4])
                    engine.cv2.rectangle(canvas, (x,y), (x+w,y+h), (45,230,85), 3)
                self._bridge.preview.emit((canvas, usable))
            for f in self.source.frames(seconds=self.seconds, fps=FPS, stop=self._stop,
                                        on_frame=preview):
                frames.append(np.array(f, copy=True))
            self._bridge.finished.emit(frames, "")
        except FaceError as exc:
            self._bridge.finished.emit(None, str(exc))
        except Exception as exc:                                  # nunca dejar el diálogo bloqueado
            self._bridge.finished.emit(None, f"Error de la cámara: {type(exc).__name__}")

    def _on_preview(self, frame) -> None:
        try:
            if isinstance(frame, tuple):
                frame, detected = frame
                self.status.setText("Rostro detectado · gira despacio." if detected else "Muestra un solo rostro y acércate.")
            rgb = np.ascontiguousarray(frame[:, ::-1, ::-1])      # espejo y BGR -> RGB
            h, w = rgb.shape[:2]
            img = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()
            self.view.setPixmap(QPixmap.fromImage(img).scaled(self.view.size(), Qt.KeepAspectRatio,
                                                              Qt.SmoothTransformation))
        except Exception:
            return
        self._count += 1
        self.progress.setValue(min(100, int(100 * self._count / (self.seconds * 30.0))))

    def _on_finished(self, frames, error: str) -> None:
        self._busy = False
        if error or not frames:
            self.btn_start.setEnabled(True)
            self.btn_start.setText("Reintentar")
            self.status.setText(error or "No llegaron imágenes de la cámara.")
            self.status.setProperty("role", "error")
            self.status.style().unpolish(self.status)
            self.status.style().polish(self.status)
            return
        self.progress.setValue(100)
        self.frames = frames
        self.accept()

    def reject(self) -> None:
        self._stop.set()
        super().reject()

    def done(self, r: int) -> None:
        self._stop.set()
        super().done(r)
