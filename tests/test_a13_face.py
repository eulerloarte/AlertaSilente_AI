"""A13 · reconocimiento facial con el motor real (YuNet + SFace) sobre dos rostros reales de imágenes públicas.

Limitación honesta: solo hay DOS personas distintas disponibles sin internet, así que estas pruebas comprueban que el
pipeline funciona y separa esas dos identidades; NO miden tasas de falsa aceptación/rechazo con usuarios reales."""
from pathlib import Path

import cv2
import numpy as np
import pytest

from alertasilente.accounts import AccountLocked, AccountStore, AuthError
from alertasilente.database import Database
from alertasilente.face import (FaceEngine, FaceError, Observation, capture_for_enrollment, capture_for_login,
                                pick_vectors)
from alertasilente.face_match import cosine, FACE_THRESHOLD

DATA = Path(__file__).parent / "data" / "faces"
PW = "Hola_2026!"


@pytest.fixture(scope="module")
def engine():
    try:
        return FaceEngine()
    except FaceError as exc:                       # pragma: no cover
        pytest.skip(str(exc))


def img(name):
    return cv2.imread(str(DATA / f"{name}.jpg"))


def variants(name):
    base = img(name)
    return [base, cv2.convertScaleAbs(base, alpha=0.7), cv2.GaussianBlur(base, (5, 5), 0), cv2.flip(base, 1),
            cv2.convertScaleAbs(base, alpha=1.1, beta=15)]


class TurningEngine:
    """Usa el motor real (vectores reales) pero fija el giro de cabeza, porque no hay una cámara con una persona que gire."""

    def __init__(self, engine, yaws):
        self.e, self.yaws, self.i = engine, list(yaws), 0

    def observe_many(self, frames):
        out = []
        for f in frames:
            o = self.e.observe(f)
            out.append(Observation(o.vector, self.yaws[self.i % len(self.yaws)], o.score, o.width))
            self.i += 1
        return out, ""


TURN = [-0.15, -0.05, 0.0, 0.08, 0.18]


def test_same_person_is_close_and_different_people_are_far(engine):
    a = [engine.observe(f).vector for f in variants("eileen")]
    b = [engine.observe(f).vector for f in variants("grace")]
    same = [cosine(a[0], v) for v in a[1:]] + [cosine(b[0], v) for v in b[1:]]
    diff = [cosine(x, y) for x in a for y in b]
    assert min(same) > 0.75 and max(diff) < 0.3
    assert max(diff) < FACE_THRESHOLD < min(same)


def test_no_face_many_faces_and_small_face(engine):
    with pytest.raises(FaceError, match="ningún rostro"):
        engine.observe(np.zeros((300, 300, 3), np.uint8))
    with pytest.raises(FaceError):
        engine.observe(None)
    both = np.hstack([img("grace"), img("grace")])             # dos personas de tamaño parecido frente a la cámara
    with pytest.raises(FaceError, match="más de un rostro"):
        engine.observe(both)
    tiny = np.full((600, 600, 3), 127, np.uint8)
    t = cv2.resize(img("grace"), (140, 140))
    tiny[100:240, 100:240] = t
    with pytest.raises(FaceError):
        engine.observe(tiny)


def test_photo_without_head_turn_is_rejected(engine):
    frames = variants("grace") * 2                       # una foto (con cambios de luz/desenfoque), nadie gira la cabeza
    with pytest.raises(FaceError, match="giro"):
        capture_for_login(engine, frames)
    with pytest.raises(FaceError, match="Gira"):
        capture_for_enrollment(engine, frames)


def test_different_people_in_one_capture_are_rejected(engine):
    mixed = [img("eileen"), img("grace"), img("eileen"), img("grace"), img("eileen")]
    with pytest.raises(FaceError, match="distintos"):
        capture_for_login(TurningEngine(engine, TURN), mixed)


def test_too_few_frames(engine):
    with pytest.raises(FaceError):
        capture_for_login(engine, [img("grace")])


def test_enroll_and_login_end_to_end(engine):
    store = AccountStore(Database(":memory:"))
    store.register("admin", PW)
    store.register("eileen", PW)
    store.register("grace", PW)
    vecs_e = capture_for_enrollment(TurningEngine(engine, TURN), variants("eileen"))
    vecs_g = capture_for_enrollment(TurningEngine(engine, TURN), variants("grace"))
    assert 3 <= len(vecs_e) <= 5
    store.enroll_face("eileen", vecs_e)
    store.enroll_face("grace", vecs_g)
    # entra cada una con su rostro (identificación 1:N)
    assert store.verify_face(capture_for_login(TurningEngine(engine, TURN), variants("eileen"))).username == "eileen"
    assert store.verify_face(capture_for_login(TurningEngine(engine, TURN), variants("grace"))).username == "grace"
    # una con el nombre de la otra: no entra
    with pytest.raises(AuthError):
        store.verify_face(capture_for_login(TurningEngine(engine, TURN), variants("grace")), username="eileen")


def test_unknown_face_is_rejected_and_locks_after_repeats(engine):
    store = AccountStore(Database(":memory:"), clock=lambda: 1000.0)
    store.register("admin", PW)                    # la primera cuenta es la del administrador
    store.register("eileen", PW)
    store.enroll_face("eileen", capture_for_enrollment(TurningEngine(engine, TURN), variants("eileen")))
    stranger = capture_for_login(TurningEngine(engine, TURN), variants("grace"))
    for _ in range(4):
        with pytest.raises(AuthError):
            store.verify_face(stranger)
    with pytest.raises(AccountLocked):
        store.verify_face(stranger)


def test_pick_vectors_spreads_over_yaw():
    obs = [Observation(np.ones(128, np.float32) / np.sqrt(128) * (1 + i * 0.0), y, 0.9, 100) for i, y in
           enumerate([-0.3, -0.2, -0.1, 0.0, 0.05, 0.1, 0.2, 0.3])]
    assert len(pick_vectors(obs, 5)) == 5 and len(pick_vectors(obs[:3], 5)) == 3


def test_services_face_api(tmp_path, engine):
    from alertasilente.app import Services
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    sv.accounts.register("admin", PW)            # la primera cuenta es administradora (sin entrada por rostro por defecto)
    sv.accounts.register("grace", PW)
    sv._face_engine = TurningEngine(engine, TURN)
    # TurningEngine solo implementa observe_many, que es lo que usan capture_*
    n = sv.enroll_face("grace", variants("grace"))
    assert n >= 3
    assert sv.login_with_face(variants("grace")).username == "grace"
    sv.close()
