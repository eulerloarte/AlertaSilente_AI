"""Pantalla de acceso de la versión de escritorio: entrar, registrarse y entrar con el rostro.

* Tres situaciones: «setup» (primer uso: se crea la cuenta del administrador), «login» y «register».
* Usuario y contraseña se pueden escribir o dictar por voz (Whisper local; el audio no se guarda).
* «Entrar con el rostro» abre la cámara; la comparación es local y no se guarda ninguna foto.
* Las cuentas viven en la base de datos SQLite: al volver a abrir la aplicación se entra con las mismas.
* Si el administrador dejó una contraseña temporal, se pide elegir una nueva antes de continuar.

Módulo del curso: programación orientada a eventos, hilos y señales, validación de entradas, excepciones.
"""
from __future__ import annotations

import threading
from typing import Optional

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox, QProgressBar,
                               QPushButton, QToolButton, QVBoxLayout)

from ..accounts import (Account, AccountError, AccountLocked, AuthError, password_strength, validate_password,
                        validate_username)
from ..dictation import PASSWORD_DICTATION_WARNING, DictationUnavailable, describe_password
from ..face import FaceError
from . import theme
from .qt_icons import pixmap, qicon


class _Bridge(QObject):
    dictated = Signal(str, object, str)        # (campo, DictationResult | None, mensaje de error)
    face_done = Signal(object, str)            # (Account | None, mensaje)


class LoginDialog(QDialog):
    """Devuelve `self.account` (Account) al aceptar."""

    def __init__(self, services, mode: Optional[str] = None, parent=None, camera_source=None):
        super().__init__(parent)
        self.sv = services
        accounts = services.accounts
        self.setup_mode = accounts.needs_setup()
        self.mode = "setup" if self.setup_mode else (mode if mode in ("login", "register") else "login")
        self.account: Optional[Account] = None
        self._camera_source = camera_source
        self._warned = False                          # el aviso de contraseña dictada se muestra una vez por sesión
        self._busy_field: Optional[str] = None
        self._face_busy = False
        self._bridge = _Bridge()
        self._bridge.dictated.connect(self._on_dictated)
        self._bridge.face_done.connect(self._on_face_done)
        self.setWindowTitle("AlertaSilente AI")
        self.setModal(True)
        self.setMinimumWidth(440)
        t = theme.tokens(services.settings)
        self._t = t
        self.setStyleSheet(theme.build_stylesheet(services.settings))     # el diálogo no hereda el estilo de la ventana

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(12)
        brand = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(pixmap("wave", t["brand"], 36))
        logo.setAccessibleName("Logotipo")
        name = QLabel("AlertaSilente AI")
        name.setProperty("role", "title")
        brand.addWidget(logo)
        brand.addWidget(name, 1)
        lay.addLayout(brand)

        # pestañas Entrar / Crear cuenta (no aparecen en el primer uso)
        self.tabs = QHBoxLayout()
        self.tab_login = QPushButton("Entrar")
        self.tab_register = QPushButton("Crear cuenta")
        for b, m in ((self.tab_login, "login"), (self.tab_register, "register")):
            b.setCheckable(True)
            b.setProperty("variant", "ghost")
            b.clicked.connect(lambda _=False, m=m: self.set_mode(m))
            self.tabs.addWidget(b)
        lay.addLayout(self.tabs)

        self.title = QLabel("")
        self.title.setProperty("role", "h2")
        self.subtitle = QLabel("")
        self.subtitle.setProperty("role", "muted")
        self.subtitle.setWordWrap(True)
        lay.addWidget(self.title)
        lay.addWidget(self.subtitle)

        self.user_edit = QLineEdit()
        self.user_edit.setPlaceholderText("Usuario")
        self.user_edit.setAccessibleName("Usuario")
        self.user_edit.setMaxLength(32)
        self.user_edit.setClearButtonEnabled(True)
        self.pass_edit = QLineEdit()
        self.pass_edit.setPlaceholderText("Contraseña")
        self.pass_edit.setAccessibleName("Contraseña")
        self.pass_edit.setEchoMode(QLineEdit.Password)
        self.pass_edit.setMaxLength(128)
        self.confirm_edit = QLineEdit()
        self.confirm_edit.setPlaceholderText("Repite la contraseña")
        self.confirm_edit.setAccessibleName("Repetir contraseña")
        self.confirm_edit.setEchoMode(QLineEdit.Password)
        self.confirm_edit.setMaxLength(128)
        self.btn_mic_user = self._mic_button("Dictar el usuario", "user")
        self.btn_mic_pass = self._mic_button("Dictar la contraseña", "password")
        self.btn_toggle = QToolButton()
        self.btn_toggle.setCheckable(True)
        self.btn_toggle.setIcon(qicon("eye", t["ink2"]))
        self.btn_toggle.setToolTip("Mostrar u ocultar la contraseña")
        self.btn_toggle.setAccessibleName("Mostrar contraseña")
        self.btn_toggle.toggled.connect(self._toggle_visibility)
        lay.addLayout(self._field_row("Usuario", self.user_edit, self.btn_mic_user))
        lay.addLayout(self._field_row("Contraseña", self.pass_edit, self.btn_toggle, self.btn_mic_pass))
        self.confirm_box = self._field_row("Repetir contraseña", self.confirm_edit)
        lay.addLayout(self.confirm_box)

        self.strength_label = QLabel("")
        self.strength_label.setProperty("role", "muted")
        self.strength = QProgressBar()
        self.strength.setRange(0, 3)
        self.strength.setTextVisible(False)
        self.strength.setAccessibleName("Fortaleza de la contraseña")
        self.pass_edit.textChanged.connect(self._update_strength)
        lay.addWidget(self.strength_label)
        lay.addWidget(self.strength)

        self.enroll_face = QCheckBox("Registrar mi rostro al crear la cuenta (opcional)")
        lay.addWidget(self.enroll_face)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setAccessibleName("Mensaje")
        self.status.setProperty("role", "muted")
        lay.addWidget(self.status)

        self.submit = QPushButton("")
        self.submit.setDefault(True)
        self.submit.clicked.connect(self.attempt)
        self.btn_face = QPushButton("Entrar con el rostro")
        self.btn_face.setIcon(qicon("face", t["ink"]))
        self.btn_face.setProperty("variant", "secondary")
        self.btn_face.clicked.connect(self.start_face_login)
        self.pass_edit.returnPressed.connect(self.attempt)
        self.confirm_edit.returnPressed.connect(self.attempt)
        self.user_edit.returnPressed.connect(self.pass_edit.setFocus)
        lay.addWidget(self.submit)
        lay.addWidget(self.btn_face)
        self.set_mode(self.mode)
        self.user_edit.setFocus()

    # ------------------------------------------------------------ modos
    def set_mode(self, mode: str) -> None:
        self.enroll_face.setVisible(mode in ("setup","register"))
        if self.setup_mode:
            mode = "setup"
        self.mode = mode
        creating = mode in ("setup", "register")
        self.tab_login.setVisible(not self.setup_mode)
        self.tab_register.setVisible(not self.setup_mode)
        self.tab_login.setChecked(mode == "login")
        self.tab_register.setChecked(mode == "register")
        self.setWindowTitle("AlertaSilente AI · " + {"setup": "Crear administrador", "login": "Iniciar sesión",
                                                     "register": "Crear cuenta"}[mode])
        self.title.setText({"setup": "Crea la cuenta del administrador", "login": "Inicia sesión",
                            "register": "Crea tu cuenta"}[mode])
        self.subtitle.setText({
            "setup": "Es el primer uso. Esta cuenta podrá gestionar a los demás usuarios. "
                     "Puedes escribir o dictar tus datos.",
            "login": "Escribe tus datos, dicta con el micrófono o entra con el rostro.",
            "register": "Elige un usuario y una contraseña. Puedes escribirlos o dictarlos."}[mode])
        for w in (self.strength, self.strength_label):
            w.setVisible(creating)
        for i in range(self.confirm_box.count()):
            w = self.confirm_box.itemAt(i).widget()
            if w is not None:
                w.setVisible(creating)
            else:
                lay = self.confirm_box.itemAt(i).layout()
                for j in range(lay.count() if lay else 0):
                    lay.itemAt(j).widget().setVisible(creating)
        self.submit.setText("Entrar" if mode == "login" else ("Crear cuenta de administrador" if mode == "setup"
                                                              else "Crear cuenta"))
        self._refresh_face_button()
        self._update_strength()
        self._set_status("")

    def _face_available(self) -> bool:
        acc = self.sv.accounts
        return self.mode == "login" and acc.policy_bool("face_login") and any(a.has_face for a in acc.list_users())

    def _refresh_face_button(self) -> None:
        self.btn_face.setVisible(self._face_available())

    # ------------------------------------------------------------ piezas
    def _mic_button(self, tip: str, field: str) -> QToolButton:
        b = QToolButton()
        b.setIcon(qicon("mic", self._t["brand"] if hasattr(self, "_t") else "#0B5563"))
        b.setToolTip(tip + " con la voz")
        b.setAccessibleName(tip)
        b.setCheckable(False)
        b.clicked.connect(lambda: self.start_dictation(field))
        return b

    def _field_row(self, label: str, *widgets) -> QVBoxLayout:
        box = QVBoxLayout()
        box.setSpacing(4)
        lab = QLabel(label)
        lab.setProperty("role", "muted")
        box.addWidget(lab)
        row = QHBoxLayout()
        row.addWidget(widgets[0], 1)
        for w in widgets[1:]:
            row.addWidget(w)
        box.addLayout(row)
        return box

    def _toggle_visibility(self, shown: bool) -> None:
        mode = QLineEdit.Normal if shown else QLineEdit.Password
        self.pass_edit.setEchoMode(mode)
        self.confirm_edit.setEchoMode(mode)
        self.btn_toggle.setIcon(qicon("eye-off" if shown else "eye", self._t["ink2"]))

    def _update_strength(self) -> None:
        level, label = password_strength(self.pass_edit.text())
        self.strength.setValue(level)
        self.strength_label.setText(f"Fortaleza de la contraseña: {label}")

    def _set_status(self, text: str, role: str = "muted") -> None:
        self.status.setText(text)
        self.status.setProperty("role", role)
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    # ------------------------------------------------------------ dictado
    def _confirm_password_dictation(self) -> bool:
        """Aviso previo; se puede sustituir en las pruebas."""
        box = QMessageBox(self)
        box.setWindowTitle("Dictar contraseña")
        box.setIcon(QMessageBox.Warning)
        box.setText(PASSWORD_DICTATION_WARNING)
        box.setStandardButtons(QMessageBox.Ok | QMessageBox.Cancel)
        box.button(QMessageBox.Ok).setText("Entiendo, dictar")
        box.button(QMessageBox.Cancel).setText("Cancelar")
        return box.exec() == QMessageBox.Ok

    def start_dictation(self, field: str, waveform=None) -> bool:
        """Empieza a dictar `field` ('user' o 'password'). `waveform` permite probar sin micrófono."""
        if self._busy_field:
            return False
        if field == "password" and not self._warned:
            if not self._confirm_password_dictation():
                return False
            self._warned = True
        self._busy_field = field
        btn = self.btn_mic_user if field == "user" else self.btn_mic_pass
        btn.setEnabled(False)
        btn.setIcon(qicon("record", self._t["danger"]))
        self._set_status("Escuchando… di el " + ("usuario" if field == "user" else "texto de la contraseña")
                         + ". Puedes decir «arroba», «punto», «guion bajo» o «mayúscula».", "muted")
        kind = "username" if field == "user" else "password"

        def work():
            try:
                result = self.sv.dictate(kind, waveform)
                self._bridge.dictated.emit(field, result, "")
            except DictationUnavailable as exc:
                self._bridge.dictated.emit(field, None, str(exc))
            except Exception as exc:                       # nunca dejar el botón bloqueado
                self._bridge.dictated.emit(field, None, f"No se pudo dictar: {type(exc).__name__}")

        threading.Thread(target=work, daemon=True, name="dictado").start()
        return True

    def _on_dictated(self, field: str, result, error: str) -> None:
        self._busy_field = None
        btn = self.btn_mic_user if field == "user" else self.btn_mic_pass
        btn.setEnabled(True)
        btn.setIcon(qicon("mic", self._t["brand"]))
        if error:
            self._set_status(error, "error")
            return
        if not result.value:
            self._set_status("No se escuchó nada. Prueba de nuevo, más cerca del micrófono.", "error")
            return
        if field == "user":
            self.user_edit.setText(result.value)
            self._set_status(f"Usuario dictado: {result.value}. Revísalo y sigue con la contraseña.", "ok")
            self.pass_edit.setFocus()
        else:
            self.pass_edit.setText(result.value)
            if self.mode in ("setup", "register"):
                self.confirm_edit.setText(result.value)     # se dictó una vez: se revisa con el ojo, no se repite
            # No se muestra la contraseña: solo su longitud y tipos de caracteres. El ojo permite revisarla.
            self._set_status("Contraseña dictada (" + describe_password(result.value) + "). "
                             "Pulsa el ojo si quieres revisarla.", "ok")

    # ------------------------------------------------------------ acciones
    def attempt(self) -> bool:
        user, pw = self.user_edit.text().strip(), self.pass_edit.text()
        accounts = self.sv.accounts
        try:
            if self.mode in ("setup", "register"):
                problems = validate_username(user) + validate_password(pw, user)
                if not problems and pw != self.confirm_edit.text():
                    problems = ["Las dos contraseñas no coinciden."]
                if problems:
                    self._set_status(" ".join(problems), "error")
                    return False
                self.account = accounts.register(user, pw)
                if self.enroll_face.isChecked():
                    from .camera_dialog import CameraDialog
                    try:
                        cam = CameraDialog(self.sv, title="Registrar mi rostro",
                            instruction="Si continúas se guardará una huella facial en tu PC. Puedes cancelar y entrar con contraseña.", parent=self)
                        if cam.exec() == QDialog.Accepted and cam.frames:
                            self.sv.enroll_face(self.account.username, cam.frames)
                    except Exception as exc:
                        QMessageBox.information(self, "Cuenta creada", f"Puedes registrar tu rostro después, desde Cuenta. {exc}")
            else:
                if not user or not pw:
                    self._set_status("Escribe o dicta el usuario y la contraseña.", "error")
                    return False
                self.account = accounts.verify(user, pw)
                if self.account.must_change and not self._force_new_password(pw):
                    self.account = None
                    return False
        except AccountLocked as exc:
            self._set_status(str(exc), "error")
            return False
        except (AuthError, AccountError) as exc:
            self._set_status(str(exc), "error")
            self.pass_edit.selectAll()
            self.pass_edit.setFocus()
            return False
        self.pass_edit.clear()
        self.confirm_edit.clear()
        self.accept()
        return True

    def _force_new_password(self, old: str) -> bool:
        """El administrador fijó una contraseña temporal: hay que elegir una propia antes de entrar."""
        user = self.account.username
        for _ in range(3):
            new, ok = QInputDialog.getText(self, "Contraseña nueva", "Tu contraseña es temporal. Elige una nueva:",
                                           QLineEdit.Password)
            if not ok:
                self._set_status("Debes elegir una contraseña nueva para entrar.", "error")
                return False
            try:
                self.sv.accounts.change_password(user, old, new)
                self.account = self.sv.accounts.get(user)
                return True
            except AccountError as exc:
                self._set_status(str(exc), "error")
        return False

    # ------------------------------------------------------------ rostro
    def start_face_login(self) -> bool:
        if self._face_busy:
            return False
        from .camera_dialog import CameraDialog
        try:
            self.sv.face_engine()
        except FaceError as exc:
            self._set_status(str(exc), "error")
            return False
        dlg = CameraDialog(self.sv, "Entrar con el rostro", source=self._camera_source, parent=self)
        if dlg.exec() != QDialog.Accepted or not dlg.frames:
            return False
        self._face_busy = True
        self.btn_face.setEnabled(False)
        self._set_status("Comparando el rostro…", "muted")
        frames, user = dlg.frames, self.user_edit.text().strip() or None

        def work():
            try:
                acc = self.sv.login_with_face(frames, user)
                self._bridge.face_done.emit(acc, "")
            except (FaceError, AuthError) as exc:
                self._bridge.face_done.emit(None, str(exc))
            except Exception as exc:
                self._bridge.face_done.emit(None, f"No se pudo usar el rostro: {type(exc).__name__}")

        threading.Thread(target=work, daemon=True, name="rostro").start()
        return True

    def _on_face_done(self, account, message: str) -> None:
        self._face_busy = False
        self.btn_face.setEnabled(True)
        if account is None:
            self._set_status(message, "error")
            return
        self.account = account
        self.accept()
