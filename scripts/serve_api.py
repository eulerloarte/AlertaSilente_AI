"""Servidor local de desarrollo para los mismos handlers serverless usados en Vercel."""
from __future__ import annotations

import argparse
import os
import sys
from http.server import ThreadingHTTPServer
from importlib import import_module
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from api.index import handler  # noqa: E402


def load_local_database_url():
    """Solo para desarrollo: el entorno explícito prevalece sobre .env.local."""
    if "DATABASE_URL" in os.environ:
        return
    path = ROOT / ".env.local"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, separator, value = line.partition("=")
        if separator and key.strip() == "DATABASE_URL":
            os.environ["DATABASE_URL"] = value.strip().strip('"').strip("'")
            return


def main():
    parser = argparse.ArgumentParser(description="API serverless local de AlertaSilente")
    parser.add_argument("--port", type=int, default=os.environ.get("ALERTASILENTE_DEV_API_PORT") or 8001)
    args = parser.parse_args()
    load_local_database_url()
    if os.environ.get("DATABASE_URL", "").strip():
        try:
            import_module("psycopg")
            import_module("segno")
        except ImportError:
            parser.exit(1, "Faltan dependencias de la API compartida. Instálalas con python -m pip install -r requirements.txt\n")
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    print(f"API compartida de AlertaSilente en http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
