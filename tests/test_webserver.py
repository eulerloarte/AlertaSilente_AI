"""Servidor web local: autenticación, anti-CSRF, ajustes, eventos, SSE, archivos estáticos y HTTPS."""
import json
import ssl
import threading
import time
import urllib.error
import urllib.request

import pytest

from alertasilente.app import Services
from alertasilente.models import Alert
from alertasilente.config import Priority
from alertasilente.webserver import AlertaWebServer, ensure_certificate, settings_from_web, settings_to_web

H = {"Content-Type": "application/json", "X-Requested-With": "AlertaSilente"}


@pytest.fixture
def srv(tmp_path):
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    sv.accounts.create("ana", "Hola_2026!")
    s = AlertaWebServer(sv, port=0, https=False, cert_dir=tmp_path / "cert")
    s.start()
    yield s
    s.stop()
    sv.close()


def call(srv, path, method="GET", body=None, headers=None, cookie=None):
    h = dict(headers if headers is not None else H)
    if cookie:
        h["Cookie"] = cookie
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(srv.url + path.lstrip("/"), data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


def login(srv, user="ana", pw="Hola_2026!"):
    st, body, hdr = call(srv, "/api/login", "POST", {"username": user, "password": pw})
    cookie = (hdr.get("Set-Cookie") or "").split(";")[0] if st == 200 else None
    return st, json.loads(body), cookie


def test_hello_is_public_and_reports_accounts(srv):
    st, body, _ = call(srv, "/api/hello")
    data = json.loads(body)
    assert st == 200 and data["app"] == "AlertaSilente" and data["accounts"] is True and data["user"] is None


def test_default_binds_to_localhost_only(srv):
    assert srv._httpd.server_address[0] == "127.0.0.1"
    assert AlertaWebServer(srv.sv, lan=True, https=False).host == "0.0.0.0"


def test_login_ok_sets_secure_cookie_flags(srv):
    st, data, cookie = login(srv)
    assert st == 200 and data["user"] == "ana" and cookie.startswith("as_session=")
    _, _, hdr = call(srv, "/api/login", "POST", {"username": "ana", "password": "Hola_2026!"})
    flags = hdr.get("Set-Cookie")
    assert "HttpOnly" in flags and "SameSite=Strict" in flags


def test_login_wrong_password_and_lockout(srv):
    for _ in range(4):
        assert login(srv, pw="mala")[0] == 401
    assert login(srv, pw="mala")[0] == 423                 # 5.º fallo: bloqueada
    assert login(srv)[0] == 423                            # ni con la clave correcta mientras dure el bloqueo


def test_unknown_user_same_error(srv):
    a, b = login(srv, "ana", "x")[1]["error"], login(srv, "nadie", "x")[1]["error"]
    assert a == b


def test_api_requires_session_and_csrf_header(srv):
    assert call(srv, "/api/settings")[0] == 401
    assert call(srv, "/api/events")[0] == 401
    _, _, cookie = login(srv)
    assert call(srv, "/api/settings", cookie=cookie)[0] == 200
    st, _, _ = call(srv, "/api/settings", "PUT", {"sensitivity": 0.9}, headers={"Content-Type": "application/json"}, cookie=cookie)
    assert st == 403                                       # sin X-Requested-With no se acepta (anti-CSRF)
    assert call(srv, "/api/login", "POST", {"username": "ana", "password": "Hola_2026!"}, headers={"Content-Type": "application/json"})[0] == 403


def test_settings_roundtrip_and_validation(srv):
    _, _, cookie = login(srv)
    st, body, _ = call(srv, "/api/settings", "PUT", {"sensitivity": 0.8, "disabled": ["dog_bark"], "confirmK": 1}, cookie=cookie)
    assert st == 200 and json.loads(body)["sensitivity"] == 0.8
    assert srv.sv.settings.sensitivity == 0.8 and srv.sv.settings.disabled == ["dog_bark"]
    st, body, _ = call(srv, "/api/settings", "PUT", {"confirmN": 99}, cookie=cookie)
    assert st == 422 and srv.sv.settings.confirm_n == 3


def test_logout_closes_session(srv):
    _, _, cookie = login(srv)
    assert call(srv, "/api/logout", "POST", {}, cookie=cookie)[0] == 200
    assert call(srv, "/api/settings", cookie=cookie)[0] == 401


def test_mobile_event_is_stored_and_validated(srv):
    _, _, cookie = login(srv)
    ev = {"key": "doorbell", "title": "Timbre", "priority": 2, "confidence": 0.8, "repeats": 1, "source": "mobile"}
    assert call(srv, "/api/events", "POST", ev, cookie=cookie)[0] == 200
    rows = json.loads(call(srv, "/api/events", cookie=cookie)[1])
    assert rows[0]["title"] == "Timbre" and rows[0]["source"] == "mobile"
    assert call(srv, "/api/events", "POST", {"key": "x"}, cookie=cookie)[0] == 422
    assert call(srv, "/api/events", "POST", {**ev, "priority": 9}, cookie=cookie)[0] == 422


def test_body_too_large_and_bad_json(srv):
    _, _, cookie = login(srv)
    big = {"key": "x" * 300_000}
    assert call(srv, "/api/events", "POST", big, cookie=cookie)[0] == 413
    req = urllib.request.Request(srv.url + "api/events", data=b"{no json", method="POST", headers={**H, "Cookie": cookie})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req)
    assert e.value.code == 400


def test_static_files_types_headers_and_traversal(srv):
    st, body, hdr = call(srv, "/")
    assert st == 200 and b"AlertaSilente" in body and hdr["X-Content-Type-Options"] == "nosniff"
    assert "microphone=(self)" in hdr["Permissions-Policy"]
    st, _, hdr = call(srv, "/vendor/litert/wasm/litert_wasm_internal.wasm")
    assert st == 200 and hdr["Content-Type"] == "application/wasm"
    assert call(srv, "/js/engine.js")[2]["Content-Type"].startswith("text/javascript")
    assert call(srv, "/manifest.webmanifest")[2]["Content-Type"].startswith("application/manifest+json")
    assert call(srv, "/..%2f..%2falertasilente%2fconfig.py")[0] == 404
    assert call(srv, "/%2e%2e/%2e%2e/main.py")[0] == 404
    assert call(srv, "/no-existe.js")[0] == 404


def test_sse_delivers_pc_alerts_but_not_mobile_ones(srv):
    _, _, cookie = login(srv)
    got = []

    def listen():
        req = urllib.request.Request(srv.url + "api/stream", headers={**H, "Cookie": cookie})
        with urllib.request.urlopen(req, timeout=8) as r:
            for line in r:
                got.append(line.decode())
                if line.startswith(b"data:") and len(got) > 1 and got[-2].startswith("event: alert"):
                    return                                  # el primer `ping` (latido) no corta la lectura
    t = threading.Thread(target=listen, daemon=True)
    t.start()
    for _ in range(50):
        if srv.broadcaster.count:
            break
        time.sleep(0.05)
    srv._on_alert(Alert("x", "Nada", "m", Priority.LOW, 0.5, source="mobile"))     # no se reenvía
    srv.sv.simulate_event("doorbell")                                           # alerta de la PC: sí
    t.join(5)
    text = "".join(got)
    assert "event: alert" in text and "Timbre" in text and "Nada" not in text


def test_stream_requires_login(srv):
    assert call(srv, "/api/stream")[0] == 401


def test_https_with_self_signed_certificate(tmp_path):
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    s = AlertaWebServer(sv, port=0, https=True, cert_dir=tmp_path / "cert")
    try:
        s.start()
        ctx = ssl.create_default_context(cafile=str(tmp_path / "cert" / "cert.pem"))
        ctx.check_hostname = False                      # el nombre lo cubre el SAN; aquí solo se verifica la cadena
        with urllib.request.urlopen(f"https://127.0.0.1:{s.actual_port}/api/hello", context=ctx, timeout=5) as r:
            assert r.status == 200 and "Strict-Transport-Security" in r.headers
        assert (tmp_path / "cert" / "key.pem").exists()
    finally:
        s.stop()
        sv.close()


def test_certificate_reused_and_regenerated_when_ip_changes(tmp_path):
    c1, _ = ensure_certificate(tmp_path, "192.168.1.20")
    first = c1.read_bytes()
    assert ensure_certificate(tmp_path, "192.168.1.20")[0].read_bytes() == first
    assert ensure_certificate(tmp_path, "192.168.1.99")[0].read_bytes() != first


def test_settings_mapping_roundtrip():
    from alertasilente.config import Settings
    s = Settings(sensitivity=0.7, disabled=["knock"])
    w = settings_to_web(s)
    assert settings_from_web(Settings(), w).sensitivity == 0.7 and settings_from_web(Settings(), w).disabled == ["knock"]


# ----------------------------------------------------------------------------- A14/A15 · registro, roles, administración, rostro
PW = "Hola_2026!"


@pytest.fixture
def srv2(tmp_path):
    sv = Services(db_path=tmp_path / "b.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    sv.accounts.register("jefa", PW)                       # primera cuenta = administradora
    sv.accounts.register("ana", PW)
    s = AlertaWebServer(sv, port=0, https=False, cert_dir=tmp_path / "cert")
    s.start()
    yield s
    s.stop()
    sv.close()


def post(srv, path, body, cookie=None):
    st, raw, hdr = call(srv, path, "POST", body, cookie=cookie)
    return st, json.loads(raw or b"{}"), hdr


def test_hello_reports_setup_registration_and_role(srv2):
    st, data = json.loads(call(srv2, "/api/hello")[1]), None
    assert st["setup"] is False and st["registration"] is True and st["faceLogin"] is True and st["role"] is None
    _, _, cookie = login(srv2, "jefa", PW)
    me = json.loads(call(srv2, "/api/hello", cookie=cookie)[1])
    assert me["user"] == "jefa" and me["role"] == "admin"


def test_first_account_cannot_be_created_from_the_network(tmp_path):
    sv = Services(db_path=tmp_path / "c.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    s = AlertaWebServer(sv, port=0, https=False, cert_dir=tmp_path / "cert")
    s.start()
    try:
        assert json.loads(call(s, "/api/hello")[1])["setup"] is True
        st, data, _ = post(s, "/api/register", {"username": "intruso", "password": "Clave-larga-77"})
        assert st == 403 and "computadora" in data["error"] and not sv.accounts.has_accounts()
    finally:
        s.stop()
        sv.close()


def test_register_creates_normal_user_and_opens_session(srv2):
    st, data, hdr = post(srv2, "/api/register", {"username": "luis", "password": "Clave-larga-77"})
    assert st == 200 and data["role"] == "user" and "as_session=" in hdr["Set-Cookie"]
    cookie = hdr["Set-Cookie"].split(";")[0]
    me = json.loads(call(srv2, "/api/me", cookie=cookie)[1])
    assert me["username"] == "luis" and me["role"] == "user"
    srv2.sv.accounts.verify("luis", "Clave-larga-77")                      # quedó en la base de datos
    assert post(srv2, "/api/register", {"username": "luis", "password": "Clave-larga-77"})[0] == 422
    assert post(srv2, "/api/register", {"username": "x", "password": "123"})[0] == 422


def test_register_respects_policy_and_rate_limit(srv2):
    boss = srv2.sv.accounts.get("jefa")
    srv2.sv.accounts.set_policy(boss, "allow_registration", False)
    st, data, _ = post(srv2, "/api/register", {"username": "luis", "password": "Clave-larga-77"})
    assert st == 403 and "desactivó" in data["error"]
    srv2.sv.accounts.set_policy(boss, "allow_registration", True)
    for i in range(10):
        assert post(srv2, "/api/register", {"username": f"user{i:02d}", "password": "Clave-larga-77"})[0] == 200
    assert post(srv2, "/api/register", {"username": "otro01", "password": "Clave-larga-77"})[0] == 429


def test_register_needs_csrf_header(srv2):
    st, _, _ = call(srv2, "/api/register", "POST", {"username": "luis", "password": "Clave-larga-77"},
                    headers={"Content-Type": "application/json"})
    assert st == 403


def test_normal_user_cannot_use_admin_api(srv2):
    _, _, cookie = login(srv2, "ana", PW)
    for path in ("/api/admin/users", "/api/admin/policy", "/api/admin/audit"):
        assert call(srv2, path, cookie=cookie)[0] == 403
    assert post(srv2, "/api/admin/role", {"username": "ana", "role": "admin", "password": PW}, cookie)[0] == 403
    assert srv2.sv.accounts.get("ana").role == "user"
    assert call(srv2, "/api/admin/users")[0] == 401


def test_admin_lists_users_and_manages_them_with_password(srv2):
    _, _, cookie = login(srv2, "jefa", PW)
    users = json.loads(call(srv2, "/api/admin/users", cookie=cookie)[1])["users"]
    assert {u["username"] for u in users} == {"jefa", "ana"} and "pwHash" not in json.dumps(users)
    # sin contraseña de confirmación no hace nada
    assert post(srv2, "/api/admin/role", {"username": "ana", "role": "admin"}, cookie)[0] == 401
    assert post(srv2, "/api/admin/role", {"username": "ana", "role": "admin", "password": "mala"}, cookie)[0] == 401
    assert srv2.sv.accounts.get("ana").role == "user"
    assert post(srv2, "/api/admin/role", {"username": "ana", "role": "admin", "password": PW}, cookie)[0] == 200
    assert srv2.sv.accounts.get("ana").role == "admin"
    assert post(srv2, "/api/admin/role", {"username": "ana", "role": "user", "password": PW}, cookie)[0] == 200
    assert post(srv2, "/api/admin/users", {"username": "pedro", "newPassword": "Temporal-clave-77", "role": "user",
                                           "password": PW}, cookie)[0] == 200
    assert srv2.sv.accounts.get("pedro").must_change
    assert post(srv2, "/api/admin/role", {"username": "ana", "role": "dios", "password": PW}, cookie)[0] == 422
    assert post(srv2, "/api/admin/unlock", {"username": "ana", "password": PW}, cookie)[0] == 200
    audit = json.loads(call(srv2, "/api/admin/audit", cookie=cookie)[1])["entries"]
    assert any(e["action"] == "cambiar_rol" for e in audit) and PW not in json.dumps(audit)


def test_admin_deactivate_and_delete_close_sessions(srv2):
    _, _, admin = login(srv2, "jefa", PW)
    _, _, ana = login(srv2, "ana", PW)
    assert call(srv2, "/api/settings", cookie=ana)[0] == 200
    assert post(srv2, "/api/admin/active", {"username": "ana", "active": False, "password": PW}, admin)[0] == 200
    assert call(srv2, "/api/settings", cookie=ana)[0] == 401              # la sesión abierta dejó de valer
    assert login(srv2, "ana", PW)[0] == 401
    assert post(srv2, "/api/admin/active", {"username": "ana", "active": True, "password": PW}, admin)[0] == 200
    _, _, ana = login(srv2, "ana", PW)
    assert post(srv2, "/api/admin/delete", {"username": "ana", "password": PW}, admin)[0] == 200
    assert call(srv2, "/api/settings", cookie=ana)[0] == 401 and srv2.sv.accounts.get("ana") is None


def test_admin_cannot_demote_or_delete_last_admin(srv2):
    _, _, admin = login(srv2, "jefa", PW)
    st, data, _ = post(srv2, "/api/admin/role", {"username": "jefa", "role": "user", "password": PW}, admin)
    assert st == 422 and "único administrador" in data["error"]
    st, data, _ = post(srv2, "/api/admin/delete", {"username": "jefa", "password": PW}, admin)
    assert st == 422
    assert srv2.sv.accounts.get("jefa").role == "admin"


def test_admin_policy_via_api(srv2):
    _, _, admin = login(srv2, "jefa", PW)
    assert post(srv2, "/api/admin/policy", {"key": "face_login", "value": False, "password": PW}, admin)[0] == 200
    assert json.loads(call(srv2, "/api/admin/policy", cookie=admin)[1])["face_login"] is False
    assert json.loads(call(srv2, "/api/hello")[1])["faceLogin"] is False
    assert post(srv2, "/api/admin/policy", {"key": "otra", "value": True, "password": PW}, admin)[0] == 422
    assert post(srv2, "/api/admin/policy", {"key": "face_login", "value": "si", "password": PW}, admin)[0] == 422


def test_temporary_password_forces_change_before_anything_else(srv2):
    boss = srv2.sv.accounts.get("jefa")
    srv2.sv.accounts.admin_create(boss, "pedro", "Temporal-clave-77")
    st, data, cookie = login(srv2, "pedro", "Temporal-clave-77")
    assert st == 200 and data["mustChange"] is True
    st, body, _ = call(srv2, "/api/settings", cookie=cookie)
    assert st == 403 and json.loads(body)["mustChange"] is True
    assert call(srv2, "/api/me", cookie=cookie)[0] == 200
    assert post(srv2, "/api/change-password", {"old": "mala", "new": "Mi-propia-clave-55"}, cookie)[0] == 401
    assert post(srv2, "/api/change-password", {"old": "Temporal-clave-77", "new": "123"}, cookie)[0] == 422
    assert post(srv2, "/api/change-password", {"old": "Temporal-clave-77", "new": "Mi-propia-clave-55"}, cookie)[0] == 200
    assert call(srv2, "/api/settings", cookie=cookie)[0] == 200


def test_delete_own_account_needs_password(srv2):
    _, _, cookie = login(srv2, "ana", PW)
    assert post(srv2, "/api/delete-account", {"password": "mala"}, cookie)[0] == 401
    assert srv2.sv.accounts.get("ana")
    assert post(srv2, "/api/delete-account", {"password": PW}, cookie)[0] == 200
    assert srv2.sv.accounts.get("ana") is None and call(srv2, "/api/me", cookie=cookie)[0] == 401


# ---- rostro por la red (el celular manda los vectores; aquí se calculan con el motor real)
def _obs(name):
    from face_helpers import TURN, face_frames, real_engine
    eng = real_engine()
    return [{"vector": [float(x) for x in eng.observe(f).vector], "yaw": TURN[i % len(TURN)]}
            for i, f in enumerate(face_frames(name))]


def test_face_enroll_and_login_over_http(srv2):
    _, _, cookie = login(srv2, "ana", PW)
    assert post(srv2, "/api/face/enroll", {"observations": _obs("eileen")}, cookie)[0] == 401      # pide la contraseña
    st, data, _ = post(srv2, "/api/face/enroll", {"observations": _obs("eileen"), "password": PW}, cookie)
    assert st == 200 and data["hasFace"] and srv2.sv.accounts.get("ana").has_face
    st, data, hdr = post(srv2, "/api/face/login", {"observations": _obs("eileen")})
    assert st == 200 and data["user"] == "ana" and "as_session=" in hdr["Set-Cookie"]
    st, data, _ = post(srv2, "/api/face/login", {"observations": _obs("grace")})
    assert st == 401 and "No se reconoció" in data["error"]
    assert post(srv2, "/api/face/remove", {}, cookie)[0] == 200 and not srv2.sv.accounts.get("ana").has_face


def test_face_login_rejects_no_head_turn_and_malformed_data(srv2):
    _, _, cookie = login(srv2, "ana", PW)
    post(srv2, "/api/face/enroll", {"observations": _obs("eileen"), "password": PW}, cookie)
    still = [dict(o, yaw=0.01) for o in _obs("eileen")]                           # sin girar la cabeza (foto)
    st, data, _ = post(srv2, "/api/face/login", {"observations": still})
    assert st == 401 and "giro" in data["error"].lower()
    for bad in (None, [], "x", [{"vector": [0.1] * 5, "yaw": 0}] * 5, [{"vector": [0.0] * 128, "yaw": 0}] * 5,
                [{"vector": ["a"] * 128, "yaw": 0}] * 5, [{"vector": [1.0] * 128, "yaw": 99}] * 5,
                [{"vector": [True] * 128, "yaw": 0}] * 5):
        assert post(srv2, "/api/face/login", {"observations": bad})[0] == 401


def test_face_login_disabled_for_admin_by_default_and_lockout(srv2):
    # el administrador registra su rostro, pero la política por defecto no deja entrar con él
    _, _, admin = login(srv2, "jefa", PW)
    st, data, _ = post(srv2, "/api/face/enroll", {"observations": _obs("grace"), "password": PW}, admin)
    assert srv2.sv.accounts.get("jefa").has_face and "contraseña" in data["note"]     # se le avisa al registrar
    assert json.loads(call(srv2, "/api/hello")[1])["anyFace"] is False                 # no se ofrece un botón que falla
    for _ in range(7):                                    # edición 4: motivo claro y SIN bloqueo (antes: 423)
        st, data, _ = post(srv2, "/api/face/login", {"observations": _obs("grace")})
        assert st == 401 and "Nadie puede entrar" in data["error"]
    st, data, _ = post(srv2, "/api/face/login", {"observations": _obs("grace"), "username": "jefa"})
    assert st == 401 and "administrador" in data["error"]
    # el bloqueo sigue existiendo para caras desconocidas frente a una cuenta que sí puede entrar
    _, _, ana = login(srv2, "ana", PW)
    post(srv2, "/api/face/enroll", {"observations": _obs("eileen"), "password": PW}, ana)
    for _ in range(5):
        st, _, _ = post(srv2, "/api/face/login", {"observations": _obs("grace")})
    assert st == 423                                                              # bloqueo tras fallos seguidos


def test_admin_can_allow_own_face_login_when_enrolling(srv2):
    _, _, admin = login(srv2, "jefa", PW)
    st, data, _ = post(srv2, "/api/face/enroll", {"observations": _obs("grace"), "password": PW, "allowAdminFace": True}, admin)
    assert st == 200 and data["note"] == ""
    st, data, _ = post(srv2, "/api/face/login", {"observations": _obs("grace")})
    assert st == 200 and data["user"] == "jefa"


def test_secure_cookie_can_be_enabled_behind_https_proxy(srv, monkeypatch):
    monkeypatch.setenv("ALERTASILENTE_SECURE_COOKIES", "1")
    status, _, headers = call(srv, "/api/login", "POST", {"username": "ana", "password": "Hola_2026!"})
    assert status == 200
    cookie = headers.get("Set-Cookie")
    assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=Strict" in cookie
