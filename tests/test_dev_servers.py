"""Comprueba frontend y API con procesos locales independientes y una sola URL de navegador."""
import json
import os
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

from api.index import handler


def test_separate_frontend_proxies_http_and_sse_to_api():
    node = shutil.which("node")
    if not node:
        pytest.skip("node no está instalado")
    api = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=api.serve_forever, daemon=True)
    thread.start()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = os.environ.copy()
    env["PORT"] = str(port)
    env["ALERTASILENTE_DEV_API_PORT"] = str(api.server_port)
    env["ALERTASILENTE_OPEN_BROWSER"] = "0"
    root = Path(__file__).resolve().parents[1]
    command = [node, str(root / "scripts" / "serve_frontend.mjs")]
    proc = subprocess.Popen(command, cwd=root, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            if proc.poll() is not None:
                pytest.fail(proc.stderr.read())
            try:
                with urllib.request.urlopen(base + "/", timeout=1) as response:
                    assert b"AlertaSilente" in response.read()
                break
            except (OSError, urllib.error.URLError):
                time.sleep(0.1)
        else:
            pytest.fail("El frontend no se inició")
        again = subprocess.run(command, cwd=root, env=env, capture_output=True, encoding="utf-8", timeout=6)
        assert again.returncode == 0 and "ya está abierto" in again.stdout

        # El mismo puerto no se debe reutilizar con un proxy configurado hacia otra API.
        other_api = "65535" if api.server_port != 65535 else "65534"
        different = subprocess.run(command, cwd=root, env={**env, "ALERTASILENTE_DEV_API_PORT": other_api},
                                   capture_output=True, encoding="utf-8", timeout=6)
        assert different.returncode == 1 and f"El puerto {port} está ocupado" in different.stderr
        with urllib.request.urlopen(base + "/api/health", timeout=5) as response:
            assert json.load(response)["runtime"] == "serverless"
        data = json.dumps({"reference": "hola mundo", "hypothesis": "hola"}).encode()
        request = urllib.request.Request(base + "/api/algorithms/wer", data=data,
                                        headers={"Content-Type": "application/json", "Accept": "text/event-stream"})
        with urllib.request.urlopen(request, timeout=5) as response:
            body = response.read()
            assert response.headers["Content-Type"].startswith("text/event-stream")
            assert b"event: progress" in body and b"event: result" in body
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        if proc.stderr:
            proc.stderr.close()
        api.shutdown()
        api.server_close()
        thread.join(timeout=2)


def test_frontend_reports_a_port_occupied_by_another_service():
    node = shutil.which("node")
    if not node:
        pytest.skip("node no está instalado")
    root = Path(__file__).resolve().parents[1]
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as other:
        worker = threading.Thread(target=other.serve_forever, daemon=True)
        worker.start()
        try:
            env = {**os.environ, "PORT": str(other.server_port), "ALERTASILENTE_OPEN_BROWSER": "0"}
            run = subprocess.run([node, str(root / "scripts" / "serve_frontend.mjs")], cwd=root, env=env,
                                 capture_output=True, encoding="utf-8", timeout=6)
            assert run.returncode == 1
            assert f"El puerto {other.server_port} está ocupado" in run.stderr
            assert "Unhandled" not in run.stderr
        finally:
            other.shutdown()
            worker.join(timeout=2)
