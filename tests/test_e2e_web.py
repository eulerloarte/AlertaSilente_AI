"""Prueba de navegador (Chromium sin pantalla) de la app servida por `AlertaWebServer`.

Se omite sola si no hay Playwright/Chromium. Usa HTTP en localhost (cuenta como contexto seguro) y una pantalla de
celular de 390 px de ancho: inicio de sesión, que ninguna vista se desborde, que no haya errores de JavaScript,
los perfiles de lugar, la bienvenida, el modo anfitrión (ventana de la PC) y que una alerta de la PC llegue al celular."""
import os
import pytest

pw = pytest.importorskip("playwright.sync_api")

from alertasilente.app import Services  # noqa: E402
from alertasilente.webserver import AlertaWebServer  # noqa: E402

PASSWORD = "Hola_2026!"
VIEWS = ("captions", "rooms", "places", "more", "devices", "history", "settings", "account", "home")


@pytest.fixture
def served(tmp_path):
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    sv.accounts.create("dylan", PASSWORD)
    srv = AlertaWebServer(sv, port=0, https=False, cert_dir=tmp_path / "cert")
    url = srv.start()
    yield sv, url
    srv.stop()
    sv.close()


@pytest.fixture
def browser():
    with pw.sync_playwright() as p:
        try:
            b = p.chromium.launch(executable_path=os.environ.get("ALERTASILENTE_TEST_BROWSER"))
        except Exception as exc:                   # Chromium no instalado
            pytest.skip(f"Chromium no disponible: {exc}")
        yield b
        b.close()


def _page(browser, width=390, height=844):
    ctx = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "401" not in m.text else None)   # el 401 es la contraseña incorrecta de la prueba
    return page, errors


def login(page, url, user="dylan", password=PASSWORD):
    page.goto(url)
    page.wait_for_selector("form[data-form=auth]")
    page.fill("#a-user", user)
    page.fill("#a-pass", password)
    page.click("button[type=submit]")
    page.wait_for_selector(".listen")


def go(page, view):
    if page.locator(f'[data-action="nav"][data-view="{view}"]:visible').count() == 0:
        page.locator('[data-action="nav"][data-view="more"]:visible').first.click()
        page.wait_for_selector('body[data-view="more"]')
    page.locator(f'[data-action="nav"][data-view="{view}"]:visible').first.click()
    page.wait_for_selector(f'body[data-view="{view}"]')


def overflow(page):
    return page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")


def test_captions_preserve_answer_and_release_recognizer_when_leaving(served, browser):
    _, url = served
    page, errors = _page(browser)
    page.add_init_script("""window.SpeechRecognition = class {
        start() { window.recognizer = this; this.onstart?.(); }
        abort() { this.aborted = true; this.onend?.(); }
        say(text) { this.onresult({resultIndex: 0,
          results: [Object.assign([{transcript: text}], {isFinal: true})]}); }
    };""")
    try:
        login(page, url)
        go(page, 'captions')
        page.locator('#say-text').fill('Mi respuesta sin enviar')
        page.get_by_role('button', name='Iniciar', exact=True).click()
        page.evaluate("window.recognizer.say('Primera frase')")
        original = page.get_by_text('Primera frase', exact=False).element_handle()
        page.locator('#return-live').click()
        page.evaluate("window.recognizer.say('Segunda frase')")
        assert page.get_by_text('Segunda frase', exact=False).count() == 0
        page.locator('#return-live').click()
        page.get_by_text('Segunda frase', exact=False).wait_for()
        assert original.evaluate('(line) => line.isConnected')
        page.evaluate("window.recognizer.onerror({error: 'network'})")
        assert page.locator('#say-text').input_value() == 'Mi respuesta sin enviar'
        assert 'conexión' in page.locator('#caption-status').inner_text()
        page.get_by_role('button', name='Iniciar', exact=True).click()
        go(page, 'home')
        assert page.evaluate('window.recognizer.aborted')
        go(page, 'captions')
        assert page.locator('#say-text').input_value() == 'Mi respuesta sin enviar'
        page.get_by_role('button', name='Mostrar en pantalla').click()
        assert 'Mi respuesta sin enviar' in page.locator('#cap-box').inner_text()
        assert not errors, errors
    finally:
        page.context.close()


def test_login_navigation_no_overflow_and_pc_alert_reaches_phone(served, browser):
    sv, url = served
    page, errors = _page(browser)
    page.goto(url)
    page.wait_for_selector("form[data-form=auth]")
    page.fill("#a-user", "dylan")
    page.fill("#a-pass", "clave-incorrecta")
    page.click("button[type=submit]")
    page.wait_for_selector("#a-err:not(:empty)")
    assert "incorrectos" in page.inner_text("#a-err")
    page.fill("#a-pass", PASSWORD)
    page.click("button[type=submit]")
    page.wait_for_selector(".listen")
    assert overflow(page) <= 0, "inicio se desborda a 390 px"
    # cinco pestañas grandes abajo: Inicio, Conversar, Salas, Turnos, Más
    labels = page.locator("nav.tabbar .tab").all_inner_texts()
    assert [t.strip() for t in labels] == ["Inicio", "Conversar", "Salas", "Turnos", "Más"]
    for view in VIEWS:
        go(page, view)
        page.wait_for_timeout(120)
        assert overflow(page) <= 0, f"la vista {view} se desborda {overflow(page)}px a 390 px de ancho"
    # en «Dispositivos» del celular no se piden direcciones IP: se escanea el QR de la PC
    go(page, "devices")
    assert "192.168" not in page.inner_text("#view") and page.locator('[data-action="device-test"]').count() == 1
    # una alerta que nace en la PC aparece en el celular por el canal SSE
    sv.simulate_event("baby_cry")
    page.wait_for_selector("#overlay.show", timeout=10000)
    assert "bebé" in page.inner_text("#overlay h2").lower()
    page.click('[data-action="alert-feedback"][data-value="Incorrecto"]')
    assert not errors, errors


def test_presets_quest_and_onboarding(served, browser):
    _, url = served
    page, errors = _page(browser)
    login(page, url)
    # el celular ya quedó conectado a la PC (canal SSE abierto): ese paso se marca solo
    page.wait_for_selector('.quest-ring b:text-is("1/5")')
    page.click('[data-action="sim"][data-key="doorbell"]')
    page.wait_for_selector("#overlay.show")
    page.click('[data-action="dismiss"]')
    assert "2/5" in page.inner_text(".quest")
    go(page, "settings")
    page.click('[data-action="preset"][data-p="noche"]')
    disabled = page.evaluate("Object.keys(localStorage).filter(k => k.startsWith('as.user.') && k.endsWith('as.settings.v1')).map(k => JSON.parse(localStorage[k]).disabled)[0]")
    assert "doorbell" not in disabled and "water" in disabled and "fire_alarm" not in disabled
    assert page.locator('.tile.on[data-p="noche"]').count() == 1
    page.click('[data-action="sens"][data-v="0.25"]')
    go(page, "home")
    assert "3/5" in page.inner_text(".quest")
    # en «De noche» las categorías apagadas no aparecen entre las pruebas
    assert page.locator('[data-action="sim"][data-key="water"]').count() == 0
    # la bienvenida se puede volver a ver; elige un perfil y prueba el aviso
    go(page, "account")
    page.click('[data-action="onboarding"]')
    page.click('[data-action="onb-next"]')
    page.click('[data-action="onb-preset"][data-p="calle"]')
    page.click('[data-action="onb-test"]')
    page.wait_for_selector("#overlay.show")
    page.click('[data-action="dismiss"]')
    page.click('[data-action="onb-skip"]')
    assert not page.locator("#onboard.show").count()
    assert not errors, errors


def test_desktop_width_uses_sidebar_and_mobile_uses_tabbar(served, browser):
    _, url = served
    for width, expect_sidebar in ((1280, True), (390, False)):
        page, errors = _page(browser, width, 800)
        login(page, url)
        assert page.locator("aside.rail").is_visible() == expect_sidebar
        assert page.locator("nav.tabbar").is_visible() == (not expect_sidebar)
        assert not errors, errors
        page.context.close()


def test_host_window_uses_pc_microphone_and_shows_phone_qr(tmp_path, browser):
    """La ventana de escritorio es la misma app con «modo anfitrión»: crea la primera cuenta, escucha con el
    micrófono de la PC (aquí simulado), recibe sus alertas y muestra el QR para conectar teléfonos."""
    sv = Services(db_path=tmp_path / "h.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    srv = AlertaWebServer(sv, port=0, https=False, cert_dir=tmp_path / "cert", host_mode=True)
    url = srv.start()
    try:
        page, errors = _page(browser, 1280, 860)
        page.goto(url)
        page.wait_for_selector("form[data-form=auth][data-mode=setup]")       # primera cuenta desde la PC
        page.fill("#a-user", "admin")
        page.fill("#a-pass", PASSWORD)
        if page.locator("#a-pass2").count():
            page.fill("#a-pass2", PASSWORD)
        page.click("form[data-form=auth] button[type=submit]")
        page.wait_for_selector(".listen")
        assert page.locator('aside.rail [data-view="sounds"]').count() == 1      # «Mis sonidos» solo en la PC
        page.click('[data-action="sim"][data-key="knock"]')                      # la simulación ocurre en la PC
        page.wait_for_selector("#overlay.show", timeout=10000)
        assert "puerta" in page.inner_text("#overlay h2").lower()
        page.click('[data-action="dismiss"]')
        page.locator('aside.rail [data-view="devices"]').click()
        page.wait_for_selector("#lan-toggle")
        page.locator("#lan-toggle").check(force=True)
        page.wait_for_selector(".qr-box img", timeout=20000)
        assert srv.lan_server is not None and "https://" in page.inner_text("#view")
        page.locator('aside.rail [data-view="history"]').click()
        page.wait_for_selector("#view .item", timeout=10000)
        assert "golpes" in page.inner_text("#view").lower() or "puerta" in page.inner_text("#view").lower()
        assert not errors, errors
    finally:
        srv.stop()
        sv.close()


def test_edicion4_dark_mode_button_history_backup_and_learning(served, browser):
    """Modo oscuro visible desde el acceso, respaldo del historial sin audio, importación y «Falsa alarma» que aprende."""
    sv, url = served
    page, errors = _page(browser)
    page.goto(url)
    page.wait_for_selector("form[data-form=auth]")
    btn = page.locator(".auth-tools .theme-btn")
    assert btn.is_visible()
    before = page.evaluate("document.documentElement.dataset.theme")
    btn.click()
    after = page.evaluate("document.documentElement.dataset.theme")
    assert after in ("dark", "light") and after != before or after == "dark"
    page.fill("#a-user", "dylan"); page.fill("#a-pass", PASSWORD); page.click("button[type=submit]")
    page.wait_for_selector(".listen")
    assert page.locator("header.topbar .theme-btn").is_visible()
    # «Falsa alarma» en dos avisos que oyó la PC: la PC sube el umbral de esos sonidos (A14)
    for key in ("dog_bark", "knock"):
        sv.simulate_event(key)
        page.wait_for_selector("#overlay.show [data-action='alert-feedback']", timeout=10000)
        with page.expect_response(lambda response: response.url.endswith('/api/feedback')
                                  and response.request.method == 'POST' and response.request.post_data_json['key'] == key) as saved:
            page.click('[data-action="alert-feedback"][data-value="Incorrecto"]')
        assert saved.value.ok
        page.wait_for_selector(".toast:has-text('más segura')", timeout=10000)
    assert sv.settings.threshold_offsets == {"dog_bark": 0.03, "knock": 0.03}
    go(page, "settings")
    assert page.locator(".learn-list, #adaptive-toggle").count() >= 1 and page.locator("#ambient-toggle").count() == 1
    # respaldo JSON: sin audio, con las correcciones; se puede volver a importar sin duplicar
    go(page, "history")
    with page.expect_download() as dl:
        page.click('[data-action="export"][data-fmt="json"]')
    import json
    data = json.loads(open(dl.value.path(), encoding="utf-8").read())
    assert data["formato"] == "alertasilente-historial" and len(data["correcciones"]) == 2
    assert all(set(e) <= {"ts", "key", "title", "priority", "confidence", "source", "latency_ms", "repeats"} for e in data["eventos"])
    page.set_input_files("#import-file", dl.value.path())
    page.wait_for_selector(".toast:has-text('Importado')")
    assert "repetidos" in page.inner_text("#toasts")
    assert not errors, errors
