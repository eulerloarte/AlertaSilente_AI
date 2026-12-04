"""Descarga ESC-50 (2000 clips, 50 clases, licencia CC BY-NC: solo uso no comercial)."""
import io
import urllib.request
import zipfile
from pathlib import Path

URL = "https://github.com/karolpiczak/ESC-50/archive/refs/heads/master.zip"
DEST = Path(__file__).resolve().parent.parent / "data"

if __name__ == "__main__":
    DEST.mkdir(exist_ok=True)
    print("Descargando ESC-50 (~600 MB)... puede tardar.")
    with urllib.request.urlopen(URL) as resp:
        data = resp.read()
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        zf.extractall(DEST)
    print(f"Listo: {DEST / 'ESC-50-master'}")
