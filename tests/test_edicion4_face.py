"""Edición 4 · rostro: registro guiado de 200 muestras, calidad de cada cuadro y errores de inicio de sesión corregidos.

Los vectores salen del motor real (YuNet + SFace) sobre dos rostros públicos; la postura (giro/inclinación) se fija a mano
porque no hay una persona real moviendo la cabeza frente a la cámara."""
import json
import urllib.request

import cv2
import numpy as np
import pytest

from alertasilente.accounts import AccountStore, AuthError
from alertasilente.database import Database
from alertasilente.face import (FaceEngine, FaceError, Observation, crop_quality, enrollment_from_observations,
                                guided_enrollment, observations_from_client, quality_problem, MAX_CLIENT_ENROLL)
from alertasilente.face_match import (MAX_TEMPLATES, POSE_TARGET, POSES, consolidate, cosine, decode_templates, encode_templates,
                                      pitch_from_landmarks, pose_of, robust_mean, score_against)
from face_helpers import DATA

PW = "Hola_2026!"
POSE_ANGLES = {"centro": (0.0, 0.55), "derecha": (-0.2, 0.55), "izquierda": (0.2, 0.55), "arriba": (0.0, 0.47),
               "abajo": (0.0, 0.63)}


@pytest.fixture(scope="module")
def engine():
    try:
        return FaceEngine()
    except FaceError as exc:                       # pragma: no cover
        pytest.skip(str(exc))


def base_vectors(engine, name):
    """Muchas variantes realistas de la misma foto: brillo, contraste, pequeño desenfoque, espejo, ruido."""
    base = cv2.imread(str(DATA / f"{name}.jpg"))
    rng = np.random.default_rng(1)
    out = []
    for i in range(40):
        img = cv2.convertScaleAbs(base, alpha=float(rng.uniform(0.75, 1.2)), beta=float(rng.uniform(-15, 20)))
        if i % 3 == 0:
            img = cv2.GaussianBlur(img, (3, 3), 0)
        if i % 4 == 0:
            img = cv2.flip(img, 1)
        noise = rng.normal(0, 4, img.shape)
        img = np.clip(img.astype(np.float64) + noise, 0, 255).astype(np.uint8)
        out.append(engine.observe(img).vector)
    return out


def guided_obs(vectors, per_pose=POSE_TARGET):
    obs = []
    for p in POSES:
        yaw, pitch = POSE_ANGLES[p]
        for i in range(per_pose):
            obs.append(Observation(vectors[i % len(vectors)], yaw, 0.9, 100, pitch, p))
    return obs


def test_pose_of_uses_the_persons_own_frontal_pose():
    base_yaw, base_pitch = 0.03, 0.61                      # cada cara es distinta: se compara contra su frente
    assert pose_of(0.03, 0.61, base_yaw, base_pitch) == "centro"
    assert pose_of(-0.15, 0.61, base_yaw, base_pitch) == "derecha"       # nariz hacia la izquierda de la imagen
    assert pose_of(0.20, 0.61, base_yaw, base_pitch) == "izquierda"
    assert pose_of(0.03, 0.54, base_yaw, base_pitch) == "arriba"
    assert pose_of(0.03, 0.68, base_yaw, base_pitch) == "abajo"
    assert pose_of(0.10, 0.61, base_yaw, base_pitch) is None             # intermedia: no cuenta para ninguna


def test_pitch_from_real_landmarks_is_in_frontal_range(engine):
    for name in ("eileen", "grace"):
        _, found = engine.faces(cv2.imread(str(DATA / f"{name}.jpg")))
        assert 0.45 <= pitch_from_landmarks(found[0][4:14]) <= 0.7


def test_quality_rejects_blurry_dark_and_cut_faces(engine):
    base = cv2.imread(str(DATA / "eileen.jpg"))
    assert engine.observe(base).sharpness > 100
    with pytest.raises(FaceError, match="borrosa"):
        engine.observe(cv2.GaussianBlur(base, (21, 21), 0))
    with pytest.raises(FaceError, match="poca luz"):
        engine.observe(cv2.convertScaleAbs(base, alpha=0.12))
    assert quality_problem(50, 120, (1, 50, 100, 100), (640, 480)).startswith("Centra la cara")
    assert quality_problem(50, 120, (100, 50, 100, 100), (640, 480)) == ""


def test_guided_enrollment_builds_pose_templates_that_separate_people(engine):
    eileen, grace = base_vectors(engine, "eileen"), base_vectors(engine, "grace")
    obs = guided_obs(eileen)
    assert len(obs) == 100 == 5 * POSE_TARGET            # edición 5: 100 fotos
    templates = guided_enrollment(obs)
    assert len(templates) == 6 <= MAX_TEMPLATES            # 5 posturas + promedio general
    assert min(score_against(v, templates) for v in eileen) > 0.75
    assert max(score_against(v, templates) for v in grace) < 0.4
    # el promedio de muchas muestras se parece más a cada foto que una foto suelta a otra
    single = np.mean([cosine(eileen[0], v) for v in eileen[1:]])
    assert np.mean([score_against(v, templates) for v in eileen]) >= single
    # el formato guardado sigue siendo el de siempre (las plantillas antiguas de 5 vectores también se leen)
    assert len(decode_templates(encode_templates(templates))) == 6


def test_guided_enrollment_rejects_another_person_and_missing_turns(engine):
    eileen, grace = base_vectors(engine, "eileen"), base_vectors(engine, "grace")
    mixed = guided_obs(eileen)
    for o in mixed[::3]:
        o.vector = grace[0]                                # un tercio de las muestras es otra persona
    with pytest.raises(FaceError, match="rostros distintos"):
        guided_enrollment(mixed)
    only_center = [o for o in guided_obs(eileen) if o.pose in ("centro", "arriba", "abajo")]
    with pytest.raises(FaceError, match="Gira la cabeza"):
        guided_enrollment(only_center)
    two_poses = [o for o in guided_obs(eileen) if o.pose in ("centro", "derecha")]
    with pytest.raises(FaceError, match="Faltan posturas"):
        guided_enrollment(two_poses)
    # unas pocas muestras malas se descartan sin rechazar el registro
    few_bad = guided_obs(eileen)
    for o in few_bad[:10]:
        o.vector = grace[0]
    assert len(enrollment_from_observations(few_bad)) == 6


def test_client_payload_with_200_samples_is_accepted():   # el servidor sigue aceptando hasta 240
    rng = np.random.default_rng(0)
    v = rng.normal(size=128)
    items = [{"vector": list(np.round(v + rng.normal(0, .05, 128), 4)), "yaw": POSE_ANGLES[p][0], "pitch": POSE_ANGLES[p][1],
              "pose": p} for p in POSES for _ in range(40)]
    obs = observations_from_client(items, MAX_CLIENT_ENROLL)
    assert len(obs) == 200 and {o.pose for o in obs} == set(POSES)
    with pytest.raises(FaceError):
        observations_from_client(items)                    # el inicio de sesión sigue limitado a 40 cuadros
    with pytest.raises(FaceError):
        observations_from_client([{**items[0], "pose": "de lado"}] * 5, MAX_CLIENT_ENROLL)


def test_robust_mean_ignores_outliers():
    rng = np.random.default_rng(3)
    a = rng.normal(size=128)
    vecs = [a + rng.normal(0, .1, 128) for _ in range(20)] + [-a] * 3
    assert cosine(robust_mean(vecs), a) > 0.95
    assert consolidate({"centro": [a] * 2}) == [pytest.approx(robust_mean([a, a]))] or len(consolidate({"centro": [a] * 2})) == 1


# ------------------------------------------------------------------ errores del inicio de sesión con rostro
def store_with(engine, *names):
    st = AccountStore(Database(":memory:"))
    st.register("admin", PW)                               # la primera cuenta es la del administrador
    for n in names:
        st.register(n, PW)
    return st


def test_admin_face_gives_a_clear_reason_and_no_lockout(engine):
    st = AccountStore(Database(":memory:"))
    st.register("dylan", PW)                               # único usuario = administrador (el caso del equipo)
    eileen = base_vectors(engine, "eileen")
    st.enroll_face("dylan", guided_enrollment(guided_obs(eileen)))
    assert st.face_login_available() is False             # antes aparecía el botón y siempre fallaba
    for _ in range(8):                                      # no bloquea: no es un ataque, es una regla
        with pytest.raises(AuthError, match="Nadie puede entrar"):
            st.verify_face(eileen[0])
    with pytest.raises(AuthError, match="administrador entran con contraseña"):
        st.verify_face(eileen[0], "dylan")
    st.set_policy(st.verify("dylan", PW), "face_admin", True)
    assert st.face_login_available() and st.verify_face(eileen[5]).username == "dylan"


def test_same_face_in_two_accounts_asks_for_username(engine):
    st = store_with(engine, "jorge", "jorge_pruebas")
    tpl = guided_enrollment(guided_obs(base_vectors(engine, "grace")))
    st.enroll_face("jorge", tpl)
    st.enroll_face("jorge_pruebas", tpl)
    probe = base_vectors(engine, "grace")[7]
    for _ in range(6):
        with pytest.raises(AuthError, match="más de una cuenta"):
            st.verify_face(probe)
    assert st.verify_face(probe, "jorge_pruebas").username == "jorge_pruebas"


def test_server_enroll_with_200_samples_and_face_login(tmp_path, engine):
    from alertasilente.app import Services
    from alertasilente.webserver import AlertaWebServer
    sv = Services(db_path=tmp_path / "f.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    sv.accounts.register("admin", PW)
    sv.accounts.register("ana", PW)
    srv = AlertaWebServer(sv, port=0, https=False, cert_dir=tmp_path / "cert")
    url = srv.start()
    try:
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
        headers = {"Content-Type": "application/json", "X-Requested-With": "AlertaSilente"}

        def call(path, body):
            req = urllib.request.Request(url + path, json.dumps(body).encode(), headers, method="POST")
            try:
                with opener.open(req, timeout=10) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read())

        assert call("api/login", {"username": "ana", "password": PW})[0] == 200
        vecs = base_vectors(engine, "eileen")
        items = [{"vector": [round(float(x), 4) for x in vecs[i % 40]], "yaw": POSE_ANGLES[p][0], "pitch": POSE_ANGLES[p][1],
                  "pose": p} for p in POSES for i in range(40)]
        status, body = call("api/face/enroll", {"observations": items, "password": PW})
        assert status == 200 and body["templates"] == 6, body
        call("api/logout", {})
        login = [{"vector": [round(float(x), 4) for x in vecs[i]], "yaw": [-0.15, -0.05, 0.0, 0.08, 0.18][i % 5]} for i in range(10)]
        status, body = call("api/face/login", {"observations": login})
        assert status == 200 and body["user"] == "ana", body
    finally:
        srv.stop()
        sv.close()
