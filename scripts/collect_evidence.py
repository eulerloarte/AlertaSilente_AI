"""Ejecuta las verificaciones del proyecto y guarda la EVIDENCIA real en docs/evidencia/.

Cada archivo empieza con la fecha, el sistema, la versión de Python y el comando exacto, y contiene la salida
sin editar. Uso:  python scripts/collect_evidence.py
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "evidencia"
PY = sys.executable
ENV = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONIOENCODING": "utf-8"}

STEPS = [
    ("01_compileall.log", [PY, "-m", "compileall", "-q", "."], "Compilación de todo el código a bytecode"),
    ("02_pyflakes.log", [PY, "-m", "pyflakes", "backend/alertasilente", "frontend/desktop", "tests", "scripts", "backend/main.py"], "Análisis estático"),
    ("03_pytest_verbose.log", [PY, "-m", "pytest", "-v", "-p", "no:cacheprovider", "--durations=5",
                               f"--junitxml={OUT / 'pytest_junit.xml'}"], "Todas las pruebas, una por una"),
    ("04_cobertura.log", [PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--cov=alertasilente",
                          "--cov-report=term-missing"], "Cobertura de código"),
    ("05_demo_algoritmos.log", [PY, "backend/main.py", "demo-algoritmos"], "Demostración reproducible de A1-A10"),
    ("06_doctor.log", [PY, "backend/main.py", "doctor"], "Diagnóstico del entorno"),
    ("07_vectores_android.log", [PY, "scripts/make_golden_vectors.py", "--check"], "Vectores Python↔Kotlin al día"),
]
for n in range(1, 11):
    STEPS.append((f"algoritmo_A{n}.log", [PY, "backend/main.py", "demo-algoritmos", "--algoritmo", f"A{n}"], f"Demo A{n}"))

PER_ALGORITHM_TESTS = {
    "A1": "tests/test_a1_audio_validation.py", "A2": "tests/test_a2_features.py", "A3": "tests/test_a3_classifier.py",
    "A4": "tests/test_a4_threshold.py", "A5": "tests/test_a5_consensus.py", "A6": "tests/test_a6_priority_alerts.py",
    "A7": "tests/test_a7_cooldown.py", "A8": "tests/test_a8_custom_sounds.py",
    "A9": "tests/test_a9_segmentation_wer.py", "A10": "tests/test_a10_database.py",
}
for algo, path in PER_ALGORITHM_TESTS.items():
    STEPS.append((f"prueba_{algo}.log", [PY, "-m", "pytest", "-v", "-p", "no:cacheprovider", path], f"Pruebas de {algo}"))


def header(cmd, why):
    return (f"# {why}\n# Fecha: {datetime.now().isoformat(timespec='seconds')}\n# Sistema: {platform.platform()}\n"
            f"# Python: {sys.version.split()[0]}\n# Directorio: proyecto (raíz)\n# Comando: {' '.join(Path(c).name if c == PY else c for c in cmd)}\n"
            + "#" * 70 + "\n")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    kotlin = shutil.which("kotlinc")
    summary = []
    for name, cmd, why in STEPS:
        t0 = datetime.now()
        proc = subprocess.run(cmd, cwd=ROOT, env=ENV, capture_output=True, text=True, timeout=1800)
        out = proc.stdout + (("\n[stderr]\n" + proc.stderr) if proc.stderr.strip() else "")
        (OUT / name).write_text(header(cmd, why) + out + f"\n# Código de salida: {proc.returncode}\n", encoding="utf-8")
        summary.append((name, proc.returncode, (datetime.now() - t0).total_seconds()))
        print(f"{name:32} salida={proc.returncode} ({summary[-1][2]:.1f} s)", flush=True)
    freeze = subprocess.run([PY, "-m", "pip", "list", "--format=freeze"], capture_output=True, text=True).stdout
    wanted = ("numpy", "scipy", "soundfile", "ai-edge-litert", "PySide6", "pytest", "pytest-cov", "pyinstaller", "pyflakes")
    deps = "\n".join(l for l in freeze.splitlines() if l.split("==")[0] in wanted)
    (OUT / "00_entorno.txt").write_text(
        f"Fecha: {datetime.now().isoformat(timespec='seconds')}\nSistema: {platform.platform()}\n"
        f"Python: {sys.version}\nkotlinc: {kotlin or 'no instalado'}\n\nDependencias relevantes:\n{deps}\n", encoding="utf-8")
    failed = [s for s in summary if s[1] != 0]
    print("\nFallos:", failed or "ninguno")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
