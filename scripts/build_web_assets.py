"""Genera los archivos de la app web/móvil que salen del código de Python (una sola fuente de verdad).

  web/js/icons.js          iconos (alertasilente/icons.py)
  web/data/rules.json      reglas de alerta (alertasilente/config.py)
  web/data/classes.json    nombres de las 521 clases de YAMNet
  web/img/*.png, favicon   logotipo de la app (se dibuja aquí, sin imágenes externas)
  web/model/yamnet.tflite  copia del modelo incluido en models/
  web/model/face/*.onnx    copia de los modelos de rostro (models/face)

Uso:  python scripts/build_web_assets.py [--check]
--check no escribe nada: sale con error si algún archivo generado está desactualizado.
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from alertasilente.config import DEFAULT_RULES, RIVAL_RATIO, RULES_VERSION, VIBRATION_BY_PRIORITY  # noqa: E402
from alertasilente.icons import ICONS  # noqa: E402

WEB = ROOT / "frontend" / "web"
BRAND = "#0B5563"          # azul petróleo de la marca
BRAND_DARK = "#083D47"


def icons_js() -> str:
    body = ",\n".join(f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in ICONS.items())
    return ("// GENERADO por scripts/build_web_assets.py desde alertasilente/icons.py. No editar a mano.\n"
            f"export const ICONS = {{\n{body}\n}};\n"
            "export function icon(name, size = 24, extra = '') {\n"
            "  const inner = ICONS[name] || ICONS.bell;\n"
            "  const fill = (name === 'play' || name === 'record') ? 'currentColor' : 'none';\n"
            "  return `<svg class=\"ico ${extra}\" width=\"${size}\" height=\"${size}\" viewBox=\"0 0 24 24\" fill=\"${fill}\" "
            "stroke=\"currentColor\" stroke-width=\"1.8\" stroke-linecap=\"round\" stroke-linejoin=\"round\" "
            "aria-hidden=\"true\" focusable=\"false\">${inner}</svg>`;\n"
            "}\n")


def rules_json() -> str:
    rules = []
    for r in DEFAULT_RULES.values():
        rules.append({"key": r.key, "label": r.label_es, "message": r.message_es, "patterns": list(r.patterns),
                      "priority": int(r.priority), "minConfidence": r.min_confidence, "cooldown": float(r.cooldown_s),
                      "color": r.color, "icon": r.icon, "confirmWindows": r.confirm_windows,
                      "rivals": list(r.rivals), "defaultOn": r.default_on})
    vib = {str(int(k)): list(v) for k, v in VIBRATION_BY_PRIORITY.items()}
    return json.dumps({"rules": rules, "vibration": vib, "rivalRatio": RIVAL_RATIO, "rulesVersion": RULES_VERSION},
                      ensure_ascii=False, indent=1) + "\n"


def classes_json() -> str:
    with open(ROOT / "backend" / "models" / "yamnet_class_map.csv", newline="", encoding="utf-8") as f:
        names = [row["display_name"] for row in csv.DictReader(f)]
    return json.dumps(names, ensure_ascii=False) + "\n"


def logo_svg() -> str:
    bars = [(-26, 14), (-13, 30), (0, 46), (13, 30), (26, 14)]
    rects = "".join(f'<rect x="{50 + dx - 4}" y="{50 - h / 2}" width="8" height="{h}" rx="4" fill="#fff"/>' for dx, h in bars)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
            f'<rect width="100" height="100" rx="22" fill="{BRAND}"/>{rects}'
            '<circle cx="79" cy="21" r="6" fill="#F4B740"/></svg>\n')


def draw_logo_png(size: int, maskable: bool = False):
    from PIL import Image, ImageDraw
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    radius = 0 if maskable else int(s * 0.22)
    d.rounded_rectangle([0, 0, s - 1, s - 1], radius=radius, fill=BRAND)
    k = s / 100 * (0.72 if maskable else 1.0)
    off = (s - 100 * k) / 2
    for dx, h in [(-26, 14), (-13, 30), (0, 46), (13, 30), (26, 14)]:
        x0, x1 = off + (50 + dx - 4) * k, off + (50 + dx + 4) * k
        y0, y1 = off + (50 - h / 2) * k, off + (50 + h / 2) * k
        d.rounded_rectangle([x0, y0, x1, y1], radius=4 * k, fill="white")
    cx, cy, r = off + 79 * k, off + 21 * k, 6 * k
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill="#F4B740")
    return img.resize((size, size), Image.LANCZOS)


def png_bytes(size: int, maskable: bool = False) -> bytes:
    import io
    buf = io.BytesIO()
    draw_logo_png(size, maskable).save(buf, "PNG", optimize=True)
    return buf.getvalue()


def outputs() -> dict:
    return {
        "js/icons.js": icons_js().encode("utf-8"),
        "data/rules.json": rules_json().encode("utf-8"),
        "data/classes.json": classes_json().encode("utf-8"),
        "img/favicon.svg": logo_svg().encode("utf-8"),
        "img/icon-192.png": png_bytes(192),
        "img/icon-512.png": png_bytes(512),
        "img/icon-maskable-512.png": png_bytes(512, maskable=True),
        "img/apple-touch-icon.png": png_bytes(180),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    stale = []
    for rel, data in outputs().items():
        path = WEB / rel
        if args.check:
            # los PNG pueden variar entre versiones de Pillow: solo se exige que existan
            if not path.exists() or (not rel.endswith(".png") and path.read_bytes() != data):
                stale.append(rel)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    model_src, model_dst = ROOT / "backend" / "models" / "yamnet.tflite", WEB / "model" / "yamnet.tflite"
    if args.check:
        if not model_dst.exists() or model_dst.stat().st_size != model_src.stat().st_size:
            stale.append("model/yamnet.tflite")
        for src in sorted((ROOT / "backend" / "models" / "face").glob("*.onnx")):
            dst = WEB / "model" / "face" / src.name
            if not dst.exists() or dst.stat().st_size != src.stat().st_size:
                stale.append(f"model/face/{src.name}")
        for name in ("ort.wasm.min.mjs", "ort-wasm-simd-threaded.mjs", "ort-wasm-simd-threaded.wasm"):
            if not (WEB / "vendor" / "ort" / name).exists():
                stale.append(f"vendor/ort/{name} (se instala a mano; ver LICENCIAS_Y_ATRIBUCIONES.md)")
        if stale:
            print("Desactualizado:", ", ".join(stale))
            return 1
        print("Archivos web al día.")
        return 0
    model_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(model_src, model_dst)
    (WEB / "model" / "face").mkdir(parents=True, exist_ok=True)
    for src in sorted((ROOT / "backend" / "models" / "face").glob("*.onnx")):
        shutil.copyfile(src, WEB / "model" / "face" / src.name)
    print(f"Generados {len(outputs())} archivos + modelo en {WEB}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
