"""Capa de servicios: une todos los módulos. La GUI y la CLI usan esta clase."""
from __future__ import annotations

import dataclasses
import json
import logging
import threading
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from .accounts import AccountStore
from .alert_engine import AlertEngine
from .audio_io import (BacklogStats, MicrophoneSource, load_audio, record_seconds, windows_from_queue)
from .config import CUSTOM_SOUNDS_PATH, Settings, DB_PATH, HOP_SECONDS, SAMPLE_RATE, WINDOW_SECONDS
from .custom_sounds import BACKGROUND, CustomSoundRecognizer
from .database import Database
from .dictation import DictationResult, DictationUnavailable, normalize_credential
from .models import Alert
from .notifiers import (CallbackNotifier, ConsoleNotifier, LightWebhookNotifier,
                        NotificationDispatcher, NtfyNotifier)
from .pipeline import MonitorPipeline
from .privacy import require_custom_consent
from .simulator import SimulatedModel
from .transcription import LiveCaptioner, SpeechTranscriber, UtteranceSegmenter
from .tts import SpeechSynthesizer

log = logging.getLogger("alertasilente.app")


class Services:
    def __init__(self, db_path=DB_PATH, simulate: bool = False, console: bool = True,
                 custom_path=CUSTOM_SOUNDS_PATH):
        self.simulate = simulate
        self.db = Database(db_path)
        self.settings = self.db.load_settings()
        self.accounts = AccountStore(self.db)
        self.engine = AlertEngine(self.settings)
        try:
            self.recognizer = CustomSoundRecognizer(custom_path)
        except Exception:                     # archivo corrupto: se informa y se parte de cero
            log.exception("No se pudo leer los sonidos propios; se inicia vacío")
            self.recognizer = CustomSoundRecognizer(None)
            self.recognizer.path = Path(custom_path) if custom_path else None
        purged = self.db.purge_older_than(self.settings.retention_days)
        if purged:
            log.info("Retención: se borraron %d eventos antiguos", purged)
        self.dispatcher = NotificationDispatcher(
            ([ConsoleNotifier()] if console else []) +
            [NtfyNotifier(self.settings), LightWebhookNotifier(self.settings)])
        self._model = None
        self._sim = SimulatedModel()
        self._mic: Optional[MicrophoneSource] = None
        self._mic_lock = threading.Lock()
        self.ambient = None              # A15 · perfil del ruido de fondo del lugar activo
        self.backlog = None              # audio descartado por atraso (diagnóstico)
        self._mon_thread: Optional[threading.Thread] = None
        self._mic_users = 0
        self._mon_stop = threading.Event()
        self._cap_stop = threading.Event()
        self._cap_lock = threading.RLock()
        self._mon_queue = self._cap_queue = None
        self._tts: Optional[SpeechSynthesizer] = None
        self._transcriber = None
        self._listeners: list = []
        self._face_engine = None

    # ---------------- modelos ----------------
    def get_model(self):
        if self._model is None:
            if self.simulate:
                self._model = self._sim
            else:
                from .classifier import load_default_model
                self._model = load_default_model()
        return self._model

    def add_alert_listener(self, fn: Callable[[Alert], None]) -> None:
        self.dispatcher.add(CallbackNotifier(fn))

    def _emit(self, alert: Alert, latency_ms: float) -> None:
        self.dispatcher.dispatch(alert)
        self.db.add_event(alert, latency_ms)

    def save_settings(self) -> None:
        self.db.save_settings(self.settings)

    def update_settings(self, new: Settings) -> list:
        """Valida y aplica unos ajustes nuevos al mismo objeto que usa el motor (efecto inmediato).

        Devuelve la lista de problemas; si no está vacía, no se cambia nada."""
        problems = new.validate()
        if problems:
            return problems
        clean = new.sanitized()
        place_changed = clean.place != self.settings.place or clean.ambient_filter != self.settings.ambient_filter
        if place_changed:
            self.save_ambient()                       # se guarda el perfil del lugar anterior
        self.engine.mutate(lambda: self.settings.__dict__.update(clean.__dict__))
        self.save_settings()
        if place_changed and self._mon_queue is not None:   # la escucha en curso usa el perfil del lugar nuevo
            self.ambient = self._load_ambient() if clean.ambient_filter else None
        return []

    # ---------------- micrófono compartido ----------------
    def _acquire_mic(self) -> MicrophoneSource:
        with self._mic_lock:
            if self._mic is None:
                mic = MicrophoneSource()
                mic.start()              # si falla (sin micrófono/permiso) no se guarda estado
                self._mic = mic
            self._mic_users += 1
            return self._mic

    def _release_mic(self, q) -> None:
        with self._mic_lock:
            if self._mic is None:
                return
            self._mic.unsubscribe(q)
            self._mic_users -= 1
            if self._mic_users <= 0:
                self._mic.stop()
                self._mic, self._mic_users = None, 0

    @staticmethod
    def _report(on_error, message: str) -> None:
        if on_error:
            on_error(RuntimeError(message))
        else:
            raise RuntimeError(message)

    # ---------------- monitoreo de sonidos ----------------
    def start_monitoring(self, on_status=None, on_error=None) -> None:
        if self._mon_queue is not None or self.simulate:
            return
        self._mon_stop.clear()
        try:
            mic = self._acquire_mic()
        except Exception as exc:
            self._report(on_error, f"No se pudo abrir el micrófono: {exc}")
            return
        self._mon_queue = mic.subscribe(maxsize=50)       # 5 s como máximo; si se llena se descarta lo más viejo
        self.ambient = self._load_ambient() if self.settings.ambient_filter else None
        pipe = MonitorPipeline(self.get_model, self.engine, self._emit, self.recognizer,
                               on_status=on_status, on_error=on_error, ambient=lambda: self.ambient)
        win, hop = int(WINDOW_SECONDS * SAMPLE_RATE), int(HOP_SECONDS * SAMPLE_RATE)
        self.backlog = BacklogStats()
        gen = windows_from_queue(self._mon_queue, win, hop, self._mon_stop, stats=self.backlog)
        self._mon_thread = threading.Thread(target=pipe.run, args=(gen, self._mon_stop), daemon=True, name="monitor")
        self._mon_thread.start()

    # ---------------- A15 · perfil del ruido de fondo por lugar ----------------
    def _load_ambient(self):
        from .ambient import AmbientProfile, protected_labels
        try:
            saved = json.loads(self.db.get_pref("ambient:" + self.settings.place) or "{}")
        except ValueError:
            saved = {}
        return AmbientProfile(protected=protected_labels(priority_overrides=self.settings.priority_overrides), floors=saved)

    def save_ambient(self) -> None:
        if getattr(self, "ambient", None) is not None and self.ambient.names:
            self.db.set_pref("ambient:" + self.settings.place, self.ambient.to_json())

    def forget_ambient(self, place: Optional[str] = None) -> None:
        self.db.delete_pref("ambient:" + (place or self.settings.place))
        if getattr(self, "ambient", None) is not None:
            self.ambient = None

    def stop_monitoring(self) -> None:
        """Detiene la escucha y LIBERA el micrófono (si nadie más lo usa) antes de volver: así otra aplicación o el
        dictado pueden abrirlo enseguida sin el error «dispositivo ocupado»."""
        self._mon_stop.set()
        if self._mon_thread is not None and self._mon_thread is not threading.current_thread():
            self._mon_thread.join(timeout=2.0)         # el generador revisa la señal de parada cada 0,5 s
        self._mon_thread = None
        self.save_ambient()
        if self._mon_queue is not None:
            self._release_mic(self._mon_queue)
            self._mon_queue = None

    @property
    def mic_active(self) -> bool:
        """True mientras el micrófono esté abierto (la interfaz lo muestra siempre)."""
        return self._mic is not None

    def simulate_event(self, key: str) -> list:
        """Dispara una alerta de demostración (no usa audio real).

        Usa un motor temporal con reloj virtual: no altera el historial ni el enfriamiento del motor real."""
        demo = AlertEngine(self.settings)
        alerts = []
        for i in range(self.settings.confirm_n + self.settings.confirm_k):
            alerts += demo.process(self._sim.scene_result(key), now=i * HOP_SECONDS)
            if alerts:
                break
        flagged = [dataclasses.replace(a, source="simulated") for a in alerts]
        for a in flagged:
            self._emit(a, 0.0)
        return flagged

    # ---------------- subtítulos y voz ----------------
    @property
    def captions_active(self) -> bool:
        return self._cap_queue is not None

    def start_captions(self, on_text, on_error=None) -> bool:
        with self._cap_lock:
            if self.captions_active:
                return True
            try:
                mic = self._acquire_mic()
            except Exception as exc:
                self._report(on_error, f"No se pudo abrir el micrófono: {exc}")
                return False
            channel = self._cap_queue = mic.subscribe()
            stop = self._cap_stop = threading.Event()

            def report_text(text):
                if not stop.is_set():
                    on_text(text)

            def report_error(error):
                if not stop.is_set():
                    self._report(on_error, str(error))

            def run():
                try:
                    loader = lambda: SpeechTranscriber(self.settings.whisper_model, self.settings.language)
                    LiveCaptioner(loader, channel, report_text, report_error).run(stop)
                finally:
                    with self._cap_lock:
                        if self._cap_stop is stop:
                            self.stop_captions()

            threading.Thread(target=run, daemon=True).start()
            return True

    def stop_captions(self) -> None:
        with self._cap_lock:
            self._cap_stop.set()
            if self._cap_queue is not None:
                self._release_mic(self._cap_queue)
                self._cap_queue = None

    def speak(self, text: str) -> None:
        if self._tts is None:
            self._tts = SpeechSynthesizer(self.settings.language)
        self._tts.speak(text)

    # ---------------- dictado de usuario y contraseña (A12) ----------------
    def get_transcriber(self):
        """Whisper se carga una sola vez y se reutiliza (subtítulos y dictado)."""
        if self._transcriber is None:
            self._transcriber = SpeechTranscriber(self.settings.whisper_model, self.settings.language)
        return self._transcriber

    def listen_once(self, timeout_s: float = 8.0, max_phrase_s: float = 6.0) -> Optional[np.ndarray]:
        """Graba UNA frase corta del micrófono (se detiene sola tras una pausa). Devuelve None si no se oyó nada.

        Comparte el micrófono con el monitoreo si ya está abierto. El audio solo vive en memoria."""
        import queue as _queue
        import time as _time
        try:
            mic = self._acquire_mic()
        except Exception as exc:
            raise DictationUnavailable(f"No se pudo abrir el micrófono: {exc}") from exc
        q = mic.subscribe()
        seg = UtteranceSegmenter(silence_s=0.9, max_s=max_phrase_s)
        deadline = _time.monotonic() + timeout_s
        try:
            while _time.monotonic() < deadline:
                try:
                    block = q.get(timeout=0.3)
                except _queue.Empty:
                    continue
                utterance = seg.feed(block)
                if utterance is not None:
                    return utterance
            return seg.flush()
        finally:
            self._release_mic(q)

    def dictate(self, kind: str = "username", waveform: Optional[np.ndarray] = None) -> DictationResult:
        """Dicta un usuario o una contraseña: escucha (o recibe) una frase, la transcribe y la convierte en caracteres.

        `waveform` permite probar sin micrófono. El texto reconocido no se registra en los logs."""
        if waveform is None:
            waveform = self.listen_once()
            if waveform is None:
                return DictationResult(value="", kind=kind)
        try:
            text = self.get_transcriber().transcribe(waveform)
        except ImportError as exc:
            raise DictationUnavailable("Falta faster-whisper para el dictado. Ejecuta: pip install faster-whisper") from exc
        except Exception as exc:
            raise DictationUnavailable(f"No se pudo reconocer la voz: {type(exc).__name__}. "
                                       "Si es la primera vez, ejecuta: python scripts/precache_models.py") from exc
        return normalize_credential(text, kind)

    # ---------------- rostro (A13) ----------------
    def face_engine(self):
        """Motor facial (OpenCV). Se carga la primera vez que se usa. Lanza FaceError si faltan los modelos."""
        if self._face_engine is None:
            from .face import FaceEngine
            self._face_engine = FaceEngine()
        return self._face_engine

    def enroll_face(self, username: str, frames) -> int:
        """Guarda la plantilla facial de `username` (solo vectores, nunca fotos). Devuelve cuántos vectores guardó."""
        from .face import capture_for_enrollment
        vectors = capture_for_enrollment(self.face_engine(), frames)
        self.accounts.enroll_face(username, vectors)
        return len(vectors)

    def login_with_face(self, frames, username: Optional[str] = None):
        """Entrada con el rostro. Devuelve la cuenta o lanza FaceError / AuthError / AccountLocked."""
        from .face import capture_for_login
        return self.accounts.verify_face(capture_for_login(self.face_engine(), frames), username)

    # ---------------- sonidos personalizados ----------------
    def _embed(self, waveform: np.ndarray):
        win = int(WINDOW_SECONDS * SAMPLE_RATE)
        if len(waveform) < win:
            waveform = np.pad(waveform, (0, win - len(waveform)))
        return self.get_model().analyze(waveform)

    def add_custom_example(self, name: str, waveform: np.ndarray) -> int:
        if name != BACKGROUND:
            require_custom_consent(self.settings)       # privacidad: solo con permiso explícito
            if not name.strip() or len(name) > 40:
                raise ValueError("El nombre debe tener entre 1 y 40 caracteres.")
        return self.recognizer.add_example(name.strip() if name != BACKGROUND else name,
                                           self._embed(waveform).frame_embeddings)

    def remove_custom(self, name: str) -> None:
        self.recognizer.remove(name)
        self.engine.mutate(lambda: self.settings.custom_sounds.pop(name, None))
        if self.recognizer.path and self.recognizer.names:
            self.recognizer.save()
        self.save_settings()

    def record_custom_example(self, name: str, seconds: float = 3.0) -> int:
        return self.add_custom_example(name, record_seconds(seconds))

    def add_custom_folder(self, name: str, folder) -> int:
        n = 0
        for f in sorted(Path(folder).glob("*")):
            if f.suffix.lower() in {".wav", ".flac", ".ogg"}:
                n = self.add_custom_example(name, load_audio(f))
        return n

    # Clases de ESC-50 incluidas como "fondo genérico" (se omiten alarmas/sirenas/bocinas
    # porque podrían parecerse al sonido que el usuario quiere registrar).
    BACKGROUND_CLASSES = {"rain", "keyboard_typing", "clock_tick", "wind", "footsteps",
                          "water_drops", "dog", "door_wood_knock", "crying_baby", "glass_breaking"}

    def add_default_background(self, root=None) -> int:
        """Añade ejemplos negativos genéricos (sonidos que NO son el del usuario).

        Es idempotente: si ya se añadieron antes (incluso en otra sesión) no duplica nada."""
        if self.recognizer.default_background_added:
            return 0
        import csv
        from .config import SAMPLES_DIR
        root = Path(root) if root else SAMPLES_DIR / "esc50_mini"
        meta = root / "meta" / "esc50.csv"
        if not meta.exists():
            return 0
        n = 0
        with open(meta, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if row["category"] in self.BACKGROUND_CLASSES:
                    self.add_custom_example(BACKGROUND, load_audio(root / "audio" / row["filename"]))
                    n += 1
        self.recognizer.default_background_added = n > 0
        return n

    def train_custom(self, priority: int = 2, default_background: bool = True) -> dict:
        if default_background:
            self.add_default_background()
        stats = self.recognizer.train()
        def register():
            for name in self.recognizer.names:
                self.settings.custom_sounds.setdefault(name, int(priority))
        self.engine.mutate(register)        # el hilo de audio recorre custom_sounds: se cambia con el candado
        self.save_settings()
        return stats

    # ---------------- A14 · adaptación al hogar ----------------
    def record_feedback(self, key: str, verdict: str, username: str = "", event_ts: Optional[float] = None,
                        now: Optional[float] = None) -> dict:
        """Guarda «Falsa alarma» / «Era ese sonido» y recalcula los ajustes aprendidos."""
        import time as _time
        self.db.add_feedback(key, verdict, _time.time() if now is None else now, username, event_ts)
        return self.relearn(now)

    def relearn(self, now: Optional[float] = None) -> dict:
        """Recalcula `threshold_offsets` con las correcciones y el historial. Si la adaptación está apagada, los borra."""
        import time as _time
        from .adaptation import compute_offsets
        now = _time.time() if now is None else now
        offsets = (compute_offsets(self.db.feedback_list(since=now - 60 * 86400), now,
                                   self.db.search_events(since=now - 7 * 86400, limit=10_000), self.settings)
                   if self.settings.adaptive else {})
        if offsets != self.settings.threshold_offsets:
            self.engine.mutate(lambda: setattr(self.settings, "threshold_offsets", offsets))
            self.save_settings()
        return dict(offsets)

    def close(self) -> None:
        self.stop_monitoring()
        self.stop_captions()
        if self._tts:
            self._tts.close()
        self.db.close()
