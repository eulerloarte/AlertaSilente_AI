"""A12 · Dictado por voz para campos de usuario y contraseña.

La persona dice, por ejemplo, «maria punto perez guion bajo veinticinco» y el sistema escribe `maria.perez_25`.
Hay dos piezas:

* `normalize_credential(texto, tipo)`: convierte lo que reconoció el motor de voz en caracteres. Es lógica pura,
  se prueba sin micrófono y tiene una copia idéntica en JavaScript (`web/js/dictation.js`) que usa los MISMOS
  casos de prueba (`tests/data/dictation_cases.json`).
* `Services.dictate(tipo)` (en `app.py`): graba una frase con el micrófono, la transcribe con Whisper (sin internet,
  en este equipo) y la normaliza.

Privacidad: el audio no se guarda y el texto dictado no se escribe en los registros. Para contraseñas la interfaz
avisa antes de la primera vez que otras personas podrían oír lo que se dicta en voz alta.

Módulos del curso: cadenas, diccionarios, listas, expresiones regulares, Unicode, funciones puras, excepciones.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

KINDS = ("username", "password", "text")


class DictationUnavailable(RuntimeError):
    """No se puede dictar (falta el micrófono o el reconocedor de voz). El mensaje está en español."""


# palabra(s) pronunciada(s) -> carácter. Se comparan sin tildes ni mayúsculas.
SYMBOLS = {
    ("arroba",): "@", ("punto",): ".", ("coma",): ",", ("guion", "bajo"): "_", ("guion", "medio"): "-",
    ("guion",): "-", ("menos",): "-", ("subrayado",): "_", ("barra", "baja"): "_", ("barra",): "/",
    ("barra", "invertida"): "\\", ("numeral",): "#", ("almohadilla",): "#",
    ("dolar",): "$", ("signo", "de", "dolar"): "$", ("porcentaje",): "%", ("asterisco",): "*",
    ("mas",): "+", ("exclamacion",): "!", ("signo", "de", "exclamacion"): "!", ("interrogacion",): "?",
    ("ampersand",): "&", ("y", "comercial"): "&", ("igual",): "=", ("dos", "puntos"): ":",
    ("punto", "y", "coma"): ";", ("abre", "parentesis"): "(", ("cierra", "parentesis"): ")",
    ("espacio",): " ",
}
DIGITS = {"cero": "0", "uno": "1", "un": "1", "dos": "2", "tres": "3", "cuatro": "4", "cinco": "5",
          "seis": "6", "siete": "7", "ocho": "8", "nueve": "9"}
LETTER_NAMES = {"a": "a", "be": "b", "ce": "c", "de": "d", "e": "e", "efe": "f", "ge": "g", "hache": "h",
                "i": "i", "jota": "j", "ka": "k", "ele": "l", "eme": "m", "ene": "n", "enie": "ñ", "o": "o",
                "pe": "p", "cu": "q", "erre": "r", "ese": "s", "te": "t", "u": "u", "uve": "v", "ve": "v",
                "equis": "x", "ye": "y", "zeta": "z", "doble": "w"}
_MAX_SEQ = max(len(k) for k in SYMBOLS)
_PUNCT = re.compile(r"[.,;:!?¡¿\"'“”«»()\[\]{}…]")


def _fold(word: str) -> str:
    """Minúsculas y sin tildes (conserva la ñ para no confundir «año» con «ano»)."""
    word = word.lower().replace("ñ", "\0")
    word = "".join(c for c in unicodedata.normalize("NFD", word) if unicodedata.category(c) != "Mn")
    return word.replace("\0", "ñ")


@dataclass
class DictationResult:
    value: str
    kind: str
    raw_words: int = 0
    notes: list = field(default_factory=list)       # p. ej. «arroba → @» (nunca incluye la contraseña completa)

    def __repr__(self) -> str:                      # evita filtrar la contraseña en registros o excepciones
        shown = self.value if self.kind != "password" else "*" * len(self.value)
        return f"DictationResult(kind={self.kind!r}, value={shown!r})"


def normalize_credential(text: str, kind: str = "username") -> DictationResult:
    """Convierte el texto reconocido en el valor del campo.

    Reglas: se ignoran los signos de puntuación que añade el reconocedor; las palabras dictadas
    («arroba», «punto», «guion bajo», «dólar»...) se convierten en símbolos; «uno, dos...» en dígitos;
    «letra be» en `b`; «mayúscula» pone en mayúscula la palabra siguiente y «mayúsculas ... minúsculas» un tramo.
    En usuario y contraseña las palabras se pegan sin espacios (salvo que se diga «espacio»).
    Las palabras corrientes se escriben en minúsculas: las mayúsculas solo vienen de «mayúscula»."""
    if kind not in KINDS:
        raise ValueError(f"tipo desconocido: {kind!r}")
    words = _PUNCT.sub(" ", unicodedata.normalize("NFKC", text or "")).split()
    folded = [_fold(w) for w in words]
    out, notes = [], []
    upper_next, upper_run, i = False, False, 0
    while i < len(words):
        # 1) símbolos de varias palabras (los más largos primero)
        hit = None
        for size in range(min(_MAX_SEQ, len(words) - i), 0, -1):
            sym = SYMBOLS.get(tuple(folded[i:i + size]))
            if sym is not None:
                hit = (size, sym)
                break
        if hit:
            size, sym = hit
            out.append(sym)
            if sym not in "abcdefghijklmnopqrstuvwxyz0123456789":
                notes.append(f"{' '.join(words[i:i + size]).lower()} → {sym.strip() or 'espacio'}")
            i += size
            continue
        w, f = words[i], folded[i]
        if f in ("mayuscula", "mayusc"):
            upper_next = True
        elif f == "mayusculas":
            upper_run = True
        elif f == "minusculas":
            upper_run = False
        elif f == "minuscula":
            upper_next = False
        elif f == "letra" and i + 1 < len(words) and folded[i + 1] in LETTER_NAMES:
            ch = LETTER_NAMES[folded[i + 1]]
            if folded[i + 1] == "doble" and i + 2 < len(words) and folded[i + 2] in ("ve", "uve"):
                ch, i = "w", i + 1
            out.append(ch.upper() if (upper_next or upper_run) else ch)
            upper_next = False
            i += 1
        elif f in DIGITS:
            out.append(DIGITS[f])
        else:
            token = w.lower()
            if upper_next or upper_run:
                token = token.upper() if upper_run else token[:1].upper() + token[1:]
                upper_next = False
            out.append(token)
        i += 1
    value = "".join(out)
    if kind == "username":
        value = value.lower()
    return DictationResult(value=value, kind=kind, raw_words=len(words), notes=notes)


def describe_password(value: str) -> str:
    """Resumen que se puede mostrar sin revelar la contraseña: longitud y tipos de carácter."""
    if not value:
        return "No se escuchó nada."
    kinds = []
    if re.search(r"[a-zñáéíóúü]", value):
        kinds.append("minúsculas")
    if re.search(r"[A-ZÑÁÉÍÓÚÜ]", value):
        kinds.append("mayúsculas")
    if re.search(r"\d", value):
        kinds.append("números")
    if re.search(r"[^\w\s]|_", value):
        kinds.append("símbolos")
    return f"{len(value)} caracteres: " + ", ".join(kinds)


PASSWORD_DICTATION_WARNING = (
    "Dictar una contraseña en voz alta puede ser escuchado por otras personas. "
    "Hazlo solo en un lugar privado. El audio se procesa en este equipo y no se guarda."
)
