"""A9 (parte de evaluación) · Tasa de error de palabras (WER) con programación dinámica propia.

WER = (S + D + I) / N, donde S = sustituciones, D = eliminaciones, I = inserciones y N = número
de palabras de la frase de referencia. Se calcula con la distancia de Levenshtein sobre palabras.

Módulos del curso: cadenas (strings), listas, bucles anidados, matrices (listas de listas), funciones,
diccionarios, excepciones.
"""
from __future__ import annotations

import re
import unicodedata

_WORD = re.compile(r"[a-z0-9ñ]+")


def normalize_text(text: str) -> list:
    """Minúsculas, sin tildes (conserva la ñ), sin puntuación; devuelve la lista de palabras."""
    text = unicodedata.normalize("NFD", text.lower().replace("ñ", "\u0001"))
    text = "".join(c for c in text if unicodedata.category(c) != "Mn").replace("\u0001", "ñ")
    return _WORD.findall(text)


def edit_operations(ref: list, hyp: list) -> dict:
    """Distancia de edición entre dos listas de palabras, con el desglose S/D/I.

    Tabla d[i][j] = coste mínimo de convertir ref[:i] en hyp[:j]. Complejidad O(len(ref)·len(hyp))
    en tiempo y memoria."""
    n, m = len(ref), len(hyp)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost = 0 if ref[i - 1] == hyp[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1,          # eliminación
                          d[i][j - 1] + 1,          # inserción
                          d[i - 1][j - 1] + cost)   # coincidencia o sustitución
    # retroceso para contar cada tipo de error
    i, j, s, dele, ins = n, m, 0, 0, 0
    while i > 0 or j > 0:
        if i > 0 and j > 0 and d[i][j] == d[i - 1][j - 1] + (0 if ref[i - 1] == hyp[j - 1] else 1):
            s += 0 if ref[i - 1] == hyp[j - 1] else 1
            i, j = i - 1, j - 1
        elif i > 0 and d[i][j] == d[i - 1][j] + 1:
            dele += 1
            i -= 1
        else:
            ins += 1
            j -= 1
    return {"distance": d[n][m], "substitutions": s, "deletions": dele, "insertions": ins, "ref_words": n}


def wer(reference: str, hypothesis: str) -> float:
    """WER entre dos frases (0.0 = perfecto; puede superar 1.0 si hay muchas inserciones)."""
    ref, hyp = normalize_text(reference), normalize_text(hypothesis)
    if not ref:
        raise ValueError("La frase de referencia no tiene palabras.")
    return edit_operations(ref, hyp)["distance"] / len(ref)


def corpus_wer(pairs) -> dict:
    """WER global de una lista de (referencia, hipótesis): suma de errores / suma de palabras."""
    errors = words = 0
    detail = []
    for ref, hyp in pairs:
        r, h = normalize_text(ref), normalize_text(hyp)
        if not r:
            continue
        ops = edit_operations(r, h)
        errors += ops["distance"]
        words += ops["ref_words"]
        detail.append({"ref": ref, "hyp": hyp, **ops, "wer": ops["distance"] / ops["ref_words"]})
    if words == 0:
        raise ValueError("No hay palabras de referencia.")
    return {"wer": errors / words, "errors": errors, "words": words, "phrases": detail}
