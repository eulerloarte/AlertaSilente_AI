"""Figuras del informe a partir de docs/evaluacion/*.json y un diagrama de arquitectura (Graphviz).
Uso: python scripts/make_figures.py"""
from __future__ import annotations
import json, subprocess
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / "docs" / "img"
E = ROOT / "docs" / "evaluacion"
r = json.loads((E / "resultados.json").read_text(encoding="utf-8"))
sens = json.loads((E / "sensibilidad.json").read_text(encoding="utf-8"))

# 1) compromiso sensibilidad / falsas alarmas (sensibilidad en el eje x; valores anotados)
fig, ax1 = plt.subplots(figsize=(6.4, 3.8), dpi=150)
x = [s["sensibilidad"] for s in sens]
ax1.plot(x, [100 * s["recall"] for s in sens], "o-", color="#1F618D", label="Eventos detectados (%)")
ax1.fill_between(x, [100 * s["recall_ci95"][0] for s in sens], [100 * s["recall_ci95"][1] for s in sens], color="#1F618D", alpha=.15)
ax1.set_xlabel("Sensibilidad configurada"); ax1.set_ylabel("Eventos detectados (%)", color="#1F618D"); ax1.set_ylim(40, 100)
ax2 = ax1.twinx()
ax2.plot(x, [s["falsas_alarmas_por_hora"] for s in sens], "s--", color="#B03A2E", label="Falsas alarmas por hora")
ax2.set_ylabel("Falsas alarmas por hora", color="#B03A2E")
for s in sens:
    ax1.annotate(f"{100 * s['recall']:.0f}%", (s["sensibilidad"], 100 * s["recall"]), textcoords="offset points", xytext=(0, 7), ha="center", fontsize=8, color="#1F618D")
    ax2.annotate(f"{s['falsas_alarmas_por_hora']:.0f}", (s["sensibilidad"], s["falsas_alarmas_por_hora"]), textcoords="offset points", xytext=(14, -3), ha="left", fontsize=8, color="#B03A2E")
ax1.set_xlim(-0.05, 1.15); ax1.set_title("Compromiso detectar vs. molestar (folds de prueba)", fontsize=10)
fig.tight_layout(); fig.savefig(IMG / "fig_sensibilidad.png"); plt.close(fig)

# 2) sensibilidad por clase con IC95 %
pcs = r["prueba_defecto"]["per_class"]
names = list(pcs); rec = [100 * pcs[k]["recall"] for k in names]
lo = [100 * (pcs[k]["recall"] - pcs[k]["recall_ci95"][0]) for k in names]
hi = [100 * (pcs[k]["recall_ci95"][1] - pcs[k]["recall"]) for k in names]
fig, ax = plt.subplots(figsize=(6.4, 3.4), dpi=150)
ax.barh(names, rec, xerr=[lo, hi], color="#2E86C1", capsize=3)
ax.set_xlim(0, 105); ax.set_xlabel("Sensibilidad (%) con IC95 % de Wilson"); ax.invert_yaxis()
for i, v in enumerate(rec):
    ax.text(2, i, f"{v:.0f}%", va="center", color="white", fontsize=8, fontweight="bold")
ax.set_title("Sensibilidad por categoría (partición de prueba)", fontsize=10)
fig.tight_layout(); fig.savefig(IMG / "fig_por_clase.png"); plt.close(fig)

# 3) robustez
labels = ["Sin ruido", "SNR 20 dB", "SNR 10 dB", "SNR 0 dB", "Dos sonidos\n(ambos)"]
vals = [100 * r["prueba_defecto"]["positives"]["accuracy"]] + [100 * r["ruido"][k]["recall"] for k in ("SNR 20 dB", "SNR 10 dB", "SNR 0 dB")] + [100 * r["dos_sonidos"]["both_rate"]]
fig, ax = plt.subplots(figsize=(6.4, 3.2), dpi=150)
bars = ax.bar(labels, vals, color=["#1E8449", "#B7950B", "#CA6F1E", "#B03A2E", "#7B241C"])
for b, v in zip(bars, vals):
    ax.text(b.get_x() + b.get_width() / 2, v + 1.5, f"{v:.0f}%", ha="center", fontsize=9)
ax.set_ylim(0, 100); ax.set_ylabel("Eventos detectados (%)"); ax.set_title("Robustez: ruido y sonidos simultáneos", fontsize=10)
fig.tight_layout(); fig.savefig(IMG / "fig_robustez.png"); plt.close(fig)

# 4) arquitectura
dot = r'''digraph G { rankdir=LR; node [fontname="Helvetica", fontsize=11, shape=box, style="rounded,filled", fillcolor="#EBF5FB"]; edge [fontname="Helvetica", fontsize=9];
 mic [label="Micrófono / archivo\n(audio_io, A1)"]; val [label="Validación y\nsaneamiento (A1)"]; feat [label="Características\n(A2)"]; yam [label="YAMNet TFLite\n(biblioteca) + agregación\n(A3)", fillcolor="#FCF3CF"];
 cus [label="Sonidos propios\nsoftmax (A8)"]; eng [label="Motor de alertas:\numbral (A4) → consenso (A5)\n→ enfriamiento (A7)\n→ prioridad (A6)", fillcolor="#D5F5E3"];
 not [label="Notificadores:\npantalla, luz, vibración (ntfy),\nfoco, voz"]; db [label="SQLite (A10)\nsolo metadatos", shape=cylinder, fillcolor="#FADBD8"]; gui [label="Interfaz PySide6\naccesible"];
 whi [label="Segmentación (A9) →\nWhisper (biblioteca) → WER"]; kt [label="Android (Kotlin)\nmismo motor, paridad probada", fillcolor="#E8DAEF"];
 mic -> val -> feat; val -> yam; yam -> cus [label="521 puntajes"]; yam -> eng; cus -> eng; feat -> gui [label="nivel"]; eng -> not; eng -> db; not -> gui; db -> gui; val -> whi; whi -> gui; eng -> kt [style=dashed, label="portado"]; }'''
(IMG / "arq.dot").write_text(dot, encoding="utf-8")
subprocess.run(["dot", "-Tpng", "-Gdpi=130", str(IMG / "arq.dot"), "-o", str(IMG / "fig_arquitectura.png")], check=True)
(IMG / "arq.dot").unlink()
print("figuras generadas")
