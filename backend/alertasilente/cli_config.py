"""Configuración interactiva por consola: entrada con `input()`, validación y salida con `print()`.

Es el módulo del proyecto que ejemplifica el Módulo 1 del curso (entrada/salida y validación).
Todas las funciones reciben `input_fn` y `print_fn`, así las pruebas automáticas simulan al usuario.
"""
from __future__ import annotations

from typing import Callable

from .config import (CONFIRM_N_MAX, DEFAULT_RULES, FONT_SCALE_RANGE, RETENTION_DAYS_MAX, WHISPER_MODELS,
                     Priority, Settings)
from .privacy import DATA_NOTICE, is_safe_webhook

MAX_ATTEMPTS = 3


class InputAborted(Exception):
    """La persona agotó los intentos o escribió 'cancelar'."""


def _read(prompt: str, input_fn, print_fn):
    input_fn = input_fn or input          # se resuelven al llamar (no al definir) para poder simular al usuario
    try:
        raw = input_fn(prompt)
    except EOFError:
        raise InputAborted("Entrada terminada.") from None
    raw = raw.strip()
    if raw.lower() in {"cancelar", "salir", "q"}:
        raise InputAborted("Cancelado por la persona.")
    return raw


def ask_float(prompt, lo, hi, default=None, input_fn=None, print_fn=None) -> float:
    """Pide un número decimal en [lo, hi]. Enter acepta `default`. Reintenta hasta MAX_ATTEMPTS veces."""
    print_fn = print_fn or print
    for _ in range(MAX_ATTEMPTS):
        raw = _read(f"{prompt} [{lo}-{hi}]" + (f" (Enter = {default})" if default is not None else "") + ": ",
                    input_fn, print_fn)
        if raw == "" and default is not None:
            return float(default)
        try:
            value = float(raw.replace(",", "."))
        except ValueError:
            print_fn("  No es un número. Ejemplo: 0.5")
            continue
        if value != value or not lo <= value <= hi:
            print_fn(f"  Fuera de rango: debe estar entre {lo} y {hi}.")
            continue
        return value
    raise InputAborted("Demasiados intentos inválidos.")


def ask_int(prompt, lo, hi, default=None, input_fn=None, print_fn=None) -> int:
    print_fn = print_fn or print
    for _ in range(MAX_ATTEMPTS):
        raw = _read(f"{prompt} [{lo}-{hi}]" + (f" (Enter = {default})" if default is not None else "") + ": ",
                    input_fn, print_fn)
        if raw == "" and default is not None:
            return int(default)
        try:
            value = int(raw)
        except ValueError:
            print_fn("  Escribe un número entero, por ejemplo 3.")
            continue
        if not lo <= value <= hi:
            print_fn(f"  Fuera de rango: debe estar entre {lo} y {hi}.")
            continue
        return value
    raise InputAborted("Demasiados intentos inválidos.")


def ask_yes_no(prompt, default=None, input_fn=None, print_fn=None) -> bool:
    print_fn = print_fn or print
    hint = "s/n" if default is None else ("S/n" if default else "s/N")
    for _ in range(MAX_ATTEMPTS):
        raw = _read(f"{prompt} ({hint}): ", input_fn, print_fn).lower()
        if raw == "" and default is not None:
            return default
        if raw in {"s", "si", "sí", "y", "yes"}:
            return True
        if raw in {"n", "no"}:
            return False
        print_fn("  Responde con 's' (sí) o 'n' (no).")
    raise InputAborted("Demasiados intentos inválidos.")


def ask_choice(prompt, options, default=None, input_fn=None, print_fn=None) -> str:
    print_fn = print_fn or print
    options = list(options)
    for _ in range(MAX_ATTEMPTS):
        raw = _read(f"{prompt} ({'/'.join(options)})" + (f" (Enter = {default})" if default else "") + ": ",
                    input_fn, print_fn).lower()
        if raw == "" and default:
            return default
        if raw in options:
            return raw
        print_fn(f"  Opción no válida. Elige una de: {', '.join(options)}.")
    raise InputAborted("Demasiados intentos inválidos.")


def ask_url(prompt, default="", input_fn=None, print_fn=None) -> str:
    """URL http(s) o vacío (= desactivar)."""
    print_fn = print_fn or print
    for _ in range(MAX_ATTEMPTS):
        raw = _read(f"{prompt} (vacío = desactivado): ", input_fn, print_fn)
        if raw == "":
            return ""
        if is_safe_webhook(raw):
            return raw
        print_fn("  La dirección debe empezar con http:// o https://")
    raise InputAborted("Demasiados intentos inválidos.")


def configure_settings(settings: Settings, input_fn: Callable = None, print_fn: Callable = None) -> Settings:
    """Recorre las preferencias, valida cada respuesta y devuelve una copia nueva (no modifica la original).

    Si la persona cancela, se devuelve la configuración original sin cambios."""
    print_fn = print_fn or print
    print_fn(DATA_NOTICE)
    print_fn("\nConfiguración (escribe 'cancelar' para salir sin cambios)\n")
    new = Settings.from_json(settings.to_json())
    try:
        new.sensitivity = ask_float("Sensibilidad (0 = menos avisos, 1 = más avisos)", 0.0, 1.0,
                                    settings.sensitivity, input_fn, print_fn)
        new.confirm_n = ask_int("Ventanas que se recuerdan (n)", 1, CONFIRM_N_MAX, settings.confirm_n,
                                input_fn, print_fn)
        new.confirm_k = ask_int("Aciertos necesarios para avisar (k)", 1, new.confirm_n,
                                min(settings.confirm_k, new.confirm_n), input_fn, print_fn)
        new.font_scale = ask_float("Tamaño de letra (1.0 = normal)", *FONT_SCALE_RANGE, settings.font_scale,
                                   input_fn, print_fn)
        new.high_contrast = ask_yes_no("¿Alto contraste?", settings.high_contrast, input_fn, print_fn)
        new.flash_enabled = ask_yes_no("¿Destello de pantalla?", settings.flash_enabled, input_fn, print_fn)
        new.vibration_enabled = ask_yes_no("¿Vibración en el celular?", settings.vibration_enabled,
                                           input_fn, print_fn)
        new.whisper_model = ask_choice("Modelo de subtítulos", WHISPER_MODELS, settings.whisper_model,
                                       input_fn, print_fn)
        new.retention_days = ask_int("Días que se conserva el historial (0 = no guardar)", 0,
                                     RETENTION_DAYS_MAX, settings.retention_days, input_fn, print_fn)
        new.consent_custom_recording = ask_yes_no(
            "¿Autorizas guardar características numéricas de tus sonidos personalizados?",
            settings.consent_custom_recording, input_fn, print_fn)
        if ask_yes_no("¿Configurar avisos a celular/foco por internet?", False, input_fn, print_fn):
            new.ntfy_url = ask_url("Dirección ntfy", input_fn=input_fn, print_fn=print_fn)
            new.light_url = ask_url("Dirección del foco (puede usar {color}, {priority}, {key})",
                                    input_fn=input_fn, print_fn=print_fn)
        if ask_yes_no("¿Desactivar alguna categoría?", False, input_fn, print_fn):
            keys = list(DEFAULT_RULES)
            print_fn("  Categorías: " + ", ".join(keys))
            while True:
                key = _read("  Categoría a alternar (Enter = terminar): ", input_fn, print_fn).lower()
                if key == "":
                    break
                if key not in DEFAULT_RULES:
                    print_fn("  No existe esa categoría.")
                elif key in new.disabled:
                    new.disabled.remove(key)
                    print_fn(f"  {key}: activada")
                else:
                    new.disabled.append(key)
                    print_fn(f"  {key}: desactivada")
    except InputAborted as exc:
        print_fn(f"\n{exc} No se guardó ningún cambio.")
        return settings
    problems = new.validate()
    if problems:                                  # no debería ocurrir, pero se comprueba antes de guardar
        print_fn("Hay valores inválidos: " + " ".join(problems))
        return settings
    print_fn("\nConfiguración lista.")
    return new


def priority_menu_label(p: Priority) -> str:
    return f"{int(p)} = {p.label_es}"
