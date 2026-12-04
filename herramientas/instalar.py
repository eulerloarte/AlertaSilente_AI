#!/usr/bin/env python3
"""Instalador automático de AlertaSilente AI (solo usa la biblioteca estándar de Python).

    python herramientas/instalar.py                 instala todo en la carpeta backend/.venv, prepara los modelos y revisa el entorno
    python herramientas/instalar.py --ejecutar      además abre la aplicación al terminar
    python herramientas/instalar.py --minimo        solo el núcleo (simulador, pruebas, demo)
    python herramientas/instalar.py --dev           añade pytest, pyinstaller y Pillow (desarrollo)
    python herramientas/instalar.py --sin-modelos   no descarga Whisper (los subtítulos y el dictado lo necesitan)
    python herramientas/instalar.py --simular       muestra lo que haría sin instalar nada

Lee los grupos de requirements.txt (líneas «# [nombre · obligatorio|opcional] descripción»). Cada grupo se instala
por separado: si uno opcional falla, se avisa y se sigue; si falla el núcleo, se detiene con un mensaje claro.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import venv
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIN_PYTHON = (3, 10)
HEADING = re.compile(r"^#\s*\[(?P<name>[^\]·]+?)\s*·\s*(?P<kind>obligatorio|opcional)\]\s*(?P<desc>.*)$")


@dataclass
class Group:
    name: str
    required: bool
    description: str = ""
    packages: list = field(default_factory=list)


def parse_requirements(text: str) -> list:
    """Divide requirements.txt en grupos. Los paquetes antes del primer encabezado van a un grupo «general»."""
    groups, current = [], None
    for raw in text.splitlines():
        line = raw.strip()
        m = HEADING.match(line)
        if m:
            current = Group(m["name"].strip(), m["kind"] == "obligatorio", m["desc"].strip())
            groups.append(current)
            continue
        line = line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        if current is None:
            current = Group("general", True)
            groups.append(current)
        current.packages.append(line)
    return [g for g in groups if g.packages]


def venv_python(root: Path = ROOT, windows: bool = None) -> Path:
    windows = (os.name == "nt") if windows is None else windows
    return root / "backend" / ".venv" / ("Scripts/python.exe" if windows else "bin/python")


def pip_command(python: Path, packages: list) -> list:
    return [str(python), "-m", "pip", "install", "--disable-pip-version-check", *packages]


def system_hints(platform: str = sys.platform) -> list:
    """Paquetes del sistema que pip no puede instalar (solo se avisa; nunca se usa sudo por la persona)."""
    if platform.startswith("linux"):
        return ["Linux: para micrófono y voz instala  sudo apt install libportaudio2 espeak-ng"]
    if platform == "darwin":
        return ["macOS: si falla el micrófono instala  brew install portaudio"]
    return []


class Installer:
    def __init__(self, args, say=print, run=None):
        self.args, self.say = args, say
        self.run = run or (lambda cmd: subprocess.call(cmd, cwd=ROOT))
        self.results: list = []                      # (grupo, ok)

    def step(self, text: str) -> None:
        self.say(f"\n== {text}")

    def ensure_venv(self) -> Path:
        py = venv_python()
        if self.args.simular:
            self.say(f"  (simulación) crear entorno virtual en {ROOT / 'backend' / '.venv'}")
            return py
        if not py.exists():
            self.say("  Creando entorno virtual en backend/.venv ...")
            venv.EnvBuilder(with_pip=True, clear=False).create(ROOT / "backend" / ".venv")
        return py

    def select_groups(self) -> list:
        groups = parse_requirements((ROOT / "backend" / "requirements.txt").read_text(encoding="utf-8"))
        if self.args.minimo:
            groups = [g for g in groups if g.required]
        return groups

    def install_groups(self, py: Path, groups: list) -> bool:
        for g in groups:
            kind = "obligatorio" if g.required else "opcional"
            self.say(f"  - {g.name} ({kind}): {', '.join(g.packages)}")
            if self.args.simular:
                self.say("    (simulación) " + " ".join(pip_command(py, g.packages)))
                self.results.append((g, True))
                continue
            ok = self.run(pip_command(py, g.packages)) == 0
            self.results.append((g, ok))
            if not ok and g.required:
                self.say(f"\nNo se pudo instalar «{g.name}», que es obligatorio. Revisa tu conexión a internet y que tu "
                         f"Python sea de 64 bits y de la versión {MIN_PYTHON[0]}.{MIN_PYTHON[1]} a 3.13.")
                return False
            if not ok:
                self.say(f"    Aviso: «{g.name}» no se instaló. {g.description} dejará de funcionar, el resto sí.")
        return True

    def install_dev(self, py: Path) -> None:
        if self.args.dev:
            extra = ["pytest>=8.0", "pytest-cov>=5.0", "pyinstaller>=6.0", "pyflakes>=3.0", "Pillow>=10.0"]
            self.step("Herramientas de desarrollo")
            if self.args.simular:
                self.say("  (simulación) " + " ".join(pip_command(py, extra)))
            elif self.run(pip_command(py, extra)) != 0:
                self.say("  Aviso: no se pudieron instalar algunas herramientas de desarrollo.")

    def prepare_models(self, py: Path) -> None:
        if self.args.sin_modelos or self.args.minimo:
            return
        names = {g.name for g, ok in self.results if ok}
        if "subtítulos" not in names:
            return
        self.step("Preparando los modelos (YAMNet ya viene incluido; se descarga Whisper, necesita internet)")
        cmd = [str(py), str(ROOT / "scripts" / "precache_models.py")]
        if self.args.simular:
            self.say("  (simulación) " + " ".join(cmd))
        elif self.run(cmd) != 0:
            self.say("  Aviso: no se descargó Whisper. La detección de sonidos funciona igual; "
                     "para subtítulos y dictado ejecuta de nuevo con internet.")

    def doctor(self, py: Path) -> bool:
        self.step("Revisando el entorno")
        cmd = [str(py), str(ROOT / "backend" / "main.py"), "doctor"]
        if self.args.simular:
            self.say("  (simulación) " + " ".join(cmd))
            return True
        return self.run(cmd) == 0

    def summary(self) -> None:
        self.step("Resumen")
        for g, ok in self.results:
            self.say(f"  [{'OK' if ok else 'FALLÓ':5}] {g.name:12} {g.description}")
        for hint in system_hints():
            self.say("  Nota: " + hint)

    def main(self) -> int:
        if sys.version_info < MIN_PYTHON:
            self.say(f"Se necesita Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} o más nuevo; tienes "
                     f"{sys.version.split()[0]}. Descárgalo de https://www.python.org/downloads/")
            return 2
        self.say("AlertaSilente AI - instalación automática")
        self.step("Entorno virtual")
        py = self.ensure_venv()
        self.step("Bibliotecas")
        if not self.args.simular:
            self.run([str(py), "-m", "pip", "install", "--upgrade", "pip", "--disable-pip-version-check", "-q"])
        if not self.install_groups(py, self.select_groups()):
            return 1
        self.install_dev(py)
        self.prepare_models(py)
        healthy = self.doctor(py)
        self.summary()
        if self.args.simular:
            self.say("\nSimulación terminada: no se instaló nada.")
            return 0
        launcher = "herramientas/INICIAR.bat" if os.name == "nt" else "./herramientas/iniciar.sh"
        self.say(f"\nListo. Para abrir la aplicación: {launcher}   (en el celular: {launcher.replace('INICIAR', 'INICIAR_CELULAR').replace('iniciar', 'iniciar_celular')})")
        if not healthy:
            self.say("El diagnóstico encontró algo obligatorio que falta: revisa las líneas marcadas FALTA.")
            return 1
        if self.args.ejecutar:
            self.say("\nAbriendo AlertaSilente AI...")
            return self.run([str(py), str(ROOT / "backend" / "main.py"), "gui"])
        return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Instala AlertaSilente AI y todas sus bibliotecas.")
    p.add_argument("--ejecutar", action="store_true", help="abrir la aplicación al terminar")
    p.add_argument("--minimo", action="store_true", help="solo el núcleo (sin interfaz, micrófono, celular ni voz)")
    p.add_argument("--dev", action="store_true", help="añadir herramientas de desarrollo y pruebas")
    p.add_argument("--sin-modelos", action="store_true", help="no descargar Whisper")
    p.add_argument("--simular", action="store_true", help="mostrar los pasos sin instalar nada")
    return p


def main(argv=None) -> int:
    return Installer(build_parser().parse_args(argv)).main()


if __name__ == "__main__":
    sys.exit(main())
