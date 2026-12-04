"""Innovación 3 (parte 2): el texto escrito por la persona sorda se reproduce con voz sintética."""
from __future__ import annotations

import logging
import queue
import threading
from typing import Optional

log = logging.getLogger("alertasilente.tts")


def pick_voice(voices, language_hint: str = "es") -> Optional[str]:
    """Elige el id de la voz cuyo idioma coincide con `language_hint`.

    Antes se buscaba el texto "es" dentro de todo el id (coincidía con "Microsoft", "voices"...).
    Ahora se compara contra la lista de idiomas declarada o contra palabras completas del nombre."""
    hint = language_hint.lower()
    names = {"es": ("spanish", "español", "espanol"), "en": ("english", "inglés")}.get(hint, (hint,))
    for v in voices:
        langs = getattr(v, "languages", None) or []
        codes = []
        for lang in langs:
            if isinstance(lang, bytes):
                lang = lang.decode("utf-8", "ignore")
            codes.append(str(lang).lower().strip("\x05\x02\x00 ").replace("_", "-"))
        if any(c == hint or c.startswith(hint + "-") for c in codes):
            return v.id
        words = str(getattr(v, "name", "")).lower().replace("-", " ").replace("_", " ").split()
        if any(n in words for n in names):
            return v.id
        tail = str(v.id).lower().replace("\\", "/").rsplit("/", 1)[-1]
        if hint in tail.replace("-", "_").replace(".", "_").split("_"):
            return v.id
    return None


class SpeechSynthesizer:
    """pyttsx3 no es seguro entre hilos: el motor vive dentro de un único hilo trabajador."""

    def __init__(self, language_hint: str = "es", rate: int = 160, engine_factory=None):
        self._q: queue.Queue = queue.Queue()
        self._hint, self._rate = language_hint, rate
        self._factory = engine_factory
        self.available = threading.Event()
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    def _worker(self):
        try:
            if self._factory is not None:
                engine = self._factory()
            else:
                import pyttsx3
                engine = pyttsx3.init()
            engine.setProperty("rate", self._rate)
            voice = pick_voice(engine.getProperty("voices"), self._hint)
            if voice:
                engine.setProperty("voice", voice)
            else:
                log.warning("No hay voz para el idioma %r; se usa la voz predeterminada.", self._hint)
            self.available.set()
        except Exception as exc:
            log.warning("Síntesis de voz no disponible: %s", exc)
            engine = None
        while True:
            text = self._q.get()
            if text is None:
                break
            if engine is not None:
                try:
                    engine.say(text)
                    engine.runAndWait()
                except Exception as exc:
                    log.warning("Error al reproducir voz: %s", exc)

    def speak(self, text: str) -> None:
        if text and text.strip():
            self._q.put(text.strip())

    def close(self) -> None:
        self._q.put(None)
        self._thread.join(timeout=2.0)
