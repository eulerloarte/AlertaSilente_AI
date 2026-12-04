"""Interfaz de escritorio (PySide6): barra lateral con monitoreo, subtítulos, historial, preferencias,
sonidos propios, conexión del celular y cuenta.

Accesibilidad (ver docs/ACCESIBILIDAD.md):
* cada alerta se muestra con ICONO + TEXTO + PRIORIDAD escrita y barras (nunca solo con color);
* el estado del micrófono está siempre visible y se puede apagar con un botón o Ctrl+Shift+M;
* tamaño de letra ajustable (0,8x a 2,0x), tema claro / oscuro / automático, alto contraste;
* destello y vibración opcionales (el destello no pasa de 1 por segundo);
* los errores se muestran en un aviso dentro de la ventana (no bloquean ni se pierden);
* los hilos de audio nunca tocan widgets: usan señales de Qt (clase `Bridge`);
* sin emojis: todos los símbolos son iconos SVG (alertasilente/icons.py), los mismos que usa la app web.

Módulo del curso: programación orientada a eventos, señales/slots, herencia, hilos, validación de entradas.
"""
from __future__ import annotations

import csv
import logging
import sys
import threading
import time
from typing import Callable, Optional

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QAbstractItemView
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout,
                               QFrame, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QMainWindow, QMessageBox, QProgressBar, QPushButton, QScrollArea,
                               QSlider, QSpinBox, QStackedWidget, QTableWidget, QTableWidgetItem,
                               QTextEdit, QVBoxLayout, QWidget)

from ..accounts import (Account, AccountError, AuthError, PermissionDenied, ROLES, POLICY_DEFAULTS, validate_password,
                        validate_username)
from ..face import FaceError
from ..app import Services
from ..config import DEFAULT_RULES, FONT_SCALE_RANGE, THEMES, Priority, Settings
from ..custom_sounds import BACKGROUND
from ..icons import has_icon
from ..models import Alert
from ..privacy import DATA_NOTICE, is_safe_webhook
from . import theme
from .qr import qr_pixmap
from .qt_icons import clear_cache, pixmap, priority_pixmap, qicon

log = logging.getLogger("alertasilente.gui")

QUICK_PHRASES = ["Hola, soy una persona sorda. ¿Puede hablar más despacio?",
                 "Gracias.", "Por favor, escríbalo en la pantalla.", "¿Puede repetirlo?"]
THEME_LABELS = {"auto": "Automático (según el sistema)", "light": "Claro", "dark": "Oscuro"}

# (clave, texto, icono)
PAGES = [("monitor", "Monitoreo", "activity"), ("captions", "Subtítulos", "captions"),
         ("history", "Historial", "history"), ("settings", "Preferencias", "sliders"),
         ("custom", "Sonidos propios", "wave"), ("phone", "Celular", "smartphone"),
         ("account", "Cuenta", "user"), ("admin", "Administración", "users")]
ROLE_LABELS = {"admin": "Administrador", "user": "Usuario"}
POLICY_LABELS = {"allow_registration": "Permitir que cualquiera cree una cuenta nueva (si se apaga, solo el administrador crea cuentas)",
                 "face_login": "Permitir entrar con el rostro",
                 "face_admin": "Permitir entrar con el rostro a los administradores (menos seguro que la contraseña)"}


class Bridge(QObject):
    """Los hilos de audio no pueden tocar widgets: emiten señales que Qt entrega al hilo de la GUI."""
    alert = Signal(object)
    status = Signal(str)
    caption = Signal(str)
    error = Signal(str)
    custom_progress = Signal(str)
    mic_changed = Signal()
    task_done = Signal(object)        # una función que se ejecuta en el hilo de la GUI al terminar un trabajo en segundo plano


def _card() -> QFrame:
    f = QFrame()
    f.setProperty("card", True)
    return f


def _label(text: str = "", role: str = "", wrap: bool = True) -> QLabel:
    lab = QLabel(text)
    if role:
        lab.setProperty("role", role)
    lab.setWordWrap(wrap)
    return lab


class MainWindow(QMainWindow):
    def __init__(self, sv: Services, web_factory: Optional[Callable] = None):
        super().__init__()
        self.sv, self.bridge = sv, Bridge()
        self._web_factory = web_factory           # permite sustituir el servidor en las pruebas
        self.web = None
        self.setWindowTitle("AlertaSilente AI")
        self.resize(1080, 760)
        self.setMinimumSize(720, 520)
        self.last_alert: Optional[Alert] = None
        self.last_error: str = ""
        self.current_account: Optional[Account] = None
        self.logout_requested = False
        self._themed: list = []                   # (widget, icono, rol de color) para repintar al cambiar de tema
        self._flash_ticks, self._flash_color = 0, "#FFFFFF"
        self._flash_timer = QTimer(self, interval=500)      # 1 destello por segundo: < 3 por segundo (WCAG 2.3.1)
        self._flash_timer.timeout.connect(self._flash_step)

        root, outer = QWidget(), QHBoxLayout()
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        root.setLayout(outer)
        outer.addWidget(self._build_rail())
        body, body_lay = QWidget(), QVBoxLayout()
        body_lay.setContentsMargins(20, 16, 20, 16)
        body_lay.setSpacing(12)
        body.setLayout(body_lay)
        self.error_banner = self._build_error_banner()
        body_lay.addWidget(self.error_banner)
        self.pages = QStackedWidget()
        builders = {"monitor": lambda: self._scrollable(self._build_monitor()), "captions": self._build_captions,
                    "history": self._build_history, "settings": lambda: self._scrollable(self._build_settings()),
                    "custom": lambda: self._scrollable(self._build_custom()),
                    "phone": lambda: self._scrollable(self._build_phone()),
                    "account": lambda: self._scrollable(self._build_account()),
                    "admin": lambda: self._scrollable(self._build_admin())}
        for key, _text, _ico in PAGES:
            self.pages.addWidget(builders[key]())
        body_lay.addWidget(self.pages, 1)
        outer.addWidget(body, 1)
        self.setCentralWidget(root)

        self.bridge.alert.connect(self._show_alert)
        self.bridge.status.connect(self.status_label.setText)
        self.bridge.caption.connect(self._append_caption)
        self.bridge.error.connect(self.show_error)
        self.bridge.custom_progress.connect(self._custom_progress)
        self.bridge.mic_changed.connect(self.refresh_mic_state)
        self.bridge.task_done.connect(lambda fn: fn())
        sv.add_alert_listener(self.bridge.alert.emit)
        QShortcut(QKeySequence("Ctrl+Shift+M"), self, activated=self.mic_off)
        QShortcut(QKeySequence("Ctrl+M"), self, activated=self.btn_monitor.click)
        for i in range(len(PAGES)):
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, activated=lambda i=i: self.show_page(i))
        self._mic_timer = QTimer(self, interval=1000)
        self._mic_timer.timeout.connect(self.refresh_mic_state)
        self._mic_timer.start()
        self.show_page(0)
        self._apply_theme()
        self.refresh_mic_state()
        self.refresh_account()
        self._refresh_nav_access()

    # ------------------------------------------------------------ piezas comunes
    @staticmethod
    def _scrollable(widget: QWidget) -> QScrollArea:
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setWidget(widget)
        return area

    def _themed_icon(self, widget, name: str, role: str = "ink") -> None:
        """Registra un icono que cambia de color con el tema."""
        self._themed.append((widget, name, role))
        self._paint_icon(widget, name, role)

    def _tokens(self) -> dict:
        try:
            dark = QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
        except Exception:
            dark = False
        return theme.tokens(self.sv.settings, dark)

    def _paint_icon(self, widget, name: str, role: str) -> None:
        color = self._tokens()[role]
        if isinstance(widget, QLabel):
            widget.setPixmap(pixmap(name, color, widget.property("icon_size") or 24))
        else:
            widget.setIcon(qicon(name, color, 20))
            widget.setIconSize(QSize(20, 20))

    def _icon_label(self, name: str, size: int = 24, role: str = "ink") -> QLabel:
        lab = QLabel()
        lab.setProperty("icon_size", size)
        lab.setFixedSize(size, size)
        lab.setAccessibleName("")
        self._themed_icon(lab, name, role)
        return lab

    def _button(self, text: str, icon: str = "", variant: str = "", role: str = "brand_ink") -> QPushButton:
        b = QPushButton(text)
        if variant:
            b.setProperty("variant", variant)
        if icon:
            # el icono contrasta con el fondo del botón: claro sobre el botón principal, oscuro sobre los demás
            self._themed_icon(b, icon, role if not variant or variant == "danger" else "ink")
        return b

    def _page_header(self, title: str, subtitle: str = "") -> QVBoxLayout:
        box = QVBoxLayout()
        box.setSpacing(2)
        t = _label(title, "title", wrap=False)
        t.setAccessibleName(title)
        box.addWidget(t)
        if subtitle:
            box.addWidget(_label(subtitle, "muted"))
        return box

    def _build_rail(self) -> QFrame:
        rail = QFrame()
        rail.setObjectName("rail")
        rail.setFixedWidth(228)
        self.rail = rail
        lay = QVBoxLayout(rail)
        lay.setContentsMargins(12, 16, 12, 12)
        lay.setSpacing(4)
        brand = QHBoxLayout()
        brand.addWidget(self._icon_label("wave", 30, "brand"))
        self.brand_name = _label("AlertaSilente", "h2", wrap=False)
        brand.addWidget(self.brand_name, 1)
        lay.addLayout(brand)
        lay.addSpacing(10)
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons = {}
        for i, (key, text, ico) in enumerate(PAGES):
            b = QPushButton(text)
            b.setProperty("nav", True)
            b.setCheckable(True)
            b.setAccessibleName(f"Ir a {text}")
            b.setToolTip(f"{text} (Ctrl+{i + 1})")
            self._themed_icon(b, ico, "ink2")
            b.clicked.connect(lambda _=False, i=i: self.show_page(i))
            self.nav_group.addButton(b, i)
            self.nav_buttons[key] = b
            lay.addWidget(b)
        lay.addStretch()
        # estado del micrófono: siempre visible
        mic = QFrame()
        mic.setProperty("card", True)
        ml = QVBoxLayout(mic)
        ml.setSpacing(6)
        row = QHBoxLayout()
        self.mic_icon = self._icon_label("mic-off", 22, "ok")
        self.mic_label = _label("Micrófono apagado", "ok")
        self.mic_label.setAccessibleName("Estado del micrófono")
        row.addWidget(self.mic_icon)
        row.addWidget(self.mic_label, 1)
        ml.addLayout(row)
        self.btn_mic_off = self._button("Apagar micrófono", "mic-off", "ghost")
        self.btn_mic_off.setAccessibleName("Apagar micrófono")
        self.btn_mic_off.setToolTip("Apagar micrófono (Ctrl+Mayús+M)")
        self.btn_mic_off.clicked.connect(self.mic_off)
        ml.addWidget(self.btn_mic_off)
        lay.addWidget(mic)
        self.mic_card = mic
        return rail

    def show_page(self, index: int) -> None:
        index = max(0, min(self.pages.count() - 1, index))
        if PAGES[index][0] == "admin" and not self._is_admin():
            index = [k for k, _, _ in PAGES].index("account")          # solo los administradores ven esa página
        self.pages.setCurrentIndex(index)
        self.nav_group.button(index).setChecked(True)
        if PAGES[index][0] == "history":
            self.refresh_history()
        if PAGES[index][0] == "account":
            self.refresh_account()
        if PAGES[index][0] == "admin":
            self.refresh_admin()

    def current_page(self) -> str:
        return PAGES[self.pages.currentIndex()][0]

    def resizeEvent(self, event):
        """En ventanas angostas la barra lateral se reduce a iconos (el texto pasa a la ayuda emergente)."""
        compact = self.width() < 860
        self.rail.setFixedWidth(64 if compact else 228)
        for key, text, _ in PAGES:
            self.nav_buttons[key].setText("" if compact else text)
        cols = 5 if self.width() >= 1100 else 3 if self.width() >= 720 else 2
        if cols != self.sim_cols:                    # los botones de prueba se reparten según el ancho disponible
            self.sim_cols = cols
            for i, b in enumerate(self.sim_buttons.values()):
                self.sim_grid.addWidget(b, i // cols, i % cols)
        self.brand_name.setVisible(not compact)
        self.mic_label.setVisible(not compact)
        self.btn_mic_off.setText("" if compact else "Apagar micrófono")
        super().resizeEvent(event)

    def _build_error_banner(self) -> QFrame:
        box = QFrame()
        box.setObjectName("errorBanner")
        row = QHBoxLayout(box)
        row.addWidget(self._icon_label("alert", 22, "danger"))
        self.error_text = QLabel("")
        self.error_text.setWordWrap(True)
        self.error_text.setAccessibleName("Aviso de error")
        close = QPushButton("Cerrar aviso")
        close.setProperty("variant", "ghost")
        close.clicked.connect(lambda: box.setVisible(False))
        row.addWidget(self.error_text, 1)
        row.addWidget(close)
        box.setVisible(False)
        return box

    def show_error(self, message: str) -> None:
        """Muestra el error dentro de la ventana (no bloquea) y apaga lo que estuviera escuchando."""
        log.warning("Error mostrado a la persona: %s", message)
        self.last_error = message
        self.error_text.setText(f"Error: {message}")
        self.error_banner.setVisible(True)
        for btn in (self.btn_monitor, self.btn_caption):
            if btn.isChecked():
                btn.setChecked(False)
        self.refresh_mic_state()

    def refresh_mic_state(self) -> None:
        on = self.sv.mic_active
        self.mic_label.setText("Micrófono activo" if on else "Micrófono apagado")
        self.mic_label.setProperty("role", "error" if on else "ok")
        self.mic_label.style().unpolish(self.mic_label)
        self.mic_label.style().polish(self.mic_label)
        name, role = ("mic", "danger") if on else ("mic-off", "ok")
        self._themed = [(w, n, r) if w is not self.mic_icon else (w, name, role) for w, n, r in self._themed]
        self._paint_icon(self.mic_icon, name, role)
        self.btn_mic_off.setEnabled(on)

    def mic_off(self) -> None:
        for btn in (self.btn_monitor, self.btn_caption):
            if btn.isChecked():
                btn.setChecked(False)
        self.refresh_mic_state()

    # ------------------------------------------------------------ monitoreo
    def _build_monitor(self) -> QWidget:
        w, lay = QWidget(), QVBoxLayout()
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        w.setLayout(lay)
        lay.addLayout(self._page_header("Monitoreo", "Escucha los sonidos del entorno y avisa con luz y texto."))
        top = QHBoxLayout()
        self.btn_monitor = QPushButton("Iniciar")
        self.btn_monitor.setProperty("listen", True)
        self.btn_monitor.setCheckable(True)
        self.btn_monitor.setFixedSize(120, 120)
        self.btn_monitor.setToolTip("Iniciar o detener el monitoreo (Ctrl+M)")
        self.btn_monitor.setAccessibleName("Iniciar monitoreo")
        self.btn_monitor.toggled.connect(self._toggle_monitor)
        self.btn_monitor.setEnabled(not self.sv.simulate)
        top.addWidget(self.btn_monitor)
        st = QVBoxLayout()
        self.status_label = _label("Detenido" if not self.sv.simulate else "Modo simulación (sin micrófono)", "h2")
        self.status_label.setAccessibleName("Estado del monitoreo")
        hint = _label("Atajos: Ctrl+M inicia o detiene · Ctrl+Mayús+M apaga el micrófono.", "muted")
        st.addStretch()
        st.addWidget(self.status_label)
        st.addWidget(hint)
        st.addStretch()
        top.addSpacing(8)
        top.addLayout(st, 1)
        lay.addLayout(top)

        # tarjeta de la última alerta: icono + título + mensaje + prioridad (texto y barras) + confianza
        self.alert_card = QFrame()
        self.alert_card.setObjectName("alertCard")
        self.alert_card.setAccessibleName("Última alerta")
        self.alert_card.setMinimumHeight(190)
        cl = QHBoxLayout(self.alert_card)
        cl.setContentsMargins(24, 18, 24, 18)
        self.alert_icon = QLabel()
        self.alert_icon.setFixedSize(72, 72)
        self.alert_icon.setProperty("icon_size", 72)
        self.alert_icon.setAlignment(Qt.AlignCenter)
        cl.addWidget(self.alert_icon)
        cl.addSpacing(10)
        txt = QVBoxLayout()
        self.alert_title = QLabel("Sin alertas")
        self.alert_title.setObjectName("alertTitle")
        self.alert_title.setWordWrap(True)
        self.alert_message = QLabel("Cuando se detecte un sonido importante aparecerá aquí.")
        self.alert_message.setObjectName("alertMessage")
        self.alert_message.setWordWrap(True)
        prow = QHBoxLayout()
        self.alert_bars = QLabel()
        self.alert_priority = QLabel("")
        self.alert_priority.setObjectName("alertPriority")
        prow.addWidget(self.alert_bars)
        prow.addWidget(self.alert_priority, 1)
        txt.addStretch()
        txt.addWidget(self.alert_title)
        txt.addWidget(self.alert_message)
        txt.addLayout(prow)
        txt.addStretch()
        cl.addLayout(txt, 1)
        lay.addWidget(self.alert_card)

        self.conf_bar = QProgressBar()
        self.conf_bar.setTextVisible(False)
        self.conf_bar.setAccessibleName("Confianza de la última alerta")
        self.conf_label = _label("Confianza: sin alertas todavía", "muted", wrap=False)
        self.conf_bar.valueChanged.connect(lambda v: self.conf_label.setText(f"Confianza de la última alerta: {v} %"))
        self.vib_label = _label("", "muted")
        lay.addWidget(self.conf_label)
        lay.addWidget(self.conf_bar)
        lay.addWidget(self.vib_label)

        box = _card()
        bl = QVBoxLayout(box)
        bl.addWidget(_label("Probar alertas sin audio real", "h2"))
        bl.addWidget(_label("Pulsa un sonido para ver cómo se vería y se oiría el aviso.", "muted"))
        grid = QGridLayout()
        grid.setSpacing(8)
        self.sim_grid, self.sim_cols = grid, 5
        self.sim_buttons = {}
        for i, rule in enumerate(DEFAULT_RULES.values()):
            b = self._button(rule.label_es, rule.icon if has_icon(rule.icon) else "bell", "secondary")
            b.setAccessibleName(f"Simular {rule.label_es}")
            b.clicked.connect(lambda _=False, k=rule.key: self.sv.simulate_event(k))
            grid.addWidget(b, i // 5, i % 5)
            self.sim_buttons[rule.key] = b
        bl.addLayout(grid)
        lay.addWidget(box)
        lay.addStretch()
        return w

    def _toggle_monitor(self, on: bool):
        if on:
            self.btn_monitor.setText("Detener")
            self.btn_monitor.setAccessibleName("Detener monitoreo")
            self.status_label.setText("Cargando modelo y escuchando...")
            self.sv.start_monitoring(on_status=self._on_status,
                                     on_error=lambda e: self.bridge.error.emit(f"Error de monitoreo: {e}"))
        else:
            self.btn_monitor.setText("Iniciar")
            self.btn_monitor.setAccessibleName("Iniciar monitoreo")
            self.sv.stop_monitoring()
            self.status_label.setText("Detenido")
        self.refresh_mic_state()

    def _on_status(self, result, latency_ms, alerts, window=None):
        """Se ejecuta en el hilo de audio: solo emite señales."""
        if result is None:
            self.bridge.status.emit("Escuchando... (silencio)")
        else:
            top = ", ".join(f"{n} {s:.0%}" for n, s in result.top(3))
            self.bridge.status.emit(f"Escuchando · {top} · {latency_ms:.0f} ms")

    def _show_alert(self, a: Alert):
        s = self.sv.settings
        self.last_alert = a
        self._flash_color = a.color
        repeats = f"  (x{a.repeats})" if a.repeats > 1 else ""
        self.alert_title.setText(f"{a.title}{repeats}")
        self.alert_message.setText(a.message)
        self.alert_priority.setText(f"Prioridad: {a.priority.label_es}")
        self.conf_bar.setValue(int(a.confidence * 100))
        if s.vibration_enabled and is_safe_webhook(s.ntfy_url):
            self.vib_label.setText("Vibración enviada al celular.")
        elif s.vibration_enabled:
            self.vib_label.setText("Vibración: configura un tema ntfy en Preferencias.")
        else:
            self.vib_label.setText("Vibración desactivada.")
        if s.flash_enabled:
            self._flash_ticks = 6 if a.priority >= Priority.HIGH else 4
            self._flash_timer.start()
        self._paint_card(a.color)

    def _paint_card(self, bg: Optional[str] = None, fg: Optional[str] = None):
        """Pinta la tarjeta de alerta. Sin alerta usa los colores del tema; con alerta, el color de la regla."""
        s = self.sv.settings
        t = self._tokens()
        if bg is None:
            bg, fg = t["surface"], t["ink"]
        if s.high_contrast:
            bg, fg = "#000000", "#FFFF00"
        fg = fg or "#FFFFFF"
        size = int(30 * s.font_scale)
        border = "6px solid #FFFFFF" if s.high_contrast else f"2px solid {t['line']}"
        self.alert_card.setStyleSheet(
            f"QFrame#alertCard{{background:{bg};border:{border};border-radius:18px;}}"
            f"QFrame#alertCard QLabel{{background:transparent;color:{fg};}}"
            f"QLabel#alertTitle{{font-size:{size}px;font-weight:700;}}"
            f"QLabel#alertMessage{{font-size:{int(size * 0.55)}px;}}"
            f"QLabel#alertPriority{{font-size:{int(size * 0.5)}px;font-weight:600;}}")
        icon_name = self.last_alert.icon if self.last_alert and has_icon(self.last_alert.icon) else "bell"
        shown = fg if self.last_alert or s.high_contrast else t["ink2"]
        self.alert_icon.setPixmap(pixmap(icon_name if self.last_alert else "wave", shown, 72))
        level = int(self.last_alert.priority) if self.last_alert else 0
        self.alert_bars.setPixmap(priority_pixmap(level, shown, 26))
        self.alert_bars.setVisible(bool(self.last_alert))

    def _flash_step(self):
        self._flash_ticks -= 1
        if self._flash_ticks <= 0:
            self._flash_timer.stop()
            self._paint_card(self._flash_color)
        else:
            self._paint_card(self._flash_color if self._flash_ticks % 2 else "#FFFFFF",
                             None if self._flash_ticks % 2 else "#11262D")

    # ------------------------------------------------------------ subtítulos
    def _build_captions(self) -> QWidget:
        w, lay = QWidget(), QVBoxLayout()
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        w.setLayout(lay)
        lay.addLayout(self._page_header("Subtítulos", "Convierte la voz de quien te habla en texto y responde en voz alta."))
        self.btn_caption = self._button("Iniciar subtítulos", "captions")
        self.btn_caption.setCheckable(True)
        self.btn_caption.setAccessibleName("Iniciar subtítulos")
        self.btn_caption.toggled.connect(self._toggle_captions)
        self.captions = QTextEdit(readOnly=True)
        self.captions.setAccessibleName("Subtítulos")
        self.captions.setPlaceholderText("Aquí aparecerá lo que se diga cerca del micrófono.")
        self.reply = QLineEdit(placeholderText="Escribe tu respuesta y pulsa Hablar...")
        self.reply.setAccessibleName("Tu respuesta")
        self.reply.returnPressed.connect(self._speak)
        speak = self._button("Hablar", "volume")
        speak.setAccessibleName("Hablar la respuesta")
        speak.clicked.connect(self._speak)
        row = QHBoxLayout()
        row.addWidget(self.reply, 1)
        row.addWidget(speak)
        lay.addWidget(self.btn_caption, 0, Qt.AlignLeft)
        lay.addWidget(self.captions, 1)
        lay.addLayout(row)
        quick = QHBoxLayout()
        for phrase in QUICK_PHRASES:
            b = QPushButton(phrase[:28] + ("…" if len(phrase) > 28 else ""))
            b.setProperty("variant", "secondary")
            b.setToolTip(phrase)
            b.setAccessibleName(phrase)
            b.clicked.connect(lambda _=False, p=phrase: self.sv.speak(p))
            quick.addWidget(b)
        lay.addLayout(quick)
        return w

    def _toggle_captions(self, on: bool):
        if on:
            self.btn_caption.setText("Detener subtítulos")
            self.btn_caption.setAccessibleName("Detener subtítulos")
            self.sv.start_captions(self.bridge.caption.emit,
                                   lambda e: self.bridge.error.emit(f"Error de subtítulos: {e}"))
        else:
            self.btn_caption.setText("Iniciar subtítulos")
            self.btn_caption.setAccessibleName("Iniciar subtítulos")
            self.sv.stop_captions()
        self.refresh_mic_state()

    def _append_caption(self, text: str):
        self.captions.append(f"[{time.strftime('%H:%M:%S')}] {text}")

    def _speak(self):
        text = self.reply.text()
        if text.strip():
            self.captions.append(f"<i>Tú: {text}</i>")
            self.sv.speak(text)
            self.reply.clear()

    # ------------------------------------------------------------ historial
    def _build_history(self) -> QWidget:
        w, lay = QWidget(), QVBoxLayout()
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        w.setLayout(lay)
        lay.addLayout(self._page_header("Historial", "Alertas recientes. Se guardan solo en este equipo."))
        self.hist_text = QLineEdit(placeholderText="Buscar por nombre (ej. timbre)")
        self.hist_text.setAccessibleName("Buscar en el historial")
        self.hist_text.returnPressed.connect(self.refresh_history)
        self.hist_prio = QComboBox()
        self.hist_prio.setAccessibleName("Prioridad mínima")
        self.hist_prio.addItem("Todas las prioridades", 0)
        for p in Priority:
            self.hist_prio.addItem(f"{p.label_es} o más", int(p))
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Hora", "Sonido", "Prioridad", "Confianza", "Veces", "Origen"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setAccessibleName("Tabla de historial")
        self.hist_summary = _label("", "muted")
        search = self._button("Buscar", "send")
        export = self._button("Exportar CSV", "download", "secondary")
        clear = self._button("Borrar historial", "trash", "ghost")
        search.clicked.connect(self.refresh_history)
        export.clicked.connect(self._export_dialog)
        clear.clicked.connect(self.clear_history)
        row = QHBoxLayout()
        row.addWidget(self.hist_text, 1)
        row.addWidget(self.hist_prio)
        for x in (search, export, clear):
            row.addWidget(x)
        lay.addLayout(row)
        lay.addWidget(self.table, 1)
        lay.addWidget(self.hist_summary)
        return w

    def refresh_history(self):
        events = self.sv.db.search_events(text=self.hist_text.text(), min_priority=self.hist_prio.currentData(),
                                          limit=200)
        t = self._tokens()
        self.table.setRowCount(len(events))
        for r, e in enumerate(events):
            prio = Priority(e["priority"])
            vals = [time.strftime("%d/%m %H:%M:%S", time.localtime(e["ts"])), e["title"],
                    prio.label_es, f"{e['confidence']:.0%}", str(e["repeats"]),
                    "Celular" if e["source"] == "mobile" else e["source"]]
            for c, v in enumerate(vals):
                item = QTableWidgetItem(v)
                if c == 2:                                   # prioridad: barras + texto
                    item.setIcon(qicon("wave", t["ink"]))    # se sustituye abajo por las barras reales
                    item.setIcon(self._prio_icon(int(prio), theme.prio_color(t, int(prio))))
                self.table.setItem(r, c, item)
        stats = self.sv.db.event_stats()
        self.hist_summary.setText("Resumen: " + (", ".join(f"{s['title']} {s['total']}" for s in stats[:6])
                                                 if stats else "todavía no hay eventos"))

    @staticmethod
    def _prio_icon(level: int, color: str):
        from PySide6.QtGui import QIcon
        icon = QIcon()
        icon.addPixmap(priority_pixmap(level, color, 18))
        return icon

    def _confirm(self, text: str) -> bool:
        return QMessageBox.question(self, "AlertaSilente", text) == QMessageBox.Yes

    def clear_history(self):
        if self._confirm("¿Borrar todo el historial de alertas?"):
            self.sv.db.clear_history()
            self.refresh_history()

    def export_history(self, path: str) -> int:
        data = self.sv.db.export("csv")
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(data)
        return max(0, len(data.strip().splitlines()) - 1)

    def _export_dialog(self):
        path, _ = QFileDialog.getSaveFileName(self, "Exportar historial", "historial.csv", "CSV (*.csv)")
        if path:
            try:
                n = self.export_history(path)
                self.hist_summary.setText(f"Exportadas {n} filas a {path}")
            except OSError as exc:
                self.show_error(f"No se pudo exportar: {exc}")

    # ------------------------------------------------------------ preferencias
    def _build_settings(self) -> QWidget:
        s = self.sv.settings
        w, lay = QWidget(), QVBoxLayout()
        lay.setContentsMargins(0, 0, 8, 0)
        lay.setSpacing(12)
        w.setLayout(lay)
        lay.addLayout(self._page_header("Preferencias", "Ajusta cómo se avisa y cómo se ve la aplicación."))

        # --- alertas
        c1 = _card()
        f1 = QFormLayout(c1)
        f1.setLabelAlignment(Qt.AlignLeft)
        f1.addRow(_label("Avisos", "h2"))
        self.sens = QSlider(Qt.Horizontal, minimum=0, maximum=100, value=int(s.sensitivity * 100))
        self.sens.setAccessibleName("Sensibilidad")
        self.sens_value = _label(f"{self.sens.value()} %", "muted", wrap=False)
        self.sens.valueChanged.connect(lambda v: self.sens_value.setText(f"{v} %"))
        srow = QHBoxLayout()
        srow.addWidget(self.sens, 1)
        srow.addWidget(self.sens_value)
        self.chk_flash = QCheckBox("Señal luminosa en pantalla", checked=s.flash_enabled)
        self.chk_vib = QCheckBox("Vibración en el celular (ntfy)", checked=s.vibration_enabled)
        self.ntfy = QLineEdit(s.ntfy_url, placeholderText="https://ntfy.sh/mi-tema-secreto")
        self.ntfy.setAccessibleName("Dirección ntfy")
        self.light = QLineEdit(s.light_url, placeholderText="http://192.168.1.50/relay/0?turn=on&timer=3")
        self.light.setAccessibleName("Dirección del foco")
        f1.addRow("Sensibilidad", srow)
        f1.addRow("", self.chk_flash)
        f1.addRow("", self.chk_vib)
        f1.addRow("Tema ntfy", self.ntfy)
        f1.addRow("URL de foco", self.light)
        lay.addWidget(c1)

        # --- apariencia
        c2 = _card()
        f2 = QFormLayout(c2)
        f2.addRow(_label("Apariencia", "h2"))
        self.theme_combo = QComboBox()
        self.theme_combo.setAccessibleName("Tema visual")
        for key in THEMES:
            self.theme_combo.addItem(THEME_LABELS[key], key)
        self.theme_combo.setCurrentIndex(THEMES.index(s.theme if s.theme in THEMES else "auto"))
        self.contrast = QCheckBox("Alto contraste", checked=s.high_contrast)
        lo, hi = FONT_SCALE_RANGE
        self.font = QSlider(Qt.Horizontal, minimum=int(lo * 10), maximum=int(hi * 10), value=int(s.font_scale * 10))
        self.font.setAccessibleName("Tamaño de letra")
        self.font_value = _label(f"{self.font.value() / 10:.1f}x", "muted", wrap=False)
        self.font.valueChanged.connect(lambda v: self.font_value.setText(f"{v / 10:.1f}x"))
        frow = QHBoxLayout()
        frow.addWidget(self.font, 1)
        frow.addWidget(self.font_value)
        f2.addRow("Tema", self.theme_combo)
        f2.addRow("", self.contrast)
        f2.addRow("Tamaño de letra", frow)
        lay.addWidget(c2)

        # --- categorías
        c3 = _card()
        g3 = QGridLayout(c3)
        g3.addWidget(_label("Categorías y prioridad", "h2"), 0, 0, 1, 2)
        self.rule_checks, self.rule_prios = {}, {}
        for i, rule in enumerate(DEFAULT_RULES.values(), start=1):
            row = QHBoxLayout()
            row.addWidget(self._icon_label(rule.icon if has_icon(rule.icon) else "bell", 20, "ink2"))
            chk = QCheckBox(rule.label_es, checked=s.is_enabled(rule.key))
            row.addWidget(chk, 1)
            holder = QWidget()
            holder.setProperty("plain", True)
            holder.setLayout(row)
            cb = QComboBox()
            cb.setAccessibleName(f"Prioridad de {rule.label_es}")
            for p in Priority:
                cb.addItem(p.label_es, int(p))
            cb.setCurrentIndex(int(s.priority_for(rule)) - 1)
            self.rule_checks[rule.key], self.rule_prios[rule.key] = chk, cb
            g3.addWidget(holder, i, 0)
            g3.addWidget(cb, i, 1)
        lay.addWidget(c3)

        # --- detección
        c4 = _card()
        f4 = QFormLayout(c4)
        f4.addRow(_label("Detección avanzada", "h2"))
        self.confirm_k = QSpinBox(minimum=1, maximum=10, value=s.confirm_k)
        self.confirm_k.setAccessibleName("Aciertos necesarios (k)")
        self.confirm_n = QSpinBox(minimum=1, maximum=10, value=s.confirm_n)
        self.confirm_n.setAccessibleName("Ventanas recordadas (n)")
        self.retention = QSpinBox(minimum=0, maximum=3650, value=s.retention_days)
        self.retention.setAccessibleName("Días de historial")
        f4.addRow("Aciertos necesarios (k)", self.confirm_k)
        f4.addRow("Ventanas recordadas (n)", self.confirm_n)
        f4.addRow("Días de historial (0 = no guardar)", self.retention)
        lay.addWidget(c4)

        # --- privacidad
        c5 = _card()
        pl = QVBoxLayout(c5)
        pl.addWidget(_label("Privacidad", "h2"))
        pl.addWidget(_label(DATA_NOTICE))
        self.chk_consent = QCheckBox("Autorizo guardar características numéricas de mis sonidos propios",
                                     checked=s.consent_custom_recording)
        wipe = self._button("Borrar todos mis datos", "trash", "danger")
        wipe.clicked.connect(self.wipe_data)
        pl.addWidget(self.chk_consent)
        pl.addWidget(wipe, 0, Qt.AlignLeft)
        lay.addWidget(c5)

        self.settings_msg = _label("", "muted")
        self.settings_msg.setAccessibleName("Resultado de guardar preferencias")
        save = self._button("Guardar preferencias", "check")
        save.clicked.connect(self._save_settings)
        lay.addWidget(save, 0, Qt.AlignLeft)
        lay.addWidget(self.settings_msg)
        lay.addStretch()
        return w

    def collect_settings(self) -> Settings:
        """Lee los controles y construye unos Settings nuevos (sin aplicarlos)."""
        new = Settings.from_json(self.sv.settings.to_json())
        new.sensitivity = self.sens.value() / 100
        new.flash_enabled, new.vibration_enabled = self.chk_flash.isChecked(), self.chk_vib.isChecked()
        new.ntfy_url, new.light_url = self.ntfy.text().strip(), self.light.text().strip()
        new.high_contrast, new.font_scale = self.contrast.isChecked(), self.font.value() / 10
        new.theme = self.theme_combo.currentData()
        new.confirm_n, new.confirm_k = self.confirm_n.value(), self.confirm_k.value()
        new.retention_days = self.retention.value()
        new.consent_custom_recording = self.chk_consent.isChecked()
        new.disabled = [k for k, c in self.rule_checks.items() if not c.isChecked()]
        new.priority_overrides = {k: cb.currentData() for k, cb in self.rule_prios.items()
                                  if cb.currentData() != int(DEFAULT_RULES[k].priority)}
        return new

    def _save_settings(self) -> bool:
        problems = self.sv.update_settings(self.collect_settings())
        if problems:
            self._set_msg(self.settings_msg, "No se guardó: " + " ".join(problems), "error")
            return False
        self._set_msg(self.settings_msg, "Preferencias guardadas.", "ok")
        self._apply_theme()
        return True

    @staticmethod
    def _set_msg(label: QLabel, text: str, role: str = "muted") -> None:
        label.setText(text)
        label.setProperty("role", role)
        label.style().unpolish(label)
        label.style().polish(label)

    def wipe_data(self):
        from ..privacy import wipe_all
        if self.sv.accounts.has_accounts() and not self._is_admin():
            self._set_msg(self.settings_msg, "Solo un administrador puede borrar todos los datos.", "error")
            return
        if self.sv.accounts.has_accounts() and not self._reauth():
            return
        if self._confirm("Se borrarán historial, sonidos propios, cuentas y ajustes. ¿Continuar?"):
            if self.web is not None:
                self._stop_phone()
            wipe_all(self.sv)
            self.refresh_history()
            self._apply_theme()
            self._set_msg(self.settings_msg, "Datos borrados.", "ok")
            self._refresh_custom_list()
            had_session = self.current_account is not None
            self.current_account = None
            self.refresh_account()
            if had_session:
                self.logout()                # ya no hay cuentas: al volver se crea la del administrador

    def _apply_theme(self):
        t = self._tokens()
        self.setStyleSheet(theme.build_stylesheet(self.sv.settings,
                                                  t is theme.DARK))
        self.error_banner.setStyleSheet(
            f"QFrame#errorBanner{{background:{t['danger_soft']};border:2px solid {t['danger']};border-radius:12px;}}"
            f"QFrame#errorBanner QLabel{{background:transparent;color:{t['ink']};font-weight:600;}}")
        for widget, name, role in self._themed:
            self._paint_icon(widget, name, role)
        self._paint_card(self._flash_color if self.last_alert else None,
                         None)

    # ------------------------------------------------------------ sonidos propios
    def _build_custom(self) -> QWidget:
        w, lay = QWidget(), QVBoxLayout()
        lay.setContentsMargins(0, 0, 8, 0)
        lay.setSpacing(12)
        w.setLayout(lay)
        lay.addLayout(self._page_header(
            "Sonidos propios", "Enseña a la aplicación un sonido de tu casa, como tu timbre o tu microondas."))
        card = _card()
        cl = QVBoxLayout(card)
        self.custom_name = QLineEdit(placeholderText="Nombre (ej. timbre_casa)")
        self.custom_name.setAccessibleName("Nombre del sonido propio")
        self.custom_name.setMaxLength(40)
        self.custom_prio = QComboBox()
        self.custom_prio.setAccessibleName("Prioridad del sonido propio")
        for p in Priority:
            self.custom_prio.addItem(p.label_es, int(p))
        self.custom_prio.setCurrentIndex(2)
        self.custom_status = _label("Primero autoriza el guardado en Preferencias > Privacidad. Luego graba "
                                    "3 ejemplos de tu sonido o más, otros 3 de fondo ambiental, y entrena.", "muted")
        self.custom_status.setAccessibleName("Estado de sonidos propios")
        self.btn_rec_sound = self._button("Grabar ejemplo del sonido (3 s)", "record")
        self.btn_rec_bg = self._button("Grabar fondo ambiental (3 s)", "record", "secondary")
        self.btn_train = self._button("Entrenar", "activity")
        self.btn_remove = self._button("Olvidar el sonido seleccionado", "trash", "ghost")
        self.custom_list = QListWidget()
        self.custom_list.setAccessibleName("Sonidos propios registrados")
        self.btn_rec_sound.clicked.connect(lambda: self._record_custom(False))
        self.btn_rec_bg.clicked.connect(lambda: self._record_custom(True))
        self.btn_train.clicked.connect(self._train_custom)
        self.btn_remove.clicked.connect(self.remove_selected_custom)
        row = QHBoxLayout()
        row.addWidget(self.custom_name, 1)
        row.addWidget(self.custom_prio)
        cl.addLayout(row)
        rec = QHBoxLayout()
        rec.addWidget(self.btn_rec_sound)
        rec.addWidget(self.btn_rec_bg)
        rec.addWidget(self.btn_train)
        cl.addLayout(rec)
        cl.addWidget(self.custom_status)
        lay.addWidget(card)
        lay.addWidget(self.custom_list, 1)
        lay.addWidget(self.btn_remove, 0, Qt.AlignLeft)
        self._refresh_custom_list()
        return w

    def _refresh_custom_list(self):
        self.custom_list.clear()
        rec = self.sv.recognizer
        for name in rec.names:
            self.custom_list.addItem(f"{name}: {rec.example_count(name)} ejemplos")
        if BACKGROUND in rec._frames:
            self.custom_list.addItem(f"fondo ambiental: {rec.example_count(BACKGROUND)} ejemplos")

    def _custom_progress(self, text: str):
        self.custom_status.setText(text)
        self._refresh_custom_list()
        self._set_custom_busy(False)

    def _set_custom_busy(self, busy: bool):
        for b in (self.btn_rec_sound, self.btn_rec_bg, self.btn_train):
            b.setEnabled(not busy)

    def _run_custom(self, job, start_msg: str):
        self.custom_status.setText(start_msg)
        self._set_custom_busy(True)

        def work():
            try:
                self.bridge.custom_progress.emit(job())
            except Exception as exc:                 # incluye ConsentRequired y errores de micrófono
                self.bridge.custom_progress.emit(f"Aviso: {exc}")
        threading.Thread(target=work, daemon=True).start()

    def _record_custom(self, background: bool):
        name = BACKGROUND if background else self.custom_name.text().strip()
        if not name:
            self.custom_status.setText("Escribe primero un nombre para tu sonido.")
            return
        if not background and not self.sv.settings.consent_custom_recording:
            self.custom_status.setText("Primero autoriza el guardado en Preferencias > Privacidad.")
            return
        self._run_custom(lambda: f"Ejemplos de '{name}': {self.sv.record_custom_example(name, 3.0)}",
                         "Grabando 3 s...")

    def _train_custom(self):
        def job():
            stats = self.sv.train_custom(self.custom_prio.currentData())
            acc = stats["cv_accuracy"]
            return (f"Entrenado. Validación cruzada: {acc:.0%}. Prueba con grabaciones nuevas."
                    if acc is not None else "Entrenado. Prueba con grabaciones nuevas.")
        self._run_custom(job, "Entrenando...")

    def remove_selected_custom(self):
        item = self.custom_list.currentItem()
        if item is None:
            self.custom_status.setText("Selecciona un sonido de la lista.")
            return
        name = item.text().split(":")[0]
        name = BACKGROUND if name == "fondo ambiental" else name
        self.sv.remove_custom(name)
        self.custom_status.setText(f"Se olvidó '{name}'.")
        self._refresh_custom_list()

    # ------------------------------------------------------------ celular
    def _build_phone(self) -> QWidget:
        w, lay = QWidget(), QVBoxLayout()
        lay.setContentsMargins(0, 0, 8, 0)
        lay.setSpacing(12)
        w.setLayout(lay)
        lay.addLayout(self._page_header(
            "Usar en el celular",
            "El celular escucha y avisa con vibración; esta computadora guarda el historial. "
            "Los dos dispositivos deben estar en la misma red Wi-Fi."))
        card = _card()
        cl = QHBoxLayout(card)
        cl.setSpacing(20)
        left = QVBoxLayout()
        self.btn_phone = self._button("Activar acceso desde el celular", "smartphone")
        self.btn_phone.setCheckable(True)
        self.btn_phone.setAccessibleName("Activar acceso desde el celular")
        self.btn_phone.toggled.connect(self._toggle_phone)
        self.phone_status = _label("Desactivado. Solo esta computadora puede abrir la aplicación web.", "muted")
        self.phone_status.setAccessibleName("Estado del acceso desde el celular")
        self.phone_url = QLabel("")
        self.phone_url.setProperty("role", "h2")
        self.phone_url.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.phone_url.setAccessibleName("Dirección para el celular")
        self.phone_url.setWordWrap(True)
        steps = _label("1. Pulsa el botón de arriba.\n"
                       "2. En el celular, apunta la cámara al código QR o escribe la dirección.\n"
                       "3. Si el navegador avisa que el certificado no es de confianza, elige «Avanzado» y "
                       "«Continuar»: es el certificado de esta misma computadora.\n"
                       "4. Permite el micrófono. Usa «Agregar a pantalla de inicio» para instalarla.", "muted")
        left.addWidget(self.btn_phone, 0, Qt.AlignLeft)
        left.addWidget(self.phone_status)
        left.addWidget(self.phone_url)
        left.addWidget(steps)
        left.addStretch()
        cl.addLayout(left, 1)
        self.qr_label = QLabel()
        self.qr_label.setFixedSize(236, 236)
        self.qr_label.setAlignment(Qt.AlignCenter)
        self.qr_label.setAccessibleName("Código QR para abrir la aplicación en el celular")
        self.qr_label.setVisible(False)
        cl.addWidget(self.qr_label, 0, Qt.AlignTop)
        lay.addWidget(card)

        sec = _card()
        sl = QVBoxLayout(sec)
        sl.addWidget(_label("Seguridad", "h2"))
        self.phone_security = _label(
            "El acceso solo funciona dentro de tu red local y usa HTTPS. Si no hay cuenta, cualquier "
            "dispositivo de tu red que conozca la dirección podría abrirla: crea una cuenta en la sección "
            "Cuenta para pedir usuario y contraseña. El audio del celular se analiza en el propio celular y "
            "no se envía a ninguna parte.")
        sl.addWidget(self.phone_security)
        lay.addWidget(sec)
        lay.addStretch()
        return w

    def _make_web(self):
        if self._web_factory is not None:
            return self._web_factory(self.sv)
        from ..webserver import AlertaWebServer
        return AlertaWebServer(self.sv, lan=True)

    def _toggle_phone(self, on: bool) -> None:
        if on:
            try:
                self.web = self._make_web()
                url = self.web.start()
            except Exception as exc:
                self.web = None
                self.btn_phone.blockSignals(True)
                self.btn_phone.setChecked(False)
                self.btn_phone.blockSignals(False)
                self._set_msg(self.phone_status, f"No se pudo activar: {exc}", "error")
                self.show_error(f"No se pudo activar el acceso desde el celular: {exc}")
                return
            self.btn_phone.setText("Desactivar acceso desde el celular")
            self.btn_phone.setAccessibleName("Desactivar acceso desde el celular")
            self.phone_url.setText(url)
            pm = qr_pixmap(url, 232)
            if pm is not None:
                self.qr_label.setPixmap(pm)
                self.qr_label.setVisible(True)
                self._set_msg(self.phone_status, "Activo. Abre esta dirección en el celular:", "ok")
            else:
                self.qr_label.setVisible(False)
                self._set_msg(self.phone_status,
                              "Activo. Escribe esta dirección en el celular (para ver el código QR instala «segno»):",
                              "ok")
        else:
            self._stop_phone()

    def _stop_phone(self) -> None:
        if self.web is not None:
            try:
                self.web.stop()
            except Exception:
                log.exception("Error al detener el servidor web")
            self.web = None
        self.btn_phone.blockSignals(True)
        self.btn_phone.setChecked(False)
        self.btn_phone.blockSignals(False)
        self.btn_phone.setText("Activar acceso desde el celular")
        self.btn_phone.setAccessibleName("Activar acceso desde el celular")
        self.phone_url.setText("")
        self.qr_label.clear()
        self.qr_label.setVisible(False)
        self._set_msg(self.phone_status, "Desactivado. Solo esta computadora puede abrir la aplicación web.", "muted")

    # ------------------------------------------------------------ sesión y permisos
    def set_account(self, account: Optional[Account]) -> None:
        self.current_account = account
        self.refresh_account()
        self._refresh_nav_access()

    @property
    def current_user(self) -> Optional[str]:
        return self.current_account.username if self.current_account else None

    @current_user.setter
    def current_user(self, name: Optional[str]) -> None:
        self.set_account(self.sv.accounts.get(name) if name else None)

    def _is_admin(self) -> bool:
        """Se vuelve a leer de la base: el rol pudo cambiar mientras la ventana estaba abierta."""
        if self.current_account is None:
            return False
        fresh = self.sv.accounts.get(self.current_account.username)
        return bool(fresh and fresh.is_admin)

    def _refresh_nav_access(self) -> None:
        btn = self.nav_buttons.get("admin")
        if btn is not None:
            btn.setVisible(self._is_admin())

    def _prompt_password(self, title: str, label: str) -> Optional[str]:
        """Pide una contraseña; se sustituye en las pruebas."""
        text, ok = QInputDialog.getText(self, title, label, QLineEdit.Password)
        return text if ok else None

    def _reauth(self, msg_label: Optional[QLabel] = None) -> bool:
        """Antes de una acción delicada se vuelve a pedir la contraseña de quien está dentro."""
        label = msg_label or self.account_msg
        if self.current_account is None:
            self._set_msg(label, "Inicia sesión para continuar.", "error")
            return False
        pw = self._prompt_password("Confirmar", "Escribe tu contraseña para continuar:")
        if pw is None:
            return False
        try:
            self.sv.accounts.reauthenticate(self.current_account, pw)
        except (AuthError, AccountError) as exc:
            self._set_msg(label, str(exc), "error")
            return False
        return True

    def _background(self, work: Callable, done: Callable) -> None:
        """Ejecuta `work` en un hilo y llama a `done(resultado, error)` en el hilo de la GUI."""
        def run():
            try:
                res, err = work(), None
            except Exception as exc:
                res, err = None, exc
            self.bridge.task_done.emit(lambda: done(res, err))
        threading.Thread(target=run, daemon=True, name="tarea").start()

    def _close_phone_sessions(self) -> None:
        if self.web is not None:
            self.web.sessions.close_all()

    # ------------------------------------------------------------ cuenta
    def _build_account(self) -> QWidget:
        w, lay = QWidget(), QVBoxLayout()
        lay.setContentsMargins(0, 0, 8, 0)
        lay.setSpacing(12)
        w.setLayout(lay)
        lay.addLayout(self._page_header(
            "Cuenta", "Tu cuenta se guarda solo en este equipo. Puedes entrar con usuario y contraseña, "
                      "dictándolos con la voz, o con el rostro."))
        card = _card()
        cl = QVBoxLayout(card)
        self.account_status = _label("", "h2")
        self.account_status.setAccessibleName("Estado de la cuenta")
        self.account_detail = _label("", "muted")
        cl.addWidget(self.account_status)
        cl.addWidget(self.account_detail)
        row = QHBoxLayout()
        self.btn_account_password = self._button("Cambiar contraseña", "lock", "secondary")
        self.btn_account_logout = self._button("Cerrar sesión", "logout", "secondary")
        self.btn_account_delete = self._button("Eliminar mi cuenta", "trash", "danger")
        self.btn_account_password.clicked.connect(self.change_password)
        self.btn_account_logout.clicked.connect(self.logout)
        self.btn_account_delete.clicked.connect(self.delete_account)
        for b in (self.btn_account_password, self.btn_account_logout, self.btn_account_delete):
            row.addWidget(b)
        row.addStretch()
        cl.addLayout(row)
        lay.addWidget(card)

        face = _card()
        fl = QVBoxLayout(face)
        fl.addWidget(_label("Reconocimiento facial", "h2"))
        self.face_status = _label("", "muted")
        self.face_status.setAccessibleName("Estado del rostro")
        fl.addWidget(self.face_status)
        fl.addWidget(_label("Se guarda una huella numérica de tu rostro, no la foto. Todo se calcula en este equipo "
                            "y puedes borrarla cuando quieras. Un video o una máscara podrían engañarlo: para una "
                            "cuenta importante usa también una contraseña fuerte.", "muted"))
        frow = QHBoxLayout()
        self.btn_face_enroll = self._button("Registrar mi rostro", "face")
        self.btn_face_remove = self._button("Borrar mi rostro", "trash", "secondary")
        self.btn_face_enroll.clicked.connect(self.enroll_my_face)
        self.btn_face_remove.clicked.connect(self.remove_my_face)
        frow.addWidget(self.btn_face_enroll)
        frow.addWidget(self.btn_face_remove)
        frow.addStretch()
        fl.addLayout(frow)
        lay.addWidget(face)
        self.account_msg = _label("", "muted")
        lay.addWidget(self.account_msg)
        lay.addStretch()
        return w

    def refresh_account(self) -> None:
        acc = self.sv.accounts.get(self.current_account.username) if self.current_account else None
        if acc is not None:
            self.current_account = acc
        signed = acc is not None
        self.account_status.setText(f"{acc.username} · {ROLE_LABELS.get(acc.role, acc.role)}" if signed
                                    else "Sin sesión iniciada")
        self.account_detail.setText(
            "El celular pedirá un usuario y contraseña de esta lista de cuentas." if signed
            else "Cierra y vuelve a abrir la aplicación para iniciar sesión.")
        for b in (self.btn_account_password, self.btn_account_logout, self.btn_account_delete,
                  self.btn_face_enroll):
            b.setEnabled(signed)
        self.btn_face_remove.setEnabled(signed and acc.has_face)
        self.btn_face_enroll.setText("Volver a registrar mi rostro" if signed and acc.has_face
                                     else "Registrar mi rostro")
        self.face_status.setText("Tu rostro está registrado: puedes entrar mirando a la cámara." if signed and acc.has_face
                                 else "Todavía no registraste tu rostro.")

    def change_password(self) -> bool:
        if self.current_account is None:
            return False
        user = self.current_account.username
        old = self._prompt_password("Cambiar contraseña", "Contraseña actual:")
        if old is None:
            return False
        new = self._prompt_password("Cambiar contraseña", "Contraseña nueva:")
        if new is None:
            return False
        try:
            self.sv.accounts.change_password(user, old, new)
        except (AuthError, AccountError) as exc:
            self._set_msg(self.account_msg, str(exc), "error")
            return False
        self._set_msg(self.account_msg, "Contraseña cambiada.", "ok")
        return True

    def logout(self) -> None:
        """Cierra la sesión: la ventana se oculta y `run_gui` pide volver a entrar."""
        self.logout_requested = True
        self.close()

    def delete_account(self) -> bool:
        if self.current_account is None:
            return False
        if not self._confirm("¿Eliminar tu cuenta? Se borra también tu rostro registrado."):
            return False
        if not self._reauth():
            return False
        try:
            self.sv.accounts.delete(self.current_account.username, actor=self.current_account.username)
        except AccountError as exc:
            self._set_msg(self.account_msg, str(exc), "error")
            return False
        self._close_phone_sessions()
        self.current_account = None
        self._set_msg(self.account_msg, "Cuenta eliminada.", "ok")
        self.logout()
        return True

    # ---- rostro propio
    def enroll_my_face(self, source=None) -> bool:
        """Pide consentimiento, abre la cámara y guarda la huella del rostro (nunca la foto)."""
        if self.current_account is None:
            return False
        if not self._confirm("Vas a registrar tu rostro. Se guardará una huella numérica (no la foto) solo en este "
                             "equipo, y podrás borrarla cuando quieras. ¿Continuar?"):
            return False
        try:
            self.sv.face_engine()
        except FaceError as exc:
            self._set_msg(self.account_msg, str(exc), "error")
            return False
        from .camera_dialog import CameraDialog
        dlg = CameraDialog(self.sv, "Registrar mi rostro", source=source, parent=self)
        if dlg.exec() != QDialog.Accepted or not dlg.frames:
            return False
        user, frames = self.current_account.username, dlg.frames
        self._set_msg(self.account_msg, "Guardando la huella del rostro…", "muted")
        self.btn_face_enroll.setEnabled(False)

        def done(_res, err):
            self.btn_face_enroll.setEnabled(True)
            if err is not None:
                self._set_msg(self.account_msg, str(err) if isinstance(err, (FaceError, AccountError))
                              else f"No se pudo registrar el rostro: {type(err).__name__}", "error")
            else:
                self._set_msg(self.account_msg, "Rostro registrado.", "ok")
            self.refresh_account()
        self._background(lambda: self.sv.enroll_face(user, frames), done)
        return True

    def remove_my_face(self) -> bool:
        if self.current_account is None or not self._confirm("¿Borrar la huella de tu rostro?"):
            return False
        self.sv.accounts.remove_face(self.current_account.username)
        self._set_msg(self.account_msg, "Rostro borrado.", "ok")
        self.refresh_account()
        return True

    # ------------------------------------------------------------ administración
    def _build_admin(self) -> QWidget:
        w, lay = QWidget(), QVBoxLayout()
        lay.setContentsMargins(0, 0, 8, 0)
        lay.setSpacing(12)
        w.setLayout(lay)
        lay.addLayout(self._page_header(
            "Administración", "Gestiona las cuentas, las reglas de acceso y revisa la actividad. "
                              "Las acciones delicadas piden tu contraseña otra vez."))
        users = _card()
        ul = QVBoxLayout(users)
        ul.addWidget(_label("Usuarios", "h2"))
        self.admin_table = QTableWidget(0, 5)
        self.admin_table.setHorizontalHeaderLabels(["Usuario", "Rol", "Estado", "Rostro", "Último acceso"])
        self.admin_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.admin_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.admin_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.admin_table.verticalHeader().setVisible(False)
        self.admin_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.admin_table.setMinimumHeight(190)
        self.admin_table.setAccessibleName("Lista de usuarios")
        ul.addWidget(self.admin_table)
        specs = [("btn_admin_new", "Nuevo usuario", "plus", "", self.admin_new_user),
                 ("btn_admin_role", "Cambiar rol", "edit", "secondary", self.admin_toggle_role),
                 ("btn_admin_active", "Activar / desactivar", "refresh", "secondary", self.admin_toggle_active),
                 ("btn_admin_reset", "Restablecer contraseña", "key", "secondary", self.admin_reset_password),
                 ("btn_admin_unlock", "Desbloquear", "lock", "secondary", self.admin_unlock),
                 ("btn_admin_face", "Quitar rostro", "face", "secondary", self.admin_remove_face),
                 ("btn_admin_delete", "Eliminar usuario", "trash", "danger", self.admin_delete_user)]
        grid = QGridLayout()
        for i, (attr, text, ico, variant, fn) in enumerate(specs):
            b = self._button(text, ico, variant)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            setattr(self, attr, b)
            grid.addWidget(b, i // 4, i % 4)
        ul.addLayout(grid)
        self.admin_msg = _label("", "muted")
        ul.addWidget(self.admin_msg)
        lay.addWidget(users)

        pol = _card()
        pl = QVBoxLayout(pol)
        pl.addWidget(_label("Reglas de acceso", "h2"))
        self.policy_boxes = {}
        for key in POLICY_DEFAULTS:
            cb = QCheckBox(POLICY_LABELS[key])
            cb.setAccessibleName(POLICY_LABELS[key])
            cb.clicked.connect(lambda checked, key=key: self.admin_set_policy(key, checked))
            self.policy_boxes[key] = cb
            pl.addWidget(cb)
        lay.addWidget(pol)

        log_card = _card()
        ll = QVBoxLayout(log_card)
        ll.addWidget(_label("Registro de actividad", "h2"))
        ll.addWidget(_label("Quién hizo qué y cuándo. Nunca guarda contraseñas ni imágenes.", "muted"))
        self.audit_table = QTableWidget(0, 5)
        self.audit_table.setHorizontalHeaderLabels(["Fecha", "Quién", "Acción", "Sobre", "Detalle"])
        self.audit_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.audit_table.verticalHeader().setVisible(False)
        self.audit_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.audit_table.setMinimumHeight(220)
        self.audit_table.setAccessibleName("Registro de actividad")
        ll.addWidget(self.audit_table)
        arow = QHBoxLayout()
        self.btn_audit_refresh = self._button("Actualizar", "refresh", "secondary")
        self.btn_audit_export = self._button("Exportar CSV", "download", "secondary") if has_icon("download") \
            else self._button("Exportar CSV", "", "secondary")
        self.btn_audit_refresh.clicked.connect(self.refresh_admin)
        self.btn_audit_export.clicked.connect(self._export_audit_dialog)
        arow.addWidget(self.btn_audit_refresh)
        arow.addWidget(self.btn_audit_export)
        arow.addStretch()
        ll.addLayout(arow)
        lay.addWidget(log_card)
        lay.addStretch()
        return w

    def selected_user(self) -> Optional[str]:
        rows = self.admin_table.selectionModel().selectedRows() if self.admin_table.selectionModel() else []
        if not rows:
            return None
        return self.admin_table.item(rows[0].row(), 0).text()

    def select_user(self, username: str) -> bool:
        for r in range(self.admin_table.rowCount()):
            if self.admin_table.item(r, 0).text() == username:
                self.admin_table.selectRow(r)
                return True
        return False

    def refresh_admin(self) -> None:
        if not self._is_admin():
            return
        keep = self.selected_user()
        accounts = self.sv.accounts
        users = accounts.list_users()
        self.admin_table.setRowCount(len(users))
        for r, a in enumerate(users):
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(a.last_login)) if a.last_login else "nunca"
            for c, text in enumerate([a.username, ROLE_LABELS.get(a.role, a.role),
                                      "Activa" if a.active else "Desactivada",
                                      "Registrado" if a.has_face else "—", when]):
                self.admin_table.setItem(r, c, QTableWidgetItem(text))
        if keep:
            self.select_user(keep)
        for key, cb in self.policy_boxes.items():
            cb.blockSignals(True)
            cb.setChecked(accounts.policy_bool(key))
            cb.blockSignals(False)
        rows = accounts.audit_log(self.current_account, 200)
        self.audit_table.setRowCount(len(rows))
        for r, e in enumerate(rows):
            vals = [time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(e["ts"])), e["actor"], e["action"],
                    e["target"], e["detail"]]
            for c, text in enumerate(vals):
                self.audit_table.setItem(r, c, QTableWidgetItem(str(text)))

    def _admin_target(self) -> Optional[str]:
        if not self._is_admin():
            self._set_msg(self.admin_msg, "Solo un administrador puede hacer esto.", "error")
            return None
        user = self.selected_user()
        if not user:
            self._set_msg(self.admin_msg, "Primero elige un usuario de la lista.", "error")
        return user

    def _admin_do(self, fn: Callable, ok_msg: str, sessions: bool = False) -> bool:
        try:
            fn()
        except (AccountError, PermissionDenied, AuthError) as exc:
            self._set_msg(self.admin_msg, str(exc), "error")
            self.refresh_admin()
            return False
        if sessions:
            self._close_phone_sessions()          # el celular debe volver a entrar con la situación nueva
        self._set_msg(self.admin_msg, ok_msg, "ok")
        self.refresh_admin()
        self._refresh_nav_access()
        return True

    def admin_new_user(self, username: Optional[str] = None, password: Optional[str] = None,
                       role: Optional[str] = None) -> bool:
        if not self._is_admin():
            self._set_msg(self.admin_msg, "Solo un administrador puede hacer esto.", "error")
            return False
        if username is None:
            dlg = _NewUserDialog(self)
            if dlg.exec() != QDialog.Accepted:
                return False
            username, password, role = dlg.values()
        if not self._reauth(self.admin_msg):
            return False
        return self._admin_do(lambda: self.sv.accounts.admin_create(self.current_account, username, password or "",
                                                                    role or "user"),
                              f"Usuario «{username}» creado. Deberá cambiar la contraseña al entrar.")

    def admin_toggle_role(self, role: Optional[str] = None) -> bool:
        user = self._admin_target()
        if not user:
            return False
        cur = self.sv.accounts.get(user)
        role = role or ("user" if cur and cur.role == "admin" else "admin")
        if not self._reauth(self.admin_msg):
            return False
        return self._admin_do(lambda: self.sv.accounts.admin_set_role(self.current_account, user, role),
                              f"«{user}» ahora es {ROLE_LABELS[role].lower()}.", sessions=True)

    def admin_toggle_active(self, active: Optional[bool] = None) -> bool:
        user = self._admin_target()
        if not user:
            return False
        cur = self.sv.accounts.get(user)
        active = (not cur.active) if active is None and cur else bool(active)
        if not self._reauth(self.admin_msg):
            return False
        return self._admin_do(lambda: self.sv.accounts.admin_set_active(self.current_account, user, active),
                              f"«{user}» quedó {'activa' if active else 'desactivada'}.", sessions=not active)

    def admin_reset_password(self, new: Optional[str] = None) -> bool:
        user = self._admin_target()
        if not user:
            return False
        if new is None:
            new = self._prompt_password("Restablecer contraseña",
                                        f"Contraseña temporal para «{user}» (deberá cambiarla al entrar):")
            if new is None:
                return False
        if not self._reauth(self.admin_msg):
            return False
        return self._admin_do(lambda: self.sv.accounts.admin_reset_password(self.current_account, user, new),
                              f"Contraseña temporal fijada para «{user}».", sessions=True)

    def admin_unlock(self) -> bool:
        user = self._admin_target()
        return bool(user) and self._admin_do(lambda: self.sv.accounts.admin_unlock(self.current_account, user),
                                             f"«{user}» desbloqueada.")

    def admin_remove_face(self) -> bool:
        user = self._admin_target()
        return bool(user) and self._admin_do(lambda: self.sv.accounts.admin_remove_face(self.current_account, user),
                                             f"Rostro de «{user}» borrado.")

    def admin_delete_user(self) -> bool:
        user = self._admin_target()
        if not user or not self._confirm(f"¿Eliminar a «{user}»? Esto no se puede deshacer."):
            return False
        if not self._reauth(self.admin_msg):
            return False
        return self._admin_do(lambda: self.sv.accounts.admin_delete(self.current_account, user),
                              f"Usuario «{user}» eliminado.", sessions=True)

    def admin_set_policy(self, key: str, value: bool) -> bool:
        if not self._reauth(self.admin_msg):
            self.refresh_admin()                  # deja la casilla como estaba
            return False
        return self._admin_do(lambda: self.sv.accounts.set_policy(self.current_account, key, value),
                              "Regla actualizada.")

    def export_audit(self, path: str) -> int:
        rows = self.sv.accounts.audit_log(self.current_account, 10000)
        with open(path, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["fecha", "quien", "accion", "sobre", "detalle"])
            for e in rows:
                w.writerow([time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(e["ts"])), e["actor"], e["action"],
                            e["target"], e["detail"]])
        return len(rows)

    def _export_audit_dialog(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Exportar registro", "registro_actividad.csv", "CSV (*.csv)")
        if path:
            n = self.export_audit(path)
            self._set_msg(self.admin_msg, f"Se exportaron {n} registros.", "ok")

    # ------------------------------------------------------------ cierre
    def closeEvent(self, event):
        self._flash_timer.stop()
        self._mic_timer.stop()
        if self.web is not None:
            self._stop_phone()
        self.sv.close()
        super().closeEvent(event)
        clear_cache()


class _NewUserDialog(QDialog):
    """Alta de un usuario por el administrador (la persona elegirá su propia contraseña al entrar)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Nuevo usuario")
        self.setModal(True)
        lay = QFormLayout(self)
        self.user = QLineEdit()
        self.user.setMaxLength(32)
        self.user.setAccessibleName("Usuario")
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setMaxLength(128)
        self.password.setAccessibleName("Contraseña temporal")
        self.role = QComboBox()
        for r in ROLES:
            self.role.addItem(ROLE_LABELS.get(r, r), r)
        self.role.setAccessibleName("Rol")
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        lay.addRow("Usuario", self.user)
        lay.addRow("Contraseña temporal", self.password)
        lay.addRow("Rol", self.role)
        lay.addRow(self.msg)
        row = QHBoxLayout()
        ok, cancel = QPushButton("Crear"), QPushButton("Cancelar")
        ok.setDefault(True)
        ok.clicked.connect(self._check)
        cancel.clicked.connect(self.reject)
        row.addWidget(ok)
        row.addWidget(cancel)
        lay.addRow(row)

    def values(self) -> tuple:
        return self.user.text().strip(), self.password.text(), self.role.currentData()

    def _check(self) -> None:
        u, p, _ = self.values()
        problems = validate_username(u) + validate_password(p, u)
        if problems:
            self.msg.setText(" ".join(problems))
            return
        self.accept()


def _ask_login(sv: Services) -> Optional[Account]:
    """Pantalla de acceso. Devuelve la cuenta que entró o None si se cerró la ventana.
    En el primer uso obliga a crear la cuenta del administrador (no se puede omitir)."""
    from .login import LoginDialog
    dlg = LoginDialog(sv)
    return dlg.account if dlg.exec() == QDialog.Accepted else None


def run_gui(simulate: bool = False) -> None:
    app = QApplication.instance() or QApplication(sys.argv)
    sv = Services(simulate=simulate, console=False)
    while True:
        app.setStyleSheet(theme.build_stylesheet(sv.settings))
        account = _ask_login(sv)
        if account is None:
            sv.close()
            clear_cache()
            return
        win = MainWindow(sv)
        win.set_account(account)
        win.show()
        app.exec()
        if not win.logout_requested:
            return
        sv = Services(simulate=simulate, console=False)      # el cierre anterior liberó los recursos
