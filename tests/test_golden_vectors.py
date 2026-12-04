"""Paridad Python <-> Kotlin: los vectores de referencia están al día y (si hay kotlinc) Kotlin coincide."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_golden_file_is_up_to_date_with_python_engine():
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "make_golden_vectors.py"), "--check"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_golden_file_covers_every_rule_and_many_steps():
    text = (ROOT / "frontend" / "android" / "golden" / "engine_golden.txt").read_text(encoding="utf-8")
    from alertasilente.config import DEFAULT_RULES
    for key in DEFAULT_RULES:
        assert f"RULE {key}|" in text and f"{key}@" in text, f"el escenario no ejercita {key}"
    assert text.count("\nSTEP ") > 500 and text.count("\nCASE ") >= 60


@pytest.mark.skipif(shutil.which("kotlinc") is None, reason="kotlinc no está instalado")
def test_kotlin_engine_matches_python(tmp_path):
    jar = tmp_path / "golden.jar"
    src = ROOT / "frontend" / "android" / "app" / "src"
    subprocess.run(["kotlinc", str(src / "main/java/com/alertasilente/app/AlertLogic.kt"),
                    str(src / "test/kotlin/com/alertasilente/app/GoldenTest.kt"), "-include-runtime", "-d", str(jar)],
                   check=True, capture_output=True, timeout=600)
    r = subprocess.run(["java", "-jar", str(jar), str(ROOT / "frontend" / "android" / "golden" / "engine_golden.txt")],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and "OK:" in r.stdout, r.stdout
