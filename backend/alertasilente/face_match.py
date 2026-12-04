"""A13 · Comparación de rostros: funciones puras con NumPy (sin cámara ni OpenCV), fáciles de probar.

El sistema NO guarda fotos: de cada captura solo se guarda un vector de 128 números (la «plantilla») que
describe el rostro. Para entrar se compara el vector de la cámara con las plantillas guardadas.

Decisiones (documentadas en docs/RECONOCIMIENTO_FACIAL.md):
* similitud coseno entre vectores normalizados; el umbral por defecto (0,45) es más estricto que el de
  referencia del modelo SFace (0,363) para que sea difícil que otra persona entre. No se calibró con
  usuarios de esta aplicación: no se debe confiar en él como única protección;
* en identificación 1:N se exige además un margen frente al segundo mejor candidato;
* prueba de vida sencilla: la persona debe girar la cabeza (cambia la posición de la nariz respecto a los ojos).
  Frena fotos fijas, pero NO un video de la persona ni una máscara.

Módulos del curso: álgebra lineal básica (producto punto, normas), listas, JSON, funciones puras.
"""
from __future__ import annotations

import json
from typing import Optional, Sequence

import numpy as np

EMBED_DIM = 128
FACE_THRESHOLD = 0.45
FACE_MARGIN = 0.05
MAX_TEMPLATES = 8          # edición 4: 5 posturas + promedio general (+2 de margen); las plantillas antiguas de 5 siguen sirviendo
MIN_YAW_RANGE = 0.22
TEMPLATE_VERSION = 1


def normalize(vec: Sequence[float]) -> np.ndarray:
    v = np.asarray(vec, dtype=np.float32).reshape(-1)
    if v.size != EMBED_DIM or not np.all(np.isfinite(v)):
        raise ValueError(f"El vector debe tener {EMBED_DIM} números finitos.")
    n = float(np.linalg.norm(v))
    if n < 1e-8:
        raise ValueError("Vector nulo.")
    return v / n


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    return float(np.dot(normalize(a), normalize(b)))


def score_against(vec: Sequence[float], templates: Sequence[Sequence[float]]) -> float:
    """Mayor similitud entre `vec` y las plantillas de una persona (-1 si no hay plantillas)."""
    if not templates:
        return -1.0
    v = normalize(vec)
    return max(float(np.dot(v, normalize(t))) for t in templates)


def best_match(vec: Sequence[float], candidates: dict, threshold: float = FACE_THRESHOLD,
               margin: float = FACE_MARGIN) -> tuple:
    """Identificación 1:N. Devuelve (usuario | None, mejor puntaje, segundo puntaje).

    Hay coincidencia solo si el mejor supera el umbral y supera al segundo en al menos `margin`."""
    scores = sorted(((score_against(vec, t), u) for u, t in candidates.items() if t), reverse=True)
    if not scores:
        return None, -1.0, -1.0
    best, user = scores[0]
    second = scores[1][0] if len(scores) > 1 else -1.0
    if best >= threshold and (len(scores) == 1 or best - second >= margin):
        return user, best, second
    return None, best, second


def yaw_from_landmarks(kps: Sequence[float]) -> float:
    """Giro horizontal aproximado de la cabeza con los 5 puntos de YuNet (ojo der., ojo izq., nariz, ...).

    0 = de frente; el signo indica el lado. Es una estimación, no un ángulo en grados."""
    k = np.asarray(kps, dtype=np.float32).reshape(-1)
    re_x, le_x, nose_x = float(k[0]), float(k[2]), float(k[4])
    eye_dist = le_x - re_x
    if abs(eye_dist) < 1e-3:
        return 0.0
    return float((nose_x - (re_x + le_x) / 2.0) / eye_dist)


def pitch_from_landmarks(kps: Sequence[float]) -> float:
    """Inclinación vertical aproximada: (nariz - ojos) / (boca - ojos) en el eje y. De frente ≈ 0,5-0,6.

    Al levantar la barbilla la nariz «sube» hacia los ojos y el valor BAJA; al bajarla, SUBE. Como cada cara es
    distinta, se compara siempre contra la postura de frente de la misma persona (ver `pose_of`)."""
    k = np.asarray(kps, dtype=np.float32).reshape(-1)
    eye_y, mouth_y, nose_y = (float(k[1]) + float(k[3])) / 2.0, (float(k[7]) + float(k[9])) / 2.0, float(k[5])
    span = mouth_y - eye_y
    if abs(span) < 1e-3:
        return 0.5
    return float((nose_y - eye_y) / span)


# ----------------------------------------------------------------------------- registro guiado (edición 4)
POSES = ("centro", "derecha", "izquierda", "arriba", "abajo")
POSE_TARGET = 20                 # 5 posturas x 20 = 100 muestras (edición 5)
GUIDED_MIN = 20                  # con menos muestras se usa el registro corto de siempre
YAW_STEP = 0.12                  # giro mínimo respecto a la postura de frente de la persona
PITCH_STEP = 0.05
CENTER_TOL = (0.06, 0.035)       # cuánto puede moverse y seguir contando como «de frente»
OUTLIER_COS = 0.45               # una muestra que se parece menos que esto al promedio se descarta


def pose_of(yaw: float, pitch: float, base_yaw: float = 0.0, base_pitch: float = 0.55) -> Optional[str]:
    """Postura de un cuadro respecto a la postura de frente de la misma persona. None = intermedia (no cuenta).

    Signos (YuNet da primero el ojo derecho de la persona, que en la imagen queda a la izquierda):
    girar a SU derecha -> la nariz va hacia la izquierda de la imagen -> yaw baja."""
    dy, dp = yaw - base_yaw, pitch - base_pitch
    if abs(dy) <= CENTER_TOL[0] and abs(dp) <= CENTER_TOL[1]:
        return "centro"
    if abs(dy) >= YAW_STEP and abs(dy) / YAW_STEP >= abs(dp) / PITCH_STEP:
        return "derecha" if dy < 0 else "izquierda"
    if abs(dp) >= PITCH_STEP:
        return "arriba" if dp < 0 else "abajo"
    return None


def robust_mean(vectors: Sequence[Sequence[float]], min_cos: float = OUTLIER_COS) -> Optional[np.ndarray]:
    """Promedio normalizado sin las muestras atípicas (otra cara, desenfoque fuerte, mala detección)."""
    vs = np.array([normalize(v) for v in vectors], dtype=np.float32)
    if len(vs) == 0:
        return None
    # Se parte del «medoide» (la muestra más parecida a todas las demás) y no del promedio: si un tercio de las
    # muestras fuera de otra persona, el promedio quedaría a mitad de camino y no las separaría.
    mean = vs[int(np.argmax((vs @ vs.T).sum(axis=1)))]
    for _ in range(2):                                # dos pasadas: el promedio sin atípicos es más fiable
        mean = mean / (np.linalg.norm(mean) + 1e-9)
        keep = vs[vs @ mean >= min_cos]
        if len(keep) == 0:
            return None
        mean = keep.mean(axis=0)
    return (mean / (np.linalg.norm(mean) + 1e-9)).astype(np.float32)


def consolidate(by_pose: dict) -> list:
    """Plantillas finales: un promedio robusto por postura + el promedio general. Promediar muchas muestras reduce el
    efecto de la luz y del ruido de la cámara de cada foto; separar por postura conserva cómo se ve de lado."""
    out, everything = [], []
    for pose in POSES:
        vecs = by_pose.get(pose) or []
        everything.extend(vecs)
        m = robust_mean(vecs) if len(vecs) >= 3 else None
        if m is not None:
            out.append(m)
    g = robust_mean(everything) if everything else None
    if g is not None:
        out.append(g)
    return out[:MAX_TEMPLATES]


def liveness_ok(yaws: Sequence[float], min_range: float = MIN_YAW_RANGE) -> bool:
    ys = [float(y) for y in yaws if np.isfinite(y)]
    return len(ys) >= 3 and (max(ys) - min(ys)) >= min_range


# ----------------------------------------------------------------------------- almacenamiento
def encode_templates(vectors: Sequence[Sequence[float]], model: str = "sface-int8") -> str:
    vecs = [normalize(v) for v in vectors][:MAX_TEMPLATES]
    if not vecs:
        raise ValueError("No hay capturas válidas.")
    return json.dumps({"v": TEMPLATE_VERSION, "model": model,
                       "vecs": [[round(float(x), 5) for x in v] for v in vecs]})


def decode_templates(raw: Optional[str]) -> list:
    if not raw:
        return []
    try:
        data = json.loads(raw)
        if data.get("v") != TEMPLATE_VERSION:
            return []
        return [normalize(v) for v in data["vecs"]]
    except (ValueError, TypeError, KeyError, AttributeError):
        return []
