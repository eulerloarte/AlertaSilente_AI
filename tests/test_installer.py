"""El instalador (instalar.py) se prueba sin instalar nada: lectura de requirements.txt, comandos y manejo de fallos."""
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "herramientas"))
import instalar  # noqa: E402


def test_requirements_groups_are_parsed():
    groups = instalar.parse_requirements((ROOT / "backend" / "requirements.txt").read_text(encoding="utf-8"))
    names = [g.name for g in groups]
    assert names[0] == "núcleo" and groups[0].required
    for needed in ("interfaz", "micrófono", "celular", "subtítulos", "voz"):
        assert needed in names and not next(g for g in groups if g.name == needed).required
    pkgs = {p.split(">=")[0] for g in groups for p in g.packages}
    # todo lo que importa el código del proyecto está declarado
    assert {"numpy", "scipy", "soundfile", "ai-edge-litert", "PySide6", "sounddevice", "cryptography", "segno",
            "faster-whisper", "pyttsx3"} <= pkgs
    assert all(">=" in p for g in groups for p in g.packages)           # versiones mínimas declaradas


def test_parse_ignores_comments_options_and_extras():
    text = "# [a · obligatorio] x\nfoo>=1  # nota\n-r otro.txt\n# bar>=2\n\n# [b · opcional] y\nbaz\n"
    groups = instalar.parse_requirements(text)
    assert [(g.name, g.required, g.packages) for g in groups] == [("a", True, ["foo>=1"]), ("b", False, ["baz"])]
    assert instalar.parse_requirements("foo\nbar")[0].name == "general"


def test_pip_command_and_venv_paths():
    cmd = instalar.pip_command(Path("/x/.venv/bin/python"), ["numpy>=1.26", "scipy"])
    assert cmd[1:5] == ["-m", "pip", "install", "--disable-pip-version-check"] and cmd[-2:] == ["numpy>=1.26", "scipy"]
    assert instalar.venv_python(Path("/p"), windows=True).as_posix() == "/p/backend/.venv/Scripts/python.exe"
    assert instalar.venv_python(Path("/p"), windows=False).as_posix() == "/p/backend/.venv/bin/python"


def test_dry_run_installs_nothing(capsys):
    called = []
    args = instalar.build_parser().parse_args(["--simular", "--dev"])
    rc = instalar.Installer(args, run=lambda cmd: called.append(cmd) or 0).main()
    out = capsys.readouterr().out
    assert rc == 0 and called == [] and "Simulación terminada" in out and "pytest" in out and "faster-whisper" in out


def test_minimo_only_installs_required_and_skips_models(capsys):
    cmds = []
    args = instalar.build_parser().parse_args(["--minimo"])
    inst = instalar.Installer(args, run=lambda cmd: cmds.append(cmd) or 0)
    groups = inst.select_groups()
    assert [g.name for g in groups] == ["núcleo"]
    inst.results = [(g, True) for g in groups]
    inst.prepare_models(Path("py"))
    assert cmds == []


def test_optional_failure_continues_and_required_failure_stops():
    said = []
    args = instalar.build_parser().parse_args([])
    optional_fail = instalar.Installer(args, say=said.append,
                                       run=lambda cmd: 1 if "PySide6>=6.6" in cmd else 0)
    assert optional_fail.install_groups(Path("py"), optional_fail.select_groups()) is True
    assert any("interfaz" in m and "no se instaló" in m for m in said)
    assert [ok for g, ok in optional_fail.results if g.name == "interfaz"] == [False]
    assert all(ok for g, ok in optional_fail.results if g.name != "interfaz")
    said.clear()
    required_fail = instalar.Installer(args, say=said.append, run=lambda cmd: 1)
    assert required_fail.install_groups(Path("py"), required_fail.select_groups()) is False
    assert len(required_fail.results) == 1 and any("obligatorio" in m for m in said)   # se detiene en el núcleo


def test_old_python_is_rejected(monkeypatch, capsys):
    monkeypatch.setattr(instalar, "MIN_PYTHON", (99, 0))
    assert instalar.main(["--simular"]) == 2
    assert "Python 99.0" in capsys.readouterr().out


def test_launchers_exist_and_point_to_installer():
    assert "instalar.py" in (ROOT / "herramientas" / "INSTALAR_Y_EJECUTAR.bat").read_text(encoding="utf-8")
    assert "instalar.py" in (ROOT / "herramientas" / "instalar_y_ejecutar.sh").read_text(encoding="utf-8")
    assert "main.py web --lan" in (ROOT / "herramientas" / "INICIAR_CELULAR.bat").read_text(encoding="utf-8")
    assert "main.py web --lan" in (ROOT / "herramientas" / "iniciar_celular.sh").read_text(encoding="utf-8")
    for name in ("instalar_y_ejecutar.sh", "iniciar.sh", "iniciar_celular.sh"):
        assert (ROOT / "herramientas" / name).read_bytes().startswith(b"#!")
        if sys.platform == "win32":
            continue  # NTFS no expone el bit POSIX; también se verifica en la entrada ZIP.
        assert (ROOT / "herramientas" / name).stat().st_mode & 0o111, f"{name} debe ser ejecutable"
