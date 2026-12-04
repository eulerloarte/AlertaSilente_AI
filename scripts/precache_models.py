"""Verifica YAMNet (incluido en models/) y DESCARGA Whisper para subtítulos sin internet.
Ejecútalo con internet ANTES de la feria. Whisper 'base' pesa ~150 MB."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
import numpy as np


def main(whisper_size: str = "base") -> int:
    ok = True
    print("1/3 Verificando YAMNet (incluido en el proyecto)...")
    try:
        from alertasilente.classifier import load_default_model
        m = load_default_model()
        t0 = time.time()
        m.analyze(np.zeros(32000, dtype=np.float32))
        print(f"    OK ({type(m).__name__}): {len(m.class_names)} clases, 2 s de audio en {(time.time()-t0)*1000:.0f} ms")
    except Exception as exc:
        ok = False
        print(f"    FALLO: {exc}")
    print("2/3 Verificando los modelos de rostro (YuNet + SFace, incluidos)...")
    try:
        from alertasilente.face import FaceEngine
        FaceEngine()
        print("    OK")
    except Exception as exc:
        print(f"    AVISO: {exc}\n    (Solo afecta al inicio de sesión con la cara; pip install opencv-python-headless.)")
    print(f"3/3 Descargando Whisper '{whisper_size}' (subtítulos)...")
    try:
        from alertasilente.transcription import SpeechTranscriber
        SpeechTranscriber(whisper_size, "es").transcribe(np.zeros(16000, dtype=np.float32))
        print("    OK")
    except Exception as exc:
        ok = False
        print(f"    FALLO: {exc}\n    (La detección de sonidos funciona igual; solo los subtítulos necesitan este modelo.)")
    print("\nTodo listo para usar sin internet." if ok else "\nRevisa tu conexión y vuelve a ejecutar.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:2]))
