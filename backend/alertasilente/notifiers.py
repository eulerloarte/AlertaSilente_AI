"""Salidas multisensoriales: consola, interfaz (luz/pantalla), celular (vibración) y foco.

Módulo del curso: patrón Observer/Strategy, herencia, hilos, HTTP con la librería estándar.
"""
from __future__ import annotations

import logging
import threading
import urllib.request
from abc import ABC, abstractmethod
from typing import Callable

from .config import Priority, Settings
from .models import Alert
from .privacy import is_safe_webhook

log = logging.getLogger("alertasilente.notifiers")


class Notifier(ABC):
    @abstractmethod
    def notify(self, alert: Alert) -> None: ...


class ConsoleNotifier(Notifier):
    def notify(self, alert: Alert) -> None:
        print(f"[{alert.priority.label_es.upper():8}] {alert.title} "
              f"({alert.confidence:.0%}) - {alert.message}")


class CallbackNotifier(Notifier):
    """Entrega la alerta a la interfaz gráfica."""

    def __init__(self, fn: Callable[[Alert], None]):
        self.fn = fn

    def notify(self, alert: Alert) -> None:
        self.fn(alert)


def _post_async(req: urllib.request.Request, timeout: float = 3.0) -> None:
    def worker():
        try:
            urllib.request.urlopen(req, timeout=timeout).close()
        except Exception as exc:  # red caída: la alerta local no debe fallar
            log.warning("Notificación remota falló: %s", exc)
    threading.Thread(target=worker, daemon=True).start()


class NtfyNotifier(Notifier):
    """Envía la alerta al celular con ntfy.sh (app gratuita): notificación + vibración."""

    PRIORITY = {Priority.LOW: "2", Priority.NORMAL: "3", Priority.HIGH: "4", Priority.CRITICAL: "5"}
    TAGS = {Priority.LOW: "bell", Priority.NORMAL: "bell", Priority.HIGH: "warning",
            Priority.CRITICAL: "rotating_light"}

    def __init__(self, settings: Settings):
        self.settings = settings

    def notify(self, alert: Alert) -> None:
        url = self.settings.ntfy_url.strip()
        if not url or not self.settings.vibration_enabled:
            return
        if not is_safe_webhook(url):
            log.warning("ntfy_url descartada: solo se permiten direcciones http(s).")
            return
        title = alert.title.encode("latin-1", "ignore").decode("latin-1")
        req = urllib.request.Request(url, data=alert.message.encode("utf-8"), method="POST", headers={
            "Title": title or "AlertaSilente",
            "Priority": self.PRIORITY[alert.priority],
            "Tags": self.TAGS[alert.priority],
        })
        _post_async(req)


class LightWebhookNotifier(Notifier):
    """Activa un foco/relé inteligente por HTTP. Plantilla: {color}, {priority}, {key}."""

    def __init__(self, settings: Settings):
        self.settings = settings

    def notify(self, alert: Alert) -> None:
        tpl = self.settings.light_url.strip()
        if not tpl or not self.settings.flash_enabled:
            return
        try:
            url = tpl.format(color=alert.color.lstrip("#"), priority=int(alert.priority), key=alert.key)
        except (KeyError, IndexError, ValueError):
            log.warning("light_url tiene una plantilla inválida; se ignora.")
            return
        if not is_safe_webhook(url):
            log.warning("light_url descartada: solo se permiten direcciones http(s).")
            return
        _post_async(urllib.request.Request(url, method="GET"))


class NotificationDispatcher:
    def __init__(self, notifiers=None):
        self.notifiers = list(notifiers or [])

    def add(self, notifier: Notifier) -> None:
        self.notifiers.append(notifier)

    def dispatch(self, alert: Alert) -> None:
        for n in self.notifiers:
            try:
                n.notify(alert)
            except Exception:
                log.exception("Notificador %s falló", type(n).__name__)
