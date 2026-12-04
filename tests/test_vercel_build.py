"""El build estático no incluye configuración privada ni sobrescribe carpetas ajenas."""
import shutil
import subprocess
from pathlib import Path

import pytest


def test_frontend_build_excludes_secrets_and_checks_existing_output(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node no está instalado")
    root = Path(__file__).resolve().parents[1]
    source = tmp_path / "frontend" / "web"
    scripts = tmp_path / "scripts"
    source.mkdir(parents=True)
    scripts.mkdir()
    (source / "index.html").write_text("<html>app</html>", encoding="utf-8")
    for name in (".env.local", ".env.example", "vercel.mjs"):
        (source / name).write_text("privado", encoding="utf-8")
    script = scripts / "build_frontend.mjs"
    shutil.copy2(root / "scripts" / script.name, script)
    result = subprocess.run([node, str(script)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    output = tmp_path / "dist"
    assert (output / "index.html").is_file()
    assert not any((output / name).exists() for name in (".env.local", ".env.example", "vercel.mjs"))
    (output / ".alertasilente-build").unlink()
    result = subprocess.run([node, str(script)], capture_output=True, text=True)
    assert result.returncode != 0 and (output / "index.html").exists()
