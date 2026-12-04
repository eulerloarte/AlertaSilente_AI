"""La interfaz distingue las cuentas locales cuando no hay persistencia compartida."""
import os
import shutil
import socket
import subprocess
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from api.index import handler


def test_browser_shows_local_only_warning_and_can_create_local_account():
    playwright = pytest.importorskip("playwright.sync_api")
    node = shutil.which("node")
    if not node:
        pytest.skip("node no está instalado")
    root = Path(__file__).resolve().parents[1]
    api = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=api.serve_forever, daemon=True)
    thread.start()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = os.environ.copy()
    env["PORT"] = str(port)
    env["ALERTASILENTE_DEV_API_PORT"] = str(api.server_port)
    proc = subprocess.Popen([node, str(root / "scripts" / "serve_frontend.mjs")], cwd=root, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        with playwright.sync_playwright() as p:
            try:
                browser = p.chromium.launch(executable_path=os.environ.get("ALERTASILENTE_TEST_BROWSER"),
                                            headless=True, args=["--no-sandbox"])
            except Exception as exc:
                pytest.skip(f"Chromium no disponible: {exc}")
            try:
                page = browser.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                for _ in range(100):
                    if proc.poll() is not None:
                        pytest.fail(proc.stderr.read())
                    try:
                        page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded", timeout=1000)
                        break
                    except Exception:
                        time.sleep(0.1)
                warning = page.get_by_text("La conexión compartida no está disponible", exact=False)
                warning.wait_for(state="visible", timeout=10000)
                page.locator("#a-user").fill("prueba_local")
                page.locator("#a-pass").fill("Clave_segura_2026!")
                page.locator("#a-pass2").fill("Clave_segura_2026!")
                page.get_by_role("button", name="Crear cuenta de administrador").click()
                page.locator("#view").wait_for(state="visible", timeout=10000)
                assert page.get_by_text("Los datos se guardan solo en este dispositivo", exact=False).is_visible()
                assert not errors
            finally:
                browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        if proc.stderr:
            proc.stderr.close()
        api.shutdown()
        api.server_close()
        thread.join(timeout=2)
