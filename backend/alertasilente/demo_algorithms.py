"""Demostración reproducible de los 10 algoritmos (A1–A10). No requiere micrófono ni internet.

Uso:  python backend/main.py demo-algoritmos            (todos)
      python backend/main.py demo-algoritmos --algoritmo A5
Cada demo imprime ENTRADAS -> DECISIONES -> SALIDAS y devuelve un diccionario con los resultados
(las pruebas automáticas comprueban esos diccionarios). Las señales de audio se generan con semilla fija.
"""
from __future__ import annotations

import csv
import time
from typing import Callable

import numpy as np

from .alert_engine import (AlertEngine, CooldownGate, TemporalConsensus, is_hit, required_hits, sort_alerts)
from .audio_validation import validate_waveform
from .classifier import aggregate_scores, subframe_starts
from .config import SAMPLES_DIR, DEFAULT_RULES, HOP_SECONDS, SAMPLE_RATE, Priority, Settings
from .custom_sounds import BACKGROUND, MIN_EXAMPLES, CustomSoundRecognizer
from .database import Database
from .features import describe_window, frame_signal, level_meter
from .models import Alert
from .transcription import UtteranceSegmenter, segment_stream
from .wer import corpus_wer, edit_operations, normalize_text

SAMPLES = SAMPLES_DIR


def _tone(freq, seconds, amp=0.5, sr=SAMPLE_RATE):
    t = np.arange(int(seconds * sr)) / sr
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def _load_model():
    """Modelo real (YAMNet TFLite local) si existe; si no, el simulado. Devuelve (modelo, nombre)."""
    try:
        from .classifier import load_default_model
        from .config import MODELS_DIR
        if (MODELS_DIR / "yamnet.tflite").exists():
            return load_default_model(), "YAMNet TFLite (real)"
    except Exception:
        pass
    from .simulator import SimulatedModel
    return SimulatedModel(), "modelo simulado"


# ------------------------------------------------------------------------------------ A1
def demo_a1(say: Callable = print) -> dict:
    say("A1 · Captura y validación de audio")
    rng = np.random.default_rng(1)
    cases = {
        "tono 440 Hz de 2 s (válido)": _tone(440, 2.0),
        "señal vacía": np.zeros(0, dtype=np.float32),
        "0,05 s (demasiado corta)": _tone(440, 0.05),
        "contiene NaN": np.where(rng.random(32000) < 0.01, np.nan, _tone(440, 2.0)),
        "valores en +-32768 (enteros sin normalizar)": (_tone(440, 1.0) * 32768).astype(np.float32),
        "estéreo (2 dimensiones)": np.stack([_tone(440, 1.0), _tone(660, 1.0)], axis=1),
        "silencio digital": np.zeros(32000, dtype=np.float32),
        "saturada (recortada)": np.clip(_tone(440, 2.0, amp=3.0), -1, 1),
    }
    out = {}
    for name, sig in cases.items():
        rep = validate_waveform(sig)
        verdict = "ACEPTADA" if rep.ok else "RECHAZADA"
        detail = "; ".join(rep.errors + rep.warnings) or "sin observaciones"
        say(f"  {name:48} -> {verdict:9} {detail}")
        out[name] = {"ok": rep.ok, "errors": len(rep.errors), "warnings": len(rep.warnings)}
    return out


# ------------------------------------------------------------------------------------ A2
def demo_a2(say: Callable = print) -> dict:
    say("A2 · Preprocesamiento y características (NumPy propio)")
    rng = np.random.default_rng(2)
    sig = _tone(440, 2.0, 0.4) + rng.normal(0, 0.01, 32000).astype(np.float32)
    frames = frame_signal(sig, 1024, 512)
    d = describe_window(sig)
    say(f"  Tono de 440 Hz + ruido: {len(sig)} muestras -> {frames.shape[0]} tramos de 1024 (avance 512)")
    say(f"  Nivel RMS = {d['rms_dbfs']:.1f} dBFS | frecuencia dominante = {d['dominant_hz']:.0f} Hz | "
        f"centroide = {d['centroid_hz']:.0f} Hz | cruces por cero = {d['zcr']:.3f}")
    say("  Energía por banda: " + ", ".join(f"{k}: {v:.0%}" for k, v in d["band_ratios"].items()))
    quiet = level_meter(sig * 0.01)
    loud = level_meter(sig)
    say(f"  Medidor de nivel (0..1): fuerte = {loud:.2f}, 40 dB más bajo = {quiet:.2f}")
    return {"frames": frames.shape[0], "dominant_hz": d["dominant_hz"], "rms_dbfs": d["rms_dbfs"],
            "loud_meter": loud, "quiet_meter": quiet}


# ------------------------------------------------------------------------------------ A3
def demo_a3(say: Callable = print) -> dict:
    say("A3 · Clasificación de sonidos (YAMNet + agregación propia de sub-fragmentos)")
    starts = list(subframe_starts(32000, 15600, 7680))
    say(f"  Ventana de 2 s = 32000 muestras -> sub-fragmentos de 15600 que empiezan en {starts}")
    frames = np.array([[0.1, 0.9, 0.2], [0.8, 0.1, 0.2], [0.3, 0.2, 0.7]])
    say(f"  Agregación de ejemplo (3 sub-fragmentos x 3 clases): max = {[round(float(v), 2) for v in aggregate_scores(frames)]}, "
        f"media = {[round(float(v), 2) for v in aggregate_scores(frames, 'mean')]}")
    model, name = _load_model()
    meta = SAMPLES / "esc50_mini" / "meta" / "esc50.csv"
    result = {"model": name, "starts": starts}
    if "real" in name and meta.exists():
        from .audio_io import load_audio
        with open(meta, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        settings, result["clips"] = Settings(), {}
        for cat, key in (("siren", "siren"), ("door_wood_knock", "knock"), ("crying_baby", "baby_cry")):
            row = next(r for r in rows if r["category"] == cat)
            wav = load_audio(SAMPLES / "esc50_mini" / "audio" / row["filename"])[: 2 * SAMPLE_RATE]
            t0 = time.perf_counter()
            res = model.analyze(wav)
            ms = (time.perf_counter() - t0) * 1000
            rule = DEFAULT_RULES[key]
            conf, thr = res.score_of(rule.patterns), settings.threshold_for(rule.min_confidence)
            top = ", ".join(f"{c} {sc:.2f}" for c, sc in res.top(3))
            say(f"  {row['filename']} (ESC-50: {cat}) {ms:.1f} ms | top-3: {top}")
            say(f"    regla «{rule.label_es}»: confianza {conf:.2f} vs umbral {thr:.2f} -> "
                f"{'ACIERTO' if is_hit(conf, thr) else 'no supera el umbral'}")
            result["clips"][cat] = {"confidence": conf, "threshold": thr, "latency_ms": ms}
    else:
        say("  (No hay modelo YAMNet local: se omite el análisis real.)")
    return result


# ------------------------------------------------------------------------------------ A4
def demo_a4(say: Callable = print) -> dict:
    say("A4 · Umbrales con sensibilidad")
    rule = DEFAULT_RULES["doorbell"]
    out = {}
    say(f"  Regla «{rule.label_es}»: confianza mínima base = {rule.min_confidence}")
    for sens in (0.0, 0.5, 1.0):
        thr = Settings(sensitivity=sens).threshold_for(rule.min_confidence)
        decisions = {c: is_hit(c, thr) for c in (0.20, 0.35, 0.50)}
        say(f"  sensibilidad {sens:.1f} -> umbral {thr:.2f} | " +
            ", ".join(f"conf {c:.2f}: {'ACIERTO' if h else 'no'}" for c, h in decisions.items()))
        out[sens] = {"threshold": thr, "decisions": decisions}
    return out


# ------------------------------------------------------------------------------------ A5
def demo_a5(say: Callable = print) -> dict:
    say("A5 · Consenso temporal k-de-n (k=2, n=3)")
    seq = [0, 1, 0, 1, 1, 0, 0, 1, 0, 0]
    cons, rows = TemporalConsensus(3), []
    say("  ventana: " + " ".join(f"{i:>2}" for i in range(len(seq))))
    say("  acierto: " + " ".join(f"{v:>2}" for v in seq))
    for v in seq:
        hits = cons.update(bool(v))
        rows.append(cons.satisfied(2))
        _ = hits
    say("  confirma: " + " ".join(f"{'SI' if r else '.':>2}" for r in rows))
    return {"sequence": seq, "confirmed": rows}


# ------------------------------------------------------------------------------------ A6
def demo_a6(say: Callable = print) -> dict:
    say("A6 · Priorización y generación de alertas simultáneas")
    from .models import AnalysisResult
    names = ["Fire alarm", "Dog", "Doorbell"]
    res = AnalysisResult(names, np.array([0.6, 0.9, 0.7], dtype=np.float32))
    engine = AlertEngine(Settings(), clock=lambda: 0.0)
    out = {"windows": []}
    for w in range(3):
        alerts = engine.process(res, now=w * HOP_SECONDS)
        say(f"  ventana {w}: " + (", ".join(f"{a.title} [{a.priority.label_es}, {a.confidence:.2f}]" for a in alerts)
                                  or "sin alertas (esperando confirmación)"))
        out["windows"].append([a.key for a in alerts])
    say(f"  Aciertos exigidos: crítica = {required_hits(Priority.CRITICAL, None, 2)}, "
        f"normal = {required_hits(Priority.NORMAL, None, 2)}, vidrio roto (regla k=1) = "
        f"{required_hits(Priority.HIGH, 1, 2)}")
    a = [Alert("a", "Ladrido", "", Priority.LOW, 0.95), Alert("b", "Incendio", "", Priority.CRITICAL, 0.30),
         Alert("c", "Timbre", "", Priority.NORMAL, 0.80)]
    order = [x.title for x in sort_alerts(a)]
    say("  Orden de entrega de [Ladrido(baja .95), Incendio(crítica .30), Timbre(normal .80)]: " + " > ".join(order))
    out["order"] = order
    return out


# ------------------------------------------------------------------------------------ A7
def demo_a7(say: Callable = print) -> dict:
    say("A7 · Supresión de duplicados (enfriamiento de 8 s)")
    gate, emitted, t = CooldownGate(), [], 0.0
    log = []
    while t < 20.0:
        if gate.ready("timbre", t, 8.0):
            repeats = 1 + gate.mark("timbre", t)
            emitted.append((t, repeats))
            log.append(f"t={t:4.1f}s AVISO (resume {repeats} detección/es)")
        else:
            gate.suppress("timbre")
        t += HOP_SECONDS
    say("  Detección continua cada 0,5 s durante 20 s:")
    for line in log:
        say("   " + line)
    say(f"  {len(emitted)} avisos en lugar de {int(20 / HOP_SECONDS)} detecciones.")
    return {"emitted": emitted, "detections": int(20 / HOP_SECONDS)}


# ------------------------------------------------------------------------------------ A8
def demo_a8(say: Callable = print) -> dict:
    say("A8 · Sonidos personalizados (clasificador propio: softmax / centroides)")
    model, name = _load_model()
    folder = SAMPLES / "custom_demo"
    if "real" not in name or not folder.exists():
        say("  (Se necesita YAMNet local y backend/samples/custom_demo; demostración omitida.)")
        return {"skipped": True}
    from .audio_io import load_audio

    def emb(path):
        return model.analyze(load_audio(path)).frame_embeddings

    mine = sorted((folder / "mi_sonido").glob("*.wav"))
    other = sorted((folder / "fondo").glob("*.wav"))
    hold_m, hold_o = mine[-2:], other[-2:]
    from .app import Services
    bg_files = []
    meta = SAMPLES / "esc50_mini" / "meta" / "esc50.csv"
    with open(meta, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["category"] in Services.BACKGROUND_CLASSES:
                bg_files.append(SAMPLES / "esc50_mini" / "audio" / r["filename"])
    say(f"  Entrenamiento: 8 ejemplos propios + 8 de fondo + {len(bg_files)} de fondo genérico (ESC-50 mini)")
    out = {}
    for method in ("softmax", "centroid"):
        rec = CustomSoundRecognizer(None, method=method)
        for p in mine[:-2]:
            rec.add_example("mi_sonido", emb(p))
        for p in other[:-2]:
            rec.add_example(BACKGROUND, emb(p))
        for p in bg_files:
            rec.add_example(BACKGROUND, emb(p))
        stats = rec.train()
        hits = []
        for p, expect in [(q, "mi_sonido") for q in hold_m] + [(q, None) for q in hold_o]:
            r = model.analyze(load_audio(p))
            pred = rec.predict(r)
            p_mine = pred[1] if pred else 0.0
            ok = (p_mine >= 0.5) == (expect == "mi_sonido")
            hits.append(ok)
            say(f"  [{method}] {p.name:24} esperado={'mi_sonido' if expect else 'otro':9} P(mi_sonido)={p_mine:.2f} "
                f"-> {'bien' if ok else 'MAL'}")
        say(f"  [{method}] validación cruzada agrupada: exactitud {stats['cv_accuracy']:.0%}, "
            f"exactitud balanceada {stats['cv_balanced_accuracy']:.0%}; "
            f"aciertos en 4 clips NUNCA vistos = {sum(hits)}/4 (muestra muy pequeña)")
        out[method] = {"cv_accuracy": stats["cv_accuracy"], "cv_balanced_accuracy": stats["cv_balanced_accuracy"],
                       "heldout_correct": sum(hits)}
    say(f"  Mínimo de ejemplos por clase para entrenar: {MIN_EXAMPLES}")
    return out


# ------------------------------------------------------------------------------------ A9
def demo_a9(say: Callable = print) -> dict:
    say("A9 · Segmentación de frases y WER")
    rng = np.random.default_rng(9)
    sr = SAMPLE_RATE

    def burst(seconds):
        t = np.arange(int(seconds * sr)) / sr
        env = 0.5 + 0.5 * np.sin(2 * np.pi * 3 * t)
        return (0.2 * env * np.sin(2 * np.pi * 180 * t) + rng.normal(0, 0.02, len(t))).astype(np.float32)

    quiet = lambda s: rng.normal(0, 0.0005, int(s * sr)).astype(np.float32)
    audio = np.concatenate([quiet(1.0), burst(1.5), quiet(1.5), burst(2.0), quiet(1.0), burst(0.15), quiet(1.5)])
    segs = segment_stream(audio, UtteranceSegmenter())
    say("  Audio sintético: 1,0 s silencio | 1,5 s voz | 1,5 s silencio | 2,0 s voz | 1,0 s silencio | "
        "0,15 s clic | 1,5 s silencio")
    for i, s in enumerate(segs, 1):
        say(f"  frase {i}: {s['start_s']:.1f} s -> {s['end_s']:.1f} s ({s['duration_s']:.1f} s)")
    say("  (El clic de 0,15 s se descarta: dura menos de 0,4 s de voz.)")
    pairs = [("Voy a abrir la puerta ahora", "voy a abrir la puerta ahora"),
             ("Hay alguien en la puerta", "hay alguien en la fuerte"),
             ("Necesito ayuda por favor", "necesito ayuda")]
    rep = corpus_wer(pairs)
    for p in rep["phrases"]:
        say(f"  WER «{p['ref']}» vs «{p['hyp']}»: {p['wer']:.0%} "
            f"(S={p['substitutions']} D={p['deletions']} I={p['insertions']})")
    say(f"  WER global de las 3 frases de ejemplo (hipótesis escritas a mano, NO salida de Whisper): {rep['wer']:.1%}")
    say(f"  Normalización: {normalize_text('¡Hola, ÁNGEL!')}; operaciones: "
        f"{edit_operations(['a', 'b'], ['a', 'c', 'd'])['distance']}")
    return {"segments": len(segs), "wer": rep["wer"], "spans": [(s['start_s'], s['end_s']) for s in segs]}


# ------------------------------------------------------------------------------------ A10
def demo_a10(say: Callable = print) -> dict:
    say("A10 · Registro, búsqueda y estadísticas (SQLite en memoria)")
    db, base = Database(":memory:"), 1_700_000_000.0
    data = [("doorbell", "Timbre", 2, 0.81, 0), ("doorbell", "Timbre", 2, 0.77, 40),
            ("siren", "Sirena", 3, 0.92, 90), ("fire_alarm", "Alarma de incendio", 4, 0.55, 3600 * 30),
            ("dog_bark", "Ladrido", 1, 0.66, 3600 * 31)]
    for key, title, prio, conf, off in data:
        db.add_event(Alert(key, title, "", Priority(prio), conf, timestamp=base + off), latency_ms=6.0)
    say(f"  {db.count_events()} eventos guardados (solo metadatos; nunca audio)")
    found = db.search_events(text="tim")
    say(f"  Búsqueda 'tim' -> {[e['title'] for e in found]}")
    high = db.search_events(min_priority=3)
    say(f"  Prioridad >= Alta -> {[e['title'] for e in high]}")
    say("  Estadísticas por categoría: " + "; ".join(
        f"{s['title']}={s['total']}" for s in db.event_stats()))
    purged = db.purge_older_than(1, now=base + 3600 * 31 + 60)
    say(f"  Retención de 1 día: se borraron {purged} eventos antiguos; quedan {db.count_events()}")
    remaining = db.count_events()
    csv_lines = db.export("csv").strip().splitlines()
    say(f"  Exportación CSV: {len(csv_lines) - 1} filas + encabezado")
    db.close()
    return {"search": [e["title"] for e in found], "high": [e["title"] for e in high], "purged": purged,
            "remaining": remaining, "csv_rows": len(csv_lines) - 1}


ALGORITHMS = {
    "A1": ("Captura y validación de audio", demo_a1), "A2": ("Preprocesamiento y características", demo_a2),
    "A3": ("Clasificación de sonidos", demo_a3), "A4": ("Umbrales", demo_a4),
    "A5": ("Consenso temporal", demo_a5), "A6": ("Priorización y alertas", demo_a6),
    "A7": ("Supresión de duplicados", demo_a7), "A8": ("Sonidos personalizados", demo_a8),
    "A9": ("Segmentación y transcripción (WER)", demo_a9), "A10": ("Registro, búsqueda y estadísticas", demo_a10),
}


def run(which: str = "todos", say: Callable = print) -> dict:
    keys = list(ALGORITHMS) if which.lower() in ("todos", "all") else [which.upper()]
    for k in keys:
        if k not in ALGORITHMS:
            raise ValueError(f"Algoritmo desconocido: {which!r}. Usa A1..A10 o 'todos'.")
    results = {}
    for k in keys:
        say("=" * 78)
        results[k] = ALGORITHMS[k][1](say)
    say("=" * 78)
    return results
