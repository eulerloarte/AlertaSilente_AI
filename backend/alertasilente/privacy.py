"""Privacidad por diseño: qué se guarda, consentimiento y borrado total.

Reglas del proyecto (se verifican en tests/test_privacy.py):
1. El audio crudo NUNCA se escribe en disco ni en la base de datos.
2. Los sonidos propios solo guardan características numéricas (embeddings), y solo si la persona
   dio su consentimiento explícito.
3. La persona puede borrar historial, sonidos propios y ajustes en cualquier momento.
4. Los avisos al celular/foco solo se envían a las direcciones http(s) que la persona configuró.
"""
from __future__ import annotations

from urllib.parse import urlparse

from .config import Settings

DATA_NOTICE = (
    "AlertaSilente procesa el audio del micrófono en este dispositivo y no lo guarda.\n"
    "Se guarda únicamente: tus ajustes, el historial de alertas (hora, tipo, confianza) y, si lo "
    "autorizas, características numéricas de tus sonidos personalizados (no se puede reconstruir el audio).\n"
    "Los subtítulos funcionan sin internet. Solo se usa la red si configuras un aviso al celular o a un foco."
)


class ConsentRequired(PermissionError):
    """Se intentó grabar un sonido propio sin consentimiento."""


def require_custom_consent(settings: Settings) -> None:
    if not settings.consent_custom_recording:
        raise ConsentRequired(
            "Para registrar un sonido propio debes autorizarlo antes (Ajustes > Privacidad). "
            "Solo se guardan características numéricas, nunca el audio.")


def is_safe_webhook(url: str) -> bool:
    """Acepta solo http/https con servidor; rechaza file://, ftp://, javascript:, cadenas vacías, etc."""
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def wipe_all(services) -> dict:
    """Borra historial, sonidos propios (memoria y archivo), cuentas y ajustes de la persona."""
    removed_events = services.db.clear_history()
    services.db.clear_feedback()                   # correcciones de A14 (también son datos de la persona)
    services.recognizer.clear()
    path = services.recognizer.path
    file_removed = False
    if path and path.exists():
        path.unlink()
        file_removed = True
    services.db.set_pref("settings", "")
    accounts_removed = services.accounts.wipe()
    services.settings.__dict__.update(Settings().__dict__)
    return {"events": removed_events, "custom_file_removed": file_removed, "accounts": accounts_removed}
