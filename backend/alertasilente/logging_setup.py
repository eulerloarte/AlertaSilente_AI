"""Registro de eventos de la aplicación (archivo rotativo + consola).

Nunca se registra audio ni transcripciones: solo eventos técnicos (inicio, errores, alertas emitidas).
"""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

from .config import LOG_PATH

_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
_configured = False


def setup_logging(path: Optional[Path] = None, level: int = logging.INFO, console: bool = False) -> logging.Logger:
    """Configura el logger raíz de la aplicación una sola vez (idempotente)."""
    global _configured
    logger = logging.getLogger("alertasilente")
    if _configured:
        return logger
    logger.setLevel(level)
    logger.propagate = False
    try:
        target = Path(path or LOG_PATH)
        target.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(target, maxBytes=500_000, backupCount=2, encoding="utf-8")
        handler.setFormatter(logging.Formatter(_FORMAT))
        logger.addHandler(handler)
    except OSError:                      # carpeta de solo lectura: se continúa sin archivo
        logger.addHandler(logging.NullHandler())
    if console:
        stream = logging.StreamHandler()
        stream.setFormatter(logging.Formatter(_FORMAT))
        logger.addHandler(stream)
    _configured = True
    return logger


def reset_logging_for_tests() -> None:
    """Quita los manejadores (permite reconfigurar en pruebas)."""
    global _configured
    logger = logging.getLogger("alertasilente")
    for h in list(logger.handlers):
        h.close()
        logger.removeHandler(h)
    _configured = False
