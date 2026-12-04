"""Edición 4 · contraste WCAG de los colores de la interfaz en los temas claro, oscuro y alto contraste.

Lee las variables de web/css/app.css y comprueba los pares texto/fondo que usa la app. Texto normal ≥ 4,5:1;
elementos grandes o en negrita (botones, insignias, barras) ≥ 3:1 (WCAG 2.1, criterios 1.4.3 y 1.4.11)."""
import re
from pathlib import Path

import pytest

CSS = (Path(__file__).resolve().parents[1] / "frontend" / "web" / "css" / "app.css").read_text(encoding="utf-8")


def _vars(selector_regex: str) -> dict:
    out = {}
    for block in re.findall(selector_regex + r"\s*\{([^}]*)\}", CSS):
        out.update(dict(re.findall(r"--([\w-]+):\s*(#[0-9A-Fa-f]{3,6})", block)))
    return out


def theme(name: str) -> dict:
    base = _vars(r"(?m)^:root")
    if name == "dark":
        base.update(_vars(r':root\[data-theme="dark"\]'))
    if name == "high":
        base.update(_vars(r':root\[data-contrast="high"\]'))
    return base


def lum(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    def ch(v):
        v = int(v, 16) / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(h[i:i + 2]) for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a: str, b: str) -> float:
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


TEXT_PAIRS = [("ink", "bg"), ("ink", "surface"), ("ink", "surface-2"), ("ink-2", "surface"), ("ink-2", "bg"),
              ("brand-ink", "brand"), ("brand-strong", "brand-soft"), ("ok", "ok-soft"), ("danger", "danger-soft"),
              ("danger", "surface"), ("amber", "amber-soft"), ("blue", "blue-soft"), ("purple", "purple-soft"),
              ("ok", "surface"), ("blue", "surface")]
LARGE_PAIRS = [("brand", "surface"), ("p1", "surface"), ("p2", "surface"), ("p3", "surface"), ("p4", "surface"),
               ("amber", "surface-2"), ("amber", "surface"), ("ok", "surface-2"), ("brand", "surface-2")]


@pytest.mark.parametrize("name", ["light", "dark", "high"])
def test_text_contrast_is_at_least_4_5(name):
    t = theme(name)
    bad = [(a, b, round(ratio(t[a], t[b]), 2)) for a, b in TEXT_PAIRS if a in t and b in t and ratio(t[a], t[b]) < 4.5]
    assert not bad, f"tema {name}: pares por debajo de 4,5:1 -> {bad}"


@pytest.mark.parametrize("name", ["light", "dark", "high"])
def test_large_elements_contrast_is_at_least_3(name):
    t = theme(name)
    bad = [(a, b, round(ratio(t[a], t[b]), 2)) for a, b in LARGE_PAIRS if a in t and b in t and ratio(t[a], t[b]) < 3]
    assert not bad, f"tema {name}: elementos grandes por debajo de 3:1 -> {bad}"


def test_auto_dark_block_matches_explicit_dark():
    """El modo «automático» con el sistema en oscuro debe verse igual que el modo oscuro elegido a mano."""
    auto = {}
    for block in re.findall(r'@media \(prefers-color-scheme: dark\)\s*\{\s*:root\[data-theme="auto"\]\s*\{([^}]*)\}', CSS):
        auto.update(dict(re.findall(r"--([\w-]+):\s*(#[0-9A-Fa-f]{3,6})", block)))
    dark = _vars(r':root\[data-theme="dark"\]')
    assert {k: v for k, v in auto.items()} == {k: dark[k] for k in auto}, "auto-oscuro y oscuro difieren"
    assert set(dark) <= set(auto), f"faltan en auto-oscuro: {sorted(set(dark) - set(auto))}"
