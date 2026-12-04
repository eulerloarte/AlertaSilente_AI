"""AlertaSilente AI: percepción sonora y comunicación accesible."""
__version__ = "1.0.0"

# Mantiene los imports alertasilente.gui existentes con la interfaz fuera del backend.
from pathlib import Path
import sys
if not getattr(sys, "frozen", False):
    __path__.append(str(Path(__file__).resolve().parents[2] / "frontend" / "desktop"))
