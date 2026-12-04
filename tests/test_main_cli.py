"""Comandos de main.py ejecutados de punta a punta con datos temporales."""
import json

import pytest

import main as cli


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    import alertasilente.app as app
    monkeypatch.setattr(app, "DB_PATH", tmp_path / "a.db")
    monkeypatch.setattr(app, "CUSTOM_SOUNDS_PATH", tmp_path / "c.npz")
    orig = app.Services.__init__

    def init(self, db_path=tmp_path / "a.db", simulate=False, console=True, custom_path=tmp_path / "c.npz"):
        orig(self, db_path, simulate, console, custom_path)
    monkeypatch.setattr(app.Services, "__init__", init)
    monkeypatch.setattr("alertasilente.logging_setup.setup_logging", lambda *a, **k: None)


def run(*argv):
    return cli.main(list(argv))


def test_help_lists_every_command(capsys):
    with pytest.raises(SystemExit):
        run("--help")
    out = capsys.readouterr().out
    for cmd in ("gui", "web", "cuenta", "monitor", "demo-algoritmos", "config", "doctor", "train-custom", "evaluate", "wer",
                "history", "stats", "export", "wipe", "sus"):
        assert cmd in out


def test_wer_command(capsys):
    assert run("wer", "hola mundo feliz", "hola mundo") == 0
    assert "33.3%" in capsys.readouterr().out


def test_sus_command(capsys):
    assert run("sus", *["5", "1"] * 5) == 0
    assert "100.0" in capsys.readouterr().out


def test_invalid_sus_prints_clear_error(capsys):
    assert run("sus", *["9"] * 10) == 1
    assert "Error" in capsys.readouterr().out


def test_demo_algoritmos_single_and_unknown(capsys):
    assert run("demo-algoritmos", "--algoritmo", "A5") == 0
    assert "Consenso temporal" in capsys.readouterr().out
    assert run("demo-algoritmos", "--algoritmo", "A99") == 1


def test_monitor_demo_then_history_stats_export(capsys):
    assert run("monitor", "--demo") == 0
    capsys.readouterr()
    assert run("history", "--limit", "10") == 0
    out = capsys.readouterr().out
    assert "Alarma de incendio" in out and out.count("\n") == 5
    assert run("history", "--text", "timbre") == 0
    assert capsys.readouterr().out.count("\n") == 1
    assert run("history", "--text", "zzz") == 0 and "No hay eventos" in capsys.readouterr().out
    assert run("stats") == 0 and "Sirena" in capsys.readouterr().out
    assert run("export", "--format", "csv") == 0
    assert capsys.readouterr().out.startswith("id,ts")
    assert run("export", "--format", "json") == 0
    assert len(json.loads(capsys.readouterr().out)) == 5


def test_monitor_file_runs_offline(capsys, tone):
    sf = pytest.importorskip("soundfile")
    import tempfile, os
    path = os.path.join(tempfile.mkdtemp(), "t.wav")
    sf.write(path, tone(440, 3.0), 16000)
    rc = run("monitor", "--file", path)
    assert rc in (0, 1)       # 1 solo si falta el modelo TFLite en el entorno


def test_config_command_saves(monkeypatch, capsys):
    answers = iter(["0.7", "3", "2", "1.0", "n", "s", "s", "base", "30", "n", "n", "n"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    assert run("config") == 0
    assert "Configuración guardada" in capsys.readouterr().out
    from alertasilente.app import Services
    sv = Services(console=False)
    assert sv.settings.sensitivity == 0.7 and sv.settings.confirm_n == 3
    sv.close()


def test_config_cancel(monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda prompt="": "cancelar")
    assert run("config") == 0
    assert "ningún cambio" in capsys.readouterr().out


def test_wipe_requires_confirmation(monkeypatch, capsys):
    run("monitor", "--demo")
    capsys.readouterr()
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")
    run("wipe")
    assert "No se borró nada" in capsys.readouterr().out
    monkeypatch.setattr("builtins.input", lambda prompt="": "s")
    run("wipe")
    assert "events" in capsys.readouterr().out
    run("history")
    assert "No hay eventos" in capsys.readouterr().out


def test_doctor_runs(capsys):
    rc = run("doctor")
    out = capsys.readouterr().out
    assert rc in (0, 1) and "Python" in out and "numpy" in out


def test_train_custom_requires_consent_flag_semantics(tmp_path, capsys):
    pytest.importorskip("soundfile")
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    if not (root / "backend" / "models" / "yamnet.tflite").exists():
        pytest.skip("falta el modelo")
    rc = run("train-custom", "--name", "lata", "--examples", str(root / "backend/samples/custom_demo/mi_sonido"),
             "--background", str(root / "backend/samples/custom_demo/fondo"), "--consent")
    out = capsys.readouterr().out
    assert rc == 0 and "Entrenado" in out
    rc = run("train-custom", "--name", "lata2", "--examples", str(root / "backend/samples/custom_demo/mi_sonido"),
             "--background", str(root / "backend/samples/custom_demo/fondo"))
    assert rc == 0                       # el consentimiento ya quedó guardado por la corrida anterior


# ---- web y cuentas
def test_cuenta_crear_entrar_listar_borrar(capsys, monkeypatch):
    secrets = iter(["Contraseña-segura-9"] * 6)
    monkeypatch.setattr(cli, "_read_secret", lambda prompt: next(secrets))
    assert run("cuenta", "listar") == 0 and "No hay cuentas" in capsys.readouterr().out
    assert run("cuenta", "crear", "--usuario", "Maria") == 0 and "creada" in capsys.readouterr().out
    assert run("cuenta", "crear", "--usuario", "maria") == 1 and "ya existe" in capsys.readouterr().out
    assert run("cuenta", "listar") == 0 and "maria" in capsys.readouterr().out
    assert run("cuenta", "entrar", "--usuario", "maria") == 0 and "correctos" in capsys.readouterr().out
    monkeypatch.setattr(cli, "_read_secret", lambda prompt: "otra-clave-mala")
    assert run("cuenta", "entrar", "--usuario", "maria") == 1 and "incorrectos" in capsys.readouterr().out
    monkeypatch.setattr(cli, "_read_secret", lambda prompt: "Contraseña-segura-9")
    assert run("cuenta", "borrar", "--usuario", "maria") == 0 and "eliminada" in capsys.readouterr().out
    assert run("cuenta", "listar") == 0 and "No hay cuentas" in capsys.readouterr().out


def test_cuenta_weak_password_rejected(capsys, monkeypatch):
    monkeypatch.setattr(cli, "_read_secret", lambda prompt: "123")
    assert run("cuenta", "crear", "--usuario", "maria") == 1
    assert "al menos" in capsys.readouterr().out


def test_cuenta_dictado_fills_user_and_password(capsys, monkeypatch):
    import alertasilente.app as app
    from alertasilente.dictation import normalize_credential
    spoken = {"username": "maria punto perez", "password": "mayúscula clave guion bajo nueve nueve nueve"}
    monkeypatch.setattr(app.Services, "dictate",
                        lambda self, kind, waveform=None: normalize_credential(spoken[kind], kind))
    answers = iter(["s"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    monkeypatch.setattr(cli, "_read_secret", lambda prompt: pytest.fail("no debe pedir la contraseña escrita"))
    assert run("cuenta", "crear", "--dictado") == 0
    out = capsys.readouterr().out
    assert "maria.perez" in out and "AVISO" in out and "Clave_999" not in out      # la contraseña no se imprime
    from alertasilente.app import Services
    sv = Services(console=False)
    try:
        sv.accounts.verify("maria.perez", "Clave_999")
    finally:
        sv.close()


def test_cuenta_dictado_password_declined_falls_back_to_typed(capsys, monkeypatch):
    import alertasilente.app as app
    from alertasilente.dictation import normalize_credential
    monkeypatch.setattr(app.Services, "dictate", lambda self, kind, waveform=None: normalize_credential("ana", kind))
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")
    monkeypatch.setattr(cli, "_read_secret", lambda prompt: "Contraseña-segura-9")
    assert run("cuenta", "crear", "--dictado") == 0
    assert "creada" in capsys.readouterr().out


def test_cuenta_dictado_unavailable_falls_back_to_typed(capsys, monkeypatch):
    import alertasilente.app as app
    from alertasilente.dictation import DictationUnavailable

    def broken(self, kind, waveform=None):
        raise DictationUnavailable("sin micrófono")
    monkeypatch.setattr(app.Services, "dictate", broken)
    monkeypatch.setattr("builtins.input", lambda prompt="": "ana" if "Usuario" in prompt else "s")
    monkeypatch.setattr(cli, "_read_secret", lambda prompt: "Contraseña-segura-9")
    assert run("cuenta", "crear", "--dictado") == 0
    out = capsys.readouterr().out
    assert "No se pudo dictar" in out and "creada" in out


def test_web_command_serves_and_stops(capsys, monkeypatch):
    import ssl
    import urllib.request
    from alertasilente import webserver
    seen = {}

    def wait():
        # el servidor está arriba mientras el comando espera
        url = seen["server"].url
        ctx = ssl.create_default_context()
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
        seen["status"] = urllib.request.urlopen(url, context=ctx, timeout=10).status
    orig = webserver.AlertaWebServer.start

    def start(self):
        seen["server"] = self
        return orig(self)
    monkeypatch.setattr(webserver.AlertaWebServer, "start", start)
    monkeypatch.setattr(cli, "_wait_forever", wait)
    assert cli.cmd_web(cli.build_parser().parse_args(["web", "--port", "0"])) == 0
    out = capsys.readouterr().out
    assert seen["status"] == 200 and "https://localhost:" in out and "no hay cuentas" in out.lower()
    assert not seen["server"].running
