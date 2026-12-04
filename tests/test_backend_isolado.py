"""Comprueba la API al copiar solo backend/, sin depender del frontend en el servidor."""
import os
from pathlib import Path
import shutil
import subprocess
import sys


def test_api_works_with_backend_directory_only(tmp_path):
    source = Path(__file__).resolve().parents[1] / "backend" / "alertasilente"
    service = tmp_path / "service"
    shutil.copytree(source, service / "alertasilente", ignore=shutil.ignore_patterns("__pycache__"))
    env = os.environ.copy()
    env["PYTHONPATH"] = str(service)
    env["ALERTASILENTE_DATA_DIR"] = str(tmp_path / "data")
    program = '''
import json, urllib.request
from alertasilente.app import Services
from alertasilente.webserver import AlertaWebServer
sv = Services(simulate=True, console=False)
server = AlertaWebServer(sv, port=0, https=False)
try:
    server.start()
    with urllib.request.urlopen(server.url + "api/hello", timeout=5) as response:
        data = json.load(response)
    assert data["app"] == "AlertaSilente" and data["server"] is True
finally:
    server.stop()
    sv.close()
'''
    result = subprocess.run([sys.executable, "-c", program], cwd=tmp_path, env=env,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
