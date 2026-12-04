"""Interfaz gráfica verificada sin pantalla (QT_QPA_PLATFORM=offscreen)."""
import threading
import time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

from alertasilente.app import Services  # noqa: E402
from alertasilente.gui.main_window import PAGES, MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _release_qt_objects():
    """Cierra los diálogos que dejó la prueba y libera los iconos: destruir widgets o pixmaps después de cerrar
    QApplication (al salir de Python) puede terminar el proceso con un error de memoria."""
    yield
    from alertasilente.gui.qt_icons import clear_cache
    app = QApplication.instance()
    if app is not None:
        for w in app.topLevelWidgets():
            w.close()
            w.deleteLater()
        app.processEvents()
        app.sendPostedEvents(None, 0)               # QEvent.DeferredDelete
    clear_cache()


@pytest.fixture
def win(qapp, tmp_path):
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    w = MainWindow(sv)
    w.show()
    yield w
    w.close()


def pump(qapp, cond, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_pages_navigation_and_accessible_names(win):
    assert [t for _, t, _ in PAGES] == ["Monitoreo", "Subtítulos", "Historial", "Preferencias", "Sonidos propios",
                                         "Celular", "Cuenta", "Administración"]
    assert win.pages.count() == len(PAGES)
    for key, btn in win.nav_buttons.items():
        assert btn.accessibleName().startswith("Ir a ")
    for w in (win.mic_label, win.btn_mic_off, win.alert_card, win.conf_bar, win.table, win.sens, win.qr_label):
        assert w.accessibleName()
    win.nav_buttons["history"].click()
    assert win.current_page() == "history"
    win.show_page(99)                                           # fuera de rango: se queda en la última página
    assert win.current_page() == "account"
    win.show_page(0)
    assert win.nav_buttons["monitor"].isChecked()


def test_no_emojis_in_visible_text(win):
    """La interfaz usa iconos SVG, no emojis ni símbolos decorativos."""
    import re
    emoji = re.compile("[\U0001F000-\U0001FFFF\u2600-\u27BF\u2B00-\u2BFF\u25A0-\u25FF]")
    from PySide6.QtWidgets import QAbstractButton, QLabel
    texts = [w.text() for cls in (QLabel, QAbstractButton) for w in win.findChildren(cls)]
    texts += [win.status_label.text(), win.alert_title.text()]
    bad = [t for t in texts if emoji.search(t)]
    assert not bad, bad


def test_simulated_alert_shows_icon_text_and_priority_not_only_color(win, qapp):
    win.sim_buttons["fire_alarm"].click()
    qapp.processEvents()
    assert "Alarma de incendio" in win.alert_title.text()
    assert win.alert_priority.text() == "Prioridad: Crítica"           # la prioridad va escrita
    assert win.last_alert.icon == "flame" and not win.alert_icon.pixmap().isNull()
    assert win.alert_bars.isVisibleTo(win) and not win.alert_bars.pixmap().isNull()   # y con barras
    assert win.conf_bar.value() == 85


def test_all_ten_simulation_buttons_work(win, qapp):
    for key, btn in win.sim_buttons.items():
        if key in win.sv.settings.disabled:          # las categorías apagadas por defecto no avisan
            continue
        win.sv.engine.reset()
        btn.click()
        qapp.processEvents()
        assert win.last_alert is not None and win.last_alert.key == key


def test_alert_from_worker_thread_is_delivered_via_signal(win, qapp):
    from alertasilente.models import Alert
    from alertasilente.config import Priority
    a = Alert("x", "Desde hilo", "m", Priority.HIGH, 0.7)
    t = threading.Thread(target=win.bridge.alert.emit, args=(a,))
    t.start(); t.join()
    assert pump(qapp, lambda: win.last_alert is not None and win.last_alert.title == "Desde hilo")


def test_flash_respects_setting_and_rate(win, qapp):
    win.sv.settings.flash_enabled = False
    win.sim_buttons["siren"].click()
    assert not win._flash_timer.isActive()
    win.sv.settings.flash_enabled = True
    win.sv.engine.reset()
    win.sim_buttons["siren"].click()
    assert win._flash_timer.isActive() and win._flash_timer.interval() >= 334     # < 3 destellos/s (WCAG 2.3.1)
    win._flash_timer.stop()


def test_mic_state_always_visible_and_off_button(win, qapp):
    win.refresh_mic_state()
    assert "apagado" in win.mic_label.text() and not win.btn_mic_off.isEnabled()
    win.sv._mic = object()                    # simula micrófono abierto
    win.refresh_mic_state()
    assert "activo" in win.mic_label.text() and win.btn_mic_off.isEnabled()
    win.sv._mic = None
    win.refresh_mic_state()


def test_errors_show_banner_without_blocking_and_uncheck_buttons(win, qapp):
    win.btn_caption.setChecked(True)          # no abre micrófono real: simulate=True solo afecta monitoreo
    win.show_error("No se pudo abrir el micrófono")
    assert win.error_banner.isVisible() and "micrófono" in win.error_text.text()
    assert not win.btn_caption.isChecked()
    win.error_banner.findChildren(type(win.btn_mic_off))[0].click()
    assert not win.error_banner.isVisible()


def test_save_settings_applies_immediately_and_persists(win, qapp):
    win.sens.setValue(90)
    win.chk_flash.setChecked(False)
    win.font.setValue(15)
    win.rule_checks["dog_bark"].setChecked(False)
    win.rule_prios["doorbell"].setCurrentIndex(3)
    assert win._save_settings() is True
    s = win.sv.settings
    assert s.sensitivity == 0.9 and not s.flash_enabled and s.font_scale == 1.5
    from alertasilente.config import DEFAULT_OFF
    assert set(s.disabled) == {"dog_bark", *DEFAULT_OFF} and s.priority_overrides == {"doorbell": 4}
    assert win.sv.engine.settings is s and "guardadas" in win.settings_msg.text()
    assert s.theme == "auto"
    assert "19px" in win.styleSheet()                         # int(13 * 1.5)


def test_invalid_settings_show_message_and_keep_old(win):
    win.confirm_n.setValue(2)
    win.confirm_k.setValue(5)
    win.ntfy.setText("file:///etc/passwd")
    assert win._save_settings() is False
    assert "No se guardó" in win.settings_msg.text() and win.sv.settings.confirm_k == 2
    assert "http" in win.settings_msg.text()


def test_high_contrast_and_font_scale_applied(win):
    win.contrast.setChecked(True)
    win.font.setValue(20)
    assert win._save_settings()
    css = win.styleSheet()
    assert "background:#000" in css and "26px" in css
    assert "#FFFF00" in win.alert_card.styleSheet() and "60px" in win.alert_card.styleSheet()   # int(30 * 2.0)


def test_history_search_filter_export_and_clear(win, qapp, tmp_path, monkeypatch):
    for k in ("doorbell", "siren", "fire_alarm"):
        win.sv.simulate_event(k)
    win.refresh_history()
    assert win.table.rowCount() == 3
    win.hist_text.setText("sirena")
    win.refresh_history()
    assert win.table.rowCount() == 1 and win.table.item(0, 1).text() == "Sirena"
    assert win.table.item(0, 2).text() == "Alta" and not win.table.item(0, 2).icon().isNull()
    win.hist_text.setText("")
    win.hist_prio.setCurrentIndex(4)               # Crítica o más
    win.refresh_history()
    assert win.table.rowCount() == 1
    n = win.export_history(str(tmp_path / "h.csv"))
    assert n == 3 and (tmp_path / "h.csv").read_text(encoding="utf-8").startswith("id,ts")
    monkeypatch.setattr(win, "_confirm", lambda text: False)
    win.clear_history()
    assert win.sv.db.count_events() == 3
    monkeypatch.setattr(win, "_confirm", lambda text: True)
    win.clear_history()
    assert win.sv.db.count_events() == 0 and win.table.rowCount() == 0


def test_custom_tab_requires_name_and_consent(win):
    win._record_custom(False)
    assert "nombre" in win.custom_status.text()
    win.custom_name.setText("mi_timbre")
    win._record_custom(False)
    assert "autoriza" in win.custom_status.text()


def test_custom_tab_trains_and_removes(win, qapp):
    import numpy as np
    win.sv.settings.consent_custom_recording = True
    for _ in range(3):
        win.sv.add_custom_example("mi_timbre", np.full(32000, 0.2, dtype=np.float32))
        win.sv.add_custom_example("__fondo__", np.full(32000, 0.01, dtype=np.float32))
    win._refresh_custom_list()
    assert win.custom_list.count() == 2
    win._train_custom()
    assert pump(qapp, lambda: "Entrenado" in win.custom_status.text() or "Aviso" in win.custom_status.text(), 20)
    assert "mi_timbre" in win.sv.settings.custom_sounds or "Aviso" in win.custom_status.text()
    win.custom_list.setCurrentRow(0)
    win.remove_selected_custom()
    assert "mi_timbre" not in win.sv.settings.custom_sounds and not win.sv.recognizer.is_trained


def test_wipe_data_button(win, monkeypatch):
    win.sv.simulate_event("siren")
    monkeypatch.setattr(win, "_confirm", lambda t: True)
    win.wipe_data()
    assert win.sv.db.count_events() == 0 and "borrados" in win.settings_msg.text()


def test_speak_button_sends_text_to_tts(win, monkeypatch):
    spoken = []
    monkeypatch.setattr(win.sv, "speak", spoken.append)
    win.reply.setText("  hola  ")
    win._speak()
    assert spoken == ["  hola  "] and win.reply.text() == ""
    win._speak()
    assert len(spoken) == 1                                       # texto vacío no se habla
    win.bridge.caption.emit("hola desde el micrófono")
    assert "hola desde" in win.captions.toPlainText()


def test_monitor_toggle_passes_error_to_banner(win, qapp, monkeypatch):
    win.sv.simulate = False
    monkeypatch.setattr(win.sv, "_acquire_mic", lambda: (_ for _ in ()).throw(OSError("sin dispositivo")))
    win.btn_monitor.setEnabled(True)
    win.btn_monitor.click()
    assert pump(qapp, lambda: win.error_banner.isVisible())
    assert "micrófono" in win.last_error and not win.btn_monitor.isChecked()


def test_status_callback_runs_on_audio_thread_and_updates_label(win, qapp):
    from alertasilente.simulator import SimulatedModel
    res = SimulatedModel().scene_result("siren")
    t = threading.Thread(target=win._on_status, args=(res, 12.0, [], None))
    t.start(); t.join()
    assert pump(qapp, lambda: "Escuchando" in win.status_label.text())
    t = threading.Thread(target=win._on_status, args=(None, 1.0, [], None))
    t.start(); t.join()
    assert pump(qapp, lambda: "silencio" in win.status_label.text())


def test_clean_close_stops_timers_and_services(qapp, tmp_path):
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    w = MainWindow(sv)
    w.show()
    w.sim_buttons["siren"].click()
    w.close()
    assert not w._flash_timer.isActive() and not w._mic_timer.isActive()
    with pytest.raises(Exception):
        sv.db.count_events()                                    # la base de datos quedó cerrada


# ------------------------------------------------------------------ tema, celular, cuenta, inicio de sesión
def test_theme_setting_changes_stylesheet_and_validates(win):
    light = win.styleSheet()
    win.theme_combo.setCurrentIndex(2)                      # oscuro
    assert win._save_settings()
    assert win.sv.settings.theme == "dark" and win.styleSheet() != light and "#0B181D" in win.styleSheet()
    win.sv.settings.theme = "azul"
    assert any("Tema" in p for p in win.sv.settings.validate())


def test_compact_rail_on_narrow_window(win, qapp):
    win.resize(1100, 700); qapp.processEvents()
    assert win.rail.width() == 228 and win.nav_buttons["history"].text() == "Historial"
    win.resize(760, 700); qapp.processEvents()
    assert win.rail.width() == 64 and win.nav_buttons["history"].text() == ""
    assert win.nav_buttons["history"].toolTip()                # sin texto, la ayuda emergente nombra la página


class FakeWeb:
    def __init__(self, sv, fail=False):
        self.fail, self.started, self.stopped = fail, False, False
        self.sessions = type("S", (), {"close_all": lambda self: None})()

    def start(self):
        if self.fail:
            raise OSError("puerto ocupado")
        self.started = True
        return "https://192.168.1.20:8443/"

    def stop(self):
        self.stopped = True


def test_phone_page_shows_url_and_qr_then_stops(qapp, tmp_path):
    made = []
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    w = MainWindow(sv, web_factory=lambda s: made.append(FakeWeb(s)) or made[-1])
    w.show()
    w.show_page(5)
    w.btn_phone.click()
    assert made[0].started and w.phone_url.text() == "https://192.168.1.20:8443/"
    assert w.btn_phone.isChecked() and w.qr_label.isVisibleTo(w) and not w.qr_label.pixmap().isNull()
    assert "Activo" in w.phone_status.text()
    w.btn_phone.click()
    assert made[0].stopped and w.phone_url.text() == "" and not w.qr_label.isVisibleTo(w) and w.web is None
    w.close()


def test_phone_page_failure_shows_banner_and_unchecks(qapp, tmp_path):
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    w = MainWindow(sv, web_factory=lambda s: FakeWeb(s, fail=True))
    w.show()
    w.btn_phone.click()
    assert not w.btn_phone.isChecked() and w.error_banner.isVisible() and "puerto ocupado" in w.last_error
    assert "No se pudo activar" in w.phone_status.text()
    w.close()


def test_phone_page_stops_server_on_close(qapp, tmp_path):
    made = []
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    w = MainWindow(sv, web_factory=lambda s: made.append(FakeWeb(s)) or made[-1])
    w.btn_phone.click()
    w.close()
    assert made[0].stopped


def test_qr_encodes_the_url():
    from alertasilente.gui.qr import qr_matrix, qr_pixmap
    pytest.importorskip("segno")
    m = qr_matrix("https://192.168.1.20:8443/")
    assert len(m) == len(m[0]) >= 29 and m[0][0] == 0           # zona de silencio blanca
    pm = qr_pixmap("https://192.168.1.20:8443/", 200)
    assert pm.width() == pm.height() and pm.width() >= 190


PW = "Contraseña-segura-9"


@pytest.fixture
def admin_win(qapp, tmp_path):
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    boss = sv.accounts.register("jefa", PW)                      # la primera cuenta es administradora
    w = MainWindow(sv)
    w.set_account(boss)
    w.show()
    w._prompt_password = lambda title, label: PW                 # confirmación de contraseña simulada
    yield w
    w.close()


def test_account_page_without_session_and_admin_page_hidden(win):
    win.show_page(6)
    assert "Sin sesión" in win.account_status.text()
    assert not win.nav_buttons["admin"].isVisibleTo(win)
    win.show_page(7)                                             # no administrador: lo lleva a «Cuenta»
    assert win.current_page() == "account"


def test_account_page_shows_role_and_admin_button(admin_win):
    w = admin_win
    w.show_page(6)
    assert "jefa" in w.account_status.text() and "Administrador" in w.account_status.text()
    assert w.nav_buttons["admin"].isVisibleTo(w)
    w.show_page(7)
    assert w.current_page() == "admin" and w.admin_table.rowCount() == 1


def test_normal_user_has_no_admin_page(qapp, tmp_path):
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    sv.accounts.register("jefa", PW)
    ana = sv.accounts.register("ana", PW)
    w = MainWindow(sv)
    w.set_account(ana)
    w.show()
    assert not w.nav_buttons["admin"].isVisibleTo(w) and "Usuario" in w.account_status.text()
    w.show_page(7)
    assert w.current_page() == "account"
    assert w.admin_new_user("x1y2z3", "Clave-larga-77x", "user") is False       # tampoco por código
    assert w.sv.accounts.get("x1y2z3") is None
    w.close()


def test_admin_manages_users(admin_win):
    w, st = admin_win, admin_win.sv.accounts
    w.show_page(7)
    assert w.admin_new_user("ana", "Temporal-clave-77", "user") is True
    assert w.admin_table.rowCount() == 2 and st.get("ana").must_change
    w.select_user("ana")
    assert w.admin_toggle_role() is True and st.get("ana").role == "admin"
    assert w.admin_toggle_role() is True and st.get("ana").role == "user"
    assert w.admin_toggle_active() is True and not st.get("ana").active
    assert "Desactivada" in w.admin_table.item(w.admin_table.currentRow(), 2).text()
    assert w.admin_toggle_active() is True and st.get("ana").active
    assert w.admin_reset_password("Otra-temporal-88") is True and st.get("ana").must_change
    st.verify("ana", "Otra-temporal-88")
    assert w.admin_unlock() is True
    w._confirm = lambda t: False
    assert w.admin_delete_user() is False and st.get("ana")        # sin confirmar no se borra
    w._confirm = lambda t: True
    assert w.admin_delete_user() is True and st.get("ana") is None


def test_admin_cannot_remove_last_admin_nor_use_wrong_password(admin_win):
    w, st = admin_win, admin_win.sv.accounts
    w.show_page(7)
    w.select_user("jefa")
    assert w.admin_toggle_role() is False and "único administrador" in w.admin_msg.text()
    assert w.admin_toggle_active() is False and st.get("jefa").active
    w._prompt_password = lambda title, label: "incorrecta"
    w.admin_new_user("ana", "Temporal-clave-77", "user")
    assert st.get("ana") is None and "incorrectos" in w.admin_msg.text()
    w._prompt_password = lambda title, label: None                # cancelar la confirmación
    assert w.admin_new_user("ana", "Temporal-clave-77", "user") is False


def test_admin_policies_and_audit_export(admin_win, tmp_path):
    w, st = admin_win, admin_win.sv.accounts
    w.show_page(7)
    assert w.policy_boxes["allow_registration"].isChecked() and not w.policy_boxes["face_admin"].isChecked()
    assert w.admin_set_policy("allow_registration", False) is True
    assert not st.policy_bool("allow_registration") and not w.policy_boxes["allow_registration"].isChecked()
    w.refresh_admin()
    assert w.audit_table.rowCount() >= 2
    out = tmp_path / "registro.csv"
    assert w.export_audit(str(out)) >= 2
    text = out.read_text(encoding="utf-8")
    assert "cambiar_ajuste" in text and PW not in text


def test_change_password_via_dialogs(admin_win):
    w = admin_win
    answers = iter([PW, "Otra-clave-larga-77"])
    w._prompt_password = lambda title, label: next(answers)
    assert w.change_password() is True
    w.sv.accounts.verify("jefa", "Otra-clave-larga-77")
    answers = iter(["incorrecta", "Tercera-clave-88-x"])
    assert w.change_password() is False and "incorrectos" in w.account_msg.text()


def test_delete_own_account_needs_confirmation_and_password(admin_win):
    w = admin_win
    w.sv.accounts.register("ana", PW)
    w._confirm = lambda t: False
    assert w.delete_account() is False and w.sv.accounts.get("jefa")
    w._confirm = lambda t: True
    w._prompt_password = lambda title, label: "mala"
    assert w.delete_account() is False and w.sv.accounts.get("jefa")
    w._prompt_password = lambda title, label: PW
    assert w.delete_account() is False and "único administrador" in w.account_msg.text()   # hay otra cuenta, pero no admin
    assert w.sv.accounts.get("jefa")


def test_face_enroll_and_remove_from_account_page(admin_win, qapp, monkeypatch):
    from face_helpers import FakeCamera, face_frames, install
    from alertasilente.gui.camera_dialog import CameraDialog
    from face_helpers import auto_exec
    monkeypatch.setattr(CameraDialog, "exec", auto_exec)
    w = admin_win
    install(w.sv)
    w._confirm = lambda t: False
    assert w.enroll_my_face(source=FakeCamera(face_frames())) is False            # sin consentimiento no se abre la cámara
    w._confirm = lambda t: True
    assert w.enroll_my_face(source=FakeCamera(face_frames())) is True
    assert pump(qapp, lambda: "está registrado" in w.face_status.text(), timeout=20)
    assert w.sv.accounts.get("jefa").has_face and "registrado" in w.face_status.text() and w.btn_face_remove.isEnabled()
    assert w.remove_my_face() is True and not w.sv.accounts.get("jefa").has_face


def test_logout_closes_window_and_requests_login(qapp, tmp_path):
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    w = MainWindow(sv)
    w.show()
    w.logout()
    assert w.logout_requested and not w.isVisible()


def test_wipe_requires_admin_and_removes_accounts(admin_win):
    w = admin_win
    w._confirm = lambda t: True
    out = []
    w.logout = lambda: out.append(w.sv.accounts.has_accounts())     # se comprueba justo antes de cerrar
    w.wipe_data()
    assert out == [False] and w.current_account is None


def test_wipe_denied_to_normal_user(qapp, tmp_path):
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    sv.accounts.register("jefa", PW)
    ana = sv.accounts.register("ana", PW)
    w = MainWindow(sv)
    w.set_account(ana)
    w._confirm = lambda t: True
    w.wipe_data()
    assert sv.accounts.has_accounts() and "administrador" in w.settings_msg.text()
    w.close()


# ---- diálogo de acceso con dictado por voz
@pytest.fixture
def sv_plain(tmp_path):
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    yield sv
    sv.close()


def _fake_dictate(sv, mapping):
    from alertasilente.dictation import normalize_credential

    def dictate(kind, waveform=None):
        return normalize_credential(mapping[kind], kind)
    sv.dictate = dictate


def test_login_first_use_creates_admin(qapp, sv_plain):
    from alertasilente.gui.login import LoginDialog
    d = LoginDialog(sv_plain)
    d.show()
    assert d.mode == "setup" and d.strength.isVisibleTo(d) and d.confirm_edit.isVisibleTo(d)
    assert not d.tab_login.isVisibleTo(d) and not d.btn_face.isVisibleTo(d)
    d.user_edit.setText("ma"); d.pass_edit.setText("123")
    assert d.attempt() is False and "usuario" in d.status.text().lower() and d.account is None
    d.user_edit.setText("maria.perez"); d.pass_edit.setText("Contraseña-segura-9"); d.confirm_edit.setText("otra")
    assert d.strength.value() == 3 and "Fuerte" in d.strength_label.text()
    assert d.attempt() is False and "no coinciden" in d.status.text()
    d.confirm_edit.setText("Contraseña-segura-9")
    assert d.attempt() is True and d.account.username == "maria.perez" and d.account.role == "admin"
    assert d.pass_edit.text() == "" and d.confirm_edit.text() == ""      # las contraseñas no quedan en los campos
    assert sv_plain.accounts.has_accounts()


def test_login_register_then_login_again_like_reopening_the_app(qapp, sv_plain, tmp_path):
    from alertasilente.gui.login import LoginDialog
    sv_plain.accounts.register("jefa", PW)
    d = LoginDialog(sv_plain, mode="register")
    d.show()
    assert d.mode == "register" and d.tab_login.isVisibleTo(d) and d.confirm_edit.isVisibleTo(d)
    d.user_edit.setText("ana"); d.pass_edit.setText(PW); d.confirm_edit.setText(PW)
    assert d.attempt() is True and d.account.role == "user"
    # «se vuelve a abrir la aplicación»: servicios nuevos sobre la misma base de datos
    from alertasilente.app import Services
    sv2 = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c2.npz")
    d2 = LoginDialog(sv2)
    d2.show()
    assert d2.mode == "login" and not d2.confirm_edit.isVisibleTo(d2)
    d2.user_edit.setText("ana"); d2.pass_edit.setText(PW)
    assert d2.attempt() is True and d2.account.username == "ana"
    sv2.close()


def test_login_registration_can_be_disabled_by_admin(qapp, sv_plain):
    from alertasilente.gui.login import LoginDialog
    boss = sv_plain.accounts.register("jefa", PW)
    sv_plain.accounts.set_policy(boss, "allow_registration", False)
    d = LoginDialog(sv_plain, mode="register")
    d.user_edit.setText("ana"); d.pass_edit.setText(PW); d.confirm_edit.setText(PW)
    assert d.attempt() is False and "desactivó el registro" in d.status.text()


def test_login_mode_when_account_exists_and_wrong_password(qapp, sv_plain):
    from alertasilente.gui.login import LoginDialog
    sv_plain.accounts.register("maria", "Contraseña-segura-9")
    d = LoginDialog(sv_plain)
    d.show()
    assert d.mode == "login" and not d.strength.isVisibleTo(d)
    d.user_edit.setText("maria"); d.pass_edit.setText("mala")
    assert d.attempt() is False and "incorrectos" in d.status.text()
    d.pass_edit.setText("Contraseña-segura-9")
    assert d.attempt() is True and d.account.username == "maria"


def test_login_temporary_password_forces_change(qapp, sv_plain, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    from alertasilente.gui.login import LoginDialog
    boss = sv_plain.accounts.register("jefa", PW)
    sv_plain.accounts.admin_create(boss, "ana", "Temporal-clave-77")
    d = LoginDialog(sv_plain)
    d.user_edit.setText("ana"); d.pass_edit.setText("Temporal-clave-77")
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("", False))
    assert d.attempt() is False and d.account is None                  # sin elegir una nueva no entra
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Mi-propia-clave-55", True))
    assert d.attempt() is True and not sv_plain.accounts.get("ana").must_change
    sv_plain.accounts.verify("ana", "Mi-propia-clave-55")


def test_login_lockout_message(qapp, sv_plain):
    from alertasilente.gui.login import LoginDialog
    sv_plain.accounts.register("maria", "Contraseña-segura-9")
    d = LoginDialog(sv_plain)
    d.user_edit.setText("maria")
    for _ in range(5):
        d.pass_edit.setText("mala"); d.attempt()
    assert "Espera" in d.status.text()
    d.pass_edit.setText("Contraseña-segura-9")
    assert d.attempt() is False                                     # sigue bloqueada aunque ahora sea correcta


def test_login_show_hide_password(qapp, sv_plain):
    from PySide6.QtWidgets import QLineEdit
    from alertasilente.gui.login import LoginDialog
    d = LoginDialog(sv_plain)
    assert d.pass_edit.echoMode() == QLineEdit.Password
    d.btn_toggle.click()
    assert d.pass_edit.echoMode() == QLineEdit.Normal and d.confirm_edit.echoMode() == QLineEdit.Normal
    d.btn_toggle.click()
    assert d.pass_edit.echoMode() == QLineEdit.Password


def test_login_dictation_fills_user_and_password_after_warning(qapp, sv_plain, monkeypatch):
    from alertasilente.gui.login import LoginDialog
    d = LoginDialog(sv_plain)
    d.show()
    _fake_dictate(sv_plain, {"username": "María punto Pérez guion bajo veinticinco".replace("veinticinco", "dos cinco"),
                             "password": "mayúscula clave arroba siete siete siete siete"})
    assert d.start_dictation("user") is True
    assert pump(qapp, lambda: d.user_edit.text() != "")
    assert d.user_edit.text() == "maría.pérez_25" and d.btn_mic_user.isEnabled()
    asked = []
    monkeypatch.setattr(d, "_confirm_password_dictation", lambda: asked.append(1) or True)
    assert d.start_dictation("password") is True
    assert pump(qapp, lambda: d.pass_edit.text() != "")
    assert d.pass_edit.text() == "Clave@7777" and asked == [1]
    assert d.confirm_edit.text() == "Clave@7777"                    # al registrarse, lo dictado rellena también la repetición
    assert "Clave@7777" not in d.status.text() and "10 caracteres" in d.status.text()   # no se revela
    d.start_dictation("password")                                    # el aviso solo sale una vez
    pump(qapp, lambda: d._busy_field is None)
    assert asked == [1]


def test_login_password_warning_can_be_declined(qapp, sv_plain, monkeypatch):
    from alertasilente.gui.login import LoginDialog
    d = LoginDialog(sv_plain)
    called = []
    sv_plain.dictate = lambda kind, waveform=None: called.append(kind)
    monkeypatch.setattr(d, "_confirm_password_dictation", lambda: False)
    assert d.start_dictation("password") is False
    assert called == [] and d.btn_mic_pass.isEnabled() and d._busy_field is None


def test_login_dictation_errors_are_shown_and_button_recovers(qapp, sv_plain):
    from alertasilente.dictation import DictationUnavailable, DictationResult
    from alertasilente.gui.login import LoginDialog
    d = LoginDialog(sv_plain)
    d.show()

    def broken(kind, waveform=None):
        raise DictationUnavailable("No se pudo abrir el micrófono: sin dispositivo")
    sv_plain.dictate = broken
    d.start_dictation("user")
    assert pump(qapp, lambda: "micrófono" in d.status.text())
    assert d.btn_mic_user.isEnabled() and d._busy_field is None
    sv_plain.dictate = lambda kind, waveform=None: DictationResult(value="", kind=kind)
    d.start_dictation("user")
    assert pump(qapp, lambda: "No se escuchó" in d.status.text())
    sv_plain.dictate = lambda kind, waveform=None: (_ for _ in ()).throw(RuntimeError("x"))
    d.start_dictation("user")
    assert pump(qapp, lambda: "RuntimeError" in d.status.text())
    assert d.btn_mic_user.isEnabled()


def test_login_second_dictation_ignored_while_busy_and_no_skip_button(qapp, sv_plain):
    import threading as th
    from alertasilente.dictation import normalize_credential
    from alertasilente.gui.login import LoginDialog
    d = LoginDialog(sv_plain)
    gate = th.Event()
    sv_plain.dictate = lambda kind, waveform=None: (gate.wait(2), normalize_credential("ana", kind))[1]
    assert d.start_dictation("user") is True
    assert d.start_dictation("user") is False and not d.btn_mic_user.isEnabled()
    gate.set()
    assert pump(qapp, lambda: d.user_edit.text() == "ana")
    assert not hasattr(d, "skip")                                    # ya no se puede continuar sin cuenta


def test_login_face_button_only_when_someone_has_a_face(qapp, sv_plain):
    from alertasilente.gui.login import LoginDialog
    sv_plain.accounts.register("jefa", PW)
    ana = sv_plain.accounts.register("ana", PW)
    d = LoginDialog(sv_plain)
    d.show()
    assert not d.btn_face.isVisibleTo(d)
    sv_plain.accounts.enroll_face("ana", [_unit(1), _unit(2)])
    d = LoginDialog(sv_plain)
    d.show()
    assert d.btn_face.isVisibleTo(d)
    boss = sv_plain.accounts.get("jefa")
    sv_plain.accounts.set_policy(boss, "face_login", False)
    d = LoginDialog(sv_plain)
    d.show()
    assert not d.btn_face.isVisibleTo(d)


def _unit(seed):
    import numpy as np
    v = np.random.default_rng(seed).normal(size=128).astype("float32")
    return v / np.linalg.norm(v)


def test_login_with_face_end_to_end(qapp, sv_plain, monkeypatch):
    from face_helpers import FakeCamera, auto_exec, face_frames, install
    from alertasilente.gui.camera_dialog import CameraDialog
    from alertasilente.gui.login import LoginDialog
    monkeypatch.setattr(CameraDialog, "exec", auto_exec)
    install(sv_plain)
    sv_plain.accounts.register("jefa", PW)
    sv_plain.accounts.register("ana", PW)
    sv_plain.enroll_face("ana", face_frames("eileen"))
    d = LoginDialog(sv_plain, camera_source=FakeCamera(face_frames("eileen")))
    d.show()
    assert d.btn_face.isVisibleTo(d)
    assert d.start_face_login() is True
    assert pump(qapp, lambda: d.account is not None, timeout=20)
    assert d.account.username == "ana"


def test_login_with_other_face_is_rejected(qapp, sv_plain, monkeypatch):
    from face_helpers import FakeCamera, auto_exec, face_frames, install
    from alertasilente.gui.camera_dialog import CameraDialog
    from alertasilente.gui.login import LoginDialog
    monkeypatch.setattr(CameraDialog, "exec", auto_exec)
    install(sv_plain)
    sv_plain.accounts.register("jefa", PW)
    sv_plain.accounts.register("ana", PW)
    sv_plain.enroll_face("ana", face_frames("eileen"))
    d = LoginDialog(sv_plain, camera_source=FakeCamera(face_frames("grace")))
    d.start_face_login()
    assert pump(qapp, lambda: "No se reconoció" in d.status.text(), timeout=20)
    assert d.account is None


def test_ask_login_flow(qapp, sv_plain, monkeypatch):
    from alertasilente.gui import main_window as mw
    from alertasilente.gui.login import LoginDialog
    seen = []

    def fake_exec(self):
        seen.append(self.mode)
        return 0
    monkeypatch.setattr(LoginDialog, "exec", fake_exec)
    assert mw._ask_login(sv_plain) is None and seen == ["setup"]         # primer uso: obliga a crear el administrador
    sv_plain.accounts.register("maria", PW)
    assert mw._ask_login(sv_plain) is None and seen == ["setup", "login"]
