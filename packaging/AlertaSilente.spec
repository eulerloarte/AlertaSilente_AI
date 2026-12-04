# -*- mode: python ; coding: utf-8 -*-
# PyInstaller: genera dist/AlertaSilente/ (carpeta con AlertaSilente(.exe) sin consola y AlertaSilente-cli(.exe) con consola).
# Uso (desde la raíz del proyecto):  pyinstaller --noconfirm packaging/AlertaSilente.spec
# IMPORTANTE: PyInstaller no hace compilación cruzada: el .exe se genera ejecutando esto EN WINDOWS.
import importlib.util
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).parent
datas, binaries, hiddenimports = [], [], []


def have(name):
    return importlib.util.find_spec(name) is not None


# Recursos de solo lectura que la aplicación busca junto al código (config.BASE_DIR = sys._MEIPASS)
datas += [(str(ROOT / "backend" / "models" / "yamnet.tflite"), "models"),
          (str(ROOT / "backend" / "models" / "yamnet_class_map.csv"), "models"),
          (str(ROOT / "backend" / "models" / "face"), "models/face"),   # reconocimiento facial (YuNet + SFace)
          (str(ROOT / "backend" / "samples"), "samples"),
          (str(ROOT / "frontend" / "web"), "web"),
          (str(ROOT / "frontend" / "desktop" / "gui"), "alertasilente/gui"),                 # app web/móvil (PWA) que sirve `backend/main.py web`
          (str(ROOT / "LICENCIAS_Y_ATRIBUCIONES.md"), ".")]

for pkg in ("ai_edge_litert", "faster_whisper", "ctranslate2", "tokenizers", "sounddevice", "soundfile", "pyttsx3"):
    if have(pkg):
        try:
            d, b, h = collect_all(pkg)
            datas += d; binaries += b; hiddenimports += h
        except Exception as exc:                      # p. ej. sounddevice sin PortAudio en el equipo de compilación
            print(f"AVISO: no se pudo recolectar {pkg}: {exc}")
if have("pyttsx3"):
    hiddenimports += collect_submodules("pyttsx3.drivers")
hiddenimports += ["scipy.signal"]
hiddenimports += ["alertasilente.gui." + name for name in
                  ("desktop", "main_window", "theme", "qt_icons", "qr", "login", "camera_dialog")]
for pkg in ("cryptography", "segno", "cv2"):               # HTTPS local y código QR para el celular
    if have(pkg):
        hiddenimports += collect_submodules(pkg)
if have("PySide6"):
    hiddenimports += ["PySide6.QtSvg", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets"]   # ventana web de escritorio

EXCLUDES = ["tensorflow", "tensorflow_hub", "torch", "sklearn", "librosa", "matplotlib", "pandas", "IPython",
            "tkinter", "PySide6.Qt3DCore"]   # QtWebEngine ahora se incluye: muestra la interfaz única

a = Analysis([str(ROOT / "backend" / "main.py")], pathex=[str(ROOT / "backend"), str(ROOT / "frontend" / "desktop")], binaries=binaries, datas=datas,
             hiddenimports=hiddenimports, excludes=EXCLUDES, noarchive=False)
pyz = PYZ(a.pure)

exe_gui = EXE(pyz, a.scripts, [], exclude_binaries=True, name="AlertaSilente", console=False)
exe_cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name="AlertaSilente-cli", console=True)
coll = COLLECT(exe_gui, exe_cli, a.binaries, a.datas, name="AlertaSilente")
