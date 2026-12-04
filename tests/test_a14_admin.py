"""A11/A14 · roles, registro, administración, bitácora, migración y entrada con rostro (con vectores sintéticos)."""
import json

import numpy as np
import pytest

from alertasilente.accounts import (AccountError, AccountLocked, AccountStore, AuthError, PermissionDenied, hash_password)
from alertasilente.database import Database
from alertasilente.face_match import (EMBED_DIM, FACE_THRESHOLD, best_match, cosine, decode_templates, encode_templates,
                                      liveness_ok, yaw_from_landmarks)

PW = "Hola_2026!"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def st():
    c = Clock()
    s = AccountStore(Database(":memory:"), clock=c)
    s.clock = c
    return s


@pytest.fixture
def adm(st):
    return st.register("admin", PW)


def vec(seed, noise=0.0, base=None):
    r = np.random.default_rng(seed)
    v = r.normal(size=EMBED_DIM) if base is None else base + noise * r.normal(size=EMBED_DIM)
    return v / np.linalg.norm(v)


# ------------------------------------------------------------------ registro y roles
def test_first_account_is_admin_and_next_are_users(st):
    assert st.needs_setup()
    a = st.register("Admin", PW)
    b = st.register("maria", PW)
    assert a.role == "admin" and a.is_admin and b.role == "user" and not b.is_admin
    assert not st.needs_setup() and st.active_admins() == 1


def test_accounts_persist_in_database_file(tmp_path):
    path = tmp_path / "x.db"
    s1 = AccountStore(Database(path)); s1.register("admin", PW); s1.register("maria", PW); s1.db.close()
    s2 = AccountStore(Database(path))                      # "se vuelve a abrir la aplicación"
    assert [a.username for a in s2.list_users()] == ["admin", "maria"]
    assert s2.verify("maria", PW).username == "maria" and s2.verify("admin", PW).role == "admin"


def test_registration_can_be_closed_by_admin(st, adm):
    st.set_policy(adm, "allow_registration", False)
    with pytest.raises(AccountError, match="desactiv"):
        st.register("maria", PW)
    st.set_policy(adm, "allow_registration", True)
    assert st.register("maria", PW).role == "user"


def test_duplicate_and_weak_registration(st, adm):
    with pytest.raises(AccountError, match="existe"):
        st.register("ADMIN", PW)
    with pytest.raises(AccountError):
        st.register("nuevo", "123")


def test_inactive_account_cannot_login_but_message_needs_correct_password(st, adm):
    st.register("maria", PW)
    st.admin_set_active(adm, "maria", False)
    with pytest.raises(AuthError, match="desactivada"):
        st.verify("maria", PW)
    with pytest.raises(AuthError, match="incorrectos"):
        st.verify("maria", "otra-clave-9")             # sin la clave correcta no se revela el estado
    st.admin_set_active(adm, "maria", True)
    assert st.verify("maria", PW).active


# ------------------------------------------------------------------ permisos
def test_only_admin_can_manage(st, adm):
    u = st.register("maria", PW)
    for call in (lambda: st.admin_create(u, "otro", PW), lambda: st.admin_delete(u, "admin"),
                 lambda: st.admin_set_role(u, "maria", "admin"), lambda: st.admin_set_active(u, "admin", False),
                 lambda: st.admin_reset_password(u, "admin", "Nueva_2026!"), lambda: st.audit_log(u),
                 lambda: st.set_policy(u, "allow_registration", False), lambda: st.admin_remove_face(u, "admin"),
                 lambda: st.admin_unlock(u, "admin")):
        with pytest.raises(PermissionDenied):
            call()


def test_stale_admin_object_is_rechecked(st, adm):
    st.register("ana", PW)
    st.admin_set_role(adm, "ana", "admin")
    ana = st.get("ana")
    st.admin_set_role(adm, "admin", "user")        # admin deja de serlo; ana sigue
    with pytest.raises(PermissionDenied):
        st.admin_set_active(adm, "ana", False)     # el objeto `adm` quedó viejo: se revalida en la base
    st.admin_set_active(ana, "admin", False)


def test_last_admin_is_protected(st, adm):
    st.register("maria", PW)
    with pytest.raises(AccountError, match="único administrador"):
        st.admin_set_role(adm, "admin", "user")
    with pytest.raises(AccountError, match="único administrador"):
        st.admin_set_active(adm, "admin", False)
    with pytest.raises(AccountError, match="único administrador"):
        st.delete("admin")
    with pytest.raises(AccountError, match="propia cuenta"):
        st.admin_delete(adm, "admin")
    st.admin_set_role(adm, "maria", "admin")
    st.admin_set_role(adm, "admin", "user")        # ya hay otro


def test_admin_creates_resets_unlocks_and_deletes(st, adm):
    u = st.admin_create(adm, "luis", "Temporal_2026!")
    assert u.must_change and u.role == "user"
    assert st.verify("luis", "Temporal_2026!").must_change
    st.change_password("luis", "Temporal_2026!", "Mi_clave_nueva9")
    assert not st.get("luis").must_change
    st.admin_reset_password(adm, "luis", "Otra_temporal_7")
    assert st.verify("luis", "Otra_temporal_7").must_change
    for _ in range(5):
        with pytest.raises(AuthError):
            st.verify("luis", "mala-mala-1")
    with pytest.raises(AccountLocked):
        st.verify("luis", "Otra_temporal_7")
    st.admin_unlock(adm, "luis")
    assert st.verify("luis", "Otra_temporal_7")
    st.admin_delete(adm, "luis")
    assert st.get("luis") is None
    with pytest.raises(AccountError, match="no existe"):
        st.admin_delete(adm, "luis")


def test_admin_reset_rejects_weak_password(st, adm):
    st.register("maria", PW)
    with pytest.raises(AccountError):
        st.admin_reset_password(adm, "maria", "123")


# ------------------------------------------------------------------ bitácora
def test_audit_log_records_who_did_what(st, adm):
    st.register("maria", PW)
    st.admin_set_role(adm, "maria", "admin")
    with pytest.raises(AuthError):
        st.verify("maria", "mala-clave-9")
    st.verify("maria", PW)
    log = st.audit_log(adm)
    actions = [e["action"] for e in log]
    assert {"crear_cuenta_inicial", "crear_cuenta", "cambiar_rol", "acceso_fallido", "acceso_correcto"} <= set(actions)
    role = next(e for e in log if e["action"] == "cambiar_rol")
    assert role["actor"] == "admin" and role["target"] == "maria" and role["detail"] == "user -> admin"
    assert PW not in json.dumps(log) and "scrypt" not in json.dumps(log)       # nunca contraseñas ni resúmenes


# ------------------------------------------------------------------ migración
def test_legacy_accounts_are_migrated_once():
    db = Database(":memory:")
    db.set_pref("user:vieja", json.dumps({"hash": hash_password(PW), "created": 5.0, "failed": 0, "locked_until": 0}))
    db.set_pref("user:segunda", json.dumps({"hash": hash_password(PW), "created": 9.0, "failed": 0, "locked_until": 0}))
    s = AccountStore(db)
    assert {a.username: a.role for a in s.list_users()} == {"vieja": "admin", "segunda": "user"}
    assert s.verify("vieja", PW)
    assert db.list_prefs("user:") == []
    assert len(AccountStore(db).list_users()) == 2


def test_wipe_removes_everything(st, adm):
    st.register("maria", PW)
    st.set_policy(adm, "allow_registration", False)
    assert st.wipe() == 2
    assert st.needs_setup() and st.db.audit_list() == [] and st.policy_bool("allow_registration")


# ------------------------------------------------------------------ rostro
def test_template_encoding_roundtrip_and_no_images():
    raw = encode_templates([vec(1), vec(2)])
    got = decode_templates(raw)
    assert len(got) == 2 and abs(cosine(got[0], vec(1)) - 1) < 1e-4
    assert decode_templates("basura") == [] and decode_templates(None) == [] and decode_templates('{"v":9}') == []
    assert len(json.loads(raw)["vecs"][0]) == EMBED_DIM
    with pytest.raises(ValueError):
        encode_templates([])
    with pytest.raises(ValueError):
        encode_templates([[1.0, 2.0]])


def test_best_match_threshold_and_margin():
    a, b = vec(1), vec(2)
    cands = {"ana": [a], "beto": [b]}
    assert best_match(vec(1, 0.15, a), cands)[0] == "ana"
    assert best_match(vec(3), cands)[0] is None
    twin = {"ana": [a], "gemela": [a]}                    # dos cuentas con el mismo rostro: ambiguo, no entra nadie
    assert best_match(a, twin)[0] is None


def test_face_login_flow(st, adm):
    st.register("maria", PW)
    mine = vec(7)
    st.enroll_face("maria", [vec(7, 0.1, mine), vec(7, 0.1, mine)])
    assert st.get("maria").has_face
    assert st.verify_face(vec(7, 0.12, mine)).username == "maria"                       # 1:N
    assert st.verify_face(vec(7, 0.12, mine), username="maria").username == "maria"      # 1:1
    with pytest.raises(AuthError):
        st.verify_face(vec(99))                                                          # otra persona
    with pytest.raises(AuthError):
        st.verify_face(vec(7, 0.12, mine), username="admin")                             # rostro de otra cuenta


def test_face_lockout_and_reset(st, adm):
    st.register("maria", PW)
    mine = vec(7)
    st.enroll_face("maria", [mine])
    for _ in range(4):
        with pytest.raises(AuthError):
            st.verify_face(vec(100))
    with pytest.raises(AccountLocked):
        st.verify_face(vec(101))
    with pytest.raises(AccountLocked):
        st.verify_face(mine)                              # bloqueado incluso con el rostro correcto
    st.clock.t += 31
    assert st.verify_face(mine).username == "maria"
    with pytest.raises(AuthError):
        st.verify_face(vec(100))                          # el contador volvió a cero


def test_face_policy_inactive_and_admin_rules(st, adm):
    st.register("maria", PW)
    m, a = vec(7), vec(8)
    st.enroll_face("maria", [m])
    st.enroll_face("admin", [a])
    with pytest.raises(AuthError):
        st.verify_face(a)                                 # por defecto el administrador NO entra con rostro
    st.set_policy(adm, "face_admin", True)
    assert st.verify_face(a).username == "admin"
    st.admin_set_active(adm, "maria", False)
    with pytest.raises(AuthError):
        st.verify_face(m)                                 # cuenta desactivada
    st.set_policy(adm, "face_login", False)
    with pytest.raises(AuthError, match="desactivó"):
        st.verify_face(a)


def test_face_removal_by_user_and_admin(st, adm):
    st.register("maria", PW)
    st.enroll_face("maria", [vec(7)])
    st.admin_remove_face(adm, "maria")
    assert not st.get("maria").has_face
    with pytest.raises(AccountError):
        st.enroll_face("nadie", [vec(1)])
    with pytest.raises(AccountError, match="no válidas"):
        st.enroll_face("maria", [[1, 2, 3]])


def test_liveness_and_yaw():
    straight = [200, 180, 300, 180, 250, 230, 210, 280, 290, 280]          # nariz centrada: yaw ~ 0
    left = [200, 180, 300, 180, 225, 230, 210, 280, 290, 280]
    right = [200, 180, 300, 180, 275, 230, 210, 280, 290, 280]
    assert abs(yaw_from_landmarks(straight)) < 1e-6
    assert yaw_from_landmarks(left) < -0.2 < 0.2 < yaw_from_landmarks(right)
    ys = [yaw_from_landmarks(k) for k in (left, straight, right)]
    assert liveness_ok(ys)
    assert not liveness_ok([0.0, 0.01, -0.01, 0.0])         # foto fija
    assert not liveness_ok([0.5, -0.5])                      # muy pocas capturas
    assert 0.3 < FACE_THRESHOLD < 0.7
