"""Ventana de escritorio de AlertaSilente: la misma interfaz que el teléfono, servida en esta PC.

Antes la PC tenía pantallas propias en Qt y el teléfono otras en HTML, y se desincronizaban.
Ahora hay una sola interfaz (carpeta web/). Esta ventana:

  * arranca el servidor local en 127.0.0.1 en «modo anfitrión» (host_mode): la página puede usar el
    micrófono de la PC, Whisper, la voz del sistema, los sonidos propios y abrir el acceso de los teléfonos;
  * la muestra en un QWebEngineView con un perfil persistente (la sesión se recuerda);
  * si QtWebEngine no está instalado, abre la misma página en el navegador predeterminado.

El servidor local nunca escucha en la red: los teléfonos entran por el servidor LAN (HTTPS) que la
persona activa desde «Dispositivos», y las rutas /api/host/* solo responden a 127.0.0.1.
"""
from __future__ import annotations

import logging
import sys
import time
import webbrowser
from pathlib import Path
from typing import Optional

from ..config import WEB_DIR, DATA_DIR

log = logging.getLogger(__name__)
DESKTOP_PORT = 8767


def start_local_server(sv, port: int = DESKTOP_PORT):
    """Arranca el servidor anfitrión en 127.0.0.1 (si el puerto está ocupado usa uno libre)."""
    from ..webserver import AlertaWebServer
    server = AlertaWebServer(sv, port=port, https=False, host_mode=True)
    try:
        server.start()
    except OSError:
        server = AlertaWebServer(sv, port=0, https=False, host_mode=True)
        server.start()
    return server


def webengine_available() -> bool:
    try:
        from PySide6.QtWebEngineWidgets import QWebEngineView  # noqa: F401
        return True
    except Exception:                       # ImportError o bibliotecas del sistema ausentes
        return False


def _build_window(url: str):
    """Crea la ventana con QWebEngineView. Separado para poder probarlo."""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QIcon
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QMainWindow

    profile_dir = DATA_DIR / "webview"
    profile_dir.mkdir(parents=True, exist_ok=True)
    win = QMainWindow()
    win.setWindowTitle("AlertaSilente AI")
    icon_path = WEB_DIR / "img" / "icon-192.png"
    if icon_path.exists():
        win.setWindowIcon(QIcon(str(icon_path)))
    profile = QWebEngineProfile("alertasilente", win)
    profile.setPersistentStoragePath(str(profile_dir))
    profile.setCachePath(str(profile_dir / "cache"))
    profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.AllowPersistentCookies)
    page = QWebEnginePage(profile, win)

    def on_download(item):
        # Exportar historial / respaldo: se guarda en la carpeta Descargas (sin esto QtWebEngine ignora la descarga).
        from PySide6.QtCore import QStandardPaths
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation) or str(Path.home())
        item.setDownloadDirectory(folder)
        item.accept()
    profile.downloadRequested.connect(on_download)

    # La página local es nuestra: se le conceden cámara y micrófono (rostro, QR, videos de señas).
    allowed = {QWebEnginePage.Feature.MediaAudioCapture, QWebEnginePage.Feature.MediaVideoCapture,
               QWebEnginePage.Feature.MediaAudioVideoCapture, QWebEnginePage.Feature.Notifications}

    def on_permission(origin, feature):
        ok = origin.host() in ("127.0.0.1", "localhost") and feature in allowed
        page.setFeaturePermission(origin, feature, QWebEnginePage.PermissionPolicy.PermissionGrantedByUser if ok
                                  else QWebEnginePage.PermissionPolicy.PermissionDeniedByUser)
    page.featurePermissionRequested.connect(on_permission)
    view = QWebEngineView(win)
    view.setPage(page)
    view.setUrl(QUrl(url))
    win.setCentralWidget(view)
    win.resize(1180, 800)
    win._keep = (profile, page, view)        # evita que Python libere los objetos Qt
    return win


def release_window(win) -> None:
    """Qt exige borrar la página antes que el perfil; si no, el perfil persistente puede quedar a medio guardar."""
    from PySide6.QtCore import QCoreApplication
    from shiboken6 import delete
    profile, page, view = win._keep
    for obj in (view, page, profile):
        delete(obj)
        QCoreApplication.processEvents()
    win._keep = ()


def run_desktop(simulate: bool = False, port: int = DESKTOP_PORT, open_browser=webbrowser.open) -> None:
    from ..app import Services
    sv = Services(simulate=simulate, console=False)
    server = start_local_server(sv, port)
    url = server.url
    log.info("Interfaz local en %s", url)
    try:
        if webengine_available():
            from PySide6.QtWidgets import QApplication
            app = QApplication.instance() or QApplication(sys.argv)
            app.setApplicationName("AlertaSilente AI")
            win = _build_window(url)
            win.show()
            app.exec()
            release_window(win)
        else:
            print(f"QtWebEngine no está disponible: abriendo AlertaSilente en el navegador ({url}).")
            print("Deja esta ventana abierta mientras la uses. Ctrl+C para salir.")
            open_browser(url)
            _wait()
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
        sv.close()


def _wait(stop: Optional[callable] = None) -> None:
    while not (stop and stop()):
        time.sleep(0.5)
