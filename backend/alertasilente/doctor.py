"""Diagnóstico del entorno: dice qué funciona y qué falta, con mensajes en español.

Módulos del curso: funciones, listas de tuplas, excepciones, importaciones dinámicas, archivos.
"""
from __future__ import annotations

import importlib
import importlib.util
import sys
import tempfile
from typing import Callable

from pathlib import Path

from .config import WEB_DIR, DATA_DIR, MODELS_DIR



def _import_check(module: str, required: bool, hint: str):
    try:
        mod = importlib.import_module(module)
        return True, f"{module} {getattr(mod, '__version__', '')}".strip(), required
    except Exception as exc:
        if module == "sounddevice" and isinstance(exc, OSError):
            hint = "Falta la biblioteca del sistema PortAudio (Linux: sudo apt install libportaudio2)."
        return False, f"{module}: no disponible ({type(exc).__name__}). {hint}", required


def collect_checks() -> list:
    """Devuelve una lista de (nombre, ok, detalle, obligatorio)."""
    checks = []
    ok = sys.version_info >= (3, 9)
    checks.append(("Python >= 3.9", ok, f"Python {sys.version.split()[0]}", True))
    for module, required, hint in [
        ("numpy", True, "pip install numpy"),
        ("soundfile", True, "pip install soundfile"),
        ("PySide6", False, "pip install PySide6 (solo para la interfaz gráfica)"),
        ("sounddevice", False, "pip install sounddevice (solo para el micrófono)"),
        ("faster_whisper", False, "pip install faster-whisper (solo para subtítulos)"),
        ("pyttsx3", False, "pip install pyttsx3 (solo para voz sintética)"),
        ("cryptography", False, "pip install cryptography (solo para usar la app en el celular con HTTPS)"),
        ("segno", False, "pip install segno (solo para el código QR del celular)"),
    ]:
        good, detail, req = _import_check(module, required, hint)
        checks.append((module, good, detail, req))
    tflite = any(importlib.util.find_spec(m) for m in ("ai_edge_litert", "tflite_runtime", "tensorflow"))
    checks.append(("Intérprete TFLite", tflite, "ai-edge-litert / tflite-runtime / tensorflow"
                   if tflite else "Instala: pip install ai-edge-litert", True))
    web_ok = (WEB_DIR / "index.html").is_file() and (WEB_DIR / "model" / "yamnet.tflite").is_file()
    checks.append(("App web para el celular", web_ok, str(WEB_DIR) if web_ok else
                   "Faltan archivos de web/: ejecuta python scripts/build_web_assets.py", False))
    model_ok = (MODELS_DIR / "yamnet.tflite").is_file() and (MODELS_DIR / "yamnet_class_map.csv").is_file()
    checks.append(("Modelo YAMNet local", model_ok,
                   str(MODELS_DIR / "yamnet.tflite") if model_ok else "Ejecuta: python scripts/precache_models.py", True))
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=DATA_DIR):
            pass
        checks.append(("Carpeta de datos escribible", True, str(DATA_DIR), True))
    except OSError as exc:
        checks.append(("Carpeta de datos escribible", False, f"{DATA_DIR}: {exc}", True))
    try:
        from .audio_io import list_input_devices
        devices = list_input_devices()
        checks.append(("Micrófono", bool(devices), f"{len(devices)} dispositivo(s) de entrada"
                       if devices else "No se detectó micrófono (usa --file o --demo)", False))
    except Exception as exc:
        checks.append(("Micrófono", False, str(exc), False))
    checks.extend(environment_checks())
    return checks


# ----------------------------------------------------------------------------- edición 4: entorno y red
def environment_checks(data_dir=None) -> list:
    """Problemas típicos al llevar el proyecto a otra PC o a otra red (ver docs/COMO_EJECUTAR_Y_PROBAR.md)."""
    out = []
    data_dir = DATA_DIR if data_dir is None else data_dir
    face_ok = all((MODELS_DIR / "face" / f).is_file() for f in ("face_detection_yunet_2023mar.onnx",
                                                                "face_recognition_sface_2021dec_int8.onnx"))
    out.append(("Modelos de rostro", face_ok, str(MODELS_DIR / "face") if face_ok else
                "Faltan: ejecuta python scripts/precache_models.py (solo para entrar con el rostro)", False))
    try:
        from .webserver import candidate_ips, certificate_mismatch, mdns_name
        cands = candidate_ips()
        if cands:
            best = cands[0]
            extra = f" (otras: {', '.join(c['ip'] for c in cands[1:4])})" if len(cands) > 1 else ""
            virtual = best["score"] < 0
            out.append(("IP para los teléfonos", not virtual, f"{best['ip']}{extra}" if not virtual else
                        f"{best['ip']} parece un adaptador virtual ({best['adapter']}). Desactiva VPN/WSL o conecta el Wi-Fi.",
                        False))
        else:
            out.append(("IP para los teléfonos", False, "Sin red: los teléfonos no podrán conectarse (la PC sí funciona).", False))
        old = certificate_mismatch(Path(data_dir) / "cert")
        out.append(("Certificado HTTPS", old is None, "corresponde a esta red" if old is None else
                    f"era de otra red/PC ({old}); se regenerará solo al activar los teléfonos", False))
        zc = importlib.util.find_spec("zeroconf") is not None
        out.append(("Nombre en la red (mDNS)", zc, mdns_name() if zc else
                    "opcional: pip install zeroconf para una dirección que no cambia con la IP", False))
    except Exception as exc:                                     # pragma: no cover
        out.append(("Red local", False, str(exc), False))
    for port, what in ((8767, "ventana de la PC"), (8443, "teléfonos")):
        out.append((f"Puerto {port} libre", port_free(port), what if port_free(port) else
                    f"ocupado: otra copia de AlertaSilente u otro programa ({what}); se usará otro puerto", False))
    return out


def port_free(port: int, host: str = "127.0.0.1") -> bool:
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def mic_test(seconds: float = 2.0, recorder: Callable = None) -> tuple:
    """Prueba REAL del micrófono: graba unos segundos (en memoria, no se guarda) y mide el nivel.

    Devuelve (ok, mensaje). Distingue: sin biblioteca, sin dispositivo, ocupado/sin permiso y silencio total."""
    try:
        if recorder is None:
            from .audio_io import record_seconds as recorder
        audio = recorder(seconds)
    except ImportError:
        return False, "Falta sounddevice: pip install sounddevice"
    except Exception as exc:
        text = str(exc).lower()
        if "invalid" in text or "no default" in text or "device" in text and "unavailable" in text:
            return False, "No hay micrófono predeterminado. Elige uno en Configuración → Sistema → Sonido → Entrada."
        if "busy" in text or "in use" in text or "unanticipated host error" in text or "permission" in text:
            return False, ("Windows no deja usar el micrófono u otra app lo tiene ocupado. Revisa Configuración → "
                           "Privacidad y seguridad → Micrófono (activa «aplicaciones de escritorio») y cierra Zoom/WhatsApp.")
        return False, f"No se pudo grabar: {exc}"
    from .audio_io import rms_dbfs
    import numpy as np
    level = rms_dbfs(np.asarray(audio, dtype=np.float32))
    peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
    if level < -85 or peak < 1e-4:
        return False, (f"Silencio total ({level:.0f} dBFS): el micrófono está silenciado, desactivado en Windows o "
                       "es otro dispositivo. Revisa el nivel de entrada.")
    if peak >= 0.999:
        return True, f"Funciona, pero satura ({level:.0f} dBFS): baja la ganancia de entrada."
    return True, f"Funciona: nivel {level:.0f} dBFS, pico {peak:.2f}."


def run_doctor(say: Callable = print, mic: bool = False) -> bool:
    """Imprime el diagnóstico. Devuelve True si no falta nada OBLIGATORIO. `mic=True` hace la prueba real de 2 s."""
    all_required_ok = True
    say("Diagnóstico de AlertaSilente AI\n")
    checks = collect_checks()
    if mic:
        say("  Probando el micrófono 2 segundos: habla o aplaude…")
        ok, msg = mic_test()
        checks.append(("Prueba real del micrófono", ok, msg, False))
    for name, ok, detail, required in checks:
        mark = "OK " if ok else ("FALTA" if required else "aviso")
        say(f"  [{mark:5}] {name:30} {detail}")
        all_required_ok &= ok or not required
    say("\n" + ("Todo lo obligatorio está listo." if all_required_ok else
                "Falta algo obligatorio: revisa las líneas marcadas FALTA."))
    return all_required_ok
