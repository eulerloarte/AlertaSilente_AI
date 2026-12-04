"""El empaquetado móvil no incluye configuración privada ni archivos de Vercel."""
import shutil
import subprocess
from pathlib import Path

import pytest


def test_prepare_web_omits_local_environment_and_vercel_config(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node no está instalado")
    root = Path(__file__).resolve().parents[1]
    web = tmp_path / "frontend" / "web"
    script_dir = tmp_path / "frontend" / "movil" / "scripts"
    web.mkdir(parents=True)
    script_dir.mkdir(parents=True)
    (web / "index.html").write_text("<html>app</html>", encoding="utf-8")
    for name in (".env.local", ".env.example", "vercel.mjs", "sw.js", "manifest.webmanifest"):
        (web / name).write_text("solo configuración", encoding="utf-8")
    script = script_dir / "prepare-web.mjs"
    shutil.copy2(root / "frontend" / "movil" / "scripts" / script.name, script)
    result = subprocess.run([node, str(script)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    output = script_dir.parent / "www"
    assert (output / "index.html").is_file()
    assert not any((output / name).exists() for name in
                   (".env.local", ".env.example", "vercel.mjs", "sw.js", "manifest.webmanifest"))
