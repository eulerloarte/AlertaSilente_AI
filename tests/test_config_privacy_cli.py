"""Configuración, privacidad, entrada/salida por consola, notificadores y voz."""
import types

import pytest

from alertasilente import cli_config
from alertasilente.cli_config import (InputAborted, ask_choice, ask_float, ask_int, ask_url, ask_yes_no,
                                      configure_settings)
from alertasilente.config import DEFAULT_RULES, Priority, Settings, user_data_dir
from alertasilente.models import Alert
from alertasilente.notifiers import (CallbackNotifier, ConsoleNotifier, LightWebhookNotifier, NotificationDispatcher,
                                     NtfyNotifier)
from alertasilente.privacy import ConsentRequired, is_safe_webhook, require_custom_consent
from alertasilente.tts import SpeechSynthesizer, pick_voice


def scripted(*answers):
    it = iter(answers)
    out = []
    def inp(prompt):
        try:
            return next(it)
        except StopIteration:
            raise EOFError
    return inp, out, out.append


# ------------------------------------------------------------ Settings (módulos 2, 3, 7)
def test_defaults_are_valid_and_rules_complete():
    assert Settings().validate() == [] and len(DEFAULT_RULES) == 20
    assert all(0 < r.min_confidence < 1 and r.cooldown_s > 0 for r in DEFAULT_RULES.values())


@pytest.mark.parametrize("field,value", [("sensitivity", 1.5), ("font_scale", 5), ("confirm_n", 0),
                                         ("whisper_model", "gigante"), ("retention_days", -1),
                                         ("ntfy_url", "ftp://x"), ("disabled", ["inexistente"])])
def test_validate_detects_bad_values(field, value):
    s = Settings()
    setattr(s, field, value)
    assert s.validate()


def test_confirm_k_cannot_exceed_n_and_priority_overrides_checked():
    assert Settings(confirm_k=5, confirm_n=3).validate()
    assert Settings(priority_overrides={"doorbell": 99}).validate()


def test_sanitized_clips_and_discards():
    s = Settings(sensitivity=9, font_scale=-3, confirm_n=50, confirm_k=99, disabled=["x", "alarm"],
                 priority_overrides={"doorbell": "abc", "zzz": 2}, ntfy_url=123).sanitized()
    assert s.sensitivity == 1.0 and s.font_scale == 0.8 and s.confirm_n == 10 and s.confirm_k == 10
    assert s.disabled == ["alarm"] and s.ntfy_url == "" and "zzz" not in s.priority_overrides
    assert s.validate() == []


def test_json_roundtrip_unknown_keys_and_garbage():
    s2 = Settings.from_json(Settings(sensitivity=0.8, disabled=["alarm"]).to_json())
    assert s2.sensitivity == 0.8 and s2.disabled == ["alarm"]
    assert Settings.from_json('{"sensitivity": 0.1, "campo_viejo": 1}').sensitivity == 0.1
    for bad in ("no es json", "[1,2]", "", None, '{"sensitivity": "mucho"}'):
        assert Settings.from_json(bad).validate() == []


def test_priority_parse_coerce_and_labels():
    assert Priority.parse("3") == Priority.HIGH and Priority.parse("x") is None and Priority.parse(None) is None
    assert Priority.coerce("x") == Priority.NORMAL and Priority.coerce(9, default=Priority.LOW) == Priority.LOW
    assert [p.label_es for p in Priority] == ["Baja", "Normal", "Alta", "Crítica"]


def test_user_data_dir_override(monkeypatch, tmp_path):
    monkeypatch.setenv("ALERTASILENTE_DATA_DIR", str(tmp_path))
    assert user_data_dir() == tmp_path


# ------------------------------------------------------------ entrada/salida (módulo 1)
def test_ask_float_retries_then_accepts():
    inp, out, say = scripted("abc", "7", "0,25")
    assert ask_float("Sens", 0, 1, input_fn=inp, print_fn=say) == 0.25 and len(out) == 2


def test_ask_float_default_and_abort():
    inp, _, say = scripted("")
    assert ask_float("S", 0, 1, default=0.5, input_fn=inp, print_fn=say) == 0.5
    inp, _, say = scripted("x", "y", "z")
    with pytest.raises(InputAborted):
        ask_float("S", 0, 1, input_fn=inp, print_fn=say)
    inp, _, say = scripted("nan", "inf", "cancelar")
    with pytest.raises(InputAborted):
        ask_float("S", 0, 1, input_fn=inp, print_fn=say)


def test_ask_int_choice_yesno_url():
    inp, out, say = scripted("2.5", "11", "4")
    assert ask_int("n", 1, 10, input_fn=inp, print_fn=say) == 4 and len(out) == 2
    inp, _, say = scripted("x", "5")
    assert ask_int("n", 1, 10, input_fn=inp, print_fn=say) == 5
    inp, _, say = scripted("grande", "base")
    assert ask_choice("m", ("tiny", "base"), input_fn=inp, print_fn=say) == "base"
    inp, _, say = scripted("quizás", "Sí")
    assert ask_yes_no("¿?", input_fn=inp, print_fn=say) is True
    inp, _, say = scripted("", "n")
    assert ask_yes_no("¿?", default=True, input_fn=inp, print_fn=say) is True
    inp, _, say = scripted("file:///etc/passwd", "https://ntfy.sh/mio")
    assert ask_url("u", input_fn=inp, print_fn=say) == "https://ntfy.sh/mio"
    inp, _, say = scripted("")
    assert ask_url("u", input_fn=inp, print_fn=say) == ""


def test_eof_is_treated_as_abort():
    inp, _, say = scripted()
    with pytest.raises(InputAborted):
        ask_int("n", 1, 5, input_fn=inp, print_fn=say)


def test_configure_settings_full_session_returns_new_object():
    original = Settings()
    answers = ["0.8", "5", "3", "1.5", "s", "n", "s", "small", "7", "s", "s", "https://ntfy.sh/x", "",
               "s", "baby_cry", "dog_bark", "", ]
    inp, out, say = scripted(*answers)
    new = configure_settings(original, inp, say)
    assert new is not original and original.sensitivity == 0.5
    assert (new.sensitivity, new.confirm_n, new.confirm_k, new.font_scale) == (0.8, 5, 3, 1.5)
    assert new.high_contrast and not new.flash_enabled and new.whisper_model == "small"
    assert new.retention_days == 7 and new.consent_custom_recording and new.ntfy_url == "https://ntfy.sh/x"
    assert set(new.disabled) == {"baby_cry", "dog_bark", "fire", "speech", "thunder", "cat"} and new.validate() == []   # las experimentales vienen apagadas
    assert any("no lo guarda" in line for line in out)                 # aviso de privacidad mostrado


def test_configure_settings_cancel_keeps_original():
    original = Settings(sensitivity=0.3)
    inp, out, say = scripted("0.9", "cancelar")
    assert configure_settings(original, inp, say) is original and original.sensitivity == 0.3


def test_priority_menu_label():
    assert cli_config.priority_menu_label(Priority.HIGH) == "3 = Alta"


# ------------------------------------------------------------ privacidad
def test_consent_and_safe_webhook():
    with pytest.raises(ConsentRequired):
        require_custom_consent(Settings())
    require_custom_consent(Settings(consent_custom_recording=True))
    assert is_safe_webhook("https://ntfy.sh/x") and is_safe_webhook("http://192.168.1.5/on")
    for bad in ("file:///etc/passwd", "ftp://x", "javascript:alert(1)", "", "ntfy.sh/x", "http://"):
        assert not is_safe_webhook(bad)


def test_wipe_all_removes_everything(tmp_path):
    from alertasilente.app import Services
    from alertasilente.privacy import wipe_all
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    sv.update_settings(Settings(sensitivity=0.9, consent_custom_recording=True))
    sv.simulate_event("siren")
    sv.recognizer.add_example("x", __import__("numpy").ones((2, 4)))
    sv.recognizer.save()
    res = wipe_all(sv)
    assert res["events"] == 1 and res["custom_file_removed"] and not (tmp_path / "c.npz").exists()
    assert sv.settings.sensitivity == 0.5 and not sv.settings.consent_custom_recording
    assert sv.db.count_events() == 0 and sv.recognizer.names == []
    sv.close()


def test_no_raw_audio_written_to_disk_during_use(tmp_path, monkeypatch):
    """Tras simular eventos y entrenar sonidos propios no queda ningún archivo de audio en la carpeta de datos."""
    import numpy as np
    from alertasilente.app import Services
    monkeypatch.setenv("ALERTASILENTE_DATA_DIR", str(tmp_path))
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    sv.settings.consent_custom_recording = True
    for _ in range(3):
        sv.add_custom_example("x", np.full(32000, 0.2, dtype=np.float32))
        sv.add_custom_example("__fondo__", np.full(32000, 0.01, dtype=np.float32))
    sv.recognizer.train(cv=False)
    sv.simulate_event("siren")
    sv.close()
    exts = {p.suffix.lower() for p in tmp_path.rglob("*") if p.is_file()}
    assert not exts & {".wav", ".flac", ".ogg", ".mp3", ".raw", ".pcm"}


# ------------------------------------------------------------ notificadores
def make_alert(prio=Priority.HIGH):
    return Alert("siren", "Sirena", "msg", prio, 0.9, color="#E67E22")


def test_ntfy_sends_headers_only_when_enabled_and_safe(monkeypatch):
    sent = []
    monkeypatch.setattr("alertasilente.notifiers._post_async", sent.append)
    NtfyNotifier(Settings()).notify(make_alert())                                   # sin URL
    NtfyNotifier(Settings(ntfy_url="https://ntfy.sh/t", vibration_enabled=False)).notify(make_alert())
    n = NtfyNotifier(Settings(ntfy_url="https://ntfy.sh/t"))
    n.settings.ntfy_url = "file:///etc/passwd"                                       # inseguro
    n.notify(make_alert())
    assert sent == []
    n.settings.ntfy_url = "https://ntfy.sh/t"
    n.notify(make_alert(Priority.CRITICAL))
    req = sent[0]
    assert req.get_header("Priority") == "5" and req.get_header("Tags") == "rotating_light"
    assert req.data == "msg".encode()


def test_light_webhook_template_and_safety(monkeypatch):
    sent = []
    monkeypatch.setattr("alertasilente.notifiers._post_async", sent.append)
    s = Settings(light_url="http://192.168.1.5/on?c={color}&p={priority}&k={key}")
    LightWebhookNotifier(s).notify(make_alert())
    assert sent[0].full_url == "http://192.168.1.5/on?c=E67E22&p=3&k=siren"
    s.light_url = "http://x/{malo}"
    LightWebhookNotifier(s).notify(make_alert())
    s.light_url = "file:///{key}"
    LightWebhookNotifier(s).notify(make_alert())
    s.light_url, s.flash_enabled = "http://x/", False
    LightWebhookNotifier(s).notify(make_alert())
    assert len(sent) == 1


def test_post_async_swallows_network_errors(monkeypatch):
    import urllib.request
    from alertasilente.notifiers import _post_async
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("sin red")))
    t_before = __import__("threading").active_count()
    _post_async(urllib.request.Request("http://x/"))
    import time; time.sleep(0.2)
    assert __import__("threading").active_count() <= t_before + 1


def test_dispatcher_isolates_failures(capsys):
    got = []

    class Bad(ConsoleNotifier):
        def notify(self, alert): raise RuntimeError("falla")
    d = NotificationDispatcher([Bad(), CallbackNotifier(got.append), ConsoleNotifier()])
    d.dispatch(make_alert())
    assert len(got) == 1 and "Sirena" in capsys.readouterr().out


# ------------------------------------------------------------ voz
def test_pick_voice_ignores_false_substring_matches():
    V = types.SimpleNamespace
    voices = [V(id="HKEY/Microsoft/Voices/TTS_MS_EN-US_ZIRA", name="Zira", languages=[]),
              V(id="HKEY/Microsoft/Voices/TTS_MS_ES-MX_SABINA", name="Sabina", languages=[])]
    assert pick_voice(voices, "es").endswith("SABINA") and pick_voice(voices[:1], "es") is None
    assert pick_voice([V(id="v", name="Alex", languages=[b"\x05es-ES"])], "es") == "v"
    assert pick_voice([V(id="v", name="Monica Spanish", languages=[])], "es") == "v"


def test_speech_synthesizer_uses_single_worker_with_fake_engine():
    spoken, props = [], {}

    class FakeEngine:
        def setProperty(self, k, v): props[k] = v
        def getProperty(self, k): return [types.SimpleNamespace(id="es1", name="Paulina Spanish", languages=[])]
        def say(self, t): spoken.append(t)
        def runAndWait(self): pass

    tts = SpeechSynthesizer("es", engine_factory=FakeEngine)
    tts.speak("hola"); tts.speak("   "); tts.speak("adiós")
    tts.close()
    assert spoken == ["hola", "adiós"] and props["voice"] == "es1"


def test_speech_synthesizer_without_engine_does_not_crash():
    def broken():
        raise RuntimeError("sin voces")
    tts = SpeechSynthesizer("es", engine_factory=broken)
    tts.speak("hola")
    tts.close()


def test_settings_migration_adds_experimental_rules_off_once():
    """Quien venía de la edición 2 recibe trueno, gato, fuego y voz apagados; si después los activa, se respeta."""
    import json
    from alertasilente.config import DEFAULT_OFF, RULES_VERSION
    old = json.dumps({"sensitivity": 0.6, "disabled": ["dog_bark"]})           # ajustes guardados sin rules_version
    s = Settings.from_json(old)
    assert set(s.disabled) == {"dog_bark", *DEFAULT_OFF} and s.sensitivity == 0.6
    s.disabled = ["dog_bark"]                                                  # la persona activa todo
    again = Settings.from_json(s.sanitized().to_json())
    assert again.rules_version == RULES_VERSION and again.disabled == ["dog_bark"]


def test_data_directory_keeps_existing_installation_and_uses_backend_for_new_one(monkeypatch, tmp_path):
    import alertasilente.config as config

    monkeypatch.delenv("ALERTASILENTE_DATA_DIR", raising=False)
    monkeypatch.setattr(config, "FROZEN", False)
    monkeypatch.setattr(config, "BASE_DIR", tmp_path)
    monkeypatch.setattr(config, "BACKEND_DIR", tmp_path / "backend")
    assert config.user_data_dir() == tmp_path / "backend" / "data"
    (tmp_path / "data").mkdir()
    assert config.user_data_dir() == tmp_path / "backend" / "data"  # backend aislado
    (tmp_path / "frontend").mkdir()
    assert config.user_data_dir() == tmp_path / "data"


def test_backend_resources_work_without_repository_parent(tmp_path):
    import json
    import os
    import shutil
    import subprocess
    import sys
    from pathlib import Path

    source = Path(__file__).resolve().parents[1] / "backend" / "alertasilente"
    service = tmp_path / "service"
    package = service / "alertasilente"
    package.mkdir(parents=True)
    for name in ("__init__.py", "config.py"):
        shutil.copy2(source / name, package / name)
    env = os.environ.copy()
    env.pop("ALERTASILENTE_DATA_DIR", None)
    env["PYTHONPATH"] = str(service)
    code = "import json; from alertasilente.config import MODELS_DIR, SAMPLES_DIR, DATA_DIR; print(json.dumps([str(MODELS_DIR), str(SAMPLES_DIR), str(DATA_DIR)]))"
    result = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=env, capture_output=True, text=True, check=True)
    assert json.loads(result.stdout) == [str(service / "models"), str(service / "samples"), str(service / "data")]
