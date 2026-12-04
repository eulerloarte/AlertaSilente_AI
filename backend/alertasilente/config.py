"""Configuración global, reglas de alerta y preferencias del usuario.

Módulos del curso: tipos de datos, enumeraciones, dataclasses, diccionarios, JSON,
constantes, validación de entradas y excepciones.
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from enum import IntEnum
from pathlib import Path
from typing import Optional

# --------------------------------------------------------------------------- rutas
# En modo "congelado" (PyInstaller) los recursos de solo lectura viven dentro del paquete
# y los datos del usuario en una carpeta escribible del sistema.
FROZEN = bool(getattr(sys, "frozen", False))
BACKEND_DIR = Path(__file__).resolve().parent.parent
BASE_DIR = Path(getattr(sys, "_MEIPASS", BACKEND_DIR.parent))
MODELS_DIR = BASE_DIR / "models" if FROZEN else BACKEND_DIR / "models"
WEB_DIR = BASE_DIR / "web" if FROZEN else BASE_DIR / "frontend" / "web"
SAMPLES_DIR = BASE_DIR / "samples" if FROZEN else BACKEND_DIR / "samples"


def user_data_dir() -> Path:
    """Carpeta escribible para base de datos, sonidos propios y registros.

    Prioridad: variable ALERTASILENTE_DATA_DIR > carpeta del sistema (si es un .exe)
    > datos existentes en `data/` o `backend/data/` en instalaciones nuevas."""
    override = os.environ.get("ALERTASILENTE_DATA_DIR")
    if override:
        return Path(override)
    if FROZEN:
        base = os.environ.get("APPDATA") or os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        return Path(base) / "AlertaSilente"
    legacy = BASE_DIR / "data"
    return legacy if (BASE_DIR / "frontend").is_dir() and legacy.exists() else BACKEND_DIR / "data"


DATA_DIR = user_data_dir()
DB_PATH = DATA_DIR / "alertasilente.db"
CUSTOM_SOUNDS_PATH = DATA_DIR / "custom_sounds.npz"
LOG_PATH = DATA_DIR / "alertasilente.log"

# --------------------------------------------------------------------------- audio
SAMPLE_RATE = 16_000        # YAMNet y Whisper trabajan a 16 kHz
WINDOW_SECONDS = 2.0        # ventana de análisis
HOP_SECONDS = 0.5           # avance entre ventanas
SILENCE_DBFS = -65.0        # por debajo de esto no se analiza (ahorra CPU)
YAMNET_HANDLE = "https://tfhub.dev/google/yamnet/1"

# Valores permitidos para las preferencias (validación de entradas)
WHISPER_MODELS = ("tiny", "base", "small", "medium")
THEMES = ("auto", "light", "dark")
FONT_SCALE_RANGE = (0.8, 2.0)
CONFIRM_N_MAX = 10
RETENTION_DAYS_MAX = 3650


class Priority(IntEnum):
    LOW = 1
    NORMAL = 2
    HIGH = 3
    CRITICAL = 4

    @property
    def label_es(self) -> str:
        return {1: "Baja", 2: "Normal", 3: "Alta", 4: "Crítica"}[int(self)]

    @classmethod
    def parse(cls, value) -> "Optional[Priority]":
        """Convierte un entero/cadena a Priority; devuelve None si no es una prioridad válida."""
        try:
            return cls(int(value))
        except (TypeError, ValueError):
            return None

    @classmethod
    def coerce(cls, value, default: "Optional[Priority]" = None) -> "Priority":
        """Como `parse`, pero nunca devuelve None: usa `default` (o NORMAL) si el valor no es válido."""
        parsed = cls.parse(value)
        if parsed is not None:
            return parsed
        return default if default is not None else cls.NORMAL


# Patrón de vibración (ms) por prioridad: [espera, vibra, pausa, vibra, ...]
VIBRATION_BY_PRIORITY = {
    Priority.LOW: (0, 200),
    Priority.NORMAL: (0, 300, 200, 300),
    Priority.HIGH: (0, 500, 200, 500, 200, 500),
    Priority.CRITICAL: (0, 800, 200, 800, 200, 800, 200, 800),
}


@dataclass(frozen=True)
class AlertRule:
    key: str
    label_es: str
    message_es: str
    patterns: tuple          # nombres de clases de YAMNet que activan la regla
    priority: Priority
    min_confidence: float
    cooldown_s: float
    color: str
    icon: str
    confirm_windows: Optional[int] = None   # k de "k de n"; None = usa el valor global del motor
    rivals: tuple = ()       # A11 · clases "rivales": si suenan casi tan fuerte como la regla, no es esa regla
    default_on: bool = True  # False = categoría experimental o muy frecuente: la persona la activa si la quiere


# A11 · Exclusión por clase rival: la ventana no cuenta como acierto si alguna clase rival alcanza
# RIVAL_RATIO veces el puntaje de la regla. Calibrado en el conjunto de DESARROLLO (folds 1-3 de ESC-50).
RIVAL_RATIO = 0.6

_SIRENS = ("Siren", "Civil defense siren", "Emergency vehicle", "Police car (siren)", "Ambulance (siren)",
           "Fire engine, fire truck (siren)")
_LIQUID = ("Liquid", "Pour", "Fill (with liquid)", "Drip", "Water", "Water tap, faucet", "Toilet flush",
           "Splash, splatter")

# Umbrales (min_confidence) calibrados en DESARROLLO con F-beta (beta mayor = se prefiere no perder eventos en
# las categorías de seguridad). Las categorías sin clase en ESC-50 conservan un umbral conservador y se fijó
# que no superen 0,3 % de falsos positivos por clip en desarrollo. Ver docs/EVALUACION.md.
_RULES = [
    AlertRule("doorbell", "Timbre", "Alguien podría estar tocando el timbre",
              ("Doorbell", "Ding-dong"), Priority.NORMAL, 0.35, 8, "#2E86DE", "bell",
              rivals=("Church bell", "Change ringing (campanology)")),
    AlertRule("knock", "Golpes en la puerta", "Alguien podría estar golpeando la puerta",
              ("Knock",), Priority.NORMAL, 0.25, 8, "#8E44AD", "door", rivals=("Walk, footsteps",)),
    AlertRule("siren", "Sirena", "Se detecta una sirena cercana", _SIRENS,
              Priority.HIGH, 0.60, 6, "#E67E22", "siren",
              rivals=("Vehicle horn, car horn, honking", "Air horn, truck horn")),
    AlertRule("fire_alarm", "Alarma de incendio", "Posible alarma de incendio o humo",
              ("Smoke detector, smoke alarm", "Fire alarm"),
              Priority.CRITICAL, 0.30, 5, "#C0392B", "flame", rivals=("Alarm clock",)),
    AlertRule("alarm", "Alarma / despertador", "Suena una alarma o un despertador",
              ("Alarm", "Alarm clock", "Buzzer", "Car alarm"), Priority.HIGH, 0.30, 8, "#D35400", "alarm",
              rivals=_SIRENS + ("Insect", "Cricket")),
    AlertRule("baby_cry", "Llanto de bebé", "Se escucha el llanto de un bebé",
              ("Baby cry, infant cry", "Crying, sobbing"), Priority.HIGH, 0.30, 10, "#16A085", "baby",
              rivals=("Cat", "Meow", "Caterwaul")),
    AlertRule("dog_bark", "Ladrido", "Un perro está ladrando",
              ("Bark", "Dog", "Yip", "Howl"), Priority.LOW, 0.60, 15, "#7F8C8D", "paw",
              rivals=("Chicken, rooster", "Crowing, cock-a-doodle-doo", "Pig", "Cat", "Meow")),
    AlertRule("phone", "Teléfono", "Suena un teléfono",
              ("Telephone bell ringing", "Ringtone", "Telephone"), Priority.NORMAL, 0.40, 8, "#2980B9", "phone",
              rivals=("Alarm clock", "Alarm")),
    AlertRule("glass_break", "Vidrio roto", "Se detectó un vidrio rompiéndose",
              ("Shatter", "Glass", "Breaking"), Priority.HIGH, 0.30, 10, "#B03A2E", "burst", 1,  # breve: 1 ventana
              rivals=_LIQUID),
    AlertRule("car_horn", "Bocina de auto", "Se escucha una bocina de vehículo",
              ("Vehicle horn, car horn, honking", "Air horn, truck horn", "Toot"), Priority.NORMAL, 0.25, 8,
              "#34495E", "car", rivals=_SIRENS),
    # ---- categorías nuevas (edición 3) ----
    AlertRule("explosion", "Explosión o disparo", "Se escuchó una explosión, un disparo o pirotecnia",
              ("Explosion", "Gunshot, gunfire", "Machine gun", "Artillery fire", "Fireworks", "Firecracker"),
              Priority.HIGH, 0.75, 10, "#922B21", "boom", 1, rivals=("Thunder", "Thunderstorm", "Cap gun")),
    AlertRule("scream", "Grito o pedido de ayuda", "Alguien está gritando cerca",
              ("Screaming", "Shout", "Yell", "Children shouting", "Bellow"), Priority.HIGH, 0.45, 10,
              "#A93226", "megaphone", rivals=("Laughter", "Belly laugh", "Cheering")),
    AlertRule("water", "Agua corriendo", "Parece que hay un caño o una ducha abiertos",
              ("Water tap, faucet", "Sink (filling or washing)", "Bathtub (filling or washing)"),
              Priority.NORMAL, 0.25, 30, "#1F78B4", "drop", 3,
              rivals=("Toilet flush", "Rain", "Rain on surface", "Toothbrush", "Electric toothbrush")),
    AlertRule("boiling", "Olla o tetera hirviendo", "Algo está hirviendo o silba la tetera",
              ("Boiling", "Steam whistle"), Priority.NORMAL, 0.40, 30, "#CA6F1E", "pot", 3),
    AlertRule("appliance", "Pitido de electrodoméstico", "Un microondas u otro aparato terminó (pitido)",
              ("Microwave oven", "Beep, bleep"), Priority.LOW, 0.45, 20, "#5D6D7E", "microwave",
              rivals=("Alarm clock", "Alarm", "Smoke detector, smoke alarm", "Fire alarm", "Reversing beeps")),
    AlertRule("reversing", "Vehículo retrocediendo", "Un vehículo está dando marcha atrás cerca",
              ("Reversing beeps",), Priority.NORMAL, 0.40, 15, "#7D6608", "truck"),
    AlertRule("thunder", "Tormenta o trueno", "Hay truenos cerca",
              ("Thunder", "Thunderstorm"), Priority.LOW, 0.55, 60, "#5B2C6F", "storm", default_on=False),
    AlertRule("cat", "Maullido", "Un gato está maullando",
              ("Cat", "Meow", "Caterwaul"), Priority.LOW, 0.75, 20, "#AF601A", "cat", default_on=False),
    AlertRule("fire", "Crepitar de fuego (experimental)", "Posible fuego crepitando: comprueba con la vista",
              ("Fire", "Crackle"), Priority.HIGH, 0.15, 20, "#E74C3C", "flame", 3,
              rivals=("Crumpling, crinkling", "Typing", "Rain", "Frying (food)", "Fireworks", "Explosion"),
              default_on=False),
    AlertRule("speech", "Alguien está hablando", "Una persona habla cerca de ti",
              ("Speech", "Child speech, kid speaking", "Conversation", "Narration, monologue"), Priority.LOW,
              0.85, 30, "#2471A3", "speech", 3, default_on=False),
]
DEFAULT_RULES: dict = {r.key: r for r in _RULES}
RULE_KEYS = tuple(DEFAULT_RULES)
DEFAULT_OFF = tuple(r.key for r in _RULES if not r.default_on)
RULES_VERSION = 3   # sube cuando se agregan categorías: los ajustes guardados reciben las nuevas desactivadas por defecto


# --------------------------------------------------------------------------- preferencias
PLACES = ("casa", "bebe", "noche", "calle", "trabajo")    # A15 · perfiles de lugar (iguales que en la app)
MAX_THRESHOLD_OFFSET = 0.15    # A14 · lo más que puede subir el umbral de un sonido por aprendizaje


def _clean_offsets(raw) -> dict:
    out = {}
    for k, v in (raw or {}).items() if isinstance(raw, dict) else ():
        if isinstance(k, str) and len(k) <= 80 and not isinstance(v, bool) and isinstance(v, (int, float)):
            v = round(min(MAX_THRESHOLD_OFFSET, max(0.0, float(v))), 4)
            if v > 0:
                out[k] = v
    return out


@dataclass
class Settings:
    """Preferencias de accesibilidad (se guardan en SQLite como JSON)."""
    sensitivity: float = 0.5                         # 0 = menos alertas, 1 = más alertas
    disabled: list = field(default_factory=lambda: list(DEFAULT_OFF))   # claves de reglas desactivadas
    priority_overrides: dict = field(default_factory=dict)   # clave -> prioridad (int)
    custom_sounds: dict = field(default_factory=dict)        # nombre -> prioridad (int)
    flash_enabled: bool = True
    vibration_enabled: bool = True
    ntfy_url: str = ""         # ej. https://ntfy.sh/mi-tema-secreto (vibra el celular)
    light_url: str = ""        # URL de foco/relé inteligente (opcional)
    high_contrast: bool = False
    font_scale: float = 1.0
    whisper_model: str = "base"
    language: str = "es"
    confirm_k: int = 2         # consenso temporal: k aciertos ...
    confirm_n: int = 3         # ... dentro de las últimas n ventanas
    retention_days: int = 30   # 0 = no conservar historial
    consent_custom_recording: bool = False   # permiso explícito para grabar ejemplos con el micrófono
    theme: str = "auto"        # auto | light | dark (la interfaz de escritorio y la web)
    threshold_offsets: dict = field(default_factory=dict)   # A14 · clave -> cuánto sube su umbral (aprendido del hogar)
    adaptive: bool = True      # A14 · aprender de «Falsa alarma» / «Era ese sonido»
    ambient_filter: bool = True   # A15 · restar el ruido de fondo constante de cada lugar
    place: str = "casa"        # A15 · perfil de lugar activo (casa, bebe, noche, calle, trabajo)
    rules_version: int = RULES_VERSION   # versión del catálogo de reglas con que se guardaron estos ajustes

    # ---------- serialización ----------
    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, text: str | None) -> "Settings":
        if not text:
            return cls()
        try:
            raw = json.loads(text)
        except json.JSONDecodeError:
            return cls()
        if not isinstance(raw, dict):
            return cls()
        known = {f.name for f in fields(cls)}
        if not isinstance(raw.get("rules_version"), int) or raw.get("rules_version", 0) < RULES_VERSION:
            # Ajustes de una edición anterior: las categorías nuevas que vienen apagadas siguen apagadas.
            old = raw.get("disabled") if isinstance(raw.get("disabled"), list) else []
            raw["disabled"] = list(dict.fromkeys(list(old) + list(DEFAULT_OFF)))
            raw["rules_version"] = RULES_VERSION
        try:
            return cls(**{k: v for k, v in raw.items() if k in known}).sanitized()
        except TypeError:
            return cls()

    # ---------- validación (Módulo: validación de entradas) ----------
    def validate(self) -> list:
        """Devuelve la lista de problemas encontrados (vacía si todo es válido)."""
        problems = []
        if not isinstance(self.sensitivity, (int, float)) or not 0.0 <= self.sensitivity <= 1.0:
            problems.append("La sensibilidad debe estar entre 0 y 1.")
        lo, hi = FONT_SCALE_RANGE
        if not isinstance(self.font_scale, (int, float)) or not lo <= self.font_scale <= hi:
            problems.append(f"El tamaño de letra debe estar entre {lo} y {hi}.")
        if not (isinstance(self.confirm_n, int) and 1 <= self.confirm_n <= CONFIRM_N_MAX):
            problems.append(f"confirm_n debe ser un entero entre 1 y {CONFIRM_N_MAX}.")
        elif not (isinstance(self.confirm_k, int) and 1 <= self.confirm_k <= self.confirm_n):
            problems.append("confirm_k debe ser un entero entre 1 y confirm_n.")
        if self.whisper_model not in WHISPER_MODELS:
            problems.append(f"Modelo Whisper desconocido: {self.whisper_model!r}.")
        if not (isinstance(self.retention_days, int) and 0 <= self.retention_days <= RETENTION_DAYS_MAX):
            problems.append("Los días de conservación deben estar entre 0 y 3650.")
        if self.theme not in THEMES:
            problems.append(f"Tema desconocido: {self.theme!r}.")
        for key in self.disabled:
            if key not in DEFAULT_RULES:
                problems.append(f"Categoría desconocida en 'disabled': {key!r}.")
        for key, prio in self.priority_overrides.items():
            if key not in DEFAULT_RULES or Priority.parse(prio) is None:
                problems.append(f"Prioridad inválida para {key!r}.")
        for key, off in (self.threshold_offsets or {}).items():
            if (not isinstance(key, str) or isinstance(off, bool) or not isinstance(off, (int, float))
                    or not 0.0 <= float(off) <= MAX_THRESHOLD_OFFSET):
                problems.append(f"Ajuste aprendido inválido para {key!r}.")
        for url_field in ("ntfy_url", "light_url"):
            url = getattr(self, url_field).strip()
            if url and not url.lower().startswith(("http://", "https://")):
                problems.append(f"{url_field} debe empezar con http:// o https://.")
        return problems

    def sanitized(self) -> "Settings":
        """Copia corregida: recorta valores fuera de rango y descarta entradas inválidas."""
        def num(value, default, lo, hi, cast=float):
            try:
                return min(hi, max(lo, cast(value)))
            except (TypeError, ValueError):
                return default

        n = num(self.confirm_n, 3, 1, CONFIRM_N_MAX, int)
        clean = Settings(
            sensitivity=num(self.sensitivity, 0.5, 0.0, 1.0),
            disabled=[k for k in (self.disabled or []) if k in DEFAULT_RULES],
            priority_overrides={k: int(Priority.coerce(v)) for k, v in (self.priority_overrides or {}).items()
                                if k in DEFAULT_RULES},
            custom_sounds={str(k): int(Priority.coerce(v)) for k, v in (self.custom_sounds or {}).items()},
            flash_enabled=bool(self.flash_enabled), vibration_enabled=bool(self.vibration_enabled),
            ntfy_url=_clean_url(self.ntfy_url), light_url=_clean_url(self.light_url),
            high_contrast=bool(self.high_contrast),
            font_scale=num(self.font_scale, 1.0, *FONT_SCALE_RANGE),
            whisper_model=self.whisper_model if self.whisper_model in WHISPER_MODELS else "base",
            language=(self.language if isinstance(self.language, str) and 2 <= len(self.language) <= 5 else "es"),
            confirm_k=num(self.confirm_k, 2, 1, n, int), confirm_n=n,
            retention_days=num(self.retention_days, 30, 0, RETENTION_DAYS_MAX, int),
            consent_custom_recording=bool(self.consent_custom_recording),
            theme=self.theme if self.theme in THEMES else "auto",
            threshold_offsets=_clean_offsets(self.threshold_offsets),
            adaptive=bool(self.adaptive),
            ambient_filter=bool(self.ambient_filter),
            place=self.place if self.place in PLACES else "casa",
            rules_version=RULES_VERSION,
        )
        return clean

    # ---------- consultas ----------
    def is_enabled(self, key: str) -> bool:
        return key not in self.disabled

    def priority_for(self, rule: AlertRule) -> Priority:
        return Priority.coerce(self.priority_overrides.get(rule.key, rule.priority), default=rule.priority)

    def threshold_for(self, min_confidence: float, key: Optional[str] = None) -> float:
        """A4 · Umbral efectivo. Sensibilidad alta baja el umbral; sensibilidad baja lo sube.

        umbral = min_confianza + (0.5 - sensibilidad) * 0.4 + ajuste_aprendido[clave] (A14), recortado a [0.05, 0.95]."""
        thr = min_confidence + (0.5 - self.sensitivity) * 0.4
        if key is not None:
            thr += float(self.threshold_offsets.get(key, 0.0))
        return min(0.95, max(0.05, thr))


def _clean_url(value) -> str:
    return value.strip() if isinstance(value, str) else ""
