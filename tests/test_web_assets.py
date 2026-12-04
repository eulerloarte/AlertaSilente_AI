"""Comprobaciones estáticas de la app web/móvil y de la regla «sin emojis, solo iconos»."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "frontend" / "web"
# emojis y símbolos decorativos (formas geométricas, dingbats, pictogramas); las flechas de texto no cuentan
EMOJI = re.compile("[\U0001F000-\U0001FFFF\u2600-\u27BF\u2B00-\u2BFF\u25A0-\u25FF\uFE0F]")


def test_every_rule_icon_exists_and_is_a_name_not_an_emoji():
    from alertasilente.config import DEFAULT_RULES
    from alertasilente.icons import ICONS, has_icon, svg_markup
    for rule in DEFAULT_RULES.values():
        assert has_icon(rule.icon), f"{rule.key}: falta el icono {rule.icon!r}"
        assert rule.icon.isascii() and not EMOJI.search(rule.icon)
        assert "<svg" in svg_markup(rule.icon, "#000000", 24)
    assert len(ICONS) >= 40


def test_no_emojis_in_source_files():
    """Python, JS, CSS y HTML de la aplicación (no los documentos) no usan emojis ni símbolos decorativos."""
    files = list((ROOT / "backend" / "alertasilente").rglob("*.py")) + [ROOT / "backend" / "main.py", ROOT / "herramientas" / "instalar.py"] + list((ROOT / "frontend" / "desktop").rglob("*.py"))
    files += [p for p in WEB.rglob("*") if p.suffix in (".js", ".css", ".html", ".webmanifest")
              and "vendor" not in p.parts]
    offenders = {}
    for path in files:
        hits = sorted(set(EMOJI.findall(path.read_text(encoding="utf-8"))))
        if hits:
            offenders[str(path.relative_to(ROOT))] = hits
    assert not offenders, offenders


def test_generated_web_files_are_up_to_date():
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_web_assets.py"), "--check"],
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr


def test_manifest_is_installable():
    m = json.loads((WEB / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert m["display"] in ("standalone", "fullscreen") and m["lang"].startswith("es")
    assert m["start_url"] and m["name"] and m["short_name"]
    sizes = {i["sizes"]: i for i in m["icons"]}
    assert "192x192" in sizes and "512x512" in sizes
    assert any("maskable" in i.get("purpose", "") for i in m["icons"])
    for icon in m["icons"]:
        assert (WEB / icon["src"].lstrip("./")).is_file(), icon["src"]


def test_index_is_mobile_ready_and_files_referenced_exist():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert 'name="viewport"' in html and "width=device-width" in html and "viewport-fit=cover" in html
    assert 'rel="manifest"' in html and "apple-touch-icon" in html and 'name="theme-color"' in html
    assert 'lang="es"' in html
    for ref in re.findall(r'(?:src|href)="(?!https?:|#|data:)([^"]+)"', html):
        assert (WEB / ref.split("?")[0]).is_file(), ref


def test_service_worker_precaches_only_existing_files():
    sw = (WEB / "sw.js").read_text(encoding="utf-8")
    lists = re.findall(r"const (?:SHELL|HEAVY) = \[(.*?)\];", sw, re.S)
    listed = [ref for block in lists for ref in re.findall(r"'([^']+)'", block)]
    assert len(lists) == 2 and len(listed) >= 15, "el service worker debe listar la cáscara y los archivos pesados"
    for ref in listed:
        assert (WEB / ("index.html" if ref == "./" else ref)).exists(), ref


def test_javascript_modules_parse():
    import shutil
    node = shutil.which("node")
    if not node:
        pytest.skip("node no está instalado")
    for path in sorted((WEB / "js").glob("*.js")) + [WEB / "sw.js"]:
        if path.name in ("sw.js",):
            res = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
        else:
            res = subprocess.run([node, "--input-type=module", "--check"], input=path.read_text(encoding="utf-8"),
                                 capture_output=True, text=True)
        assert res.returncode == 0, f"{path.name}: {res.stderr[:300]}"


def test_javascript_unit_tests_pass():
    import shutil
    node = shutil.which("node")
    if not node:
        pytest.skip("node no está instalado")
    tests = sorted(str(p) for p in (ROOT / "tests" / "web").glob("*.test.mjs"))
    res = subprocess.run([node, "--test", *tests], capture_output=True, text=True, cwd=ROOT)
    assert res.returncode == 0, res.stdout[-1500:] + res.stderr[-500:]


def test_frontend_uses_no_fixed_localhost_or_websocket_endpoints():
    pattern = re.compile(r"localhost|127\.0\.0\.1|wss?://|new\s+WebSocket\s*\(", re.I)
    for path in (WEB / "js").glob("*.js"):
        assert not pattern.search(path.read_text(encoding="utf-8")), path.name
