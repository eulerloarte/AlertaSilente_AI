"""A13 · Reconocimiento facial con OpenCV: YuNet (detecta el rostro y 5 puntos) + SFace (vector de 128 números).

Flujo de seguridad (ver docs/RECONOCIMIENTO_FACIAL.md):
* no se guarda ninguna foto: la imagen vive en memoria y solo se conserva el vector (la «plantilla»);
* hay que darle permiso explícito antes de registrar el rostro (lo pide la interfaz);
* la entrada exige UN solo rostro nítido y que la persona gire un poco la cabeza (prueba de vida simple);
* todos los cuadros de una captura deben ser de la misma persona;
* la decisión final (umbral, margen, bloqueo tras fallos, desactivar por el administrador) está en `accounts.py`.

Lo que NO garantiza: un video de la persona o una máscara 3D pueden engañarlo. Por eso, por defecto, el
administrador no puede entrar solo con el rostro.

Módulos del curso: visión por computador básica, hilos, excepciones, NumPy.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Optional, Sequence

import numpy as np

from .config import MODELS_DIR
from .face_match import (FACE_THRESHOLD, GUIDED_MIN, MAX_TEMPLATES, OUTLIER_COS, POSES, consolidate, cosine,
                         liveness_ok, pitch_from_landmarks, robust_mean, yaw_from_landmarks)

log = logging.getLogger("alertasilente.face")
MODEL_DIR = MODELS_DIR / "face"
DETECTOR_FILE = "face_detection_yunet_2023mar.onnx"
RECOGNIZER_FILE = "face_recognition_sface_2021dec_int8.onnx"
MIN_FACE_PX = 70            # ancho mínimo del rostro (en la imagen reducida) para aceptar la captura
MIN_DET_SCORE = 0.85
MAX_SIDE = 640              # las imágenes grandes se reducen: más rápido y sin perder precisión útil
SAME_PERSON_MIN = 0.55      # todos los cuadros de una captura deben parecerse entre sí
# Calidad de cada cuadro (edición 4). Calibrado con las imágenes de tests/data/faces y versiones desenfocadas u oscuras:
# desenfoque gaussiano 9x9 da nitidez ≈ 12 (el vector aún se parece 0,85 al original); 15x15 da ≈ 5 (0,71).
MIN_SHARPNESS = 10.0        # varianza del laplaciano del recorte con el contraste normalizado
MIN_BRIGHTNESS, MAX_BRIGHTNESS = 40.0, 225.0
EDGE_MARGIN = 0.02          # el rostro completo debe quedar dentro de la imagen
MAX_OUTLIER_SHARE = 0.15    # en el registro guiado, si más del 15 % no se parece al resto, hay otra persona


class FaceError(RuntimeError):
    """No se pudo usar el reconocimiento facial (falta el modelo, la cámara, o la captura no sirve)."""


@dataclass
class Observation:
    vector: np.ndarray          # 128 números, norma 1
    yaw: float
    score: float                # confianza del detector
    width: int                  # ancho del rostro en píxeles
    pitch: float = 0.55         # inclinación vertical (ver face_match.pitch_from_landmarks)
    pose: str = ""              # postura del registro guiado («centro», «derecha», ...) o "" si no aplica
    sharpness: float = 0.0
    brightness: float = 0.0


def crop_quality(crop_bgr: np.ndarray) -> tuple:
    """(nitidez, brillo) del recorte alineado de 112 x 112. La nitidez no depende de la luz: se normaliza el contraste."""
    import cv2
    g = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY).astype(np.float64)
    mean, std = float(g.mean()), float(g.std())
    gn = (g - mean) / (std + 1e-6) * 40.0
    return float(cv2.Laplacian(gn, cv2.CV_64F).var()), mean


def quality_problem(sharpness: float, brightness: float, box=None, size=None) -> str:
    """Mensaje para la persona si el cuadro no sirve; "" si sirve. Igual en face.js."""
    if brightness < MIN_BRIGHTNESS:
        return "Hay poca luz. Ponte de frente a una ventana o lámpara."
    if brightness > MAX_BRIGHTNESS:
        return "Hay demasiada luz detrás o sobre la cara."
    if sharpness < MIN_SHARPNESS:
        return "La imagen está borrosa. Quédate quieto un momento."
    if box is not None and size is not None:
        x, y, w, h = box
        W, H = size
        m = EDGE_MARGIN
        if x < m * W or y < m * H or x + w > (1 - m) * W or y + h > (1 - m) * H:
            return "Centra la cara: una parte queda fuera de la imagen."
    return ""


class FaceEngine:
    """Detecta y describe rostros. Los modelos se cargan una sola vez."""

    def __init__(self, model_dir: Path = MODEL_DIR):
        try:
            import cv2
        except ImportError as exc:                           # pragma: no cover
            raise FaceError("Falta OpenCV. Ejecuta: pip install opencv-python-headless") from exc
        self.cv2 = cv2
        det, rec = Path(model_dir) / DETECTOR_FILE, Path(model_dir) / RECOGNIZER_FILE
        if not det.is_file() or not rec.is_file():
            raise FaceError(f"Faltan los modelos de rostro en {model_dir}. Ejecuta: python scripts/precache_models.py")
        self._det = cv2.FaceDetectorYN.create(str(det), "", (320, 320), MIN_DET_SCORE, 0.3, 50)
        self._rec = cv2.FaceRecognizerSF.create(str(rec), "")
        self._lock = threading.Lock()

    def faces(self, bgr: np.ndarray) -> tuple:
        """(imagen reducida, lista de detecciones). Cada detección: x, y, w, h, 10 coords de puntos, confianza."""
        if bgr is None or bgr.ndim != 3 or bgr.shape[2] != 3 or min(bgr.shape[:2]) < 32:
            return bgr, []
        h, w = bgr.shape[:2]
        scale = min(1.0, MAX_SIDE / max(h, w))
        img = self.cv2.resize(bgr, None, fx=scale, fy=scale, interpolation=self.cv2.INTER_AREA) if scale < 1 else bgr
        with self._lock:
            self._det.setInputSize((img.shape[1], img.shape[0]))
            _, found = self._det.detect(img)
        return img, ([] if found is None else [f for f in found])

    def observe(self, bgr: np.ndarray) -> Observation:
        """Analiza un cuadro. Lanza FaceError con un mensaje para la persona si no sirve."""
        img, found = self.faces(bgr)
        if not found:
            raise FaceError("No se ve ningún rostro. Mira a la cámara con buena luz.")
        found.sort(key=lambda f: f[2] * f[3], reverse=True)
        main = found[0]
        if len(found) > 1 and found[1][2] * found[1][3] > 0.35 * main[2] * main[3]:
            raise FaceError("Hay más de un rostro en la imagen. Debe verse solo uno.")
        if main[2] < MIN_FACE_PX:
            raise FaceError("Acércate un poco a la cámara.")
        with self._lock:
            aligned = self._rec.alignCrop(img, main)
        sharp, bright = crop_quality(aligned)
        problem = quality_problem(sharp, bright, tuple(float(v) for v in main[:4]), (img.shape[1], img.shape[0]))
        if problem:
            raise FaceError(problem)
        with self._lock:
            vec = self._rec.feature(aligned).reshape(-1).astype(np.float32)
        n = float(np.linalg.norm(vec))
        if not np.isfinite(n) or n < 1e-6:
            raise FaceError("No se pudo describir el rostro. Prueba con más luz.")
        kps = main[4:14]
        return Observation(vec / n, yaw_from_landmarks(kps), float(main[14]), int(main[2]),
                           pitch_from_landmarks(kps), "", sharp, bright)

    def observe_many(self, frames: Iterable[np.ndarray]) -> tuple:
        """(observaciones válidas, último mensaje de error). Los cuadros sin rostro se omiten."""
        obs, last = [], ""
        for f in frames:
            try:
                obs.append(self.observe(f))
            except FaceError as exc:
                last = str(exc)
        return obs, last


def _consistent(obs: Sequence[Observation]) -> bool:
    ref = obs[0].vector
    return all(float(np.dot(ref, o.vector)) >= SAME_PERSON_MIN for o in obs[1:])


def pick_vectors(obs: Sequence[Observation], k: int = MAX_TEMPLATES) -> list:
    """Hasta `k` vectores repartidos por el giro de la cabeza (de frente y de lado), para reconocer mejor."""
    ordered = sorted(obs, key=lambda o: o.yaw)
    if len(ordered) <= k:
        return [o.vector for o in ordered]
    idx = np.linspace(0, len(ordered) - 1, k).round().astype(int)
    return [ordered[i].vector for i in idx]


def guided_enrollment(obs: Sequence[Observation]) -> list:
    """Registro guiado en 5 posturas (edición 4: 200 muestras; edición 5: 100, como en las apps de banca).

    1. Promedio robusto de todas las muestras; las que no se le parecen (otra cara, mala detección) se descartan.
    2. Si se descarta más del 15 %, había otra persona: se rechaza el registro.
    3. Hace falta haber girado a ambos lados (prueba de vida) y al menos 3 posturas con muestras.
    4. Se guarda un promedio por postura + el promedio general (`face_match.consolidate`)."""
    center = robust_mean([o.vector for o in obs])
    if center is None:
        raise FaceError("No se pudo formar la plantilla del rostro. Intenta de nuevo con más luz.")
    good = [o for o in obs if float(np.dot(center, o.vector)) >= OUTLIER_COS]
    if len(obs) - len(good) > MAX_OUTLIER_SHARE * len(obs):
        raise FaceError("Se vieron rostros distintos durante la captura. Intenta de nuevo, solo tú frente a la cámara.")
    by_pose = {p: [o.vector for o in good if o.pose == p] for p in POSES}
    if len([p for p in POSES if len(by_pose[p]) >= 3]) < 3:
        raise FaceError("Faltan posturas: sigue las flechas (de frente, a un lado, al otro, arriba y abajo).")
    if not liveness_ok([o.yaw for o in good]) or not (by_pose["derecha"] and by_pose["izquierda"]):
        raise FaceError("Gira la cabeza a un lado y al otro durante la captura.")
    return consolidate(by_pose)


def enrollment_from_observations(obs: Sequence[Observation], last: str = "") -> list:
    """Vectores para guardar. Pide que se haya girado la cabeza y que sea siempre la misma persona.

    Con el registro guiado (≥ 20 muestras con postura) se usa `guided_enrollment`; si no, el registro corto."""
    if len(obs) >= GUIDED_MIN and any(o.pose for o in obs):
        return guided_enrollment(obs)
    if len(obs) < 4:
        raise FaceError(last or "Se necesitan más cuadros con el rostro visible.")
    if not _consistent(obs):
        raise FaceError("Se vieron rostros distintos durante la captura. Intenta de nuevo, solo tú frente a la cámara.")
    if not liveness_ok([o.yaw for o in obs]):
        raise FaceError("Gira lentamente la cabeza a un lado y al otro mientras se captura.")
    return pick_vectors(obs)


def login_from_observations(obs: Sequence[Observation], last: str = "") -> np.ndarray:
    """Un solo vector para comparar: promedio de los cuadros más de frente. Exige la prueba de vida."""
    if len(obs) < 4:
        raise FaceError(last or "Se necesitan más cuadros con el rostro visible.")
    if not _consistent(obs):
        raise FaceError("Se vieron rostros distintos durante la captura.")
    if not liveness_ok([o.yaw for o in obs]):
        raise FaceError("No se detectó el giro de cabeza. Gira lentamente a un lado y al otro.")
    frontal = sorted(obs, key=lambda o: abs(o.yaw))[:3]
    mean = np.mean([o.vector for o in frontal], axis=0)
    return (mean / np.linalg.norm(mean)).astype(np.float32)


def capture_for_enrollment(engine: FaceEngine, frames: Iterable[np.ndarray]) -> list:
    obs, last = engine.observe_many(frames)
    return enrollment_from_observations(obs, last)


def capture_for_login(engine: FaceEngine, frames: Iterable[np.ndarray]) -> np.ndarray:
    obs, last = engine.observe_many(frames)
    return login_from_observations(obs, last)


MAX_CLIENT_LOGIN = 40
MAX_CLIENT_ENROLL = 240          # 200 del registro guiado + margen


def observations_from_client(items, max_items: int = MAX_CLIENT_LOGIN) -> list:
    """Convierte lo que envía el navegador ([{vector:[128], yaw:n, pitch?:n, pose?:str}]) en observaciones, validando todo.
    El navegador calcula el vector con el mismo modelo (SFace) en su propio equipo; la foto nunca viaja."""
    from .face_match import EMBED_DIM
    if not isinstance(items, list) or not (4 <= len(items) <= max_items):
        raise FaceError(f"Se necesitan entre 4 y {max_items} cuadros con el rostro visible.")
    out = []
    for it in items:
        if not isinstance(it, dict):
            raise FaceError("Datos de rostro no válidos.")
        vec, yaw = it.get("vector"), it.get("yaw")
        if (not isinstance(vec, list) or len(vec) != EMBED_DIM or isinstance(yaw, bool)
                or not isinstance(yaw, (int, float)) or not -3.0 <= float(yaw) <= 3.0
                or any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in vec)):
            raise FaceError("Datos de rostro no válidos.")
        v = np.asarray(vec, dtype=np.float64)
        n = float(np.linalg.norm(v))
        if not np.all(np.isfinite(v)) or n < 1e-6:
            raise FaceError("Datos de rostro no válidos.")
        pitch, pose = it.get("pitch", 0.55), it.get("pose", "")
        if (isinstance(pitch, bool) or not isinstance(pitch, (int, float)) or not -3.0 <= float(pitch) <= 3.0
                or pose not in ("",) + POSES):
            raise FaceError("Datos de rostro no válidos.")
        out.append(Observation((v / n).astype(np.float32), float(yaw), 1.0, 0, float(pitch), pose))
    return out


# ----------------------------------------------------------------------------- cámara
class CameraSource:
    """Cuadros de la cámara web (OpenCV). `frames()` entrega imágenes BGR durante `seconds` segundos."""

    def __init__(self, index: int = 0, opener: Optional[Callable] = None):
        self.index = index
        self._open = opener

    def frames(self, seconds: float = 4.0, fps: float = 8.0, on_frame: Optional[Callable] = None,
               stop: Optional[threading.Event] = None):
        import cv2
        cap = self._open(self.index) if self._open else cv2.VideoCapture(self.index)
        if not cap or not cap.isOpened():
            raise FaceError("No se pudo abrir la cámara. Revisa que esté conectada y que otra aplicación no la use.")
        try:
            end, gap, last = time.monotonic() + seconds, 1.0 / fps, 0.0
            while time.monotonic() < end and not (stop and stop.is_set()):
                ok, frame = cap.read()
                if not ok:
                    time.sleep(0.02)
                    continue
                if on_frame:
                    on_frame(frame)
                now = time.monotonic()
                if now - last >= gap:
                    last = now
                    yield frame
        finally:
            cap.release()
