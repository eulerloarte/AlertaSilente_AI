"""Ventana de escritorio: el servidor anfitrión local sirve la misma interfaz que el teléfono."""
import json
import threading
import urllib.request

import pytest

from alertasilente.app import Services
from alertasilente.gui import desktop


@pytest.fixture
def sv(tmp_path):
    s = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    yield s
    s.close()


def get(url):
    with urllib.request.urlopen(url, timeout=5) as r:
        return r.status, r.read().decode("utf-8", "replace")


def test_local_server_is_loopback_host_mode(sv):
    server = desktop.start_local_server(sv, port=0)
    try:
        assert server.host == "127.0.0.1" and server.host_mode and not server.https
        status, html = get(server.url)
        assert status == 200 and "js/app.js" in html
        status, body = get(server.url + "api/hello")
        hello = json.loads(body)
        assert hello["host"] is True and hello["setup"] is True       # la primera cuenta se crea en la ventana de la PC
        status, body = get(server.url + "js/kit.js")
        assert "export async function scanQR" in body
    finally:
        server.stop()


def test_port_in_use_falls_back_to_free_port(sv):
    first = desktop.start_local_server(sv, port=0)
    try:
        second = desktop.start_local_server(sv, port=first.actual_port)
        try:
            assert second.actual_port != first.actual_port
        finally:
            second.stop()
    finally:
        first.stop()


def test_without_webengine_opens_browser(monkeypatch, tmp_path):
    opened, stop = [], threading.Event()
    monkeypatch.setattr(desktop, "webengine_available", lambda: False)
    monkeypatch.setattr(desktop, "_wait", lambda: stop.wait(0.2))

    class FakeServices(Services):
        def __init__(self, simulate=False, console=False):
            super().__init__(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    monkeypatch.setattr("alertasilente.app.Services", FakeServices)
    desktop.run_desktop(simulate=True, port=0, open_browser=opened.append)
    assert opened and opened[0].startswith("http://localhost:")


def test_main_gui_dispatches_to_desktop(monkeypatch):
    import main
    calls = []
    monkeypatch.setattr(desktop, "run_desktop", lambda simulate, port: calls.append((simulate, port)))
    args = main.build_parser().parse_args(["gui", "--simulate"]) if hasattr(main, "build_parser") else None
    if args is None:
        pytest.skip("main.py sin build_parser")
    main.cmd_gui(args)
    assert calls == [(True, 8767)]


def test_webengine_window_loads_the_same_app(sv, monkeypatch):
    """La ventana real (QWebEngineView, sin pantalla) carga la app y muestra la creación de la primera cuenta."""
    if not desktop.webengine_available():
        pytest.skip("QtWebEngine no disponible")
    monkeypatch.setenv("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
    import time
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    server = desktop.start_local_server(sv, port=0)
    win = desktop._build_window(server.url)
    try:
        win.show()
        page, found = win._keep[1], {}
        end = time.time() + 25
        while time.time() < end and found.get("mode") != "setup":
            page.runJavaScript("document.querySelector('form[data-form=auth]')?.dataset.mode || ''", 0,
                               lambda r: found.__setitem__("mode", r))
            for _ in range(20):
                app.processEvents()
                time.sleep(0.025)
        assert found.get("mode") == "setup"
    finally:
        win.close()
        desktop.release_window(win)
        server.stop()
