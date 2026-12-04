"""Genera android/golden/engine_golden.txt con el motor de Python (la referencia).

El mismo archivo lo lee la prueba de Kotlin (android/app/src/test/...): si ambos motores dan las mismas
alertas en los mismos escenarios, la lógica de Android es equivalente a la de Python.
Formato de texto simple (sin bibliotecas JSON) para que Kotlin lo lea con la biblioteca estándar.

Uso:  python scripts/make_golden_vectors.py [--check]
"""
from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from alertasilente.alert_engine import AlertEngine  # noqa: E402
from alertasilente.config import DEFAULT_RULES, Settings  # noqa: E402
from alertasilente.models import AnalysisResult  # noqa: E402

OUT = ROOT / "frontend" / "android" / "golden" / "engine_golden.txt"
LABELS = sorted({p for r in DEFAULT_RULES.values() for p in r.patterns + r.rivals})


def fmt(x: float) -> str:
    return repr(float(x))


def rules_block() -> list:
    lines = []
    for r in DEFAULT_RULES.values():
        k = "-" if r.confirm_windows is None else str(r.confirm_windows)
        lines.append(f"RULE {r.key}|{int(r.priority)}|{fmt(r.min_confidence)}|{fmt(r.cooldown_s)}|{k}|"
                     + ";".join(r.patterns) + "|" + (";".join(r.rivals) or "-"))
    return lines


def run_case(name: str, settings: Settings, steps: list) -> list:
    eng = AlertEngine(settings)
    sens, k, n = fmt(settings.sensitivity), settings.confirm_k, settings.confirm_n
    disabled = ",".join(settings.disabled) or "-"
    overrides = ",".join(f"{a}:{b}" for a, b in sorted(settings.priority_overrides.items())) or "-"
    offsets = ",".join(f"{a}:{fmt(b)}" for a, b in sorted(settings.threshold_offsets.items())) or "-"
    lines = [f"CASE {name}|{sens}|{k}|{n}|{disabled}|{overrides}|{offsets}"]
    for t, scores in steps:
        names = list(scores) or ["Silence"]
        arr = np.array([scores.get(x, 0.0) for x in names], dtype=np.float64)
        alerts = eng.process(AnalysisResult(names, arr), now=t)
        score_txt = ";".join(f"{a}={fmt(b)}" for a, b in scores.items()) or "-"
        out = ";".join(f"{a.key}@{fmt(a.confidence)}@{a.repeats}@{int(a.priority)}" for a in alerts) or "-"
        lines.append(f"STEP {fmt(t)}|{score_txt}|{out}")
    return lines


def scenarios() -> list:
    cases = []
    S = Settings
    cases.append(("timbre_dos_ventanas", S(), [(0.0, {"Doorbell": 0.6}), (0.5, {"Doorbell": 0.6}), (1.0, {})]))
    cases.append(("critica_inmediata", S(), [(0.0, {"Fire alarm": 0.35}), (0.5, {"Fire alarm": 0.35})]))
    cases.append(("no_consecutivas_2_de_3", S(), [(0.0, {"Knock": 0.5}), (0.5, {}), (1.0, {"Knock": 0.5})]))
    cases.append(("muy_separadas_no_confirman", S(), [(0.0, {"Knock": 0.5}), (0.5, {}), (1.0, {}), (1.5, {"Knock": 0.5})]))
    cases.append(("vidrio_roto_k1", S(), [(0.0, {"Shatter": 0.3})]))
    cases.append(("umbral_exacto", S(), [(0.0, {"Doorbell": 0.35}), (0.5, {"Doorbell": 0.35})]))
    cases.append(("justo_debajo", S(), [(0.0, {"Doorbell": 0.3499}), (0.5, {"Doorbell": 0.3499})]))
    cases.append(("sensibilidad_0", S(sensitivity=0.0), [(0.0, {"Siren": 0.5}), (0.5, {"Siren": 0.5}), (1.0, {"Siren": 0.7}), (1.5, {"Siren": 0.7})]))
    cases.append(("sensibilidad_1", S(sensitivity=1.0), [(0.0, {"Bark": 0.25}), (0.5, {"Bark": 0.25})]))
    cases.append(("categoria_desactivada", S(disabled=["baby_cry"]), [(0.0, {"Baby cry, infant cry": 0.9}), (0.5, {"Baby cry, infant cry": 0.9})]))
    cases.append(("prioridad_cambiada", S(priority_overrides={"doorbell": 4}), [(0.0, {"Doorbell": 0.5})]))
    cases.append(("k3_n5", S(confirm_k=3, confirm_n=5), [(i * 0.5, {"Telephone bell ringing": 0.6}) for i in range(5)]))
    cases.append(("k1_n1", S(confirm_k=1, confirm_n=1), [(0.0, {"Knock": 0.6}), (0.5, {"Knock": 0.6})]))
    cases.append(("simultaneas_orden", S(), [(0.0, {"Fire alarm": 0.6, "Dog": 0.9, "Doorbell": 0.7}), (0.5, {"Fire alarm": 0.6, "Dog": 0.9, "Doorbell": 0.7})]))
    cases.append(("empate_prioridad_y_confianza", S(), [(0.0, {"Knock": 0.6, "Doorbell": 0.6}), (0.5, {"Knock": 0.6, "Doorbell": 0.6})]))
    cases.append(("enfriamiento_20s", S(), [(i * 0.5, {"Doorbell": 0.8}) for i in range(40)]))
    cases.append(("enfriamiento_critica", S(), [(i * 0.5, {"Smoke detector, smoke alarm": 0.9}) for i in range(24)]))
    cases.append(("mayusculas_en_etiquetas", S(), [(0.0, {"DOORBELL": 0.8}), (0.5, {"doorbell": 0.8})]))
    cases.append(("etiquetas_desconocidas", S(), [(0.0, {"Violin": 0.9}), (0.5, {"Violin": 0.9})]))
    cases.append(("silencio_largo", S(), [(i * 0.5, {}) for i in range(10)]))
    # A11 · exclusión por clase rival
    cases.append(("rival_sirena_tapa_alarma", S(), [(0.0, {"Alarm": 0.5, "Siren": 0.45}), (0.5, {"Alarm": 0.5, "Siren": 0.45})]))
    cases.append(("rival_debil_no_tapa", S(), [(0.0, {"Alarm": 0.5, "Siren": 0.25}), (0.5, {"Alarm": 0.5, "Siren": 0.25})]))
    cases.append(("rival_justo_en_el_limite", S(), [(0.0, {"Telephone": 0.5, "Alarm clock": 0.3}), (0.5, {"Telephone": 0.5, "Alarm clock": 0.3})]))
    cases.append(("vidrio_vs_agua", S(), [(0.0, {"Glass": 0.6, "Pour": 0.5}), (0.5, {"Glass": 0.6, "Liquid": 0.1})]))
    cases.append(("explosion_vs_trueno", S(), [(0.0, {"Explosion": 0.9, "Thunder": 0.8}), (0.5, {"Explosion": 0.9})]))
    nuevas = {"Explosion": 0.95, "Screaming": 0.8, "Water tap, faucet": 0.6, "Boiling": 0.7, "Microwave oven": 0.7,
              "Reversing beeps": 0.7, "Thunder": 0.8, "Meow": 0.9, "Fire": 0.5, "Speech": 0.95}
    cases.append(("todas_las_nuevas", S(disabled=[]), [(i * 0.5, nuevas) for i in range(8)]))
    cases.append(("nuevas_apagadas_por_defecto", S(), [(i * 0.5, {"Fire": 0.5, "Speech": 0.95}) for i in range(6)]))
    cases.append(("categorias_nuevas", S(disabled=[]), [(i * 0.5, {"Water tap, faucet": 0.5, "Speech": 0.9, "Crackle": 0.3,
                                                                   "Reversing beeps": 0.6, "Meow": 0.8}) for i in range(6)]))
    rng = random.Random(1234)
    for c in range(60):
        settings = S(sensitivity=rng.choice([0.0, 0.25, 0.5, 0.75, 1.0]),
                     confirm_n=rng.choice([1, 2, 3, 4, 5]),
                     disabled=rng.sample(list(DEFAULT_RULES), rng.choice([0, 0, 1, 2])),
                     priority_overrides=({rng.choice(list(DEFAULT_RULES)): rng.choice([1, 2, 3, 4])} if rng.random() < .3 else {}))
        settings.confirm_k = rng.randint(1, settings.confirm_n)
        steps, t = [], 0.0
        for _ in range(rng.randint(8, 30)):
            sc = {}
            for lab in rng.sample(LABELS, rng.choice([0, 1, 1, 2, 3, 4])):
                sc[lab] = rng.choice([0.05, 0.2, 0.3, 0.35, 0.4, 0.45, 0.6, 0.9])
            steps.append((t, sc))
            t += rng.choice([0.5, 0.5, 0.5, 1.0, 2.5])
        cases.append((f"aleatorio_{c:02d}", settings, steps))
    # A14 · ajuste aprendido por sonido (edición 4): sube el umbral solo de esa categoría
    cases.append(("ajuste_aprendido_sube_umbral", S(threshold_offsets={"doorbell": 0.1}),
                  [(0.0, {"Doorbell": 0.4}), (0.5, {"Doorbell": 0.4}), (1.0, {"Doorbell": 0.46}), (1.5, {"Doorbell": 0.46})]))
    cases.append(("ajuste_aprendido_no_toca_otras", S(threshold_offsets={"dog_bark": 0.15}),
                  [(0.0, {"Knock": 0.3, "Bark": 0.7}), (0.5, {"Knock": 0.3, "Bark": 0.7})]))
    cases.append(("ajuste_aprendido_recorta_a_095", S(sensitivity=0.0, threshold_offsets={"explosion": 0.15}),
                  [(0.0, {"Explosion": 0.94}), (0.5, {"Explosion": 0.96})]))
    rng2 = random.Random(4321)
    for c in range(12):
        offs = {k: rng2.choice([0.015, 0.03, 0.06, 0.09, 0.15]) for k in rng2.sample(list(DEFAULT_RULES), rng2.randint(1, 4))}
        settings = S(sensitivity=rng2.choice([0.25, 0.5, 0.75]), disabled=[], threshold_offsets=offs)
        steps = [(i * 0.5, {lab: rng2.choice([0.2, 0.3, 0.4, 0.5, 0.6, 0.8]) for lab in rng2.sample(LABELS, rng2.choice([1, 2, 3]))})
                 for i in range(rng2.randint(8, 20))]
        cases.append((f"aleatorio_ajuste_{c:02d}", settings, steps))
    return cases


def build() -> str:
    lines = ["# Vectores de referencia generados por scripts/make_golden_vectors.py (motor de Python).",
             "# No editar a mano. Formato: RULE clave|prio|min|enfr|k|etiquetas|rivales | CASE nombre|sens|k|n|desactivadas|prioridades | STEP t|puntajes|alertas"]
    lines += rules_block()
    for name, settings, steps in scenarios():
        lines += run_case(name, settings, steps)
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="solo verifica que el archivo esté al día")
    args = ap.parse_args()
    text = build()
    if args.check:
        ok = OUT.exists() and OUT.read_text(encoding="utf-8") == text
        print("al día" if ok else "DESACTUALIZADO: ejecuta python scripts/make_golden_vectors.py")
        sys.exit(0 if ok else 1)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    print(f"{OUT} ({text.count('STEP ')} pasos, {text.count('CASE ')} escenarios)")
