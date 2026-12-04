"""Prueba opcional real contra un esquema aislado y temporal de PostgreSQL."""
import http.cookiejar
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("ALERTASILENTE_NEON_INTEGRATION_TEST") != "1", reason="Requiere Neon explícitamente habilitado")


@pytest.fixture
def live_api(monkeypatch):
    import psycopg
    from psycopg.rows import dict_row
    from psycopg import sql
    from backend.alertasilente.cloud import shared
    from api.index import handler
    from backend.alertasilente.accounts import hash_password
    from scripts.serve_api import load_local_database_url

    load_local_database_url()
    url = os.environ["DATABASE_URL"].replace("-pooler.", ".", 1)
    schema = "alertasilente_test_" + secrets.token_hex(8)
    assert re.fullmatch(r"alertasilente_test_[0-9a-f]{16}", schema)
    ddl = (Path(__file__).resolve().parents[1] / "backend/migrations/001_postgres.sql").read_text(encoding="utf-8").replace("alertasilente", schema)
    rooms_ddl = (Path(__file__).resolve().parents[1] / "backend/migrations/002_rooms.sql").read_text(encoding="utf-8").replace("alertasilente", schema)
    with psycopg.connect(url) as conn:
        conn.execute(ddl)
        conn.execute(rooms_ddl)
        conn.execute(sql.SQL("INSERT INTO {}.users(username,pw_hash,role,created) VALUES(%s,%s,'admin',1)").format(sql.Identifier(schema)), ("admin_test", hash_password("ClaveSegura2026!")))

    class Proxy:
        def __init__(self):
            self.inner = psycopg.connect(url, row_factory=dict_row)
        def __enter__(self):
            self.inner.__enter__()
            return self
        def __exit__(self, *args):
            return self.inner.__exit__(*args)
        def execute(self, query, params=None):
            return self.inner.execute(query.replace("alertasilente.", schema + "."), params)
        def commit(self):
            self.inner.commit()

    monkeypatch.setattr(shared, "connect", Proxy)
    monkeypatch.setenv("DATABASE_URL", "configured")
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", url, schema
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=5)
        with psycopg.connect(url) as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def request(opener, base, path, method="GET", body=None, csrf=True):
    headers = {"Content-Type": "application/json"}
    if csrf: headers["X-Requested-With"] = "AlertaSilente"
    req = urllib.request.Request(base + path, headers=headers, method=method, data=json.dumps(body).encode() if body is not None else None)
    try:
        with opener.open(req, timeout=20) as res: return res.status, json.load(res)
    except urllib.error.HTTPError as err:
        return err.code, json.load(err)


def test_shared_accounts_sessions_profile_and_events(live_api):
    base, _, _ = live_api
    a = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    b = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    call = lambda client, path, **kw: request(client, base, path, **kw)
    assert call(a, "/api/hello")[1]["accounts"]
    assert call(a, "/api/login", method="POST", body={"username": "admin_test", "password": "incorrecta"}, csrf=False)[0] == 403
    assert call(a, "/api/login", method="POST", body={"username": "admin_test", "password": "incorrecta"})[0] == 401
    assert call(a, "/api/login", method="POST", body={"username": "admin_test", "password": "ClaveSegura2026!"})[0] == 200
    assert call(a, "/api/me")[1]["role"] == "admin"
    assert call(b, "/api/me")[0] == 401
    assert call(b, "/api/register", method="POST", body={"username": "nueva_prueba", "password": "ClavePrueba2026!"})[0] == 200
    assert call(b, "/api/profile-settings", method="PUT", body={"theme":"dark"})[0] == 200
    assert call(b, "/api/profile-settings")[1]["theme"] == "dark"
    event = {"eventId":"prueba-1", "key":"door", "title":"Puerta", "priority":2, "confidence":0.9,
             "timestamp": 1700000000123, "latencyMs": 25}
    assert call(b, "/api/events", method="POST", body=event)[0] == 200
    assert call(b, "/api/events", method="POST", body=event)[0] == 200
    private_events = call(b, "/api/events?owner=admin_test")[1]
    assert len(private_events) == 1 and private_events[0]["eventId"] == "prueba-1"
    assert private_events[0]["ts"] == 1700000000.123 and private_events[0]["latency_ms"] == 25
    assert call(a, "/api/events?owner=nueva_prueba")[1] == []
    assert call(a, "/api/events", method="POST", body={**event, "title": "Aviso privado del administrador"})[0] == 200
    assert call(a, "/api/events")[1][0]["title"] == "Aviso privado del administrador"
    assert call(b, "/api/events")[1] == private_events
    assert call(b, "/api/events", method="POST", body={k: v for k, v in event.items() if k != "eventId"})[0] == 200
    assert len(call(b, "/api/events")[1]) == 2
    assert call(b, "/api/events", method="POST", body={**event, "eventId": "inv\x00alido"})[0] == 422
    now = time.time()
    assert call(b, "/api/events", method="POST", body={**event, "eventId": "fuera-de-rango", "timestamp": 10**400})[0] == 200
    assert now <= call(b, "/api/events?limit=1")[1][0]["ts"] <= time.time()
    assert call(b, "/api/change-password", method="POST", body={"old":"ClavePrueba2026!", "new":"ClaveNueva2026!"})[0] == 200
    assert call(b, "/api/logout", method="POST", body={})[0] == 200
    assert call(b, "/api/me")[0] == 401
    assert call(b, "/api/login", method="POST", body={"username":"nueva_prueba", "password":"ClaveNueva2026!"})[0] == 200
    code, created = call(a, "/api/rooms", method="POST", body={"op":"create", "name":"Prueba"})
    assert code == 200 and len(created["code"]) == 4
    room = created["id"]
    assert call(b, "/api/rooms", method="POST", body={"op":"read", "room":room})[0] == 422
    assert call(b, "/api/rooms", method="POST", body={"op":"joinCode", "code":created["code"]})[0] == 200
    assert call(b, "/api/rooms", method="POST", body={"op":"raise", "room":room})[0] == 200
    status, state = call(a, "/api/rooms", method="POST", body={"op":"read", "room":room})
    assert status == 200 and "nueva_prueba" in state["hands"]
    assert call(a, "/api/rooms", method="POST", body={"op":"post", "room":room, "body":"Hola", "kind":"chat"})[0] == 200
    assert any(msg["body"] == "Hola" for msg in call(b, "/api/rooms", method="POST", body={"op":"read", "room":room})[1]["messages"])
    req = urllib.request.Request(base + "/api/room-stream?room=" + room)
    with a.open(req, timeout=15) as stream:
        assert stream.headers["Content-Type"].startswith("text/event-stream")
        assert b"retry:" in stream.readline()
        assert b"event: ping" in stream.readline()
        assert call(b, "/api/rooms", method="POST", body={"op":"post", "room":room, "body":"SSE", "kind":"chat"})[0] == 200
        lines = b""
        for _ in range(20):
            lines += stream.readline()
            if b'"body":"SSE"' in lines: break
        assert b'"body":"SSE"' in lines
    status, desk = call(a, "/api/rooms", method="POST", body={"op":"newDesk", "name":"Mesa"})
    assert status == 200
    assert call(b, "/api/rooms", method="POST", body={"op":"ticket", "desk":desk["id"]})[0] == 200
    assert call(a, "/api/rooms", method="POST", body={"op":"callNext", "desk":desk["id"]})[0] == 200
    assert call(a, "/api/rooms", method="POST", body={"op":"desks"})[0] == 200


def test_browser_syncs_alert_and_shows_account_history(live_api):
    playwright = pytest.importorskip("playwright.sync_api")
    import psycopg
    from psycopg import sql
    base, url, schema = live_api
    with psycopg.connect(url) as conn:
        conn.execute(sql.SQL("INSERT INTO {}.events(ts,key,title,priority,confidence,source,repeats) VALUES(1,'test','Aviso histórico de la PC',2,0.9,'pc',1)").format(sql.Identifier(schema)))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]
    env = os.environ.copy()
    env["PORT"] = str(port)
    env["ALERTASILENTE_DEV_API_PORT"] = base.rsplit(":", 1)[1]
    root = Path(__file__).resolve().parents[1]
    proc = subprocess.Popen([r"C:\Program Files\nodejs\node.exe", "scripts/serve_frontend.mjs"], cwd=root, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ.get("ALERTASILENTE_TEST_BROWSER"), headless=True, args=["--no-sandbox"])
            try:
                page = browser.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                hello_requests = []
                page.on('request', lambda req: hello_requests.append(req.url) if req.url.endswith('/api/hello') else None)
                for _ in range(100):
                    try:
                        page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded", timeout=1500); break
                    except Exception: time.sleep(.1)
                page.locator("#a-user").fill("admin_test", timeout=30000)
                assert len(hello_requests) == 1
                page.locator("#a-pass").fill("ClaveSegura2026!")
                page.locator('button[type="submit"]').click()
                page.locator("#view").wait_for(state="visible", timeout=30000)
                with page.expect_response(lambda res: res.url.endswith('/api/events') and res.request.method == 'POST') as sent:
                    page.locator('[data-action="sim"][data-key="knock"]').click()
                assert sent.value.ok and sent.value.request.post_data_json['source'] == 'simulated'
                page.locator('#overlay [data-action="dismiss"]').click()
                page.evaluate("location.hash = '#/devices'")
                with page.expect_response(lambda res: res.url.endswith('/api/me')) as checked:
                    page.get_by_role('button', name='Comprobar sincronización').click()
                assert checked.value.ok
                page.get_by_role('status').filter(has_text='La nube respondió correctamente.').wait_for()

                history_requests = []
                page.route('**/api/events?*', lambda route: history_requests.append(route))
                page.evaluate("location.hash = '#/history'")
                page.get_by_role('status').filter(has_text='Cargando el historial').wait_for()
                search = page.get_by_role('textbox', name='Buscar en el historial')
                search.fill('timbre')
                search.fill('knock')
                assert len(history_requests) == 1
                history_requests[0].abort()
                page.get_by_role('alert').filter(has_text='No se pudo cargar el historial.').wait_for()
                page.unroute('**/api/events?*')
                with page.expect_response(lambda response: '/api/events?' in response.url) as retried:
                    page.get_by_role('button', name='Reintentar').click()
                assert retried.value.ok
                assert any(event['source'] == 'simulated' and event['key'] == 'knock' for event in retried.value.json())
                item = page.locator('#history-results .item').filter(has_text='Prueba')
                try:
                    item.wait_for(timeout=3000)
                except playwright.TimeoutError:
                    pytest.fail(f'{page.locator("#history-results").inner_text()!r}, page errors: {errors}')
                assert page.get_by_text('Historial de tu cuenta en la nube.', exact=False).first.is_visible()
                search.fill('')
                page.locator('#history-results .item').filter(has_text='Archivo anterior').wait_for()
                page.evaluate("location.hash = '#/account'")
                with page.expect_response(lambda res: res.url.endswith('/api/logout') and res.request.method == 'POST') as logout:
                    page.get_by_role("button", name="Cerrar sesión").click(timeout=30000)
                assert logout.value.ok
                page.locator("#a-user").wait_for(state="visible", timeout=30000)
                assert page.request.get(f'http://127.0.0.1:{port}/api/me').status == 401
                page.reload(wait_until='domcontentloaded')
                page.locator('#a-user').wait_for()
                assert not errors
            finally:
                browser.close()
    finally:
        proc.terminate(); proc.wait(timeout=10)


def test_cloud_room_qr_decodes_and_opens_room_after_login(live_api):
    playwright = pytest.importorskip("playwright.sync_api")
    import psycopg
    from psycopg import sql

    node = shutil.which("node")
    if not node:
        pytest.skip("node no está instalado")
    api, dsn, schema = live_api
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    frontend = f"http://localhost:{port}"
    env = {**os.environ, "PORT": str(port), "ALERTASILENTE_DEV_API_PORT": api.rsplit(":", 1)[1]}
    root = Path(__file__).resolve().parents[1]
    proc = subprocess.Popen([node, "scripts/serve_frontend.mjs"], cwd=root, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    csrf = {"X-Requested-With": "AlertaSilente"}

    def sign_in(page, username, password):
        page.locator("#a-user").fill(username)
        page.locator("#a-pass").fill(password)
        page.locator('button[type="submit"]').click()
        page.locator("#view").wait_for()

    try:
        for _ in range(100):
            try:
                with urllib.request.urlopen(frontend, timeout=1) as response:
                    if response.status == 200:
                        break
            except OSError:
                time.sleep(0.05)
        else:
            pytest.fail("El frontend no se inició")
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ.get("ALERTASILENTE_TEST_BROWSER"), headless=True)
            try:
                owner = browser.new_context(viewport={"width": 390, "height": 844}).new_page()
                guest = browser.new_context(viewport={"width": 390, "height": 844}).new_page()
                owner.goto(frontend)
                sign_in(owner, "admin_test", "ClaveSegura2026!")
                owner.locator('[data-action="nav"][data-view="rooms"]:visible').first.click()
                owner.locator('[data-do="quick-create"]').click()
                image = owner.locator('#room-dlg img.qr')
                image.wait_for(state="visible")
                assert "solo abre en esta computadora" in owner.locator("[data-qr-status]").inner_text()
                path = image.get_attribute("src")
                assert path.startswith("/api/room-qr?room=")
                response = owner.request.get(frontend + path)
                assert response.headers["content-type"] == "image/svg+xml"
                assert "no-store" in response.headers["cache-control"]
                assert guest.request.get(frontend + path).status == 401
                registered = guest.request.post(frontend + "/api/register", headers=csrf, data={
                    "username": "invitado_qr", "password": "ClaveInvitado2026!",
                })
                assert registered.ok
                assert guest.request.get(frontend + path).status == 403
                guest.goto(frontend + "/#/rooms")
                guest.locator('[data-do="show-keypad"]').click()
                attempts = []
                guest.on("request", lambda req: attempts.append(req) if req.method == "POST"
                         and req.url.endswith("/api/rooms") and req.post_data_json.get("op") == "joinCode" else None)
                guest.locator("[data-code-input]").press_sequentially("0000")
                guest.get_by_role("status").filter(has_text="No hay ninguna sala abierta con ese código.").first.wait_for(state="attached")
                assert len(attempts) == 1
                guest.context.close()
                guest = browser.new_context(viewport={"width": 390, "height": 844}).new_page()

                owner.add_script_tag(url=frontend + "/vendor/qr/jsQR.js")
                invite_url = image.evaluate("""image => {
                    const canvas = document.createElement('canvas');
                    canvas.width = image.naturalWidth; canvas.height = image.naturalHeight;
                    const ctx = canvas.getContext('2d'); ctx.drawImage(image, 0, 0);
                    const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height);
                    return window.jsQR(pixels.data, pixels.width, pixels.height).data;
                }""")
                code = owner.locator("#room-dlg .big-code").inner_text()
                assert invite_url == frontend + "/#/rooms?code=" + code
                guest.goto(invite_url)
                sign_in(guest, "invitado_qr", "ClaveInvitado2026!")
                guest.locator("#messages").wait_for(state="visible")
                guest.locator('.member[data-user="invitado_qr"]').wait_for(state="visible")
                assert guest.request.get(frontend + path).ok
                owner.locator('#room-dlg button[value="close"]').click()
                guest.locator("#hand-btn").click()
                owner.locator('.member[data-user="invitado_qr"] .hand-badge').wait_for(state="visible", timeout=7000)
                owner.locator('[data-do="give"][data-user="invitado_qr"]').click()
                guest.get_by_text("Tienes la palabra", exact=True).first.wait_for(state="visible", timeout=7000)
                owner.locator('[data-do="settings-panel"]').click()
                assert owner.locator('[data-do="shared-voice"], input[name="where"][value="host"]').count() == 0
                owner.locator('#room-dlg button[value="ok"]').click()

                room_id = path.split("room=", 1)[1]
                lock = owner.request.post(frontend + "/api/rooms", headers=csrf, data={
                    "op": "settings", "room": room_id, "locked": True,
                })
                assert lock.ok
                assert owner.request.get(frontend + path).status == 409
                unlock = owner.request.post(frontend + "/api/rooms", headers=csrf, data={
                    "op": "settings", "room": room_id, "locked": False,
                })
                assert unlock.ok
                with psycopg.connect(dsn) as conn:
                    conn.execute(sql.SQL("UPDATE {}.circle SET active=0 WHERE id=%s").format(sql.Identifier(schema)), (room_id,))
                assert owner.request.get(frontend + path).status == 409
                closed = owner.request.post(frontend + "/api/rooms", headers=csrf, data={"op": "leave", "room": room_id})
                assert closed.ok
                guest.locator('[data-do="quick-create"]').wait_for(state="visible", timeout=7000)
            finally:
                browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
