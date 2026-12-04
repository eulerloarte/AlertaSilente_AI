"""Prueba de navegador (Chromium sin pantalla) de cuentas, administración y rostro de la app móvil.

* Modo «app instalada»: se sirve `web/` como archivos estáticos (sin servidor de la PC): las cuentas viven en IndexedDB
  del propio navegador, igual que en la app Android (Capacitor).
* Modo «servidor»: el celular abre la dirección de la PC (`AlertaWebServer`).

Cámara: Chromium con cámara FALSA que reproduce un video hecho con una foto real. Una foto no gira la cabeza, así que
el giro (yaw) se fija desde la prueba; los vectores sí los calcula el modelo real (YuNet + SFace) dentro del navegador.
La cámara de prueba se genera en memoria con Pillow."""
import functools
import http.server
import threading
from pathlib import Path

import os
import pytest

pw = pytest.importorskip("playwright.sync_api")

from alertasilente.app import Services  # noqa: E402
from alertasilente.webserver import AlertaWebServer  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FACES = Path(__file__).parent / "data" / "faces"
PW = "Hola_2026!"
TURN_JS = "[-0.15, -0.05, 0.0, 0.08, 0.18]"


@pytest.fixture(scope="module")
def videos(tmp_path_factory):
    import numpy as np
    from PIL import Image, ImageOps
    out = tmp_path_factory.mktemp("videos")
    paths = {}
    for name in ("eileen", "grace"):
        dst = out / f"{name}.y4m"
        with Image.open(FACES / f"{name}.jpg") as src:
            frame = ImageOps.pad(src.convert("RGB"),(640,480)).convert("YCbCr")
        y,u,v = frame.split()
        planar = b"".join(np.asarray(ch).tobytes() for ch in (y,u.resize((320,240)),v.resize((320,240))))
        with dst.open("wb") as movie:
            movie.write(b"YUV4MPEG2 W640 H480 F10:1 Ip A1:1 C420jpeg\n")
            for _ in range(20): movie.write(b"FRAME\n"+planar)
        paths[name] = dst
    return paths


@pytest.fixture
def static_url():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT / "frontend" / "web"))
    handler.log_message = lambda *a, **k: None                      # sin ruido en la salida
    class AssetServer(http.server.ThreadingHTTPServer):
        request_queue_size = 64
    httpd = AssetServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}/"
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def served(tmp_path):
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    srv = AlertaWebServer(sv, port=0, https=False, cert_dir=tmp_path / "cert")
    url = srv.start()
    yield sv, url
    srv.stop()
    sv.close()


def launch(p, video=None):
    args = ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"]
    if video:
        args.append(f"--use-file-for-fake-video-capture={video}")
    try:
        return p.chromium.launch(args=args, executable_path=os.environ.get("ALERTASILENTE_TEST_BROWSER"))
    except Exception as exc:
        pytest.skip(f"Chromium no disponible: {exc}")


def new_page(browser, width=390, height=844):
    ctx = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1, permissions=["camera"])
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "401" not in m.text and "403" not in m.text
            and "Failed to load resource" not in m.text else None)
    return page, errors


GUIDED_JS = "[" + ",".join(["[0,0.55]"] * 24 + ["[-0.2,0.55]"] * 20 + ["[0.2,0.55]"] * 20 + ["[0,0.47]"] * 20 + ["[0,0.63]"] * 30) + "]"


def fix_turn(page):
    """El video falso es una foto: fija el giro de cabeza (los vectores siguen siendo reales).
    Si `window.__guided` está activo, simula el registro guiado: frente, derecha, izquierda, arriba y abajo."""
    page.evaluate("""async () => {
      const m = await import('./js/face.js'); const turn = %s, guided = %s; let i = 0; const orig = m.FaceEngine.prototype._observe;
      m.FaceEngine.prototype._observe = async function (s) {
        const r = await orig.call(this, s);
        if (window.__guided) { const [y, p] = guided[Math.min(window.__g++, guided.length - 1)]; r.yaw = y; r.pitch = p; }
        else r.yaw = turn[i++ %% turn.length];
        return r; };
    }""" % (TURN_JS, GUIDED_JS))


def enroll_guided(page):
    """Registro guiado de 100 muestras con la cámara falsa (la postura se simula, los vectores son reales).
    Comprueba que los pasos aparecen de uno en uno y que el recuadro sigue la cara."""
    page.wait_for_selector("#cam-start:not([disabled])", timeout=60000)
    page.wait_for_selector(".fc-stage .face-box:not([hidden])", timeout=30000)        # recuadro que sigue el rostro
    assert "óvalo" in page.inner_text("#g-text").lower()
    page.evaluate("window.__g = 0; window.__guided = true")   # la vista previa no consume la secuencia de posturas
    page.click("#cam-start")
    page.wait_for_selector("#g-step:has-text('Paso 1 de 5')", timeout=30000)
    assert page.locator("#g-dots li.now").count() == 1 and page.locator("#g-dots li:visible").count() == 1   # un paso a la vez
    page.wait_for_selector("#g-step:has-text('Paso 2 de 5')", timeout=90000)          # aparece el siguiente paso
    assert "derecha" in page.inner_text("#g-text").lower() and page.locator("#g-dots li.done").count() == 1
    assert page.locator("#g-dots li:visible").count() == 2 and page.locator("#cam-start:visible").count() == 0
    page.wait_for_selector("#face-status:has-text('registrado')", timeout=240000)
    page.evaluate("window.__guided = false")


def submit_auth(page, user=None, password=None, again=None):
    if user is not None:
        page.fill("#a-user", user)
    if password is not None:
        page.fill("#a-pass", password)
    if again is not None:
        page.fill("#a-pass2", again)
    page.click("form[data-form=auth] button[type=submit]")


def expect_error(page, text):
    page.wait_for_selector(f"#a-err:text-matches('{text}', 'i')", timeout=15000)


def go(page, view):
    """Navega como una persona: por la pestaña visible o, en el celular, por «Más»."""
    if page.locator(f'[data-action="nav"][data-view="{view}"]:visible').count() == 0:
        page.locator('[data-action="nav"][data-view="more"]:visible').first.click()
        page.wait_for_selector('body[data-view="more"]')
    page.locator(f'[data-action="nav"][data-view="{view}"]:visible').first.click()
    page.wait_for_selector(f'body[data-view="{view}"]')


def confirm_password(page, password=PW):
    page.wait_for_selector("#dlg[open] #f-pw")
    page.fill("#f-pw", password)
    page.click("#dlg-ok")


def no_overflow(page, where):
    over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    assert over <= 0, f"{where}: se desborda {over}px a 390 px de ancho"


def logout(page):
    go(page, "account")
    page.click('[data-action="logout"]')
    page.wait_for_selector("form[data-form=auth]")


# ---------------------------------------------------------------------------------------------- app instalada (local)
def test_installed_app_setup_register_login_admin_and_persistence(static_url):
    with pw.sync_playwright() as p:
        browser = launch(p)
        page, errors = new_page(browser)
        page.goto(static_url)
        page.wait_for_selector("form[data-form=auth][data-mode=setup]")           # primer uso: obliga a crear el administrador
        assert "administrador" in page.inner_text(".auth").lower() and page.locator("[data-action=auth-switch]").count() == 0
        submit_auth(page, "jefa", PW, "otra-distinta")
        expect_error(page, "no coinciden")
        submit_auth(page, "jefa", PW, PW)
        page.wait_for_selector(".listen")
        go(page, "account")
        assert "Administrador" in page.inner_text("#view")
        no_overflow(page, "cuenta")
        go(page, "admin")                                                          # el administrador ve su panel
        page.wait_for_selector(".user-item")
        no_overflow(page, "administración")
        # crea un usuario con contraseña temporal
        page.click('[data-action="adm-new"]')
        page.wait_for_selector("#dlg[open] #f-username")
        page.fill("#f-username", "ana"); page.fill("#f-password", "Temporal-clave-77")
        page.click("#dlg-ok")
        confirm_password(page)
        page.wait_for_selector('.user-item[data-user="ana"]')
        assert "Contraseña temporal" in page.inner_text('.user-item[data-user="ana"]')
        # la regla de registro se puede apagar
        page.locator("#p-allow_registration").evaluate("e => e.click()")
        confirm_password(page)
        page.wait_for_selector("#toasts :text('Regla actualizada')")
        logout(page)
        assert page.locator("[data-action=auth-switch]").count() == 0              # sin pestaña «Crear cuenta»

        # «se vuelve a abrir la aplicación»: recarga y la cuenta sigue en la base de datos del dispositivo
        page.reload()
        page.wait_for_selector("form[data-form=auth][data-mode=login]")
        submit_auth(page, "jefa", "mala")
        expect_error(page, "incorrectos")
        # ana entra con la temporal y debe elegir una nueva
        submit_auth(page, "ana", "Temporal-clave-77")
        page.wait_for_selector("form[data-form=auth][data-mode=change]")
        submit_auth(page, None, "Mi-propia-clave-55", "Mi-propia-clave-55")
        page.wait_for_selector(".listen")
        assert page.locator('[data-action="nav"][data-view="admin"]:visible').count() == 0      # una usuaria no ve Administración
        logout(page)
        submit_auth(page, "jefa", PW)
        page.wait_for_selector(".listen")
        go(page, "admin")
        page.wait_for_selector(".user-item")
        log = page.inner_text("table.log")
        assert "crear_cuenta_inicial" in log and "restablecer" not in log and PW not in page.content()
        # borrar todos los datos vuelve al primer uso
        go(page, "settings")
        page.click('[data-action="wipe"]')
        page.click("#dlg-ok")
        confirm_password(page)
        page.wait_for_selector("form[data-form=auth][data-mode=setup]")
        assert not errors, errors
        browser.close()


def test_installed_app_register_when_allowed(static_url):
    with pw.sync_playwright() as p:
        browser = launch(p)
        page, errors = new_page(browser)
        page.goto(static_url)
        page.wait_for_selector("form[data-form=auth][data-mode=setup]")
        submit_auth(page, "jefa", PW, PW)
        page.wait_for_selector(".listen")
        logout(page)
        page.click('[data-action="auth-switch"][data-to="register"]')
        page.wait_for_selector("form[data-form=auth][data-mode=register]")
        submit_auth(page, "luis", "123", "123")
        expect_error(page, "contraseña")
        submit_auth(page, "luis", "Clave-larga-77", "Clave-larga-77")
        page.wait_for_selector(".listen")
        go(page, "account")
        assert "Usuario" in page.inner_text("#view") and page.locator('[data-action="nav"][data-view="admin"]:visible').count() == 0
        assert not errors, errors
        browser.close()


def test_installed_app_face_enroll_login_and_wrong_face(static_url, videos):
    with pw.sync_playwright() as p:
        browser = launch(p, videos["eileen"])
        page, errors = new_page(browser)
        page.goto(static_url)
        page.wait_for_selector("form[data-form=auth][data-mode=setup]")
        submit_auth(page, "jefa", PW, PW)
        page.wait_for_selector(".listen")
        logout(page)
        page.click('[data-action="auth-switch"][data-to="register"]')
        submit_auth(page, "ana", PW, PW)
        page.wait_for_selector(".listen")
        fix_turn(page)
        go(page, "account")
        page.click('[data-action="face-enroll"]')                                  # pide consentimiento, contraseña y abre la cámara
        page.wait_for_selector("#dlg[open] #dlg-check")
        page.check("#dlg-check"); page.click("#dlg-ok")
        confirm_password(page)
        enroll_guided(page)
        assert not errors, errors
        logout(page)
        assert page.locator('[data-action="face-login"]').count() == 1
        no_overflow(page, "acceso con botón de rostro")
        page.click('[data-action="face-login"]')
        page.wait_for_selector("#cam-start:not([disabled])", timeout=60000)
        page.wait_for_selector(".face-box:visible", timeout=60000)
        page.click("#cam-start")
        page.wait_for_selector(".listen", timeout=90000)                           # entró solo con el rostro
        go(page, "account")
        assert "ana" in page.inner_text("#acc-name")
        browser.close()


def test_installed_app_wrong_face_is_rejected(static_url, videos, tmp_path):
    """Registra el rostro con una cámara (Eileen) y prueba entrar con otra (Grace) en el mismo perfil de navegador."""
    profile = tmp_path / "perfil"
    with pw.sync_playwright() as p:
        def session(video):
            args = ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", f"--use-file-for-fake-video-capture={video}"]
            try:
                ctx = p.chromium.launch_persistent_context(str(profile), executable_path=os.environ.get("ALERTASILENTE_TEST_BROWSER"), args=args, viewport={"width": 390, "height": 844}, permissions=["camera"])
            except Exception as exc:
                pytest.skip(f"Chromium no disponible: {exc}")
            return ctx, ctx.new_page()
        ctx, page = session(videos["eileen"])
        page.goto(static_url)
        page.wait_for_selector("form[data-form=auth][data-mode=setup]")
        submit_auth(page, "jefa", PW, PW)
        page.wait_for_selector(".listen")
        logout(page)
        page.click('[data-action="auth-switch"][data-to="register"]')
        submit_auth(page, "ana", PW, PW)
        page.wait_for_selector(".listen")
        fix_turn(page)
        go(page, "account")
        page.click('[data-action="face-enroll"]')
        page.wait_for_selector("#dlg[open] #dlg-check"); page.check("#dlg-check"); page.click("#dlg-ok")
        confirm_password(page)
        enroll_guided(page)
        ctx.close()
        ctx, page = session(videos["grace"])
        page.goto(static_url)
        page.wait_for_selector("form[data-form=auth][data-mode=login]")
        fix_turn(page)
        page.click('[data-action="face-login"]')
        page.wait_for_selector("#cam-start:not([disabled])", timeout=60000); page.click("#cam-start")
        page.wait_for_selector("#a-err:has-text('No se reconoció')", timeout=90000)
        assert page.locator(".listen").count() == 0
        ctx.close()


# ---------------------------------------------------------------------------------------------- navegador con el servidor de la PC
def test_server_mode_register_login_admin_panel_and_policies(served):
    sv, url = served
    with pw.sync_playwright() as p:
        browser = launch(p)
        page, errors = new_page(browser)
        page.goto(url)
        page.wait_for_selector("form[data-form=auth], .notice.warn")
        assert "se crea en la ventana de AlertaSilente de la computadora" in page.inner_text(".auth")      # no se crea el admin desde la red
        sv.accounts.register("jefa", PW)
        page.reload()
        page.wait_for_selector("[data-action=auth-switch][data-to=register]")
        page.click("[data-action=auth-switch][data-to=register]")
        submit_auth(page, "luis", "Clave-larga-77", "Clave-larga-77")
        page.wait_for_selector(".listen")
        assert sv.accounts.get("luis").role == "user"
        logout(page)
        submit_auth(page, "jefa", PW)
        page.wait_for_selector(".listen")
        go(page, "admin")
        page.wait_for_selector('.user-item[data-user="luis"]')
        no_overflow(page, "administración")
        page.click('.user-item[data-user="luis"] [data-action="adm-active"]')
        confirm_password(page)
        page.wait_for_selector('.user-item[data-user="luis"] .chip.live')
        assert not sv.accounts.get("luis").active
        page.click('.user-item[data-user="luis"] [data-action="adm-delete"]')
        page.click("#dlg-ok")
        confirm_password(page, "incorrecta")
        page.wait_for_selector("#adm-err:not(:empty)")
        assert sv.accounts.get("luis") is not None                                   # contraseña incorrecta: no se borró
        page.click('.user-item[data-user="luis"] [data-action="adm-delete"]')
        page.click("#dlg-ok")
        confirm_password(page)
        page.wait_for_selector('.user-item[data-user="luis"]', state="detached")
        assert sv.accounts.get("luis") is None
        assert not errors, errors
        browser.close()
